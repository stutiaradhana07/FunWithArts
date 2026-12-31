from uuid import uuid4
from django.core import mail
from django.test import TestCase
from .emails import process_email_retry_queue
from .models import EmailDeliveryTracking


class ContactTests(TestCase):
    def test_accept_once_and_escape_message(self):
        data = dict(key=str(uuid4()), first_name='Buyer', last_name='One',
                    email='buyer@example.org', message='<b>Hi</b>')
        def submit():
            return self.client.post('/api/contact/', data, content_type='application/json', REMOTE_ADDR='192.0.2.87')
        self.assertEqual(submit().status_code, 202)
        self.assertEqual(submit().status_code, 202)
        data['message'] = 'Changed'
        self.assertEqual(submit().status_code, 409)
        data['email'] = 'invalid'
        self.assertEqual(submit().status_code, 400)
        tracking = EmailDeliveryTracking.objects.get()
        self.assertIn('&lt;b&gt;', tracking.body_html)
        process_email_retry_queue()
        process_email_retry_queue()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['notifications@funwithartstudio.com'])

    def test_health_identifies_missing_queue_record(self):
        from io import StringIO
        from datetime import timedelta
        from django.utils import timezone
        from django.core.management import call_command
        from django.core.management.base import CommandError
        row = EmailDeliveryTracking.objects.create(status='retry', recipient_email='test@example.org')
        EmailDeliveryTracking.objects.filter(pk=row.pk).update(updated_at=timezone.now()-timedelta(hours=1))
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command('check_store_health', stdout=output)
        self.assertIn('orphan_retries=1', output.getvalue())
