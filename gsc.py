#!/usr/bin/env python3
"""
Google Search Console CLI — manage sitemaps, inspect URLs, query analytics.

Usage:
  gsc sites                              List your Search Console sites
  gsc set-site <url>                     Set the default site for this project
  gsc sitemap list [--site <url>]        List submitted sitemaps
  gsc sitemap submit <url> [--site <url>]  Submit a sitemap
  gsc sitemap delete <url> [--site <url>]  Delete a sitemap
  gsc sitemap status <url> [--site <url>]  Get detailed sitemap status
  gsc index check <url> [--site <url>]     Inspect a URL's indexing status
  gsc index bulk [--site <url>] [--sitemap <url>]
  gsc analytics [--site <url>] [--start YYYY-MM-DD] [--end YYYY-MM-DD]
                [--dimensions query|page|country|device] [--limit N] [--json]
  gsc queries [--site <url>] [--limit N]
  gsc pages [--site <url>] [--limit N]
  gsc countries [--site <url>] [--limit N]
  gsc devices [--site <url>] [--limit N]

Authentication:
  Google OAuth2 credentials are read from a JSON token file. By default the
  tool looks for:

    1. --token flag
    2. GSC_TOKEN_PATH environment variable
    3. ./google_token.json (project-local)
    4. ~/.config/gsc/google_token.json

  To obtain a token file, use the Google OAuth2 flow with these scopes:
    https://www.googleapis.com/auth/webmasters         (sitemap + index write)
    https://www.googleapis.com/auth/webmasters.readonly  (analytics + index read)

  A helper script for the OAuth flow is available at:
    https://github.com/slavadubrov/gsc/blob/main/scripts/auth.py

Configuration:
  The default site URL is resolved from:

    1. --site flag (per-command)
    2. GSC_SITE environment variable
    3. ./gsc-site (project-local file containing the URL)
    4. First site discovered via the Search Console API
"""

import argparse
import json
import os
import sys
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse
from xml.etree import ElementTree

# Suppress verbose Google library warnings
warnings.filterwarnings("ignore")
os.environ["GOOGLE_API_CLIENT_VERBOSE"] = "error"


def _resolve_token_path():
    """Find the Google OAuth2 token file."""
    # 1. CLI flag (set later via args.token, checked early)
    # 2. Environment variable
    env_path = os.environ.get("GSC_TOKEN_PATH")
    if env_path and Path(env_path).exists():
        return Path(env_path)
    # 3. Project-local
    local = Path.cwd() / "google_token.json"
    if local.exists():
        return local
    # 4. XDG config
    xdg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    config = xdg / "gsc" / "google_token.json"
    if config.exists():
        return config
    # Fallback
    return None


def _resolve_site():
    """Find the default Search Console site URL."""
    # 1. Environment variable
    env_site = os.environ.get("GSC_SITE")
    if env_site:
        return env_site.strip()
    # 2. Project-local file
    local = Path.cwd() / "gsc-site"
    if local.exists():
        return local.read_text().strip()
    return None


def _save_site(url):
    local = Path.cwd() / "gsc-site"
    local.write_text(url.strip())
    print(f"Default site: {url.strip()}  (saved to {local})")


def _get_creds(token_path=None):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    path = Path(token_path) if token_path else _resolve_token_path()
    if not path or not path.exists():
        print("ERROR: No Google token found.", file=sys.stderr)
        print("  Set GSC_TOKEN_PATH or put google_token.json in the project root.")
        print("  See scripts/auth.py for the OAuth helper.")
        sys.exit(1)

    creds = Credentials.from_authorized_user_file(str(path))
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        path.write_text(json.dumps(json.loads(creds.to_json()), indent=2))
    return creds


def _get_service(token_path=None):
    from googleapiclient.discovery import build
    return build("searchconsole", "v1", credentials=_get_creds(token_path))


# ── SITEMAP ────────────────────────────────────────────────────

