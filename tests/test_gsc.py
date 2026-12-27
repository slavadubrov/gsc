import socket
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlparse

import gsc


class AnalyticsTests(unittest.TestCase):
    def test_positive_limit_before_auth(self):
        for command in ["analytics", "queries"]:
            for limit in ["0", "-1"]:
                with (
                    patch("sys.argv", ["gsc", command, "--limit", limit]),
                    patch("sys.stderr"),
                    self.assertRaises(SystemExit) as exc,
                ):
                    gsc.main()
                self.assertEqual(exc.exception.code, 2)


class SitemapSafetyTests(unittest.TestCase):
    def test_rejects_non_public_sitemap_host(self):
        addresses = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]
        with patch("gsc.socket.getaddrinfo", return_value=addresses):
            with self.assertRaisesRegex(gsc.SitemapError, "non-public"):
                gsc._assert_safe_sitemap_url("https://internal.example/sitemap.xml")

    def test_pinned_connection_uses_the_validated_ip(self):
        connection = gsc._PinnedHTTPConnection(
            "attacker.example",
            8080,
            resolved_host="8.8.8.8",
            timeout=30,
        )
        socket_mock = Mock()
        with patch("gsc.socket.create_connection", return_value=socket_mock) as create:
            connection.connect()
        create.assert_called_once_with(("8.8.8.8", 8080), 30, None)
        self.assertIs(connection.sock, socket_mock)

    def test_fetch_passes_the_resolved_ip_to_the_connection(self):
        response = SimpleNamespace(
            status=200,
            getheader=lambda _: None,
            read=lambda _: b"<urlset/>",
        )
        connection = SimpleNamespace(
            request=Mock(),
            getresponse=lambda: response,
            close=Mock(),
        )
        parsed = urlparse("https://attacker.example/sitemap.xml")
        with (
            patch(
                "gsc._resolve_public_sitemap_url",
                return_value=(parsed, "8.8.8.8"),
            ),
            patch(
                "gsc._open_pinned_connection", return_value=connection
            ) as open_connection,
        ):
            self.assertEqual(
                gsc._fetch_sitemap("https://attacker.example/sitemap.xml"),
                b"<urlset/>",
            )
        open_connection.assert_called_once_with(parsed, "8.8.8.8")

    def test_parses_only_http_sitemap_urls(self):
        sitemap = b"""<?xml version='1.0'?>
        <urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
          <url><loc>https://example.com/one</loc></url>
          <url><loc>file:///etc/passwd</loc></url>
        </urlset>"""
        with patch("gsc._fetch_sitemap", return_value=sitemap):
            self.assertEqual(
                gsc._parse_sitemap_urls("https://example.com/sitemap.xml", max_urls=10),
                ["https://example.com/one"],
            )

    def test_limits_urls_from_one_sitemap(self):
        sitemap = b"""<?xml version='1.0'?>
        <urlset xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
          <url><loc>https://example.com/one</loc></url>
          <url><loc>https://example.com/two</loc></url>
        </urlset>"""
        with patch("gsc._fetch_sitemap", return_value=sitemap):
            self.assertEqual(
                gsc._parse_sitemap_urls("https://example.com/sitemap.xml", max_urls=1),
                ["https://example.com/one"],
            )

    def test_limits_sitemap_index_documents(self):
        sitemap_index = b"""<?xml version='1.0'?>
        <sitemapindex xmlns='http://www.sitemaps.org/schemas/sitemap/0.9'>
          <sitemap><loc>https://example.com/child.xml</loc></sitemap>
        </sitemapindex>"""
        with (
            patch("gsc._fetch_sitemap", return_value=sitemap_index),
            patch("gsc.MAX_SITEMAP_DOCUMENTS", 1),
        ):
            with self.assertRaisesRegex(gsc.SitemapError, "document limit"):
                gsc._parse_sitemap_urls("https://example.com/sitemap.xml", max_urls=10)

    def test_collect_urls_deduplicates_and_honors_limit(self):
        service = SimpleNamespace(
            sitemaps=lambda: SimpleNamespace(
                list=lambda **_: SimpleNamespace(
                    execute=lambda: {
                        "sitemap": [
                            {"path": "https://example.com/one.xml"},
                            {"path": "https://example.com/two.xml"},
                        ]
                    }
                )
            )
        )
        args = SimpleNamespace(sitemap=None)
        with patch(
            "gsc._parse_sitemap_urls",
            side_effect=[
                ["https://example.com/a", "https://example.com/b"],
                ["https://example.com/b", "https://example.com/c"],
            ],
        ):
            self.assertEqual(
                gsc._collect_urls(args, "https://example.com/", service, max_urls=2),
                ["https://example.com/a", "https://example.com/b"],
            )


class InputValidationTests(unittest.TestCase):
    def test_site_validation_accepts_url_prefix_and_domain_property(self):
        self.assertEqual(
            gsc._validate_site("https://example.com"), "https://example.com/"
        )
        self.assertEqual(
            gsc._validate_site("sc-domain:example.com"), "sc-domain:example.com"
        )

    def test_site_validation_rejects_query_strings(self):
        with self.assertRaisesRegex(ValueError, "site must"):
            gsc._validate_site("https://example.com/?unexpected=true")

    def test_bulk_limit_is_bounded(self):
        self.assertEqual(gsc._bulk_limit_argument("10"), 10)
        with self.assertRaisesRegex(Exception, "between"):
            gsc._bulk_limit_argument(str(gsc.MAX_INSPECTION_URLS + 1))
