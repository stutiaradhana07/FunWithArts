"""Run non-payment maintenance from a single Railway cron execution."""
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
import requests


class Command(BaseCommand):
    help = 'Retry mail, audit guest carts and check the live storefront and API.'

    def handle(self, **options):
        failures = []
        for command, kwargs in [
            ('process_email_retries', {}),
            ('cleanup_guest_carts', {'dry_run': True}),
            ('check_store_health', {}),
        ]:
            try:
                call_command(command, **kwargs)
            except Exception:
                failures.append(command)

        for url, marker in [
            ('https://www.funwithartstudio.com/', 'id="root"'),
            ('https://funwitharts-production.up.railway.app/api/health/', '"ok"'),
        ]:
            try:
                response = requests.get(url, timeout=(5, 20))
                if response.status_code != 200 or marker not in response.text:
                    failures.append(url)
            except requests.RequestException:
                failures.append(url)
        if failures:
            raise CommandError('Check failed: ' + ', '.join(failures))
