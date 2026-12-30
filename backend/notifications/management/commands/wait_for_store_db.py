"""Wait for a sleeping Railway Postgres instance before running migrations."""
import time

from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, connection


class Command(BaseCommand):
    requires_system_checks = []

    def handle(self, **options):
        for attempt in range(12):
            try:
                with connection.cursor() as cursor:
                    cursor.execute('SELECT 1')
                return
            except OperationalError:
                connection.close()
                if attempt == 11:
                    raise CommandError('Database did not become ready.') from None
                time.sleep(5)
