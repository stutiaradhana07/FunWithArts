from unittest.mock import patch, Mock
from django.core.mail import EmailMultiAlternatives, send_mail
from django.test import SimpleTestCase, override_settings
from . import zoho


@override_settings(EMAIL_BACKEND='notifications.zoho.ZohoBackend',
                   DEFAULT_FROM_EMAIL='Studio <studio@example.com>')
@patch.dict('os.environ', ZOHO_CLIENT_ID='client', ZOHO_CLIENT_SECRET='test-secret',
            ZOHO_REFRESH_TOKEN='refresh', ZOHO_ACCOUNT_ID='123', ZOHO_DOMAIN='zoho.com')
@patch('notifications.zoho.requests.post')
class ZohoTests(SimpleTestCase):
    def setUp(self):
        self.old = (zoho._token, zoho._expiry)
        zoho._token = None

    def tearDown(self):
        zoho._token, zoho._expiry = self.old

    def test_html_and_tracking_code(self, post):
        accepted = Mock(status_code=200, **{'json.return_value': {'status': {'code': 200}}})
        post.side_effect = [Mock(status_code=200, **{'json.return_value': {'access_token': 'one'}}),
                            accepted, accepted]
        message = EmailMultiAlternatives('Receipt', 'text', to=['buyer@example.com'])
        message.attach_alternative('<p>Receipt</p>', 'text/html')
        self.assertEqual(message.send(), 1)
        self.assertEqual(send_mail('Code', '123', None, ['buyer@example.com']), 1)
        self.assertEqual(post.call_count, 3)
        html = post.call_args_list[1].kwargs['json']
        self.assertEqual(html['fromAddress'], 'studio@example.com')
        self.assertEqual(html['content'], '<p>Receipt</p>')
        self.assertEqual(post.call_args.kwargs['json']['mailFormat'], 'plaintext')

    def test_reauth_and_rejection(self, post):
        post.side_effect = [Mock(status_code=200, **{'json.return_value': {'access_token': 'old'}}),
                            Mock(status_code=401),
                            Mock(status_code=200, **{'json.return_value': {'access_token': 'new'}}),
                            Mock(status_code=200, **{'json.return_value': {'status': {'code': 400}}})]
        with self.assertRaises(zoho.ZohoError):
            send_mail('Code', '123', None, ['buyer@example.com'])
        self.assertEqual(post.call_count, 4)
        self.assertTrue(post.call_args.kwargs['headers']['Authorization'].endswith('new'))

    def test_auth_failure(self, post):
        post.return_value = Mock(status_code=400)
        self.assertEqual(send_mail('Code', '123', None, ['buyer@example.com'], fail_silently=True), 0)
        self.assertEqual(post.call_count, 1)
