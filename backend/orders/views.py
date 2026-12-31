import hashlib
import json
from django.db import transaction
from payments.models import CheckoutAttempt
from payments.settlement import verify_capture
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.views.decorators.cache import never_cache
from rest_framework.decorators import throttle_classes
from rest_framework.throttling import SimpleRateThrottle
import razorpay
from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination
from django.shortcuts import get_object_or_404
from .delivery import lookup_pincode, SHIPPING_FEE
from .models import Order, ExchangeRequest
from .serializers import (
    GuestOrderLookupSerializer,
    OrderCreateSerializer,
    OrderSerializer,
    ExchangeRequestCreateSerializer,
    ExchangeRequestSerializer,
)


ORDER_FILTER_FIELDS = ['status']
ORDER_ORDERING_FIELDS = ['created_at', 'total_amount']


def checkout_response(order, code):
    data = OrderSerializer(order).data
    response = Response(data, status=code)
    response['Cache-Control'] = 'no-store'
    return response


@api_view(['GET', 'POST'])
def order_list_create(request):
    """
    GET  /api/orders/?status=shipped&ordering=-created_at&page=2
         Paginated (10/page), filterable by status, orderable by date/amount.
         Requires authentication — users only see their own orders.
    POST /api/orders/ → Create an order for the signed-in customer.
    """
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return Response({'detail': 'Sign in before placing an order.'}, status=401)
        user = request.user
        data = request.data.copy()
        key = request.headers.get('Idempotency-Key') or data.get('checkout_key')
        data.pop('checkout_key', None)
        with transaction.atomic():
            attempt = None
            if key:
                if not isinstance(key, str) or len(key) > 128:
                    return Response({'error': 'Invalid checkout key'}, status=400)
                scope = f'{request.user.pk}:{key}'
                fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
                attempt, created = CheckoutAttempt.objects.select_for_update().get_or_create(
                    key=hashlib.sha256(scope.encode()).hexdigest(), defaults={'fingerprint': fingerprint})
                if not created:
                    if attempt.fingerprint != fingerprint or not attempt.order_id:
                        return Response({'error': 'Checkout details changed'}, status=409)
                    return checkout_response(attempt.order, 200)
            serializer = OrderCreateSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            order = serializer.save(user=user)
            if attempt:
                attempt.order = order
                attempt.save(update_fields=['order'])
        return checkout_response(order, 201)

    # GET — requires auth
    if not request.user.is_authenticated:
        return Response(
            {'error': 'Authentication required to view order history.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    qs = Order.objects.filter(user=request.user).prefetch_related('items')

    # Apply status filtering (same as DjangoFilterBackend with filterset_fields=['status'])
    status_param = request.query_params.get('status', '').strip()
    if status_param:
        qs = qs.filter(status=status_param)

    # Apply ordering (same as OrderingFilter with ordering_fields=['created_at','total_amount'])
    ordering_param = request.query_params.get('ordering', '-created_at').strip()
    allowed_ordering = {
        'created_at', '-created_at',
        'total_amount', '-total_amount',
    }
    if ordering_param in allowed_ordering:
        qs = qs.order_by(ordering_param, '-pk')
    else:
        qs = qs.order_by('-created_at', '-pk')

    # Paginate (PageNumberPagination, 10 per page)
    paginator = PageNumberPagination()
    paginator.page_size = 10
    page = paginator.paginate_queryset(qs, request)
    serializer = OrderSerializer(page, many=True)
    return paginator.get_paginated_response(serializer.data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def order_detail(request, pk):
    """
    GET /api/orders/<id>/ → Retrieve a specific order.
    - Authenticated users: Can view their own orders or staff can view any.
    - Guest users: Cannot access this endpoint (use guest_order_lookup instead).
    """
    qs = Order.objects.prefetch_related('items')
    if request.user.is_staff:
        order = get_object_or_404(qs, pk=pk)
    else:
        order = get_object_or_404(qs, pk=pk, user=request.user)
    return Response(OrderSerializer(order).data)


@api_view(['GET'])
def delivery_check(request):
    if request.query_params.get('quote') == 'flat' and 'pincode' not in request.query_params:
        return Response({'shipping_fee': SHIPPING_FEE, 'currency': 'INR'})
    pincode = request.query_params.get('pincode', '').strip()

    if not pincode.isdigit() or len(pincode) != 6:
        return Response(
            {'error': 'Invalid pincode. Please provide a 6-digit pincode.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if pincode[0] == '0':
        return Response(
            {'error': 'Invalid pincode. Indian pincodes do not start with 0.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    result = lookup_pincode(pincode)
    return Response({**result.as_dict(), 'shipping_fee': SHIPPING_FEE if result.is_serviceable else None,
                     'currency': 'INR'})


class TrackingThrottle(SimpleRateThrottle):
    scope = 'guest_tracking'
    rate = '12/min'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


@never_cache
@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([TrackingThrottle])
def guest_order_lookup(request):
    serializer = GuestOrderLookupSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    order = Order.objects.filter(
        pk=data['order_id'], user__isnull=True,
        contact_email__iexact=data['contact_email'],
    ).first()
    code = request.data.get('code')
    if code is None:
        if order and cache.add(f'tracking-mail:{order.pk}', True, timeout=60):
            signer = signing.TimestampSigner(salt='guest-tracking')
            code = signer.sign(f'{order.pk}:{order.contact_email}').rsplit(':', 2)
            send_mail('Your order tracking code',
                      f'Paste this code within 10 minutes to track order #{order.pk}:\n{code[1]}:{code[2]}',
                      settings.DEFAULT_FROM_EMAIL, [order.contact_email], fail_silently=True)
        return Response({'detail': 'If the guest order matches, check your email for a tracking code.'}, status=202)

    if order and isinstance(code, str) and code.count(':') == 1:
        signer = signing.TimestampSigner(salt='guest-tracking')
        try:
            signer.unsign(f'{order.pk}:{order.contact_email}:{code}', max_age=600)
        except (signing.BadSignature, ValueError):
            pass
        else:
            return Response({'id': order.pk, 'status': order.status})
    return Response({'detail': 'Invalid or expired tracking code.'}, status=403)


# ──────────────────────────────────────────────────────────────────────────────
# Exchange Request Views
# ──────────────────────────────────────────────────────────────────────────────

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def exchange_list_create(request):
    """
    GET  /api/exchanges/
         Returns all exchange requests for the authenticated user (newest first).

    POST /api/exchanges/
         Submit a new exchange request.
         Expects multipart/form-data with:
           - order_id (int)
           - order_item_id (int, optional)
           - exchange_type: 'same' | 'other'
           - alt_product_id (int, required if exchange_type='other')
           - reason (str, min 20 chars)
           - unboxing_video (file, MP4/MOV/WEBM, max 500 MB)
           - confirm_authentic / confirm_review / confirm_policy (bool)
    """
    if request.method == 'POST':
        serializer = ExchangeRequestCreateSerializer(
            data=request.data,
            context={'request': request},
        )
        serializer.is_valid(raise_exception=True)
        exchange = serializer.save()
        return Response(
            ExchangeRequestSerializer(exchange, context={'request': request}).data,
            status=status.HTTP_201_CREATED,
        )

    # GET — list current user's exchange requests
    qs = (
        ExchangeRequest.objects
        .filter(user=request.user)
        .select_related('order', 'order_item', 'alt_product')
        .order_by('-created_at')
    )

    paginator = PageNumberPagination()
    paginator.page_size = 10
    page = paginator.paginate_queryset(qs, request)
    serializer = ExchangeRequestSerializer(page, many=True, context={'request': request})
    return paginator.get_paginated_response(serializer.data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def exchange_detail(request, pk):
    """
    GET /api/exchanges/<id>/
    Returns the status of a specific exchange request.
    Authenticated owners can view their own; staff can view any.
    """
    if request.user.is_staff:
        exchange = get_object_or_404(
            ExchangeRequest.objects.select_related('order', 'order_item', 'alt_product'),
            pk=pk,
        )
    else:
        exchange = get_object_or_404(
            ExchangeRequest.objects.select_related('order', 'order_item', 'alt_product'),
            pk=pk,
            user=request.user,
        )
    return Response(ExchangeRequestSerializer(exchange, context={'request': request}).data)


def _get_razorpay_client():
    return razorpay.Client(
        auth=(getattr(settings, 'RAZORPAY_KEY_ID', ''), getattr(settings, 'RAZORPAY_KEY_SECRET', ''))
    )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@transaction.atomic
def exchange_create_payment_order(request, pk):
    """
    POST /api/exchanges/<pk>/create-payment-order/
    Creates a Razorpay order for the price difference on an exchange request.
    Only valid if amount_to_pay > 0 and payment_status != 'paid'.
    """
    if request.user.is_staff:
        exchange = get_object_or_404(
            ExchangeRequest.objects.select_for_update(),
            pk=pk,
        )
    else:
        exchange = get_object_or_404(
            ExchangeRequest.objects.select_for_update(),
            pk=pk,
            user=request.user,
        )

    if exchange.payment_status == 'paid':
        return Response(
            {'error': 'Payment has already been completed for this exchange request.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if exchange.amount_to_pay <= 0:
        return Response(
            {'error': 'No payment is required for this exchange.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if exchange.status in ('rejected', 'cancelled') or exchange.payment_status != 'pending':
        return Response({'error': 'Exchange is not payable'}, status=409)
    amount_paise = int(exchange.amount_to_pay * 100)

    try:
        client = _get_razorpay_client()
        razorpay_order = {'id': exchange.razorpay_order_id} if exchange.razorpay_order_id else client.order.create({
            'amount': amount_paise,
            'currency': 'INR',
            'receipt': f'exchange_{exchange.id}',
            'payment_capture': 1,
        })
        exchange.razorpay_order_id = razorpay_order['id']
        exchange.save(update_fields=['razorpay_order_id', 'updated_at'])

        return Response({
            'razorpay_order_id': razorpay_order['id'],
            'amount': amount_paise,
            'currency': 'INR',
            'key_id': getattr(settings, 'RAZORPAY_KEY_ID', ''),
            'exchange_id': exchange.id,
            'reference_id': exchange.reference_id,
            'amount_to_pay': str(exchange.amount_to_pay),
            'name': 'Fun with Art',
            'description': f'Price difference for Exchange {exchange.reference_id}',
            'prefill': {
                'email': exchange.order.contact_email or request.user.email or '',
                'contact': exchange.order.contact_phone or '',
            },
        }, status=status.HTTP_201_CREATED)
    except Exception as e:
        return Response(
            {'error': 'Payment service unavailable'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def exchange_verify_payment(request, pk):
    """
    POST /api/exchanges/<pk>/verify-payment/
    Verifies the Razorpay payment signature for an exchange request.
    Expects { razorpay_order_id, razorpay_payment_id, razorpay_signature }.
    """
    if request.user.is_staff:
        exchange = get_object_or_404(ExchangeRequest, pk=pk)
    else:
        exchange = get_object_or_404(ExchangeRequest, pk=pk, user=request.user)

    razorpay_order_id = request.data.get('razorpay_order_id')
    razorpay_payment_id = request.data.get('razorpay_payment_id')
    razorpay_signature = request.data.get('razorpay_signature')

    if not (razorpay_order_id and razorpay_payment_id and razorpay_signature):
        return Response(
            {'error': 'razorpay_order_id, razorpay_payment_id, and razorpay_signature are required.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if exchange.razorpay_order_id != razorpay_order_id:
        return Response({'error': 'Exchange order mismatch'}, status=409)
    client = _get_razorpay_client()
    try:
        client.utility.verify_payment_signature({
            'razorpay_order_id': razorpay_order_id,
            'razorpay_payment_id': razorpay_payment_id,
            'razorpay_signature': razorpay_signature,
        })
    except Exception:
        return Response(
            {'error': 'Invalid payment signature.'},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if not verify_capture(client, razorpay_order_id, razorpay_payment_id, razorpay_signature):
        return Response({'error': 'Capture not confirmed'}, status=409)
    exchange.refresh_from_db()

    return Response({
        'message': 'Exchange payment verified successfully.',
        'exchange_id': exchange.id,
        'reference_id': exchange.reference_id,
        'payment_status': exchange.payment_status,
    })
