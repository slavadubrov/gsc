"""The commands. Each one sends its requests to Google and prints the answer."""

import argparse
import json
import sys
import time
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from httplib2 import HttpLib2Error

from gsc_cli.config import (
    find_site,
    find_token,
    save_site,
    validate_site,
    write_private_json,
)
from gsc_cli.output import fail, printable
from gsc_cli.sitemaps import SitemapError, page_urls

# Google inspects at most 2,000 pages of a property per day and 600 per minute.
MAX_INSPECTIONS = 2_000
DEFAULT_INSPECTIONS = 1_000
SECONDS_BETWEEN_INSPECTIONS = 0.5
QUOTA_USED_UP = 429

VERDICT_MARKS = {"PASS": "✓", "FAIL": "❌"}

REQUEST_ERRORS = (GoogleAuthError, HttpError, HttpLib2Error, OSError)


def describe(error: Exception) -> str:
    if isinstance(error, HttpError):
        return f"Google answered HTTP {error.status_code}: {error.reason}"
    return str(error)


def connect(args: argparse.Namespace) -> Any:
    """Open the API with the saved token. Refresh the token if it is too old."""
    path = args.token.expanduser() if args.token else find_token()
    if not path or not path.exists():
        fail("No Google token found. Run gsc-auth, or set GSC_TOKEN_PATH.")

    credentials = Credentials.from_authorized_user_file(str(path))
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        write_private_json(path, json.loads(credentials.to_json()))
    return build("searchconsole", "v1", credentials=credentials)


def require_site(args: argparse.Namespace) -> str:
    """Use --site, GSC_SITE or the file gsc-site. Never guess a property."""
    site = args.site or find_site()
    if not site:
        fail(
            "No site specified. Use --site URL, set GSC_SITE, or run: gsc set-site URL",
            exit_code=2,
        )
    try:
        return validate_site(site)
    except ValueError as error:
        fail(f"Invalid site: {error}", exit_code=2)


def list_sites(args: argparse.Namespace) -> None:
    entries = connect(args).sites().list().execute().get("siteEntry", [])
    if not entries:
        print("No sites in Search Console.")
    for entry in entries:
        print(f"  {entry['siteUrl']}  [{entry.get('permissionLevel', '?')}]")


def set_site(args: argparse.Namespace) -> None:
    path = save_site(args.url)
    print(f"Default site: {printable(args.url)}  (saved to {path})")


def list_sitemaps(args: argparse.Namespace) -> None:
    site = require_site(args)
    sitemaps = connect(args).sitemaps().list(siteUrl=site).execute().get("sitemap", [])
    if not sitemaps:
        print(f"No sitemaps found for {site}")
        return
    print(f"Sitemaps for {site}:")
    for sitemap in sitemaps:
        print(f"  {printable(sitemap['path'])} {_sitemap_state(sitemap)}")


def _sitemap_state(sitemap: dict[str, Any]) -> str:
    if sitemap.get("isPending"):
        return "[⏳ pending]"
    problems = [
        f"{mark} {sitemap[name]} {name}"
        for mark, name in (("⚠", "warnings"), ("❌", "errors"))
        if int(sitemap.get(name, 0))
    ]
    submitted = ", ".join(
        f"{content.get('submitted', 0)} {content.get('type', 'web')}"
        for content in sitemap.get("contents", [])
    )
    state = f"[{', '.join(problems)}]" if problems else "✓"
    return f"{state}  submitted: {submitted}" if submitted else state


def submit_sitemap(args: argparse.Namespace) -> None:
    site = require_site(args)
    connect(args).sitemaps().submit(siteUrl=site, feedpath=args.url).execute()
    print(f"Submitted: {args.url}")


def delete_sitemap(args: argparse.Namespace) -> None:
    site = require_site(args)
    connect(args).sitemaps().delete(siteUrl=site, feedpath=args.url).execute()
    print(f"Deleted: {args.url}")


def show_sitemap(args: argparse.Namespace) -> None:
    site = require_site(args)
    result = connect(args).sitemaps().get(siteUrl=site, feedpath=args.url).execute()
    print(json.dumps(result, indent=2))


def _inspect(service: Any, site: str, url: str) -> dict[str, Any]:
    body = {"inspectionUrl": url, "siteUrl": site}
    answer = service.urlInspection().index().inspect(body=body).execute()
    return answer.get("inspectionResult", {})


