from unittest.mock import patch
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.test import SimpleTestCase


class StoreJobsTests(SimpleTestCase):
    @patch('notifications.management.commands.wait_for_store_db.time.sleep')
    @patch('notifications.management.commands.wait_for_store_db.connection')
    def test_wait(self, db, sleep):
        cursor = db.cursor.return_value
        db.cursor.side_effect = [OperationalError(), cursor]
        call_command('wait_for_store_db')
        sleep.assert_called_once_with(5)
        cursor.__enter__.return_value.execute.assert_called_once_with('SELECT 1')

    @patch('notifications.management.commands.store_maintenance.requests.get')
    @patch('notifications.management.commands.store_maintenance.call_command')
    def test_monitor(self, run, get):
        get.return_value.status_code = 200
        get.return_value.text = 'id="root" "ok"'
        call_command('store_maintenance')
        run.assert_any_call('cleanup_guest_carts', dry_run=True)
        run.assert_any_call('process_email_retries')
        run.assert_any_call('check_store_health')
        get.return_value.status_code = 502
        with self.assertRaises(CommandError):
            call_command('store_maintenance')
