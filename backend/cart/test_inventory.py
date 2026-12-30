from django.test import TestCase
from rest_framework.test import APIClient
from django.contrib.auth.models import User
from products.models import Product
from .models import Cart, CartItem


class InventoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='cart-owner')
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.product = Product.objects.create(name='Pot', price=100, stock=3, has_set_option=True)
        self.cart = Cart.objects.create(user=self.user)
        self.line = CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)

    def test_combined_add_and_update(self):
        for option in ('individual', 'set'):
            response = self.client.post('/api/cart/add/', {
                'product_id': self.product.pk, 'quantity': 2, 'purchase_option': option})
            self.assertEqual(response.status_code, 400)
        extra = CartItem.objects.create(cart=self.cart, product=self.product, purchase_option='set')
        response = self.client.patch(f'/api/cart/items/{extra.pk}/', {'quantity': 2}, format='json')
        self.assertEqual(response.status_code, 400)
        extra.refresh_from_db()
        self.assertEqual(extra.quantity, 1)

    def test_merge_replay(self):
        guest = Cart.objects.create(session_id='guest-cart')
        CartItem.objects.create(cart=guest, product=self.product, quantity=3, purchase_option='set')
        for _ in range(2):
            Cart.merge_guest_into_user(self.user, 'guest-cart')
        self.assertEqual(self.cart.items.get(purchase_option='set').quantity, 1)
        self.assertEqual(self.cart.items.get(purchase_option='individual').quantity, 2)
