import time
from unittest.mock import patch
from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from rest_framework.test import APITestCase
from payments.models import Payment
from .models import Order


class TrackingTests(APITestCase):
    url = '/api/orders/lookup/'

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.owner = User.objects.create(username='owner')
        self.other = User.objects.create(username='other')
        fields = dict(contact_email='guest@example.com', subtotal=1, total_amount=1)
        self.guest = Order.objects.create(**fields)
        self.account = Order.objects.create(user=self.owner, **fields)
        self.data = dict(order_id=self.guest.pk, contact_email=self.guest.contact_email)

    def test_lookup_requires_recent_code(self):
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.client.post(self.url, self.data).status_code, 202)
        code = mail.outbox[-1].body.splitlines()[-1]
        valid = dict(self.data, code=code)
        result = self.client.post(self.url, valid)
        self.assertEqual(result.json(), {'id': self.guest.pk, 'status': self.guest.status})
        self.assertIn('no-store', result['Cache-Control'])
        self.assertEqual(self.client.post(self.url, dict(valid, code=code+'x')).status_code, 403)
        with patch('django.core.signing.time.time', return_value=time.time()+601):
            self.assertEqual(self.client.post(self.url, valid).status_code, 403)

    def test_account_and_missing_orders_send_nothing(self):
        for pk in [self.account.pk, 99999]:
            data = dict(self.data, order_id=pk)
            self.assertEqual(self.client.post(self.url, data).status_code, 202)
            self.assertEqual(self.client.post(self.url, dict(data, code='bad')).status_code, 403)
        self.assertFalse(mail.outbox)

    def test_payment_and_order_access(self):
        for order in [self.account, self.guest]:
            payment = Payment.objects.create(order=order, amount=1)
            for path in [f'/api/payments/{payment.pk}/', f'/api/orders/{order.pk}/']:
                for user in [self.other, self.owner]:
                    self.client.force_authenticate(user=user)
                    expected = 200 if order.user == user else 404
                    self.assertEqual(self.client.get(path).status_code, expected)
