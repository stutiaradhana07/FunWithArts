from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import override_settings
from rest_framework.test import APITestCase


@override_settings(GOOGLE_CLIENT_ID="store-test")
@patch("google.oauth2.id_token.verify_oauth2_token")
class GoogleFlowTests(APITestCase):
    def sign_in(self, verify, **claims):
        verify.return_value = dict({"aud": "store-test", "email": "buyer@example.org",
                                    "email_verified": True}, **claims)
        return self.client.post("/api/auth/google/", {"id_token": "fixture"})

    def test_new_and_returning(self, verify):
        self.client.defaults["REMOTE_ADDR"] = "192.0.2.91"
        first = self.sign_in(verify)
        self.assertEqual(first.status_code, 200)
        self.assertFalse(User.objects.get().has_usable_password())
        self.client.logout()
        second = self.sign_in(verify)
        self.assertEqual(second.data["user"]["id"], first.data["user"]["id"])
        self.assertEqual(User.objects.count(), 1)
        self.assertEqual(verify.call_args.kwargs["audience"], "store-test")

    def test_existing(self, verify):
        self.client.defaults["REMOTE_ADDR"] = "192.0.2.92"
        user = User.objects.create_user("existing", "Buyer@example.org", "local-password")
        self.assertEqual(self.sign_in(verify).data["user"]["id"], user.pk)
        self.assertTrue(User.objects.get().check_password("local-password"))

    def test_rejected(self, verify):
        self.client.defaults["REMOTE_ADDR"] = "192.0.2.93"
        for claims in [{"email_verified": False}, {"aud": "other"}]:
            self.assertEqual(self.sign_in(verify, **claims).status_code, 400)
        verify.side_effect = ValueError()
        self.assertEqual(self.sign_in(verify).status_code, 400)
        self.assertFalse(User.objects.exists())
