from django.db import transaction
from .settlement import issue, verify_capture, settle, reconcile_refund
import razorpay
import json
import hmac
import hashlib
from django.core import signing
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.http import JsonResponse
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from orders.models import Order
from .models import Payment, Refund
from .serializers import (
    PaymentCreateSerializer, 
    PaymentVerificationSerializer,
    PaymentSerializer,
    RefundCreateSerializer,
    RefundSerializer
)


def owns_order(request, order):
    if order.user_id:
        return order.user_id == request.user.pk
    token = request.data.get('guest_payment_token')
    if not isinstance(token, str):
        return False
    try:
        return signing.loads(token, salt='checkout-payment', max_age=1800) == order.pk
    except signing.BadSignature:
        return False


# Initialize Razorpay client
def get_razorpay_client():
    return razorpay.Client(
        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    )


@api_view(['POST'])
@permission_classes([AllowAny])
@transaction.atomic
def create_payment_order(request):
    """
    Create a Razorpay order for given order (supports guest & authenticated users).
    POST /api/payments/create-order/
    Guests must present the signed token returned when checkout started.
    """
    serializer = PaymentCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    
    order_id = serializer.validated_data['order_id']
    try:
        order = Order.objects.select_for_update().get(id=order_id)
    except Order.DoesNotExist:
        return Response(
            {'error': 'Order not found'},
            status=status.HTTP_404_NOT_FOUND
        )
    
    if not owns_order(request, order):
        return Response({'error': 'Access denied'}, status=403)
    if order.status != 'pending' or order.payment_method == 'cod':
        return Response({'error': 'Order is not payable'}, status=409)
    try:
        payment = Payment.objects.select_for_update().filter(order=order).first()
        if payment:
            if (payment.status not in ('created', 'failed', 'pending')
                    or not payment.razorpay_order_id or payment.amount != order.total_amount
                    or payment.currency != 'INR'):
                return Response({'error': 'Payment requires review'}, status=409)
            payment.status = 'created'
            payment.save(update_fields=['status', 'updated_at'])
        else:
            # Create Razorpay order
            client = get_razorpay_client()
            razorpay_order = client.order.create({
                'amount': int(order.total_amount * 100),  # Convert to paise
                'currency': 'INR',
                'receipt': f'order_{order.id}',
                'payment_capture': 1
            })
            
            # Create payment record
            payment = Payment.objects.create(
                order=order,
                razorpay_order_id=razorpay_order['id'],
                amount=order.total_amount,
                currency='INR',
                status=Payment.PaymentStatus.CREATED
            )
        
        response_data = {
            'razorpay_order_id': payment.razorpay_order_id,
            'amount': int(order.total_amount * 100),
            'currency': 'INR',
            'receipt': f'order_{order.id}',
            'key_id': settings.RAZORPAY_KEY_ID,
            'name': 'Fun with Art',
            'description': f'Payment for Order #{order.id}',
            'prefill': {
                'email': order.contact_email,
                'contact': order.contact_phone
            }
        }
        
        return Response(response_data, status=status.HTTP_201_CREATED)
        
    except Exception as e:
        return Response(
            {'error': 'Payment service unavailable'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['POST'])
@permission_classes([AllowAny])
def verify_payment(request):
    """
    Verify Razorpay payment and update order status (supports guest & authenticated users).
    POST /api/payments/verify/
    """
    serializer = PaymentVerificationSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    
    razorpay_order_id = serializer.validated_data['razorpay_order_id']
    razorpay_payment_id = serializer.validated_data['razorpay_payment_id']
    razorpay_signature = serializer.validated_data['razorpay_signature']
    
    try:
        # Get payment record
        payment = Payment.objects.get(razorpay_order_id=razorpay_order_id)
        
        if not owns_order(request, payment.order):
            return Response({'error': 'Access denied'}, status=403)
        # Verify payment signature
        client = get_razorpay_client()
        params_dict = {
            'razorpay_order_id': razorpay_order_id,
            'razorpay_payment_id': razorpay_payment_id,
            'razorpay_signature': razorpay_signature
        }
        
        try:
            client.utility.verify_payment_signature(params_dict)
        except razorpay.errors.SignatureVerificationError:
            return Response(
                {'error': 'Invalid payment signature'},
                status=status.HTTP_400_BAD_REQUEST
            )
        
        if not verify_capture(client, razorpay_order_id, razorpay_payment_id, razorpay_signature):
            return Response({'error': 'Capture not confirmed'}, status=409)
        payment.refresh_from_db()
        return Response({
            'message': 'Payment verified successfully',
            'payment_id': payment.id,
            'order_id': payment.order.id,
            'status': payment.status
        })
        
    except Payment.DoesNotExist:
        return Response(
            {'error': 'Payment record not found'},
            status=status.HTTP_404_NOT_FOUND
        )
    except Exception as e:
        return Response(
            {'error': 'Payment service unavailable'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def payment_detail(request, payment_id):
    """
    Get payment details
    GET /api/payments/{payment_id}/
    """
    try:
        payment = Payment.objects.get(id=payment_id, order__user=request.user)
        serializer = PaymentSerializer(payment)
        return Response(serializer.data)
        
    except Payment.DoesNotExist:
        return Response(
            {'error': 'Payment not found'},
            status=status.HTTP_404_NOT_FOUND
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def create_refund(request):
    """
    Create a refund for a payment
    POST /api/payments/refund/
    """
    if not request.user.is_staff or not request.user.has_perm('payments.add_refund'):
        return Response({'error': 'Refund permission required'}, status=403)
    key = request.headers.get('Idempotency-Key', '').strip()
    if not key or len(key) > 100:
        return Response({'error': 'Supply a unique Idempotency-Key'}, status=400)
    serializer = RefundCreateSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    amount = data['amount']
    key = hashlib.sha256(f"{data['payment_id']}:{key}".encode()).hexdigest()
    with transaction.atomic():
        payment = Payment.objects.select_for_update().get(pk=data['payment_id'])
        existing = Refund.objects.filter(request_key=key).first()
        if existing:
            if existing.payment_id != payment.pk or existing.amount != amount or existing.reason != data.get('reason', ''):
                return Response({'error': 'Key already used'}, status=409)
            return Response(RefundSerializer(existing).data)
        reserved = sum(r.amount for r in payment.refunds.exclude(status='failed'))
        if (payment.status != 'captured' or not payment.razorpay_payment_id
                or amount <= 0 or reserved + amount > payment.amount):
            return Response({'error': 'Invalid refundable balance'}, status=409)
        refund = Refund.objects.create(payment=payment, amount=amount, request_key=key,
                                       requested_by=request.user, reason=data.get('reason', ''))
    # Commit the reservation before submission. A timeout may still mean acceptance.
    try:
        result = get_razorpay_client().payment.refund(payment.razorpay_payment_id, {
            'amount': int(amount * 100), 'notes': {'local_refund': str(refund.pk)}})
        if not result.get('id'):
            raise ValueError('Missing refund ID')
        Refund.objects.filter(pk=refund.pk, razorpay_refund_id__isnull=True).update(
            razorpay_refund_id=result['id'])
        refund.refresh_from_db()
        if refund.razorpay_refund_id != result['id']:
            issue(f'refund:{refund.pk}', 'Conflicting submission identifier')
    except Exception:
        issue(f'refund:{refund.pk}', 'Submission uncertain. Check provider before retry')
        refund.refresh_from_db()
    return Response(RefundSerializer(refund).data, status=202)


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """
    Handle Razorpay webhooks for payment events
    POST /api/payments/webhook/
    """
    try:
        # Get webhook signature
        webhook_signature = request.META.get('HTTP_X_RAZORPAY_SIGNATURE')
        if not webhook_signature:
            return JsonResponse({'error': 'Missing signature'}, status=400)
        
        # Verify webhook signature
        webhook_secret = settings.RAZORPAY_WEBHOOK_SECRET
        payload = request.body
        
        expected_signature = hmac.new(
            webhook_secret.encode(),
            payload,
            hashlib.sha256
        ).hexdigest()
        
        if not hmac.compare_digest(webhook_signature, expected_signature):
            return JsonResponse({'error': 'Invalid signature'}, status=400)
        
        # Parse webhook event
        event_data = json.loads(payload)
        event_type = event_data['event']
        
        if event_type == 'payment.captured':
            settle(event_data['payload']['payment']['entity'])
        elif event_type == 'payment.failed':
            entity = event_data['payload']['payment']['entity']
            if entity.get('order_id'):
                Payment.objects.filter(razorpay_order_id=entity['order_id'],
                                       status__in=['pending', 'created']).update(status='failed')
        elif event_type in ('refund.processed', 'refund.failed'):
            reconcile_refund(event_data['payload']['refund']['entity'])
        return JsonResponse({'status': 'success'})
    except (KeyError, ValueError, TypeError):
        return JsonResponse({'error': 'Invalid event'}, status=400)
