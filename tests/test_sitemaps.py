import socket
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlparse

from gsc_cli import sitemaps
from gsc_cli.sitemaps import SitemapError, page_urls


def document(tag, *locations):
    """A sitemap (tag "url") or a sitemap index (tag "sitemap")."""
    entries = "".join(f"<{tag}><loc>{url}</loc></{tag}>" for url in locations)
    namespace = "http://www.sitemaps.org/schemas/sitemap/0.9"
    return f"<root xmlns='{namespace}'>{entries}</root>".encode()


class ReadTests(unittest.TestCase):
    def read(self, files):
        with (
            patch.object(sitemaps, "_download", side_effect=lambda url: files[url]),
            patch("sys.stderr"),
        ):
            return list(page_urls("https://example.com/sitemap.xml"))

    def test_follows_an_index_and_skips_addresses_that_are_not_http(self):
        pages = self.read(
            {
                "https://example.com/sitemap.xml": document(
                    "sitemap", "https://example.com/one.xml"
                ),
                "https://example.com/one.xml": document(
                    "url", "https://example.com/a", "file:///etc/passwd"
                ),
            }
        )
        self.assertEqual(pages, ["https://example.com/a"])

    def test_a_sitemap_that_lists_itself_ends(self):
        address = "https://example.com/sitemap.xml"
        self.assertEqual(self.read({address: document("sitemap", address)}), [])

    def test_limits_files_and_depth(self):
        address = "https://example.com/sitemap.xml"
        nested = {address: document("sitemap", "https://example.com/1.xml")}
        for number in range(1, 9):
            nested[f"https://example.com/{number}.xml"] = document(
                "sitemap", f"https://example.com/{number + 1}.xml"
            )
        with self.assertRaisesRegex(SitemapError, "levels deep"):
            self.read(nested)
        with (
            patch.object(sitemaps, "MAX_FILES", 2),
            self.assertRaisesRegex(SitemapError, "more than 2 files"),
        ):
            self.read(nested)

    def test_rejects_entities_and_broken_xml(self):
        address = "https://example.com/sitemap.xml"
        bomb = b"<!DOCTYPE x [<!ENTITY a 'aaaa'>]><root>&a;</root>"
        for data in (b"\x1f\x8b not xml", bomb):
            with self.assertRaisesRegex(SitemapError, "invalid sitemap XML"):
                self.read({address: data})


class DownloadTests(unittest.TestCase):
    def test_rejects_a_host_that_is_not_public(self):
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with (
            patch.object(sitemaps.socket, "getaddrinfo", return_value=private),
            self.assertRaisesRegex(SitemapError, "non-public"),
        ):
            sitemaps._download("https://internal.example/sitemap.xml")

    def test_connects_to_the_address_that_was_checked(self):
        connection = sitemaps._connect_to(urlparse("http://a.example:8080/"), "8.8.8.8")
        with patch.object(sitemaps.socket, "create_connection") as create:
            connection.connect()
        create.assert_called_once_with(("8.8.8.8", 8080), sitemaps.TIMEOUT_SECONDS)

    def test_checks_the_host_of_every_redirect(self):
        redirect = SimpleNamespace(
            status=302, getheader=lambda _: "http://169.254.169.254/latest"
        )
        connection = Mock(getresponse=lambda: redirect)
        with (
            patch.object(sitemaps, "_connect_to", return_value=connection),
            patch.object(
                sitemaps.socket,
                "getaddrinfo",
                side_effect=lambda host, port, **_: [
                    (0, 0, 0, "", ("8.8.8.8" if host == "a.example" else host, port))
                ],
            ),
            self.assertRaisesRegex(SitemapError, "non-public"),
        ):
            sitemaps._download("https://a.example/sitemap.xml")
        connection.close.assert_called_once()
