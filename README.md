# gsc — Google Search Console CLI

A command-line tool for managing Google Search Console: sitemaps, URL inspection, and search analytics — all from the terminal.

## Quick Start

### 1. Install

```bash
git clone https://github.com/slavadubrov/gsc.git
cd gsc
pip install -r requirements.txt
```

### 2. Authenticate

You need a Google Cloud OAuth2 client. The simplest approach:

```bash
python scripts/auth.py --client-id YOUR_CLIENT_ID.apps.googleusercontent.com --client-secret GOCSPX-YOUR_SECRET --auth-url
```

This prints a URL. Open it in your browser, approve the consent screen, then paste the `localhost:1/?code=...` redirect URL back:

```bash
python scripts/auth.py --auth-code "http://localhost:1/?code=..."
```

The token is saved to `./google_token.json`. Set `GSC_TOKEN_PATH` if you prefer a different location.

**Alternative:** Download `client_secret.json` from [Google Cloud Console](https://console.cloud.google.com/apis/credentials) and run:

```bash
python scripts/auth.py --client-secret ~/Downloads/client_secret.json --auth-url
# ... approve in browser, then:
python scripts/auth.py --auth-code "http://localhost:1/?code=..."
```

### 3. Set your site

```bash
python gsc.py set-site https://your-site.com/
```

### 4. Use it

```bash
python gsc.py sitemap list
python gsc.py queries
python gsc.py index check https://your-site.com/some-page/
```

## Commands

### Sites

```bash
gsc sites              # List all sites in your Search Console
gsc set-site <url>     # Set default site for this project directory
```

### Sitemaps

```bash
gsc sitemap list                     # List submitted sitemaps
gsc sitemap submit <sitemap-url>     # Submit a new sitemap
gsc sitemap delete <sitemap-url>     # Remove a sitemap
gsc sitemap status <sitemap-url>     # Get detailed status (warnings, errors, indexed count)
```

### Index Inspection

```bash
gsc index check <url>                # Full inspection: indexing status, canonical, mobile, rich results
gsc index bulk                       # Check all URLs from all registered sitemaps
gsc index bulk --sitemap <url>       # Check all URLs from a specific sitemap
```

### Search Analytics

```bash
gsc queries [--limit 20]             # Top search queries
gsc pages [--limit 20]               # Top pages
gsc countries                        # Traffic by country
gsc devices                          # Desktop vs mobile
gsc analytics --dimensions query --start 2026-01-01 --end 2026-06-30 --limit 50
gsc analytics --dimensions page --json  # JSON output for scripting
```

All analytics commands default to the last 28 days.

## Configuration

The CLI resolves settings in this order (first match wins):

| Setting | 1. CLI flag | 2. Env var | 3. Local file | 4. API |
|---------|------------|------------|---------------|--------|
| Token path | `--token` | `GSC_TOKEN_PATH` | `./google_token.json` | `~/.config/gsc/google_token.json` |
| Site URL | `--site` | `GSC_SITE` | `./gsc-site` | First site from API |

## Scopes Required

The tool needs these OAuth scopes:

| Scope | Purpose |
|-------|---------|
| `https://www.googleapis.com/auth/webmasters` | Sitemap submit/delete |
| `https://www.googleapis.com/auth/webmasters.readonly` | Analytics, index inspection |

## License

MIT — see [LICENSE](LICENSE).
