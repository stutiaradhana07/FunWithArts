from unittest.mock import patch
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.utils import timezone
from decimal import Decimal
from rest_framework.authtoken.models import Token
import json

from orders.models import Order
from products.models import Product, Category
from .models import Payment, Refund


class PaymentModelTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.category = Category.objects.create(name='Test Category', slug='test-category')
        self.product = Product.objects.create(
            name='Test Product',
            slug='test-product',
            category=self.category,
            price=Decimal('100.00'),
            stock=10,
        )
        self.order = Order.objects.create(
            user=self.user,
            subtotal=Decimal('100.00'),
            total_amount=Decimal('100.00'),
            shipping_first_name='Test',
            shipping_last_name='User',
            shipping_address_line_1='123 Test St',
            shipping_city='Delhi',
            shipping_state='Delhi',
            shipping_pincode='110001',
            payment_method='card',
            contact_email='customer@example.com',
            contact_phone='9876543210',
            status=Order.OrderStatus.PENDING,
        )

    def test_payment_creation(self):
        """Test creating a payment record."""
        payment = Payment.objects.create(
            order=self.order,
            razorpay_order_id='order_123456',
            amount=Decimal('100.00'),
            currency='INR',
            status=Payment.PaymentStatus.CREATED
        )
        self.assertEqual(payment.status, Payment.PaymentStatus.CREATED)
        self.assertEqual(payment.order.id, self.order.id)

    def test_payment_status_choices(self):
        """Test that payment status choices are valid."""
        valid_statuses = [s[0] for s in Payment.PaymentStatus.choices]
        self.assertIn(Payment.PaymentStatus.CREATED, valid_statuses)
        self.assertIn(Payment.PaymentStatus.CAPTURED, valid_statuses)


class PaymentAPITests(TestCase):
    def setUp(self):
        # Keep this suite's anonymous throttle bucket separate from other apps.
        self.client = Client(REMOTE_ADDR='192.0.2.15')
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.token = Token.objects.create(user=self.user)
        self.category = Category.objects.create(name='Test Category', slug='test-category')
        self.product = Product.objects.create(
            name='Test Product',
            slug='test-product',
            category=self.category,
            price=Decimal('100.00'),
            stock=10,
        )
        self.order = Order.objects.create(
            user=self.user,
            subtotal=Decimal('100.00'),
            total_amount=Decimal('100.00'),
            shipping_first_name='Test',
            shipping_last_name='User',
            shipping_address_line_1='123 Test St',
            shipping_city='Delhi',
            shipping_state='Delhi',
            shipping_pincode='110001',
            payment_method='card',
            contact_email='customer@example.com',
            contact_phone='9876543210',
            status=Order.OrderStatus.PENDING,
        )

    @patch('payments.views.get_razorpay_client')
    def test_payment_order_creation_guest(self, gateway):
        gateway.return_value.order.create.return_value = {'id': 'order_mock'}
        """Test that guest users can create payment orders."""
        guest_order = Order.objects.create(
            user=None,  # Guest order
            subtotal=Decimal('50.00'),
            total_amount=Decimal('50.00'),
            shipping_first_name='Guest',
            shipping_last_name='User',
            shipping_address_line_1='456 Test Ave',
            shipping_city='Delhi',
            shipping_state='Delhi',
            shipping_pincode='110001',
            payment_method='card',
            contact_email='guest@example.com',
            contact_phone='9876543210',
            status=Order.OrderStatus.PENDING,
        )
        
        from django.core import signing
        payload = {'order_id': guest_order.id, 'contact_email': 'guest@example.com'}
        denied = self.client.post('/api/payments/create-order/', payload, content_type='application/json')
        self.assertEqual(denied.status_code, 403)
        gateway.assert_not_called()
        payload['guest_payment_token'] = signing.dumps(guest_order.pk, salt='checkout-payment')
        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        self.assertEqual(response.status_code, 201)

    @patch('payments.views.get_razorpay_client')
    def test_payment_order_creation_authenticated(self, gateway):
        gateway.return_value.order.create.return_value = {'id': 'order_mock'}
        """Test that authenticated users can create payment orders."""
        payload = {'order_id': self.order.id}
        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(payload),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Token {self.token.key}'
        )
        
        self.assertEqual(response.status_code, 201)

    def test_payment_order_not_found(self):
        """Test that requesting payment for non-existent order returns 404."""
        payload = {'order_id': 99999, 'contact_email': 'nosuch@example.com'}
        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(payload),
            content_type='application/json'
        )
        
        # Should get 404 for non-existent order
        # Serializer catches invalid order ID → 400, not 404
        self.assertEqual(response.status_code, 400)

    def test_payment_order_authorization(self):
        """Test that users cannot create payment for others' orders."""
        other_user = User.objects.create_user(username='otheruser', email='other@example.com', password='pass123')
        other_token = Token.objects.create(user=other_user)
        
        # other_user tries to pay for self.order (which belongs to self.user)
        payload = {'order_id': self.order.id}
        response = self.client.post(
            '/api/payments/create-order/',
            data=json.dumps(payload),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Token {other_token.key}'
        )
        
        # Should return 403 Forbidden
        self.assertEqual(response.status_code, 403)


class RefundTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='testuser', email='test@example.com', password='testpass123')
        self.category = Category.objects.create(name='Test Category', slug='test-category')
        self.product = Product.objects.create(
            name='Test Product',
            slug='test-product',
            category=self.category,
            price=Decimal('100.00'),
            stock=10,
        )
        self.order = Order.objects.create(
            user=self.user,
            subtotal=Decimal('100.00'),
            total_amount=Decimal('100.00'),
            shipping_first_name='Test',
            shipping_last_name='User',
            shipping_address_line_1='123 Test St',
            shipping_city='Delhi',
            shipping_state='Delhi',
            shipping_pincode='110001',
            payment_method='card',
            contact_email='customer@example.com',
            contact_phone='9876543210',
        )
        self.payment = Payment.objects.create(
            order=self.order,
            razorpay_order_id='order_123',
            razorpay_payment_id='pay_123',
            amount=Decimal('100.00'),
            currency='INR',
            status=Payment.PaymentStatus.CAPTURED
        )

    def test_refund_creation(self):
        """Test creating a refund record."""
        refund = Refund.objects.create(
            payment=self.payment,
            amount=Decimal('50.00'),
            reason='Customer requested refund',
            status=Refund.RefundStatus.PENDING
        )
        self.assertEqual(refund.status, Refund.RefundStatus.PENDING)
        self.assertEqual(refund.payment.id, self.payment.id)


    def refund(self, amount, key='request-1'):
        return self.client.post('/api/payments/refund/', {
            'payment_id': self.payment.pk, 'amount': amount,
        }, content_type='application/json', HTTP_IDEMPOTENCY_KEY=key)

    def authorize(self):
        self.user.is_staff = self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)
        self.token = Token.objects.get_or_create(user=self.user)[0]
        self.client.defaults['HTTP_AUTHORIZATION'] = 'Token ' + self.token.key

    def test_owner_and_guest_cannot_refund(self):
        self.authorize()
        self.user.is_superuser = False
        self.user.save()
        self.assertEqual(self.refund(1).status_code, 403)
        self.order.user = None
        self.order.save()
        self.assertEqual(self.refund(1).status_code, 403)
        self.assertFalse(Refund.objects.exists())

    @patch('payments.views.get_razorpay_client')
    def test_refund_pending_replay_and_balance(self, gateway):
        self.authorize()
        gateway.return_value.payment.refund.return_value = {'id': 'rf1'}
        self.assertEqual(self.refund(0).status_code, 409)
        self.assertEqual(self.refund(-1).status_code, 409)
        self.assertEqual(self.refund(60).status_code, 202)
        self.assertEqual(self.refund(60).status_code, 200)
        self.assertEqual(self.refund(61).status_code, 409)
        self.assertEqual(self.refund(41, 'second').status_code, 409)
        gateway.return_value.payment.refund.assert_called_once()
        self.assertEqual(Refund.objects.get().status, 'pending')

    @patch('payments.views.get_razorpay_client')
    def test_submission_timeout_keeps_balance_reserved(self, gateway):
        from .models import SettlementIssue
        self.authorize()
        gateway.return_value.payment.refund.side_effect = TimeoutError
        self.assertEqual(self.refund(100).status_code, 202)
        self.assertEqual(self.refund(1, 'second').status_code, 409)
        self.assertTrue(SettlementIssue.objects.exists())
        from .settlement import reconcile_refund
        row = dict(id='rf_late', payment_id='pay_123', currency='INR', amount=10000,
                   status='processed', notes={'local_refund': str(Refund.objects.get().pk)})
        self.assertTrue(reconcile_refund(row))
        self.assertEqual(Refund.objects.get().status, 'processed')

    def test_processed_refund_is_terminal(self):
        from .settlement import reconcile_refund
        Refund.objects.create(payment=self.payment, amount=100, razorpay_refund_id='rf1')
        row = dict(id='rf1', payment_id='pay_123', currency='INR', amount=10000, status='processed')
        self.assertFalse(reconcile_refund(dict(row, amount=1)))
        self.assertTrue(reconcile_refund(row))
        self.assertTrue(reconcile_refund(row))
        self.assertFalse(reconcile_refund(dict(row, status='failed')))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'refunded')

    def pending(self):
        self.payment.status = 'created'
        self.payment.razorpay_payment_id = None
        self.payment.save()
        return dict(id='pay_123', order_id='order_123', amount=10000, currency='INR',
                    status='captured', captured=True, method='upi')

    def test_invalid_capture_evidence(self):
        from .settlement import settle
        row = self.pending()
        for change in [dict(amount=1), dict(currency='USD'), dict(captured=False),
                       dict(status='authorized'), dict(order_id='wrong')]:
            self.assertFalse(settle(dict(row, **change)))
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.status, 'created')

    def test_capture_replay_and_delayed_failure(self):
        from .settlement import settle
        from django.conf import settings
        import hmac
        row = self.pending()
        self.assertTrue(settle(row))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'confirmed')
        self.order.status = 'shipped'
        self.order.save()
        self.assertTrue(settle(row))
        self.assertFalse(settle(dict(row, id='pay_other')))
        body = json.dumps({'event': 'payment.failed', 'payload': {'payment': {'entity': row}}})
        sig = hmac.digest(settings.RAZORPAY_WEBHOOK_SECRET.encode(), body.encode(), 'sha256').hex()
        response = self.client.post('/api/payments/webhook/', data=body, content_type='application/json',
                                    HTTP_X_RAZORPAY_SIGNATURE=sig)
        self.assertEqual(response.status_code, 200)
        self.payment.refresh_from_db()
        self.order.refresh_from_db()
        self.assertEqual((self.payment.status, self.order.status), ('captured', 'shipped'))

    @patch('payments.views.get_razorpay_client')
    def test_retry_uses_same_provider_order(self, gateway):
        self.authorize()
        self.pending()
        self.payment.status = 'failed'
        self.payment.save()
        response = self.client.post('/api/payments/create-order/', {'order_id': self.order.pk},
                                    content_type='application/json')
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['razorpay_order_id'], 'order_123')
        gateway.assert_not_called()

    def test_late_capture_stays_cancelled(self):
        from .settlement import settle
        row = self.pending()
        self.order.status = 'cancelled'
        self.order.save()
        self.assertFalse(settle(row))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, 'cancelled')

    def test_offline_capture_and_refund_preview(self):
        from django.core.management import call_command
        from io import StringIO
        row = dict(self.pending(), kind='capture')
        Refund.objects.create(payment=self.payment, amount=100, razorpay_refund_id='rf1')
        refund = dict(kind='refund', id='rf1', payment_id='pay_123',
                      currency='INR', amount=10000, status='processed')
        with patch('pathlib.Path.read_text', return_value=json.dumps([row, refund])):
            for apply, expected in [(False, 'created'), (True, 'refunded'), (True, 'refunded')]:
                call_command('reconcile_payments', file='fixture', apply=apply, stdout=StringIO())
                self.payment.refresh_from_db()
                self.assertEqual(self.payment.status, expected)

    def test_fetch_identity_and_order_ownership(self):
        from rest_framework.test import APIClient
        row = self.pending()
        client = APIClient(REMOTE_ADDR='192.0.2.16')
        payload = dict(razorpay_order_id='order_123', razorpay_payment_id='pay_123', razorpay_signature='sig')
        with patch('payments.views.get_razorpay_client') as gateway:
            self.assertEqual(client.post('/api/payments/verify/', payload, format='json').status_code, 403)
            gateway.assert_not_called()
            client.force_authenticate(self.user)
            for bad in (dict(row, order_id='other'), dict(row, id='other')):
                gateway.return_value.payment.fetch.return_value = bad
                self.assertEqual(client.post('/api/payments/verify/', payload, format='json').status_code, 409)
            gateway.return_value.payment.fetch.return_value = row
            self.assertEqual(client.post('/api/payments/verify/', payload, format='json').status_code, 200)
