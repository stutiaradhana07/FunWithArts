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

    @patch.dict('os.environ', STORE_JOB_KEY='x' * 48)
    @patch('notifications.scheduler.call_command')
    def test_scheduler_auth_and_audit(self, run):
        path = '/api/store-checks/'
        self.assertEqual(self.client.get(path).status_code, 405)
        self.assertEqual(self.client.post(path).status_code, 404)
        run.assert_not_called()
        auth = {'HTTP_AUTHORIZATION': 'Bearer ' + 'x' * 48}
        self.assertEqual(self.client.post(path, **auth).status_code, 200)
        self.assertTrue(run.call_args_list[1].kwargs['dry_run'])

        def report(name, stdout, **kwargs):
            if name == 'check_store_health':
                stdout.write('overdue_carts=1\nfailed_mail_24h=0\nlate_retries=0\nstuck_mail=0\nnegative_stock=0\n')
                raise CommandError()
        run.side_effect = report
        self.assertTrue(self.client.post(path, **auth).json()['deferred'])

    @patch.dict('os.environ', STORE_JOB_KEY='x' * 48, STORE_ALERT_TO='owner@example.invalid')
    @patch('notifications.scheduler.call_command')
    @patch('django.core.mail.send_mail', return_value=1)
    def test_alerts(self, send, commands):
        path = '/api/store-checks/'
        auth = {'HTTP_AUTHORIZATION': 'Bearer ' + 'x' * 48}
        self.assertEqual(self.client.post(path, HTTP_X_STORE_NOTICE='Failure').status_code, 404)
        self.assertEqual(self.client.post(path, HTTP_X_STORE_NOTICE='Other', **auth).status_code, 400)
        send.assert_not_called()
        for label in ('Failure', 'Recovered', 'TestFailure', 'TestRecovered'):
            self.assertEqual(self.client.post(path, HTTP_X_STORE_NOTICE=label, **auth).status_code, 200)
            self.assertEqual(send.call_args.args[3], ['owner@example.invalid'])
        commands.assert_not_called()
