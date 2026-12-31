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
    notice = request.headers.get("X-Store-Notice")
    if notice is not None:
        return monitoring_notice(notice)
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
        if any(int(counts.get(k, '1')) for k in urgent):
            return JsonResponse({'status': 'review'}, status=503)
        if not any(int(counts.get(k, '0')) for k in deferred):
            raise
        return JsonResponse({'status': 'ok', 'deferred': True})
    return JsonResponse({'status': 'ok', 'deferred': False})


def monitoring_notice(notice):
    from django.conf import settings
    from django.core.mail import send_mail

    messages = {
        "Failure": "A store check failed. Review the latest GitHub Actions run.",
        "Recovered": "Store checks passed again. Review any deferred maintenance warnings.",
        "TestFailure": "Simulated failure for alert testing. No outage was triggered.",
        "TestRecovered": "Simulated recovery. The alert test is complete.",
    }
    if notice not in messages:
        return HttpResponse(status=400)
    recipient = os.getenv("STORE_ALERT_TO", "").strip()
    if not recipient:
        return HttpResponse(status=503)
    label = notice.replace("Test", "[TEST] ")
    sent = send_mail(
        f"Fun With Art monitoring - {label}",
        messages[notice] + "\nhttps://github.com/stutiaradhana07/FunWithArts/actions/workflows/uptime.yml",
        settings.DEFAULT_FROM_EMAIL, [recipient],
    )
    return JsonResponse({"status": "ok" if sent else "failed"}, status=200 if sent else 503)
