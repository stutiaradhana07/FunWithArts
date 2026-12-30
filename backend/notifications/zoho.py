"""Django transactional mail via Zoho Mail HTTPS, enabled explicitly by EMAIL_BACKEND."""
import os
from email.utils import parseaddr
from threading import Lock
from time import monotonic

import requests
from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend
from django.core.validators import validate_email


class ZohoError(RuntimeError):
    """Sanitized failure, suitable for delivery tracking."""


_lock = Lock()
_token = None
_expiry = 0


def _post(url, **kwargs):
    try:
        response = requests.post(url, timeout=(4, settings.EMAIL_TIMEOUT),
                                 allow_redirects=False, **kwargs)
        if not 200 <= response.status_code < 300:
            raise ZohoError(f'Zoho HTTP {response.status_code}')
        data = response.json()
    except (requests.RequestException, ValueError):
        raise ZohoError('Zoho connection or response error') from None
    if not isinstance(data, dict):
        raise ZohoError('Invalid Zoho response')
    return data


def _access_token(domain, rejected=None):
    global _token, _expiry
    with _lock:
        if _token and _token != rejected and monotonic() < _expiry:
            return _token
        fields = {key: os.environ.get('ZOHO_' + key.upper()) for key in
                  ('client_id', 'client_secret', 'refresh_token')}
        if not all(fields.values()):
            raise ZohoError('Missing Zoho OAuth configuration')
        data = _post(f'https://accounts.{domain}/oauth/v2/token',
                     data=dict(fields, grant_type='refresh_token'))
        if not data.get('access_token'):
            raise ZohoError('Zoho OAuth refresh failed')
        _expiry = monotonic() + max(0, int(data.get('expires_in', 3600)) - 120)
        _token = data['access_token']
        return _token


class ZohoBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        for message in email_messages or ():
            if not message.recipients():
                continue
            try:
                self._send(message)
            except Exception:
                if not self.fail_silently:
                    raise
            else:
                sent += 1
        return sent

    def _send(self, message):
        domain = os.getenv('ZOHO_DOMAIN', 'zoho.com')
        account = os.getenv('ZOHO_ACCOUNT_ID', '')
        if domain not in ('zoho.com', 'zoho.in', 'zoho.eu', 'zoho.com.au', 'zoho.jp', 'zohocloud.ca') or not account.isdigit():
            raise ZohoError('Invalid Zoho region or account ID')
        if message.attachments:
            raise ZohoError('Attachments are not supported for transactional mail')
        payload = {'subject': message.subject, 'content': message.body,
                   'mailFormat': 'html' if message.content_subtype == 'html' else 'plaintext'}
        for body, mime in getattr(message, 'alternatives', ()):
            if mime == 'text/html':
                payload.update(content=body, mailFormat='html')
                break
        for key, values in [('fromAddress', [message.from_email]), ('toAddress', message.to),
                            ('ccAddress', message.cc), ('bccAddress', message.bcc)]:
            if values:
                addresses = [parseaddr(value)[1] for value in values]
                for address in addresses:
                    validate_email(address)
                payload[key] = ','.join(addresses)
        url = f'https://mail.{domain}/api/accounts/{account}/messages'
        token = _access_token(domain)
        for attempt in range(2):
            try:
                result = _post(url, json=payload, headers={'Authorization': 'Zoho-oauthtoken ' + token})
            except ZohoError as error:
                if attempt or str(error) != 'Zoho HTTP 401':
                    raise
                token = _access_token(domain, rejected=token)
                continue
            if str(result.get('status', {}).get('code')) not in ('200', '201'):
                raise ZohoError('Zoho did not accept the message')
            return
