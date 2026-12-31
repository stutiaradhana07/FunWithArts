from django.test import TestCase
from unittest.mock import patch
from . import tests
from .models import Order, StockRestoration


class CombinedStockTests(TestCase):
    setUpTestData = classmethod(tests.OrderAPITests.setUpTestData.__func__)
    setUp = tests.OrderAPITests.setUp
    _payload = tests.OrderAPITests._payload

    @patch('notifications.signals.send_whatsapp_async')
    def test_exact_stock_quote_and_cod_email(self, _whatsapp):
        from django.core import mail
        data = self._payload(self.product.pk, 3)
        data['payment_method'] = 'cod'
        quote = self.client.get('/api/delivery-check/?quote=flat').json()
        destination = self.client.get('/api/delivery-check/?pincode=110001').json()
        self.assertEqual(quote['shipping_fee'], destination['shipping_fee'])
        with self.captureOnCommitCallbacks(execute=True):
            result = self.client.post('/api/orders/', data, content_type='application/json', **self.auth)
        self.assertEqual(result.status_code, 201)
        self.assertEqual(result.json()['shipping_fee'], quote['shipping_fee'])
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 0)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.product.name, mail.outbox[0].body)
        self.assertIn('26799', mail.outbox[0].body)
        self.assertIn('notifications@funwithartstudio.com', mail.outbox[0].body)
        Order.objects.get(pk=result.json()['id']).save()
        self.assertEqual(len(mail.outbox), 1)

    def test_guest_tracking_and_shipping_mail(self):
        from django.core import mail
        data = self._payload(self.product.pk, 1)
        data.pop('items')
        order = Order.objects.create(subtotal=100, total_amount=199, **data)
        mail.outbox.clear()
        lookup = {'order_id': order.pk, 'contact_email': order.contact_email}
        url = '/api/orders/lookup/'
        self.client.post(url, lookup, content_type='application/json')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [order.contact_email])
        lookup['code'] = mail.outbox[0].body.splitlines()[-1]
        result = self.client.post(url, lookup, content_type='application/json')
        self.assertEqual(result.json(), {'id': order.pk, 'status': order.status})
        with patch('django.core.signing.time.time', return_value=4102444800):
            expired = self.client.post(url, lookup, content_type='application/json')
            self.assertEqual(expired.status_code, 403)
        with self.captureOnCommitCallbacks(execute=True):
            order.status = Order.OrderStatus.SHIPPED
            order.save()
            order.save()
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(mail.outbox[-1].to, [order.contact_email])
        self.assertIn(f'#{order.pk}', mail.outbox[-1].subject)

    def test_cancel_once_and_rollback(self):
        response = self.client.post('/api/orders/', self._payload(self.product.pk, 2), content_type='application/json', **self.auth)
        order = Order.objects.get(pk=response.json()['id'])
        order.status = 'cancelled'
        with patch('products.models.Product.objects.filter', side_effect=RuntimeError('failed')):
            with self.assertRaises(RuntimeError):
                order.save()
        self.assertFalse(StockRestoration.objects.exists())
        self.assertNotEqual(Order.objects.get(pk=order.pk).status, 'cancelled')
        order.save()
        order.save()
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 3)
        self.assertEqual(StockRestoration.objects.count(), 1)

    def test_pagination_with_ties(self):
        data = self._payload(self.product.pk, 1)
        data.pop('items')
        Order.objects.bulk_create([Order(user=self.user, subtotal=100, total_amount=199, **data) for _ in range(23)])
        ids = []
        for page in range(1, 4):
            result = self.client.get(f'/api/orders/?ordering=total_amount&page={page}', **self.auth)
            ids.extend(row['id'] for row in result.json()['results'])
        self.assertEqual(len(ids), 23)
        self.assertEqual(len(set(ids)), 23)

    def test_stale_quotes_create_no_order(self):
        for shipping, price in [('120.00', '8900'), ('99.00', '8888')]:
            data = self._payload(self.product.pk, 1)
            data['quoted_shipping'] = shipping
            data['items'][0]['quoted_price'] = price
            result = self.client.post('/api/orders/', data, content_type='application/json', **self.auth)
            self.assertEqual(result.status_code, 400)
            self.assertFalse(Order.objects.exists())
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock, 3)

    def test_reject_combined_quantities(self):
        self.product.has_set_option = True
        self.product.save()
        for option in ('individual', 'set'):
            payload = self._payload(self.product.pk, 2)
            payload['items'].append(dict(payload['items'][0], purchase_option=option))
            response = self.client.post('/api/orders/', payload, content_type='application/json', **self.auth)
            self.assertEqual(response.status_code, 400)
            self.product.refresh_from_db()
            self.assertEqual(self.product.stock, 3)
