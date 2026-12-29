import contextlib
import io
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from googleapiclient.errors import HttpError

from gsc_cli import cli, commands
from gsc_cli.sitemaps import SitemapError

SITE = "https://example.com/"


def run(*arguments, service=None):
    """Run `gsc` with a fake Google service. Return exit code, output, errors."""
    output, errors = io.StringIO(), io.StringIO()
    code = 0
    with (
        patch("sys.argv", ["gsc", *arguments]),
        patch.object(commands, "connect", return_value=service),
        patch.object(commands.time, "sleep"),
        contextlib.redirect_stdout(output),
        contextlib.redirect_stderr(errors),
    ):
        try:
            cli.main()
        except SystemExit as stop:
            code = stop.code
    return code, output.getvalue(), errors.getvalue()


def answer(state, verdict):
    return {
        "inspectionResult": {
            "indexStatusResult": {"coverageState": state, "verdict": verdict}
        }
    }


def service_with(*answers):
    service = MagicMock()
    inspect = service.urlInspection().index().inspect
    inspect.return_value.execute.side_effect = answers
    return service, inspect


class BulkTests(unittest.TestCase):
    def test_the_verdict_decides_whether_a_page_is_indexed(self):
        service, _ = service_with(
            answer("Indexed, not submitted in sitemap", "PASS"),
            answer("Crawled - currently not indexed", "NEUTRAL"),
        )
        with patch.object(commands, "page_urls", return_value=[SITE + "a", SITE + "b"]):
            code, output, _ = run(
                *("index", "bulk", "--site", SITE, "--sitemap", SITE + "s.xml"),
                service=service,
            )
        self.assertEqual(code, 0)
        self.assertIn(f"✓ Indexed (1):\n  {SITE}a\n", output)
        self.assertIn(
            f"⚠ Not indexed (1):\n  Crawled - currently not indexed: {SITE}b\n", output
        )

    def test_a_page_in_two_sitemaps_is_inspected_once(self):
        service, inspect = service_with(*[answer("Submitted and indexed", "PASS")] * 9)
        service.sitemaps().list.return_value.execute.return_value = {
            "sitemap": [{"path": SITE + "one.xml"}, {"path": SITE + "two.xml"}]
        }
        files = {
            SITE + "one.xml": [SITE + "a", SITE + "b"],
            SITE + "two.xml": [SITE + "b", SITE + "c", SITE + "d"],
        }
        with patch.object(commands, "page_urls", side_effect=files.get):
            run(
                *("index", "bulk", "--site", SITE, "--max-urls", "3"),
                service=service,
            )
        inspected = [
            call.kwargs["body"]["inspectionUrl"] for call in inspect.mock_calls[::2]
        ]
        self.assertEqual(inspected, [SITE + "a", SITE + "b", SITE + "c"])

    def test_stops_when_the_quota_is_used_up(self):
        response = SimpleNamespace(status=429, reason="Too Many Requests")
        service, inspect = service_with(
            answer("Submitted and indexed", "PASS"), HttpError(response, b"{}")
        )
        pages = [f"{SITE}{number}" for number in range(5)]
        with patch.object(commands, "page_urls", return_value=pages):
            _, output, _ = run(
                *("index", "bulk", "--site", SITE, "--sitemap", SITE + "s.xml"),
                service=service,
            )
        self.assertEqual(inspect.call_count, 2)
        self.assertIn("Stopped. 4 URLs are not checked.", output)

    def test_an_unsafe_sitemap_is_an_error_without_a_traceback(self):
        with patch.object(
            commands, "page_urls", side_effect=SitemapError("non-public")
        ):
            code, _, errors = run(
                *(
                    "index",
                    "bulk",
                    "--site",
                    SITE,
                    "--sitemap",
                    "http://127.0.0.1/s.xml",
                )
            )
        self.assertEqual((code, errors), (1, "ERROR: non-public\n"))


class OptionTests(unittest.TestCase):
    def test_site_works_before_and_after_the_command(self):
        for arguments in (
            ("--site", SITE, "sitemap", "list"),
            ("sitemap", "list", "--site", SITE),
        ):
            service = MagicMock()
            service.sitemaps().list().execute.return_value = {}
            with self.subTest(arguments):
                code, output, _ = run(*arguments, service=service)
                self.assertEqual((code, output), (0, f"No sitemaps found for {SITE}\n"))

    def test_wrong_values_stop_before_a_request(self):
        for arguments in (
            ("queries", "--limit", "0"),
            ("analytics", "--limit", "-1"),
            ("analytics", "--start", "yesterday"),
            ("index", "bulk", "--max-urls", "2001"),
            ("set-site", "https://example.com/?page=1"),
            ("sitemap", "submit", "ftp://example.com/sitemap.xml"),
        ):
            with self.subTest(arguments):
                self.assertEqual(run(*arguments)[0], 2)

    def test_the_default_period_has_28_days(self):
        start, end = commands.default_period(date(2026, 12, 29))
        self.assertEqual((start, end), ("2026-11-29", "2026-12-26"))
        days = date.fromisoformat(end) - date.fromisoformat(start)
        self.assertEqual(days.days + 1, 28)


class OutputTests(unittest.TestCase):
    def test_sitemap_list_shows_problems_and_submitted_pages(self):
        service = MagicMock()
        service.sitemaps().list().execute.return_value = {
            "sitemap": [
                {
                    "path": SITE + "one.xml",
                    "warnings": "0",
                    "errors": "0",
                    "contents": [{"type": "web", "submitted": "12", "indexed": "0"}],
                },
                {"path": SITE + "two.xml\x1b[2J", "warnings": "2", "errors": "1"},
            ]
        }
        _, output, _ = run("sitemap", "list", "--site", SITE, service=service)
        self.assertEqual(
            output.splitlines()[1:],
            [
                f"  {SITE}one.xml ✓  submitted: 12 web",
                f"  {SITE}two.xml\\x1b[2J [⚠ 2 warnings, ❌ 1 errors]",
            ],
        )

    def test_google_errors_are_short(self):
        body = b'{"error": {"message": "User has no permission"}}'
        service = MagicMock()
        service.sites().list().execute.side_effect = HttpError(
            SimpleNamespace(status=403, reason="Forbidden"), body
        )
        code, _, errors = run("sites", service=service)
        self.assertEqual(code, 1)
        self.assertEqual(
            errors,
            "ERROR: Google answered HTTP 403: User has no permission\n",
        )
