from datetime import timedelta
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command, CommandError
from django.test import TestCase
from django.utils import timezone

from .models import Cart


class MaintenanceTests(TestCase):
    def test_cleanup_only_expired_guests(self):
        now = timezone.now()
        Cart.objects.create(user=User.objects.create(username='owner'), expires_at=now - timedelta(days=2))
        Cart.objects.create(session_id='active', expires_at=now + timedelta(days=2))
        expired = Cart.objects.create(session_id='expired', expires_at=now - timedelta(days=2))
        with self.assertRaises(CommandError):
            call_command('check_store_health', stdout=StringIO())
        call_command('cleanup_guest_carts', dry_run=True, stdout=StringIO())
        self.assertEqual(Cart.objects.count(), 3)
        for _ in range(2):
            call_command('cleanup_guest_carts', stdout=StringIO())
            self.assertFalse(Cart.objects.filter(pk=expired.pk).exists())
            self.assertEqual(Cart.objects.count(), 2)
        call_command('check_store_health', stdout=StringIO())
