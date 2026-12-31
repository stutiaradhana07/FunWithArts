import unittest
from unittest.mock import patch
import uptime as m


class UptimeTests(unittest.TestCase):
    def exercise(self, down=False):
        calls = []

        def fixture(url, *args):
            calls.append(url)
            if url.endswith("categories/"):
                if down or calls.count(url) == 1:
                    raise TimeoutError()
                return "[]"
            if url.startswith(m.SITE):
                return 'id="root" Sitemap: '+m.SITE+'sitemap.xml <urlset '
            return '{"status":"ok","deferred":true}'

        with patch.object(m, "fetch", fixture), patch.object(m.time, "sleep"), patch.dict(m.os.environ, STORE_JOB_KEY="fixture"):
            failures = m.checks()
        self.assertEqual(calls.count(m.API+"store-checks/"), 0 if down else 1)
        self.assertEqual(failures, ["categories", "maintenance skipped"] if down else [])

    def test_cold_start(self):
        self.exercise()

    def test_database_down(self):
        self.exercise(True)

    def test_alerts(self):
        self.assertEqual(m.transition(["health"], False), "Failure")
        self.assertIsNone(m.transition(["health"], True))
        self.assertEqual(m.transition([], True), "Recovered")
        self.assertIsNone(m.transition([], False))
