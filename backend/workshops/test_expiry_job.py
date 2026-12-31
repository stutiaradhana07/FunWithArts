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

    def test_late_capture_after_reviewed_release(self):
        from payments.management.commands.reconcile_payments import release
        from payments.settlement import settle
        from payments.models import SettlementIssue
        user = User.objects.create(username='late')
        workshop = Workshop.objects.create(title='Clay', price=100, duration=60,
            date=timezone.localdate() + timedelta(days=1), time=time(10), total_slots=1, available_slots=0)
        booking = Booking.objects.create(user=user, workshop=workshop, amount=100, razorpay_order_id='ws1')
        Booking.objects.update(booking_date=timezone.now() - timedelta(hours=2))
        call_command('release_expired_bookings', stdout=StringIO())
        workshop.refresh_from_db()
        self.assertEqual(workshop.available_slots, 0)
        for _ in range(2):
            self.assertTrue(release(dict(kind='booking', local_id=booking.pk, order_id='ws1',
                                         verified_unpaid=True), timezone.now() - timedelta(minutes=30)))
        self.assertFalse(settle(dict(order_id='ws1', id='late', captured=True, status='captured',
                                     amount=10000, currency='INR')))
        workshop.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual((workshop.available_slots, booking.payment_status), (1, 'failed'))
        self.assertTrue(SettlementIssue.objects.exists())