def check_page(args: argparse.Namespace) -> None:
    site = require_site(args)
    result = _inspect(connect(args), site, args.url)
    index = result.get("indexStatusResult", {})
    rich = result.get("richResultsResult", {})
    google_canonical = index.get("googleCanonical")

    lines = [
        ("URL", args.url),
        (
            "Indexing",
            f"{VERDICT_MARKS.get(index.get('verdict'), '⚠')} "
            f"{index.get('coverageState', 'Unknown')}",
        ),
        ("Last crawl", index.get("lastCrawlTime", "never")),
        ("Robots.txt", index.get("robotsTxtState", "?")),
        ("User canonical", index.get("userCanonical", "(none)")),
    ]
    if google_canonical and google_canonical != args.url:
        lines.append(("Google canonical", google_canonical))
    found = ", ".join(item["richResultType"] for item in rich.get("detectedItems", []))
    lines.append(("Rich results", f"{rich['verdict']}: {found}" if found else "none"))

    for label, value in lines:
        print(f"{label + ':':<18}{printable(value)}")


def check_pages(args: argparse.Namespace) -> None:
    site = require_site(args)
    service = connect(args)
    urls = _collect_pages(service, site, args.sitemap, args.max_urls)
    if not urls:
        print("No URLs found to check.")
        return

    print(f"Checking {len(urls)} URLs...\n")
    indexed: list[str] = []
    not_indexed: list[str] = []
    errors: list[str] = []
    for number, url in enumerate(urls):
        if number:
            time.sleep(SECONDS_BETWEEN_INSPECTIONS)
        if number and number % 10 == 0:
            print(f"  Progress: {number}/{len(urls)}", file=sys.stderr)
        try:
            index = _inspect(service, site, url).get("indexStatusResult", {})
        except REQUEST_ERRORS as error:
            errors.append(f"{url}: {describe(error)}")
            if isinstance(error, HttpError) and error.status_code == QUOTA_USED_UP:
                errors.append(f"Stopped. {len(urls) - number} URLs are not checked.")
                break
            continue
        # The verdict says whether the page is indexed; the state gives the reason.
        if index.get("verdict") == "PASS":
            indexed.append(url)
        else:
            not_indexed.append(f"{index.get('coverageState', 'Unknown')}: {url}")

    _print_list("✓ Indexed", indexed)
    _print_list("⚠ Not indexed", not_indexed)
    _print_list("❌ Errors", errors)


def _print_list(title: str, lines: list[str]) -> None:
    if lines:
        print(f"{title} ({len(lines)}):")
        for line in lines:
            print(f"  {printable(line)}")
        print()


def _collect_pages(
    service: Any, site: str, sitemap: str | None, limit: int
) -> list[str]:
    """Return each page of the sitemaps once, and at most `limit` pages."""
    pages: dict[str, None] = {}
    for url in _pages_of(service, site, sitemap):
        pages[url] = None
        if len(pages) == limit:
            break
    return list(pages)


def _pages_of(service: Any, site: str, sitemap: str | None) -> Iterator[str]:
    if sitemap:
        yield from page_urls(sitemap)
        return
    registered = service.sitemaps().list(siteUrl=site).execute().get("sitemap", [])
    for entry in registered:
        try:
            yield from page_urls(entry["path"])
        except SitemapError as error:
            message = f"WARNING: Skipped sitemap {entry['path']}: {error}"
            print(printable(message), file=sys.stderr)


def show_analytics(args: argparse.Namespace) -> None:
    site = require_site(args)
    default_start, default_end = default_period(date.today())
    start, end = args.start or default_start, args.end or default_end
    if start > end:
        fail("--start must be on or before --end.", exit_code=2)

    body = {"startDate": start, "endDate": end, "rowLimit": args.limit}
    if args.dimensions:
        body["dimensions"] = [args.dimensions]
    result = connect(args).searchanalytics().query(siteUrl=site, body=body).execute()

    if args.json:
        print(json.dumps(result, indent=2))
        return
    rows = result.get("rows", [])
    if not rows:
        print(f"No data for {start} → {end}")
        return
    print(f"Search Analytics — {args.dimensions or 'overall'} ({start} → {end})")
    print(f"{'Key':<45} {'Clicks':>8} {'Impr':>8} {'CTR':>8} {'Pos':>7}")
    print("-" * 80)
    for row in rows:
        key = printable(row.get("keys", ["(total)"])[0])
        print(
            f"{key:<45} {row.get('clicks', 0):>8} {row.get('impressions', 0):>8} "
            f"{row.get('ctr', 0):>8.1%} {row.get('position', 0):>7.1f}"
        )


def default_period(today: date) -> tuple[str, str]:
    """The last 28 days for which Google has complete numbers."""
    end = today - timedelta(days=3)
    return (end - timedelta(days=27)).isoformat(), end.isoformat()
