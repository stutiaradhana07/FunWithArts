"""Narrow scheduler entry point. Never accept command names or recipients."""
from io import StringIO
import os
import secrets

from django.core.management import call_command
from django.core.management.base import CommandError
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST


@csrf_exempt
@require_POST
def scheduled_checks(request):
    # Machine authentication only. A browser session grants no access.
    key = os.environ.get('STORE_JOB_KEY', '').strip()
    supplied = request.headers.get('Authorization', '').encode()
    if len(key) < 40 or not secrets.compare_digest(supplied, ('Bearer ' + key).encode()):
        return HttpResponse(status=404)
    call_command('process_email_retries', stdout=StringIO())
    call_command('cleanup_guest_carts', dry_run=True, stdout=StringIO())
    output = StringIO()
    try:
        call_command('check_store_health', stdout=output)
    except CommandError:
        # Report the two deferred operations separately from urgent failures.
        counts = dict(line.split('=', 1) for line in output.getvalue().splitlines())
        deferred = ('overdue_carts', 'overdue_workshops')
        urgent = ('negative_stock', 'late_retries', 'stuck_mail', 'failed_mail_24h')
        if (any(int(counts.get(k, '1')) for k in urgent)
                or any(int(counts.get(k, '0')) for k in ('invalid_capacity', 'orphan_retries'))):
            return JsonResponse({'status': 'review'}, status=503)
        if not any(int(counts.get(k, '0')) for k in deferred):
            raise
        return JsonResponse({'status': 'ok', 'deferred': True})
    return JsonResponse({'status': 'ok', 'deferred': False})
