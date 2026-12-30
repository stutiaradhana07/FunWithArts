from unittest.mock import patch
from django.test import TestCase, override_settings
from .serializers import GoogleLoginSerializer


@override_settings(GOOGLE_CLIENT_ID='storefront')
class GoogleSignInTests(TestCase):
    @override_settings(GOOGLE_CLIENT_ID='')
    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_unconfigured(self, verify):
        self.assertFalse(GoogleLoginSerializer(data={'id_token': 'sample'}).is_valid())
        verify.assert_not_called()

    @patch('google.oauth2.id_token.verify_oauth2_token')
    def test_sign_in_and_link(self, verify):
        claims = dict(email='test@example.com', email_verified=True, aud='storefront')
        verify.return_value = claims
        serializer = GoogleLoginSerializer(data={'id_token': 'sample'})
        self.assertTrue(serializer.is_valid())
        self.assertEqual(verify.call_args.kwargs['audience'], 'storefront')
        user = serializer.get_or_create_user(claims)
        self.assertFalse(user.has_usable_password())
        user.set_password('test-only')
        user.save()
        again = serializer.get_or_create_user(dict(claims, email='TEST@example.com'))
        self.assertEqual(user.pk, again.pk)
        self.assertTrue(again.check_password('test-only'))
        for invalid in [dict(claims, aud='other'), dict(claims, email_verified=False)]:
            verify.return_value = invalid
            self.assertFalse(GoogleLoginSerializer(data={'id_token': 'sample'}).is_valid())
