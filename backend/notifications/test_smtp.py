from unittest.mock import patch

from django.core import mail
from django.core.management import call_command, CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from .emails import send_email_async
from .models import EmailRetryQueue


class EmailTests(TestCase):
    @override_settings(EMAIL_USE_TLS=True, EMAIL_USE_SSL=True,
                       EMAIL_HOST_USER="test", EMAIL_HOST_PASSWORD="test", EMAIL_HOST="smtp.example.org")
    def test_conflicting_encryption(self):
        with self.assertRaisesMessage(CommandError, "Enable exactly one"):
            call_command("check_smtp")

    def test_retry_once(self):
        with patch("notifications.emails.EmailMultiAlternatives.send", return_value=0):
            send_email_async("Test", "Hello", "<p>Hello</p>", ["test@example.org"])
        retry = EmailRetryQueue.objects.get()
        retry.scheduled_at = timezone.now()
        retry.save()
        call_command("process_email_retries")
        call_command("process_email_retries")
        self.assertEqual(len(mail.outbox), 1)
        retry.refresh_from_db()
        self.assertTrue(retry.is_processed)
        self.assertEqual(retry.tracking.status, retry.tracking.EmailStatus.SENT)

    @patch("notifications.emails.EmailMultiAlternatives.send", side_effect=RuntimeError("offline"))
    def test_repeated_failure_stops(self, send):
        send_email_async("Test", "Hello", "<p>Hello</p>", ["test@example.org"])
        for delay in (120, 240):
            retry = EmailRetryQueue.objects.get(is_processed=False)
            self.assertAlmostEqual((retry.scheduled_at - timezone.now()).total_seconds(), delay, delta=3)
            retry.scheduled_at = timezone.now()
            retry.save()
            call_command("process_email_retries")
        retry.refresh_from_db()
        self.assertEqual(retry.tracking.status, retry.tracking.EmailStatus.FAILED)
        self.assertEqual(send.call_count, 3)
        self.assertFalse(EmailRetryQueue.objects.filter(is_processed=False).exists())