def cmd_sitemap_list(args):
    site = _require_site(args)
    service = _get_service(args.token)
    result = service.sitemaps().list(siteUrl=site).execute()
    sitemaps = result.get("sitemap", [])
    if not sitemaps:
        print(f"No sitemaps found for {site}")
        return
    print(f"Sitemaps for {site}:")
    for sm in sitemaps:
        path = sm.get("path", "?")
        warnings_count = sm.get("warnings", 0)
        errors_count = sm.get("errors", 0)
        pending = sm.get("isPending", False)
        contents = sm.get("contents", [])
        content_info = ""
        if contents:
            c = contents[0]
            content_info = (
                f"  URLs: {c.get('submitted', 0)} submitted, "
                f"{c.get('indexed', 0)} indexed"
            )
        if pending:
            flag = " [⏳ pending]"
        else:
            flags = []
            if warnings_count:
                flags.append(f"⚠ {warnings_count} warnings")
            if errors_count:
                flags.append(f"❌ {errors_count} errors")
            flag = f" [{', '.join(flags)}]" if flags else " ✓"
        print(f"  {path}{flag}{content_info}")


def cmd_sitemap_submit(args):
    site = _require_site(args)
    service = _get_service(args.token)
    try:
        service.sitemaps().submit(siteUrl=site, feedpath=args.url).execute()
        print(f"Submitted: {args.url}")
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


def cmd_sitemap_delete(args):
    site = _require_site(args)
    service = _get_service(args.token)
    try:
        service.sitemaps().delete(siteUrl=site, feedpath=args.url).execute()
        print(f"Deleted: {args.url}")
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


def cmd_sitemap_status(args):
    site = _require_site(args)
    service = _get_service(args.token)
    try:
        result = service.sitemaps().get(siteUrl=site, feedpath=args.url).execute()
        print(json.dumps(result, indent=2))
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


# ── INDEX ──────────────────────────────────────────────────────

_COVERAGE_EMOJI = {
    "Indexed": "✓",
    "Submitted and indexed": "✓",
    "URL is on Google": "✓",
    "Error": "❌",
    "Excluded": "🚫",
    "Crawled - currently not indexed": "⚠",
    "Discovered - currently not indexed": "🔍",
    "Duplicate without user-selected canonical": "📋",
    "Duplicate, Google chose different canonical than user": "📋",
    "Page with redirect": "↗",
    "Not found (404)": "💀",
}


def cmd_index_check(args):
    site = _require_site(args)
    service = _get_service(args.token)
    body = {"inspectionUrl": args.url, "siteUrl": site}
    try:
        inspection = (
            service.urlInspection().index().inspect(body=body).execute()
        )
        idx = inspection.get("inspectionResult", {})
        index_status = idx.get("indexStatusResult", {})
        mobile = idx.get("mobileUsabilityResult", {})
        rich = idx.get("richResultsResult", {})

        coverage = index_status.get("coverageState", "Unknown")
        verdict = index_status.get("verdict", "")

        print(f"URL:            {args.url}")
        print(f"Indexing:       {_COVERAGE_EMOJI.get(coverage, '❓')} {coverage}"
              + (f" ({verdict})" if verdict and verdict != "PASS" else ""))
        print(f"Last crawl:     {index_status.get('lastCrawlTime', 'never')}")
        print(f"Robots.txt:     {index_status.get('robotsTxtState', '?')}")
        print(f"User canonical: {index_status.get('userCanonical') or '(none)'}")
        google_canonical = index_status.get("googleCanonical")
        if google_canonical and google_canonical != args.url:
            print(f"Google canonical: {google_canonical}")

        mobile_verdict = mobile.get("verdict", "")
        if mobile_verdict and mobile_verdict != "PASS":
            issues = mobile.get("issues", [])
            print(f"Mobile usability: ❌ {mobile_verdict}")
            for issue in issues:
                print(f"  - {issue.get('rule', '?')}")
        else:
            print(f"Mobile usability: ✓")

        rich_verdict = rich.get("verdict", "")
        if rich_verdict and rich_verdict != "UNKNOWN":
            items = rich.get("detectedItems", [])
            print(f"Rich results:   {rich_verdict} ({len(items)} types)")
            for item in items:
                print(f"  - {item.get('richResultType', '?')}")
        else:
            print("Rich results:   none detected")

    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)


