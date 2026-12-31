from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient

from orders.models import Order
from products.models import Category, Product
from .models import Payment, Refund


@skipUnlessDBFeature('has_select_for_update')
class PaymentRaces(TransactionTestCase):
    def setUp(self):
        call_command('seed_shipping_zones')
        self.user = User.objects.create(username='operator', is_staff=True, is_superuser=True)
        product = Product.objects.create(name='Last vase', price=100, stock=1,
                                         category=Category.objects.create(name='Clay'), is_available=True)
        self.product = product
        self.payload = dict(contact_email='test@example.org', contact_phone='9999999999',
                            shipping_first_name='A', shipping_last_name='B',
                            shipping_address_line_1='123 Street', shipping_city='Delhi',
                            shipping_state='Delhi', shipping_pincode='110001', payment_method='card',
                            items=[dict(product_id=product.pk, quantity=1)])

    def race(self, path, body, keys):
        gate = Barrier(2)
        def submit(key):
            try:
                client = APIClient()
                client.force_authenticate(self.user)
                gate.wait(timeout=10)
                return client.post(path, body, format='json', HTTP_IDEMPOTENCY_KEY=key).status_code
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as pool:
            return sorted(pool.map(submit, keys))

    def test_two_customers_last_unit(self):
        self.assertEqual(self.race('/api/orders/', self.payload, ['a', 'b']), [201, 400])
        self.product.refresh_from_db()
        self.assertEqual((Order.objects.count(), self.product.stock), (1, 0))

    def test_identical_checkout(self):
        self.assertEqual(self.race('/api/orders/', self.payload, ['a', 'a']), [200, 201])
        self.assertEqual(Order.objects.count(), 1)

    @patch('payments.views.get_razorpay_client')
    def test_simultaneous_refunds(self, gateway):
        gateway.return_value.payment.refund.return_value = {'id': 'rf1'}
        order = Order.objects.create(user=self.user, subtotal=100, total_amount=100, payment_method='card')
        payment = Payment.objects.create(order=order, amount=100, status='captured', razorpay_payment_id='p1')
        self.assertEqual(self.race('/api/payments/refund/', dict(payment_id=payment.pk, amount=60),
                                   ['a', 'b']), [202, 409])
        self.assertEqual(Refund.objects.count(), 1)
        gateway.return_value.payment.refund.assert_called_once()

    def test_booking_expiry_against_capture(self):
        from datetime import time, timedelta
        from django.utils import timezone
        from django.db import transaction
        from workshops.models import Workshop, Booking
        from .settlement import settle
        from .management.commands.reconcile_payments import release
        workshop = Workshop.objects.create(title='Clay', price=100, duration=60,
            date=timezone.localdate() + timedelta(days=1), time=time(10), total_slots=1, available_slots=0)
        booking = Booking.objects.create(user=self.user, workshop=workshop, amount=100, razorpay_order_id='w1')
        Booking.objects.update(booking_date=timezone.now() - timedelta(hours=2))
        gate = Barrier(2)
        def run(capture):
            try:
                gate.wait(timeout=10)
                with transaction.atomic():
                    if capture:
                        return settle(dict(id='wp', order_id='w1', amount=10000, currency='INR',
                                           captured=True, status='captured'))
                    return release(dict(local_id=booking.pk, kind='booking', order_id='w1',
                                        verified_unpaid=True), timezone.now() - timedelta(minutes=30))
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(run, [True, False])), 1)
        workshop.refresh_from_db()
        booking.refresh_from_db()
        self.assertIn((booking.payment_status, workshop.available_slots), [('confirmed', 0), ('failed', 1)])
