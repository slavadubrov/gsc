"""Read the page addresses in a sitemap.

A sitemap can name any address, and this program downloads it, not Google. So
every request goes to a public address that was checked first, and size, depth,
number of files and redirects are limited.
"""

import ipaddress
import socket
import sys
from collections.abc import Iterator
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import ParseResult, urljoin, urlparse
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException, ElementTree

from gsc_cli.config import validate_http_url
from gsc_cli.output import printable

MAX_BYTES = 5 * 1024 * 1024
MAX_FILES = 50
MAX_DEPTH = 3
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 30
NAMESPACE = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class SitemapError(RuntimeError):
    """The sitemap cannot be fetched or read safely."""


def page_urls(sitemap_url: str) -> Iterator[str]:
    """Yield the pages of a sitemap and of the sitemaps that it lists."""
    yield from _walk(sitemap_url, visited=set(), depth=0)


def _walk(sitemap_url: str, *, visited: set[str], depth: int) -> Iterator[str]:
    if sitemap_url in visited:
        return
    if depth > MAX_DEPTH:
        raise SitemapError(f"sitemaps are nested more than {MAX_DEPTH} levels deep")
    if len(visited) >= MAX_FILES:
        raise SitemapError(f"the sitemap index lists more than {MAX_FILES} files")
    visited.add(sitemap_url)

    try:
        root = ElementTree.fromstring(_download(sitemap_url))
    except (ParseError, DefusedXmlException) as error:
        raise SitemapError(f"invalid sitemap XML: {error}") from error

    for child in _locations(root, "sitemap"):
        yield from _walk(child, visited=visited, depth=depth + 1)
    for page in _locations(root, "url"):
        try:
            yield validate_http_url(page)
        except ValueError:
            print(
                f"WARNING: Skipped invalid sitemap URL {printable(page)}",
                file=sys.stderr,
            )


def _locations(root: Element, tag: str) -> Iterator[str]:
    for entry in root.findall(NAMESPACE + tag):
        location = entry.findtext(f"{NAMESPACE}loc", default="").strip()
        if location:
            yield location


def _download(url: str) -> bytes:
    for _ in range(MAX_REDIRECTS + 1):
        parsed, address = _resolve_public(url)
        connection = _connect_to(parsed, address)
        try:
            target = parsed.path or "/"
            if parsed.query:
                target = f"{target}?{parsed.query}"
            headers = {"Host": parsed.netloc, "User-Agent": "gsc sitemap reader"}
            connection.request("GET", target, headers=headers)
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                location = response.getheader("Location")
                if not location:
                    raise SitemapError("the redirect has no destination")
                url = urljoin(url, location)
                continue
            if not 200 <= response.status < 300:
                raise SitemapError(f"the server answered HTTP {response.status}")
            data = response.read(MAX_BYTES + 1)
        except (HTTPException, OSError) as error:
            raise SitemapError(f"could not fetch sitemap: {error}") from error
        finally:
            connection.close()

        if len(data) > MAX_BYTES:
            raise SitemapError(f"the file is larger than {MAX_BYTES // 1024**2} MiB")
        return data
    raise SitemapError(f"more than {MAX_REDIRECTS} redirects")


def _resolve_public(url: str) -> tuple[ParseResult, str]:
    """Resolve the host once and return an address that is not private."""
    try:
        parsed = urlparse(validate_http_url(url))
        found = socket.getaddrinfo(
            parsed.hostname, _port(parsed), type=socket.SOCK_STREAM
        )
    except ValueError as error:
        raise SitemapError(str(error)) from error
    except socket.gaierror as error:
        raise SitemapError(f"could not resolve the host: {error}") from error

    for *_, socket_address in found:
        address = str(socket_address[0])
        if ipaddress.ip_address(address).is_global:
            return parsed, address
    raise SitemapError("the host resolves to a non-public address")


def _port(parsed: ParseResult) -> int:
    return parsed.port or (443 if parsed.scheme == "https" else 80)


def _connect_to(parsed: ParseResult, address: str) -> HTTPConnection:
    connection_class = (
        _PinnedHTTPSConnection if parsed.scheme == "https" else _PinnedHTTPConnection
    )
    return connection_class(str(parsed.hostname), _port(parsed), address)


class _PinnedHTTPConnection(HTTPConnection):
    """Connect to the address that was checked, whatever DNS answers later."""

    def __init__(self, host: str, port: int, address: str) -> None:
        super().__init__(host, port, timeout=TIMEOUT_SECONDS)
        self._address = address

    def connect(self) -> None:
        self.sock = socket.create_connection((self._address, self.port), self.timeout)


class _PinnedHTTPSConnection(HTTPSConnection):
    """The same with TLS, which still verifies the name of the host."""

    def __init__(self, host: str, port: int, address: str) -> None:
        super().__init__(host, port, timeout=TIMEOUT_SECONDS)
        self._address = address

    def connect(self) -> None:
        sock = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