def cmd_index_bulk(args):
    site = _require_site(args)
    service = _get_service(args.token)
    urls = _collect_urls(args, site, service)

    if not urls:
        print("No URLs found to check.")
        return

    print(f"Checking {len(urls)} URLs...\n")
    indexed, not_indexed, errors = [], [], []

    for i, url in enumerate(urls):
        try:
            body = {"inspectionUrl": url, "siteUrl": site}
            result = (
                service.urlInspection().index().inspect(body=body).execute()
            )
            coverage = (
                result.get("inspectionResult", {})
                .get("indexStatusResult", {})
                .get("coverageState", "Unknown")
            )
            if coverage in ("Indexed", "Submitted and indexed", "URL is on Google"):
                indexed.append((url, coverage))
            elif coverage == "Error":
                errors.append((url, coverage))
            else:
                not_indexed.append((url, coverage))
        except Exception as e:
            errors.append((url, str(e)))
        time.sleep(0.5)
        if (i + 1) % 10 == 0:
            print(f"  Progress: {i + 1}/{len(urls)}", file=sys.stderr)

    print(f"✓ Indexed: {len(indexed)}")
    for url, _ in indexed:
        print(f"  {url}")
    print(f"\n⚠ Not indexed ({len(not_indexed)}):")
    for url, status in not_indexed:
        print(f"  {status}: {url}")
    if errors:
        print(f"\n❌ Errors ({len(errors)}):")
        for url, err in errors:
            print(f"  {url}: {err}")


def _collect_urls(args, site, service):
    """Gather URLs from sitemaps for bulk checking."""
    if args.sitemap:
        return _parse_sitemap_urls(args.sitemap)
    # Collect from all sitemaps registered in Search Console
    result = service.sitemaps().list(siteUrl=site).execute()
    all_urls = []
    for sm in result.get("sitemap", []):
        path = sm.get("path", "")
        if path:
            try:
                all_urls.extend(_parse_sitemap_urls(path))
            except Exception:
                pass
    return all_urls


def _parse_sitemap_urls(sitemap_url):
    """Extract URLs from a sitemap (handles sitemap index recursion)."""
    import urllib.request
    urls = []
    resp = urllib.request.urlopen(sitemap_url, timeout=30)
    data = resp.read()
    root = ElementTree.fromstring(data)
    ns_sm = "http://www.sitemaps.org/schemas/sitemap/0.9"

    # Check if it's a sitemap index (contains <sitemap> elements)
    sitemap_entries = root.findall(f"{{{ns_sm}}}sitemap")
    if sitemap_entries:
        for entry in sitemap_entries:
            loc = entry.find(f"{{{ns_sm}}}loc")
            if loc is not None and loc.text:
                try:
                    urls.extend(_parse_sitemap_urls(loc.text.strip()))
                except Exception:
                    pass
    else:
        # Regular sitemap
        for url_el in root.findall(f"{{{ns_sm}}}url"):
            loc = url_el.find(f"{{{ns_sm}}}loc")
            if loc is not None and loc.text:
                urls.append(loc.text.strip())
    return urls


# ── ANALYTICS ──────────────────────────────────────────────────

def _analytics_default_dates():
    end = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d")
    start = (datetime.now() - timedelta(days=31)).strftime("%Y-%m-%d")
    return start, end


def cmd_analytics(args):
    site = _require_site(args)
    service = _get_service(args.token)

    start = args.start or _analytics_default_dates()[0]
    end = args.end or _analytics_default_dates()[1]

    body = {
        "startDate": start,
        "endDate": end,
        "rowLimit": args.limit,
        "aggregationType": "auto",
    }
    if args.dimensions:
        body["dimensions"] = [args.dimensions]

    try:
        result = service.searchanalytics().query(siteUrl=site, body=body).execute()
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        print(json.dumps(result, indent=2))
        return

    rows = result.get("rows", [])
    if not rows:
        print(f"No data for {start} → {end}")
        return

    dim_label = args.dimensions or "overall"
    print(f"Search Analytics — {dim_label} ({start} → {end})")
    print(f"{'Key':<45} {'Clicks':>8} {'Impr':>8} {'CTR':>8} {'Pos':>7}")
    print("-" * 80)
    for row in rows:
        key = row.get("keys", ["(total)"])[0]
        clicks = row.get("clicks", 0)
        impressions = row.get("impressions", 0)
        ctr = row.get("ctr", 0) * 100
        position = row.get("position", 0)
        print(f"{key:<45} {clicks:>8} {impressions:>8} {ctr:>7.1f}% {position:>7.1f}")


def cmd_shortcut(args, dimension):
    """Reuse analytics for 'queries', 'pages', 'countries', 'devices'."""
    args.dimensions = dimension
    args.start = getattr(args, "start", None)
    args.end = getattr(args, "end", None)
    args.json = False
    cmd_analytics(args)


# ── SITES ──────────────────────────────────────────────────────

