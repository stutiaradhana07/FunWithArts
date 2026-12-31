"""Production checks. Do not log response bodies, recipients or credentials."""
import json
import os
import subprocess
import time
import urllib.request as http
from datetime import datetime, timezone

SITE = "https://www.funwithartstudio.com/"
API = "https://funwitharts-production.up.railway.app/api/"


class NoRedirect(http.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url, data=None, headers=None, timeout=20):
    req = http.Request(url, data=data, headers=headers or {})
    with http.build_opener(NoRedirect).open(req, timeout=timeout) as res:
        if res.status not in (200, 201):
            raise ValueError("unexpected status")
        return res.read(2000000).decode()


def checks():
    failures = []
    for name, url, valid in [
        ("health", API+"health/", lambda s: json.loads(s)["status"] == "ok"),
        ("categories", API+"products/categories/", lambda s: isinstance(json.loads(s), (list, dict))),
        ("home", SITE, lambda s: 'id="root"' in s),
        ("robots", SITE+"robots.txt", lambda s: "Sitemap: "+SITE+"sitemap.xml" in s),
        ("sitemap", SITE+"sitemap.xml", lambda s: "<urlset " in s),
    ]:
        for attempt in range(3):
            try:
                if not valid(fetch(url)):
                    raise ValueError()
                print(name, "ok")
                break
            except Exception as exc:
                print(name, getattr(exc, "code", type(exc).__name__))
                if attempt == 2:
                    failures.append(name)
                else:
                    time.sleep(3 * (attempt+1))
    if "categories" in failures:
        return failures + ["maintenance skipped"]
    try:
        key = os.environ["STORE_JOB_KEY"]
        if not key:
            raise ValueError()
        result = json.loads(fetch(API+"store-checks/", b"", {
            "Authorization": "Bearer "+key}, 120))
        if result["status"] != "ok":
            raise ValueError()
        print("maintenance ok")
        if result.get("deferred"):
            print("::warning::Guest carts or workshop bookings await manual review")
    except Exception as exc:
        print("maintenance", getattr(exc, "code", type(exc).__name__))
        failures.append("maintenance")
    return failures


def previous():
    repo = os.environ["GITHUB_REPOSITORY"]
    route = f"repos/{repo}/actions/workflows/uptime.yml/runs?branch=main&per_page=30"
    runs = json.loads(subprocess.check_output(["gh", "api", route]))["workflow_runs"]
    for run in runs:
        if run["conclusion"] not in ("success", "failure", "timed_out"):
            continue
        started = datetime.fromisoformat(run["run_started_at"].replace("Z", "+00:00"))
        gap = int((datetime.now(timezone.utc)-started).total_seconds()/60)
        print("Minutes since previous check:", gap)
        if gap > 25:
            print(f"::warning::Monitoring gap of {gap} minutes before this run")
        return run["conclusion"] != "success"
    return False

def transition(failures, was_down):
    if failures and not was_down:
        return "Failure"
    if not failures and was_down:
        return "Recovered"
    return None


def main():
    try:
        was_down = previous()
    except Exception as exc:
        print("::warning::History unavailable:", type(exc).__name__)
        was_down = False
    failures = checks()
    notice = transition(failures, was_down)
    if notice:
        print("Monitoring state:", notice)
        detail = ", ".join(failures) if failures else "All store checks passed."
        print(detail)
        notify(notice, detail)
    return int(bool(failures))


def notify(notice, detail):
    key = os.environ["STORE_JOB_KEY"]
    response = fetch(API+"store-checks/", b"", {
        "Authorization": "Bearer "+key, "X-Store-Notice": notice}, 45)
    if json.loads(response)["status"] != "ok":
        raise RuntimeError("Notification failed")


if __name__ == "__main__":
    raise SystemExit(main())
