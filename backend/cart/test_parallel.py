from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from django.contrib.auth.models import User
from django.db import connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from django.utils import timezone
from notifications.models import EmailDeliveryTracking, EmailRetryQueue
from notifications.emails import process_email_retry_queue
from orders.models import Order, OrderItem, StockRestoration
from products.models import Category, Product
from .models import Cart, CartItem


@skipUnlessDBFeature('has_select_for_update')
class ConcurrentOperations(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create(username='local-owner')
        self.product = Product.objects.create(name='Pot', price=100, stock=3,
                                               category=Category.objects.create(name='Pots'))

    def together(self, job):
        gate = Barrier(2)
        def worker(i):
            try:
                gate.wait(timeout=10)
                job(i)
            finally:
                connections.close_all()
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(worker, range(2)))

    def test_merge_two_guest_carts(self):
        Cart.objects.create(user=self.user)
        for i in range(2):
            guest = Cart.objects.create(session_id=f'guest-{i}')
            CartItem.objects.create(cart=guest, product=self.product, quantity=2)
        self.together(lambda i: Cart.merge_guest_into_user(self.user, f'guest-{i}'))
        self.assertEqual(CartItem.objects.get(cart__user=self.user).quantity, 3)
        self.assertEqual(Cart.objects.count(), 1)

    def test_cancel_twice(self):
        order = Order.objects.create(user=self.user, subtotal=200, total_amount=200, payment_method='cod')
        OrderItem.objects.create(order=order, product=self.product, product_name='Pot',
                                 quantity=2, unit_price=100, line_total=200)
        def cancel(i):
            obj = Order.objects.get(pk=order.pk)
            obj.status = 'cancelled'
            obj.save(update_fields=['status'])
        self.together(cancel)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(StockRestoration.objects.count(), 1)

    def test_overlapping_mail_workers(self):
        from django.core import mail
        tracking = EmailDeliveryTracking.objects.create(status='retry', subject='Local',
            body_plain='Test', body_html='Test', recipient_email='test@example.org')
        EmailRetryQueue.objects.create(tracking=tracking, scheduled_at=timezone.now())
        self.together(lambda i: process_email_retry_queue())
        self.assertEqual(len(mail.outbox), 1)
        tracking.refresh_from_db()
        self.assertEqual(tracking.status, 'sent')