def cmd_sites(args):
    service = _get_service(args.token)
    result = service.sites().list().execute()
    entries = result.get("siteEntry", [])
    if not entries:
        print("No sites in Search Console.")
        return
    for entry in entries:
        print(f"  {entry.get('siteUrl', '?')}  [{entry.get('permissionLevel', '?')}]")


def cmd_set_site(args):
    _save_site(args.url)


# ── HELPERS ────────────────────────────────────────────────────

def _require_site(args):
    """Resolve site URL: flag > env > local file > auto-detect from API."""
    site = args.site or _resolve_site()
    if site:
        return site
    # Auto-detect from API
    try:
        service = _get_service(args.token)
        result = service.sites().list().execute()
        entries = result.get("siteEntry", [])
        if entries:
            return entries[0]["siteUrl"]
    except Exception:
        pass

    print("ERROR: No site specified.", file=sys.stderr)
    print("  Use --site <url>, set GSC_SITE env var, or run 'gsc set-site <url>'")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Google Search Console CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--token",
        help="Path to Google OAuth2 token JSON file",
    )
    parser.add_argument(
        "--site",
        help="Site URL (overrides default; can also be used per-subcommand)",
    )

    sub = parser.add_subparsers(dest="command")

    # sites
    sub.add_parser("sites", help="List your Search Console sites")
    sp_set = sub.add_parser("set-site", help="Set default site for this project")
    sp_set.add_argument("url")

    # sitemap
    sm = sub.add_parser("sitemap", help="Sitemap management")
    sm_sub = sm.add_subparsers(dest="subcommand")
    _add_site_flag(sm_sub.add_parser("list", help="List submitted sitemaps"))
    p = sm_sub.add_parser("submit", help="Submit a sitemap")
    p.add_argument("url")
    _add_site_flag(p)
    p = sm_sub.add_parser("delete", help="Delete a sitemap")
    p.add_argument("url")
    _add_site_flag(p)
    p = sm_sub.add_parser("status", help="Get sitemap status details")
    p.add_argument("url")
    _add_site_flag(p)

    # index
    idx = sub.add_parser("index", help="URL inspection & indexing")
    idx_sub = idx.add_subparsers(dest="subcommand")
    p = idx_sub.add_parser("check", help="Inspect a single URL")
    p.add_argument("url")
    _add_site_flag(p)
    p = idx_sub.add_parser("bulk", help="Bulk-check URLs from sitemaps")
    _add_site_flag(p)
    p.add_argument("--sitemap", help="Sitemap URL to extract URLs from")

    # analytics
    ana = sub.add_parser("analytics", help="Search performance analytics")
    _add_site_flag(ana)
    ana.add_argument("--start", help="Start date (YYYY-MM-DD)")
    ana.add_argument("--end", help="End date (YYYY-MM-DD)")
    ana.add_argument(
        "--dimensions",
        choices=["query", "page", "country", "device"],
    )
    ana.add_argument("--limit", type=int, default=10)
    ana.add_argument("--json", action="store_true", help="Raw JSON output")

    for name in ("queries", "pages", "countries", "devices"):
        p = sub.add_parser(name, help=f"Top {name}")
        _add_site_flag(p)
        p.add_argument("--limit", type=int, default=10)

    args = parser.parse_args()

    if args.command == "sites":
        cmd_sites(args)
    elif args.command == "set-site":
        cmd_set_site(args)
    elif args.command == "sitemap":
        dispatch = {
            "list": cmd_sitemap_list,
            "submit": cmd_sitemap_submit,
            "delete": cmd_sitemap_delete,
            "status": cmd_sitemap_status,
        }
        dispatch.get(args.subcommand, lambda a: parser.print_help())(args)
    elif args.command == "index":
        dispatch = {"check": cmd_index_check, "bulk": cmd_index_bulk}
        dispatch.get(args.subcommand, lambda a: parser.print_help())(args)
    elif args.command == "analytics":
        cmd_analytics(args)
    elif args.command == "queries":
        cmd_shortcut(args, "query")
    elif args.command == "pages":
        cmd_shortcut(args, "page")
    elif args.command == "countries":
        cmd_shortcut(args, "country")
    elif args.command == "devices":
        cmd_shortcut(args, "device")
    else:
        parser.print_help()
        sys.exit(1)


def _add_site_flag(parser):
    parser.add_argument("--site", help="Site URL (overrides default)")


if __name__ == "__main__":
    main()
