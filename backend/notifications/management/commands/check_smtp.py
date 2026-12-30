from django.conf import settings
from django.core.mail import get_connection
from django.core.mail.backends.smtp import EmailBackend
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from email.utils import parseaddr


class Command(BaseCommand):
    help = "Check authenticated SMTP over TLS without sending a message"

    def handle(self, **options):
        if not all((settings.EMAIL_HOST, settings.EMAIL_HOST_USER, settings.EMAIL_HOST_PASSWORD)):
            raise CommandError("Set EMAIL_HOST, EMAIL_HOST_USER and EMAIL_HOST_PASSWORD")
        if settings.EMAIL_USE_TLS == settings.EMAIL_USE_SSL:
            raise CommandError("Enable exactly one of EMAIL_USE_TLS and EMAIL_USE_SSL")
        try:
            validate_email(parseaddr(settings.DEFAULT_FROM_EMAIL)[1])
        except ValidationError:
            raise CommandError("Invalid DEFAULT_FROM_EMAIL") from None
        connection = get_connection(fail_silently=False)
        if not isinstance(connection, EmailBackend):
            raise CommandError("EMAIL_BACKEND must be SMTP")
        try:
            with connection:
                pass
        except Exception as exc:
            raise CommandError(f"SMTP connection failed ({type(exc).__name__})") from None
        self.stdout.write("SMTP authentication succeeded. No mail sent.")
