# gsc

Google Search Console from the terminal: check which of your pages Google has indexed, manage sitemaps, print search
statistics.

The web page of Search Console inspects one address at a time. `gsc index bulk` inspects all pages of your sitemaps and
prints Google's reason for every page that is not indexed.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/index-bulk.dark.svg">
  <img alt="Two sitemaps with five pages go to Google's URL Inspection; three pages are indexed, two are not, each with a reason" src="docs/diagrams/index-bulk.svg" width="840">
</picture>

## Install

You need [uv](https://docs.astral.sh/uv/).

```bash
uv tool install git+https://github.com/slavadubrov/gsc
```

This installs two commands, `gsc` and `gsc-auth`, on Python 3.12 or newer.

## Sign in

`gsc` talks to Google directly, so you use your own OAuth client.

1. In [Google Cloud](https://console.cloud.google.com/), enable the *Google Search Console API* and create an OAuth client of
   the type *Desktop app*. Save its JSON file as `client_secret.json` in the current folder.
2. Print the address of the consent page and open it in a browser:

   ```bash
   gsc-auth --auth-url
   ```

3. Approve. The browser then shows an error, because nothing answers at `localhost:1`. Copy the complete address of that page:

   ```bash
   gsc-auth --auth-response 'http://localhost:1/?code=...&state=...'
   ```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/diagrams/sign-in.dark.svg">
  <img alt="The browser ends on a page that does not load; its address goes into the second command, which writes google_token.json" src="docs/diagrams/sign-in.svg" width="840">
</picture>

`gsc-auth --check` tells you whether the token works. While the consent screen of your Google Cloud project has the status
"Testing", Google [ends the access after 7 days](https://developers.google.com/identity/protocols/oauth2#expiration) and you
sign in again. The token can read and write, because `sitemap submit` and `sitemap delete` need that. Treat it like a
password.

## Use it

Save your site once, then leave out `--site`:

```bash
gsc set-site https://example.com/      # or sc-domain:example.com
gsc index bulk
```

```text
Checking 5 URLs...

✓ Indexed (3):
  https://example.com/
  https://example.com/about/
  https://example.com/blog/

⚠ Not indexed (2):
  Crawled - currently not indexed: https://example.com/blog/old-post/
  Not found (404): https://example.com/blog/draft/
```

| Command | Result |
| --- | --- |
| `gsc index bulk` | all pages of all registered sitemaps; `--sitemap URL` reads one file, `--max-urls N` stops earlier |
| `gsc index check URL` | one page: state, last crawl, robots.txt, canonical address |
| `gsc sitemap list` | submitted sitemaps with page counts, warnings and errors |
| `gsc sitemap submit URL` | submits a sitemap; `delete URL` removes it, `status URL` prints its details |
| `gsc queries` | the top 10 queries of the last 28 days; also `pages`, `countries`, `devices`; `--limit N` prints more |
| `gsc analytics` | any period, for example `--dimensions page --start 2026-01-01 --end 2026-06-30`; `--json` prints Google's answer |
| `gsc sites` | the sites of your account |

For scripts: the exit code is 0 for success, 1 if Google or a sitemap answers with an error, and 2 for a wrong option.

## Settings

The first value that exists is used. Both options work before and after the command.

| Setting | Option | Variable | File |
| --- | --- | --- | --- |
| Site | `--site` | `GSC_SITE` | `./gsc-site`, written by `gsc set-site` |
| Token | `--token` | `GSC_TOKEN_PATH` | `./google_token.json`, then `~/.config/gsc/google_token.json` |

## Limits

- Google allows [2,000 inspections](https://developers.google.com/webmaster-tools/limits) for one site and day. When they are
  used up, the command stops and says how many pages are left.
- There is half a second between two inspections. 1,000 pages take at least 8 minutes.
- `gsc` downloads the sitemaps itself. It accepts only public addresses, follows 3 redirects, and reads at most 50 files of
  5 MiB in 3 levels. It does not read compressed sitemaps (`.xml.gz`).
- Google inspects only pages of sites that you have verified in Search Console.

## Development

```bash
git clone https://github.com/slavadubrov/gsc && cd gsc
make setup
uv run gsc --help
```

`make check` runs Ruff, Pyrefly, Skylos and the tests, which need no Google account. `make help` lists every target.

License: [MIT](LICENSE).
