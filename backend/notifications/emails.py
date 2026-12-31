"""
Background email dispatcher with delivery tracking and retry mechanism.
Runs send_mail in a daemon thread so the HTTP response is never blocked by SMTP round-trips.

Features:
- Email delivery tracking via EmailDeliveryTracking model
- Automatic retry queue for failed sends
- User notification of delivery failures (stored as tracking record)
- Thread-safe fire-and-forget sending
"""

import sys
import threading
import logging
from datetime import timedelta
from django.core.mail import EmailMultiAlternatives
from django.conf import settings
from django.utils import timezone
from .models import EmailDeliveryTracking, EmailRetryQueue

logger = logging.getLogger('notifications')


def _send_mail_thread(subject, body_plain, body_html, recipient_list, user=None, tracking_id=None):
    """Internal: send email in a daemon thread with tracking and retry."""
    try:
        message = EmailMultiAlternatives(
            subject=subject,
            body=body_plain,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=recipient_list,
        )
        message.attach_alternative(body_html, 'text/html')
        if message.send(fail_silently=False) != 1:
            raise RuntimeError("Email backend did not accept the message")
        
    except Exception as e:
        logger.warning("Email failed tracking_id=%s error=%s", tracking_id, type(e).__name__)

        # Mark as failed and queue for retry
        if tracking_id:
            try:
                tracking = EmailDeliveryTracking.objects.get(id=tracking_id)
                tracking.mark_as_failed(type(e).__name__)
                
                # Queue for retry if not exhausted
                if tracking.should_retry():
                    retry_after = min(2 ** tracking.attempt_count * 60, 3600)  # Exponential backoff
                    EmailRetryQueue.objects.update_or_create(
                        tracking=tracking,
                        defaults={
                            "scheduled_at": timezone.now() + timedelta(seconds=retry_after),
                            "is_processed": False,
                        },
                    )
                    logger.info(
                        'Email retry queued — tracking_id=%s, attempt=%d, retry_after=%ds',
                        tracking_id,
                        tracking.attempt_count,
                        retry_after,
                    )
            except EmailDeliveryTracking.DoesNotExist:
                logger.warning('EmailDeliveryTracking record not found: %s', tracking_id)
    else:
        # A tracking failure after SMTP acceptance is not a delivery failure.
        if tracking_id:
            tracking = EmailDeliveryTracking.objects.get(id=tracking_id)
            tracking.mark_as_sent()
        logger.info("Email accepted tracking_id=%s", tracking_id)


def send_email_async(subject, body_plain, body_html, recipient_list, user=None):
    """
    Public API: fire-and-forget email via background daemon thread with tracking.
    
    Creates an EmailDeliveryTracking record for each recipient to monitor delivery.
    Automatically queues failed emails for retry with exponential backoff.

    Args:
        subject (str): Email subject
        body_plain (str): Plain text body
        body_html (str): HTML body
        recipient_list (list): List of recipient email addresses
        user (User, optional): Associated user for tracking context

    Usage:
        send_email_async(
            'Welcome',
            'Welcome to FunWithArts!',
            '<h1>Welcome</h1>',
            ['user@example.com'],
            user=request.user
        )
    """
    # Create tracking records for each recipient
    tracking_records = []
    for recipient_email in recipient_list:
        tracking = EmailDeliveryTracking.objects.create(
            recipient_email=recipient_email,
            user=user,
            subject=subject,
            body_plain=body_plain,
            body_html=body_html,
        )
        tracking_records.append(tracking)
    
    # Detect test mode: SQLite cannot handle concurrent writes from background threads
    is_test = (
        'test' in sys.argv
        or settings.EMAIL_BACKEND == 'django.core.mail.backends.locmem.EmailBackend'
    )
    
    for tracking in tracking_records:
        if is_test:
            # Run synchronously to avoid SQLite thread-lock errors
            _send_mail_thread(subject, body_plain, body_html, [tracking.recipient_email], user, tracking.id)
        else:
            thread = threading.Thread(
                target=_send_mail_thread,
                args=(subject, body_plain, body_html, [tracking.recipient_email], user, tracking.id),
                daemon=True,
            )
            thread.start()


def process_email_retry_queue():
    """
    Process queued emails ready for retry.
    Should be called periodically by a Celery task or management command.
    
    Example (in a management command or scheduled task):
        from notifications.emails import process_email_retry_queue
        process_email_retry_queue()
    """
    now = timezone.now()
    pending_retries = EmailRetryQueue.objects.filter(
        scheduled_at__lte=now,
        is_processed=False,
    ).select_related('tracking')
    
    # A management command must finish sending before the process exits.
    from django.db import transaction
    for retry_id in pending_retries.values_list("pk", flat=True):
        with transaction.atomic():
            retry = EmailRetryQueue.objects.select_for_update().get(pk=retry_id)
            if retry.is_processed or retry.scheduled_at > now:
                continue
            retry.is_processed = True
            retry.save(update_fields=["is_processed"])
            tracking = EmailDeliveryTracking.objects.select_for_update().get(pk=retry.tracking_id)
            if tracking.should_retry():
                _send_mail_thread(
                    tracking.subject, tracking.body_plain, tracking.body_html,
                    [tracking.recipient_email], tracking_id=tracking.pk,
                )
