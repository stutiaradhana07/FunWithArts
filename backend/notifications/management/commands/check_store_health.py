"""Read-only aggregate checks for a scheduled monitor. Never print customer data."""
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from cart.models import Cart
from notifications.models import EmailDeliveryTracking, EmailRetryQueue
from products.models import Product
from workshops.models import Booking, Workshop
from django.db.models import F, Q
from workshops.views import PENDING_BOOKING_EXPIRY_MINUTES


class Command(BaseCommand):
    help = 'Report overdue jobs and inventory anomalies without changing the database'

    def handle(self, **options):
        now = timezone.now()
        retry = EmailRetryQueue.objects.filter(is_processed=False)
        oldest = retry.order_by('scheduled_at').values_list('scheduled_at', flat=True).first()
        lag = max(0, int((now - oldest).total_seconds())) if oldest else 0
        self.stdout.write(f'oldest_retry_overdue_seconds={lag}')
        counts = {
            'late_retries': retry.filter(scheduled_at__lt=now - timedelta(minutes=15)).count(),
            'failed_mail_24h': EmailDeliveryTracking.objects.filter(
                status='failed', updated_at__gte=now - timedelta(days=1)).count(),
            'stuck_mail': EmailDeliveryTracking.objects.filter(
                status='pending', created_at__lt=now - timedelta(minutes=15)).count(),
            'overdue_carts': Cart.objects.filter(user__isnull=True, expires_at__lt=now - timedelta(days=1)).count(),
            'invalid_capacity': Workshop.objects.filter(
                Q(available_slots__lt=0) | Q(available_slots__gt=F('total_slots'))).count(),
            'orphan_retries': EmailDeliveryTracking.objects.filter(
                status='retry', updated_at__lt=now - timedelta(minutes=15)
            ).exclude(retry_queue__is_processed=False).count(),
            'negative_stock': Product.objects.filter(stock__lt=0).count(),
            'overdue_workshops': Booking.objects.filter(
                workshop__is_active=True, payment_status=Booking.PaymentStatus.PENDING,
                booking_date__lt=now - timedelta(minutes=PENDING_BOOKING_EXPIRY_MINUTES + 15)).count(),
        }
        for name, value in counts.items():
            self.stdout.write(f'{name}={value}')
        if any(counts.values()):
            raise CommandError('Review the reported store exceptions.')
