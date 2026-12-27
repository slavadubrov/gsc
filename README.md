# gsc — Google Search Console CLI

![Inspect a site in Google Search Console. Authorized site, cli command, results.](docs/workflow.svg)

With [uv](https://docs.astral.sh/uv/) and Make, run these commands from the repository root. Python 3.14 is the default.

```sh
make setup
uv run --locked gsc --help
```

`gsc` manages Search Console sitemaps, URL inspection, and search analytics from a terminal. It is a local, single-user tool: its OAuth token grants access to the Search Console properties that you authorize.

## Install

Python 3.10+ is required. The recommended workflow uses [uv](https://docs.astral.sh/uv/):

```bash
git clone https://github.com/slavadubrov/gsc.git
cd gsc
uv sync --group dev
```

Run commands through the managed environment:

```bash
uv run gsc --help
uv run gsc-auth --help
```

For a conventional `pip` installation that creates the same `gsc` and `gsc-auth` commands, run `python -m pip install -e .`.

## Authenticate

1. In Google Cloud, enable the Search Console API and create a **Desktop app** OAuth client. Download its JSON file.
2. Generate an authorization URL. Keep the terminal open and do not commit the downloaded JSON or generated token.

   ```bash
   uv run gsc-auth --client-secret ~/Downloads/client_secret.json --auth-url
   ```

3. Open the printed URL, approve the consent screen, and paste the complete `http://localhost:1/?code=...&state=...` URL back to the helper:

   ```bash
   uv run gsc-auth --client-secret ~/Downloads/client_secret.json \
     --auth-response 'http://localhost:1/?code=...&state=...'
   ```

The token is saved to `./google_token.json` with owner-only permissions on POSIX systems. To store it elsewhere, set `GSC_TOKEN_PATH` before either command.

The helper requests the read/write `webmasters` scope because sitemap submission and deletion require it. Google documents the Search Console scopes and the OAuth flow in its [authorization guide](https://developers.google.com/webmaster-tools/v1/how-tos/authorizing) and [desktop-app OAuth guide](https://developers.google.com/identity/protocols/oauth2/native-app).

## Select a property

The CLI never guesses which Search Console property to use. Save a project-local default:

```bash
uv run gsc set-site https://your-site.com/
```

Or pass `--site` for an individual command. URL-prefix properties must be absolute HTTP(S) URLs; domain properties use `sc-domain:example.com`.

```bash
uv run gsc sitemap list --site https://your-site.com/
```

## Commands

```bash
# Properties
uv run gsc sites
uv run gsc set-site https://your-site.com/

# Sitemaps
uv run gsc sitemap list
uv run gsc sitemap submit https://your-site.com/sitemap.xml
uv run gsc sitemap delete https://your-site.com/sitemap.xml
uv run gsc sitemap status https://your-site.com/sitemap.xml

# URL inspection
uv run gsc index check https://your-site.com/some-page/
uv run gsc index bulk --sitemap https://your-site.com/sitemap.xml
uv run gsc index bulk --max-urls 500

# Search analytics
uv run gsc queries --limit 20
uv run gsc pages --limit 20
uv run gsc countries --limit 20
uv run gsc devices --limit 20
uv run gsc analytics --dimensions query --start 2026-01-01 --end 2026-06-30 --limit 50
uv run gsc analytics --dimensions page --json
```

Analytics defaults to the most recent available 28-day window.

## Configuration

Settings resolve in this order (first configured value wins):

| Setting | CLI flag | Environment variable | Local file | User config file |
| --- | --- | --- | --- | --- |
| Token path | `--token` | `GSC_TOKEN_PATH` | `./google_token.json` | `~/.config/gsc/google_token.json` |
| Site URL | `--site` | `GSC_SITE` | `./gsc-site` | — |

`google_token.json`, temporary OAuth state, and `gsc-site` are ignored by Git. Treat the token as a password: do not send it in chat, include it in backups without encryption, or run the CLI from an untrusted project directory.

## Bulk sitemap safety

`gsc index bulk` only fetches public HTTP(S) sitemap documents. It rejects private or loopback destinations and unsafe redirects, uses a defensive XML parser, and limits each run to a maximum sitemap nesting depth, document count, response size, and URL count. The default inspection limit is 1,000 URLs; `--max-urls` can raise it up to 10,000.

## Development

```bash
uv run ruff check .
uv run python -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
