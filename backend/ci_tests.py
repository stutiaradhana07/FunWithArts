"""Only run against the isolated PostgreSQL service in the regression workflow."""
import os
import socket
import tempfile
from django.conf import settings
from django.core.management import execute_from_command_line

if os.environ.get('DATABASE_URL') != 'postgresql://postgres:fixture@127.0.0.1:5432/postgres':
    raise SystemExit('Expected the CI database')
os.environ['DJANGO_SETTINGS_MODULE'] = 'backend.settings'
# DJANGO_TEST selects SQLite in settings. The URL guard above restricts this
# runner to the ephemeral workflow database instead.
os.environ.pop('DJANGO_TEST', None)
if settings.DATABASES['default']['ENGINE'] != 'django.db.backends.postgresql':
    raise SystemExit('PostgreSQL is required for the concurrency suite')


def blocked(*args, **kwargs):
    raise RuntimeError('External connections disabled')


socket.socket.connect = blocked
with tempfile.TemporaryDirectory() as media:
    settings.MEDIA_ROOT = media
    settings.EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
    settings.PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
    execute_from_command_line(['manage.py', 'test', '--noinput'])
