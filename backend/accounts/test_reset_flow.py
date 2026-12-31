from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core import mail
from django.test import override_settings
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase


@override_settings(FRONTEND_URL='https://shop.example.org')
class ResetFlowTests(APITestCase):
    def test_email_expiry_and_single_use(self):
        self.client.defaults['REMOTE_ADDR'] = '192.0.2.17'
        user = User.objects.create_user('resetuser', 'buyer@example.org', 'Original-password-343')
        token = Token.objects.create(user=user)
        result = self.client.post('/api/auth/password_reset/', {'email': user.email})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [user.email])
        link = urlsplit(next(line for line in message.body.splitlines() if line.startswith('https://')))
        self.assertEqual((link.netloc, link.path), ('shop.example.org', '/reset-password/'))
        query = parse_qs(link.query)
        data = dict(uidb64=query['uid'][0], token=query['token'][0], new_password='Changed-password-984')
        path = '/api/auth/password_reset_confirm/'
        def check(expected):
            response = self.client.post('/api/auth/password_reset_check/', {
                'token': data['token'], 'uidb64': data['uidb64']})
            self.assertEqual(response.json(), {'valid': expected})
            self.assertEqual(response['Cache-Control'], 'no-store')
        check(True)
        check(True)
        later = PasswordResetTokenGenerator()._now() + timedelta(hours=25)
        with patch.object(PasswordResetTokenGenerator, '_now', return_value=later):
            check(False)
            self.assertEqual(self.client.post(path, data).status_code, 400)
        self.assertEqual(self.client.post(path, data).status_code, 200)
        check(False)
        self.assertFalse(Token.objects.filter(pk=token.pk).exists())
        self.assertEqual(self.client.post(path, data).status_code, 400)
        for password, success in [('Original-password-343', False), (data['new_password'], True)]:
            result = self.client.post('/api/auth/login/', dict(username=user.username, password=password))
            self.assertEqual(result.status_code == 200, success)
