"""The command line of `gsc`."""

import argparse
from collections.abc import Callable
from datetime import date
from pathlib import Path

from gsc_cli import commands
from gsc_cli.config import validate_http_url, validate_site
from gsc_cli.output import fail
from gsc_cli.sitemaps import SitemapError


def main() -> None:
    args = build_parser().parse_args()
    try:
        args.run(args)
    except (*commands.REQUEST_ERRORS, SitemapError) as error:
        fail(commands.describe(error))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gsc", description="Google Search Console from the terminal"
    )
    _add_common_options(parser, default=None)
    # The commands accept the same two options. SUPPRESS keeps a value that was
    # given before the command.
    common = argparse.ArgumentParser(add_help=False)
    _add_common_options(common, default=argparse.SUPPRESS)

    def add(group, name: str, run: Callable, help_text: str) -> argparse.ArgumentParser:
        command = group.add_parser(name, help=help_text, parents=[common])
        command.set_defaults(run=run)
        return command

    top = parser.add_subparsers(required=True, metavar="COMMAND")
    add(top, "sites", commands.list_sites, "List your properties")
    set_site = add(top, "set-site", commands.set_site, "Save the default property")
    set_site.add_argument("url", type=_checked(validate_site))

    sitemap = top.add_parser("sitemap", help="List, submit and delete sitemaps")
    sitemaps = sitemap.add_subparsers(required=True, metavar="ACTION")
    add(sitemaps, "list", commands.list_sitemaps, "List submitted sitemaps")
    for name, run, help_text in (
        ("submit", commands.submit_sitemap, "Submit a sitemap"),
        ("delete", commands.delete_sitemap, "Delete a sitemap"),
        ("status", commands.show_sitemap, "Print what Google knows about a sitemap"),
    ):
        add(sitemaps, name, run, help_text).add_argument(
            "url", type=_checked(validate_http_url)
        )

    index = top.add_parser("index", help="Ask which pages Google has indexed")
    checks = index.add_subparsers(required=True, metavar="ACTION")
    check = add(checks, "check", commands.check_page, "Inspect one page")
    check.add_argument("url", type=_checked(validate_http_url))
    bulk = add(checks, "bulk", commands.check_pages, "Inspect all pages of sitemaps")
    bulk.add_argument(
        "--sitemap",
        type=_checked(validate_http_url),
        help="read only this sitemap (default: all that are registered)",
    )
    bulk.add_argument(
        "--max-urls",
        type=_checked(_inspection_limit),
        default=commands.DEFAULT_INSPECTIONS,
        help=f"default {commands.DEFAULT_INSPECTIONS:,}, "
        f"at most {commands.MAX_INSPECTIONS:,}, which is Google's daily limit",
    )

    analytics = add(top, "analytics", commands.show_analytics, "Search statistics")
    analytics.add_argument("--start", type=_checked(_iso_date), help="YYYY-MM-DD")
    analytics.add_argument("--end", type=_checked(_iso_date), help="YYYY-MM-DD")
    dimensions = {
        "queries": "query",
        "pages": "page",
        "countries": "country",
        "devices": "device",
    }
    analytics.add_argument("--dimensions", choices=dimensions.values())
    analytics.add_argument("--limit", type=_checked(_positive), default=10)
    analytics.add_argument("--json", action="store_true", help="print Google's answer")
    for name, dimension in dimensions.items():
        top_list = add(top, name, commands.show_analytics, f"Top {name}")
        top_list.add_argument("--limit", type=_checked(_positive), default=10)
        top_list.set_defaults(dimensions=dimension, start=None, end=None, json=False)
    return parser


def _add_common_options(
    parser: argparse.ArgumentParser, *, default: str | None
) -> None:
    parser.add_argument(
        "--site",
        type=_checked(validate_site),
        default=default,
        help="the property, for example https://example.com/ or sc-domain:example.com",
    )
    parser.add_argument(
        "--token", type=Path, default=default, metavar="FILE", help="the token file"
    )


def _checked(convert: Callable[[str], object]) -> Callable[[str], object]:
    """Let argparse print the message of a ValueError."""

    def convert_argument(value: str) -> object:
        try:
            return convert(value)
        except ValueError as error:
            raise argparse.ArgumentTypeError(str(error)) from error

    return convert_argument


def _iso_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise ValueError("date must use YYYY-MM-DD") from error


def _positive(value: str) -> int:
    if not value.isdecimal() or int(value) == 0:
        raise ValueError("limit must be a positive integer")
    return int(value)


def _inspection_limit(value: str) -> int:
    limit = _positive(value)
    if limit > commands.MAX_INSPECTIONS:
        raise ValueError(f"limit must be between 1 and {commands.MAX_INSPECTIONS:,}")
    return limit


if __name__ == "__main__":
    main()
