from django.contrib.auth.models import User
from rest_framework.test import APITestCase


class AddressTests(APITestCase):
    url = '/api/auth/addresses/'

    def test_ownership_and_defaults(self):
        self.assertIn(self.client.get(self.url).status_code, (401, 403))
        user = User.objects.create(username='owner')
        self.client.force_authenticate(user)
        data = dict(label='Home', full='1 Test Street', city='Delhi', state='Delhi', pincode='110001')
        first = self.client.post(self.url, data, format='json')
        self.assertEqual(first.status_code, 201)
        self.assertTrue(first.data['is_default'])
        second = self.client.post(self.url, dict(data, label='Work', is_default=True), format='json')
        path = self.url + str(second.data['id']) + '/'
        self.assertEqual(self.client.get(self.url).data[0]['label'], 'Work')
        self.client.force_authenticate(User.objects.create(username='other'))
        self.assertEqual(self.client.get(self.url).data, [])
        self.assertEqual(self.client.patch(path, {'label': 'Other'}).status_code, 404)
        self.assertEqual(self.client.delete(path).status_code, 404)
        self.client.force_authenticate(user)
        self.assertEqual(self.client.patch(path, {'pincode': 'x'}).status_code, 400)
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertTrue(self.client.get(self.url).data[0]['is_default'])
