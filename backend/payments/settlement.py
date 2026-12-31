"""Shared by verified callbacks, signed webhooks and offline reconciliation."""
from django.db import transaction
from django.utils import timezone
from orders.models import Order, ExchangeRequest
from workshops.models import Booking
from .models import Payment, Refund, SettlementIssue


def issue(reference, problem):
    SettlementIssue.objects.update_or_create(
        reference=str(reference)[:255], problem=problem, defaults={'resolved': False})
    return False


def captured(data, oid, pid, amount):
    return bool(oid and pid and amount > 0 and data.get('id') == pid
                and data.get('order_id') == oid and data.get('currency') == 'INR'
                and data.get('amount') == int(amount * 100)
                and data.get('status') == 'captured' and data.get('captured') is True)


@transaction.atomic
def settle(data, signature='', expected_id=None):
    oid, pid = data.get('order_id'), data.get('id')
    if not oid or not pid or (expected_id and pid != expected_id):
        return issue(oid or 'missing', 'Invalid identifiers')
    ref = f'{oid}/{pid}'
    order_id = Payment.objects.filter(razorpay_order_id=oid).values_list('order_id', flat=True).first()
    if order_id:
        order = Order.objects.select_for_update().get(pk=order_id)
        obj = Payment.objects.select_for_update().get(order=order)
        if (obj.amount != order.total_amount or obj.currency != 'INR'
                or order.payment_method == 'cod' or obj.razorpay_order_id != oid):
            return issue(ref, 'Order mismatch')
        amount = obj.amount
        done = obj.status in ('captured', 'refunded')
        allowed = order.status == 'pending' and obj.status in ('pending', 'created', 'failed')
    else:
        obj = Booking.objects.select_for_update().filter(razorpay_order_id=oid).first()
        if obj:
            amount = obj.amount
            done = obj.payment_status == 'confirmed'
            allowed = obj.payment_status == 'pending'
        else:
            obj = ExchangeRequest.objects.select_for_update().filter(razorpay_order_id=oid).first()
            if not obj:
                return issue(ref, 'Unknown provider order')
            amount = obj.amount_to_pay
            done = obj.payment_status == 'paid'
            allowed = obj.payment_status == 'pending' and obj.status not in ('rejected', 'cancelled')
    if not captured(data, oid, pid, amount):
        return issue(ref, 'Capture evidence mismatch')
    if done and obj.razorpay_payment_id == pid:
        return True
    if done or not allowed:
        return issue(ref, 'Late or conflicting capture')
    obj.razorpay_payment_id = pid
    if signature:
        obj.razorpay_signature = signature
    if isinstance(obj, Payment):
        obj.status = 'captured'
        obj.captured_at = timezone.now()
        obj.payment_method = data.get('method')
        obj.save()
        order.status = 'confirmed'
        order.save(update_fields=['status'])
    else:
        obj.payment_status = 'confirmed' if isinstance(obj, Booking) else 'paid'
        obj.save(update_fields=['payment_status', 'razorpay_payment_id', 'razorpay_signature', 'updated_at'])
    return True


def verify_capture(client, oid, pid, signature):
    try:
        data = client.payment.fetch(pid)
    except Exception:
        return False
    if data.get('order_id') != oid:
        return issue(oid, 'Provider order mismatch')
    return settle(data, signature, pid)


@transaction.atomic
def reconcile_refund(data):
    pid, rid = data.get('payment_id'), data.get('id')
    if not pid or not rid:
        return issue('refund', 'Missing refund identifiers')
    payment = Payment.objects.select_for_update().filter(razorpay_payment_id=pid).first()
    refund = payment and payment.refunds.select_for_update().filter(razorpay_refund_id=rid).first()
    state = data.get('status')
    # A webhook can beat the synchronous submission response or follow a timeout.
    notes = data.get('notes')
    local = notes.get('local_refund') if isinstance(notes, dict) else None
    if (payment and not refund and str(local).isdigit() and state in ('pending', 'failed', 'processed')
            and data.get('currency') == payment.currency):
        refund = payment.refunds.select_for_update().filter(
            pk=local, status='pending', razorpay_refund_id__isnull=True, request_key__isnull=False).first()
        if refund and data.get('amount') == int(refund.amount * 100):
            refund.razorpay_refund_id = rid
            refund.save(update_fields=['razorpay_refund_id'])
    if (not refund or data.get('amount') != int(refund.amount * 100)
            or data.get('currency') != payment.currency or state not in ('processed', 'failed', 'pending')):
        return issue(rid, 'Unmatched refund')
    if refund.status == state:
        return True
    if refund.status != 'pending':
        return issue(rid, 'Conflicting refund state')
    refund.status = state
    if state == 'processed':
        refund.processed_at = timezone.now()
    refund.save()
    if sum(r.amount for r in payment.refunds.filter(status='processed')) == payment.amount:
        payment.status = 'refunded'
        payment.save(update_fields=['status', 'updated_at'])
    return True
