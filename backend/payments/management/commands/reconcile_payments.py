"""Offline reconciliation against reviewed records. No gateway client."""
import json
from datetime import timedelta
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from orders.models import Order
from payments.models import Payment, Refund, SettlementIssue
from payments.settlement import issue, reconcile_refund, settle
from workshops.models import Booking, Workshop


def release(row, cutoff):
    # The reviewed record must explicitly attest no open authorization or capture.
    kind, pk = row['kind'], row['local_id']
    reference = f'{kind}:{pk}'
    if row.get('verified_unpaid') is not True:
        return issue(reference, 'Unverified hold')
    if kind == 'order':
        order = Order.objects.select_for_update().get(pk=pk)
        payment = Payment.objects.select_for_update().filter(order=order).first()
        oid = payment.razorpay_order_id if payment else None
        if (order.payment_method == 'cod' or order.created_at >= cutoff
                or oid != row['order_id'] or (payment and (payment.razorpay_payment_id
                    or payment.status not in ('pending', 'created', 'failed', 'cancelled')))):
            return issue(reference, 'Order cannot be released')
        if order.status == 'cancelled':
            return True
        if order.status != 'pending':
            return issue(reference, 'Order already progressed')
        if payment:
            payment.status = 'cancelled'
            payment.save(update_fields=['status', 'updated_at'])
        order.status = 'cancelled'
        order.save(update_fields=['status'])
        return True
    booking = Booking.objects.select_for_update().get(pk=pk)
    if (booking.booking_date >= cutoff or booking.razorpay_order_id != row['order_id']
            or booking.razorpay_payment_id or booking.payment_status == 'confirmed'):
        return issue(reference, 'Booking cannot be released')
    if booking.payment_status != 'pending':
        return True
    if booking.workshop_id:
        workshop = Workshop.objects.select_for_update().get(pk=booking.workshop_id)
        if booking.seats <= 0 or workshop.available_slots + booking.seats > workshop.total_slots:
            return issue(reference, 'Invalid seat balance')
        workshop.available_slots += booking.seats
        workshop.save(update_fields=['available_slots'])
    booking.payment_status = 'failed'
    booking.save(update_fields=['payment_status', 'updated_at'])
    return True


class Command(BaseCommand):
    help = 'Preview offline reconciliation and overdue holds. Only --apply commits reviewed records.'

    def add_arguments(self, parser):
        parser.add_argument('--file')
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(minutes=30)
        try:
            rows = json.loads(Path(options['file']).read_text(encoding='utf8')) if options['file'] else []
            if not isinstance(rows, list):
                raise ValueError
            # Apply financial evidence before considering any releases.
            for row in sorted(rows, key=lambda r: {'capture': 0, 'refund': 1, 'order': 2, 'booking': 2}[r['kind']]):
                kind = row['kind']
                if kind == 'capture':
                    ok = settle(row)
                elif kind == 'refund':
                    ok = reconcile_refund(row)
                elif kind in ('order', 'booking'):
                    if any(r['kind'] == 'capture' and r.get('order_id') == row['order_id'] for r in rows):
                        ok = issue(row['order_id'], 'Conflicting release evidence')
                    else:
                        ok = release(row, cutoff)
                else:
                    raise ValueError
                self.stdout.write(f"{kind} {row.get('id', row.get('local_id'))}: {'matched' if ok else 'review'}")
        except (ValueError, KeyError, TypeError, OSError, Order.DoesNotExist, Booking.DoesNotExist) as exc:
            raise CommandError('Invalid evidence file or local ID. Batch rolled back.') from exc
        for obj in Order.objects.filter(status='pending', created_at__lt=cutoff).exclude(payment_method='cod'):
            self.stdout.write(f'Overdue order {obj.pk}')
        for pk in Booking.objects.filter(payment_status='pending', booking_date__lt=cutoff).values_list('pk', flat=True):
            self.stdout.write(f'Overdue booking {pk}')
        for pk in Refund.objects.filter(status='pending').values_list('pk', flat=True):
            self.stdout.write(f'Pending refund {pk}')
        for item in SettlementIssue.objects.filter(resolved=False):
            self.stdout.write(f'{item.reference}: {item.problem}')
        if not options['apply']:
            transaction.set_rollback(True)
            self.stdout.write('Preview only. No changes committed.')
