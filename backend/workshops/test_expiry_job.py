from datetime import time, timedelta
from io import StringIO
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from .models import Booking, Workshop


class ExpiryJobTests(TestCase):
    def test_only_expired_seats_return_once(self):
        user = User.objects.create(username='studio-test')
        workshop = Workshop.objects.create(title='Test class', price=100, duration=60,
            date=timezone.localdate() + timedelta(days=1), time=time(10), total_slots=5, available_slots=2)
        old = Booking.objects.create(user=user, workshop=workshop, seats=2)
        recent = Booking.objects.create(user=user, workshop=workshop)
        Booking.objects.filter(pk=old.pk).update(booking_date=timezone.now() - timedelta(hours=2))
        for _ in range(2):
            call_command('release_expired_bookings', stdout=StringIO())
            workshop.refresh_from_db()
            recent.refresh_from_db()
            self.assertEqual(workshop.available_slots, 4)
            self.assertEqual(recent.payment_status, Booking.PaymentStatus.PENDING)
