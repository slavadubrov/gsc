#!/usr/bin/env python3
"""
Google OAuth2 helper — obtain a token for the Google Search Console CLI.

This script walks you through the OAuth2 flow to get a token file that
the gsc CLI can use. It does NOT require a Google Cloud project to be set
up ahead of time — you can pass --client-id and --client-secret directly.

Usage:
  # Interactive: provide client ID and secret, get a token
  python scripts/auth.py --client-id XXXX.apps.googleusercontent.com --client-secret GOCSPX-XXXX

  # Or use a downloaded client_secret.json from Google Cloud Console
  python scripts/auth.py --client-secret /path/to/client_secret.json

  # Check if an existing token is still valid
  python scripts/auth.py --check

Scopes requested:
  https://www.googleapis.com/auth/webmasters           (manage sitemaps)
  https://www.googleapis.com/auth/webmasters.readonly   (analytics + indexing)
"""

import argparse
import json
import os
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

SCOPES = [
    "https://www.googleapis.com/auth/webmasters",
    "https://www.googleapis.com/auth/webmasters.readonly",
]
REDIRECT_URI = "http://localhost:1"


def _token_path():
    return Path(os.environ.get("GSC_TOKEN_PATH", Path.cwd() / "google_token.json"))


def _store_client_secret(client_id, client_secret):
    """Write a minimal OAuth client config from raw values."""
    data = {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [REDIRECT_URI],
        }
    }
    path = _client_secret_path()
    path.write_text(json.dumps(data, indent=2))
    return path


def _client_secret_path():
    return Path(__file__).resolve().parent.parent / ".gsc_client_secret.json"


def cmd_check():
    path = _token_path()
    if not path.exists():
        print(f"NO_TOKEN: {path} does not exist.")
        sys.exit(1)

    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request

    try:
        creds = Credentials.from_authorized_user_file(str(path))
        if creds.valid:
            print(f"VALID: {path}")
            sys.exit(0)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            path.write_text(json.dumps(json.loads(creds.to_json()), indent=2))
            print(f"REFRESHED: {path}")
            sys.exit(0)
        print(f"INVALID: {path} — re-authentication needed.")
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}")
        sys.exit(1)


def cmd_auth_url(client_secret_path):
    from google_auth_oauthlib.flow import Flow

    flow = Flow.from_client_secrets_file(
        str(client_secret_path),
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
        autogenerate_code_verifier=True,
    )
    auth_url, state = flow.authorization_url(
        access_type="offline",
        prompt="consent",
    )
    # Persist PKCE state for the exchange step
    pending = {
        "state": state,
        "code_verifier": flow.code_verifier,
        "redirect_uri": REDIRECT_URI,
    }
    _pending_path().write_text(json.dumps(pending, indent=2))
    print(auth_url)


def _pending_path():
    return Path(__file__).resolve().parent.parent / ".gsc_oauth_pending.json"


def cmd_exchange(code_or_url):
    from google_auth_oauthlib.flow import Flow

    pending = json.loads(_pending_path().read_text())

    # Handle full redirect URL pasted by the user
    code = code_or_url
    if code_or_url.startswith("http"):
        from urllib.parse import parse_qs, urlparse
        params = parse_qs(urlparse(code_or_url).query)
        code = params["code"][0]

    client_secret = _client_secret_path()
    flow = Flow.from_client_secrets_file(
        str(client_secret),
        scopes=SCOPES,
        redirect_uri=pending["redirect_uri"],
        state=pending["state"],
        code_verifier=pending["code_verifier"],
    )

    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"
    flow.fetch_token(code=code)

    creds = flow.credentials
    token_payload = json.loads(creds.to_json())
    token_payload["scopes"] = SCOPES
    token_payload.setdefault("type", "authorized_user")

    token_path = _token_path()
    token_path.write_text(json.dumps(token_payload, indent=2))
    _pending_path().unlink(missing_ok=True)
    _client_secret_path().unlink(missing_ok=True)  # clean up — no longer needed

    print(f"OK: Token saved to {token_path}")
    print(f"Set GSC_TOKEN_PATH={token_path} or move it to your project root.")


def main():
    parser = argparse.ArgumentParser(description="OAuth2 helper for gsc CLI")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check if token is valid")
    group.add_argument("--auth-url", action="store_true", help="Generate auth URL")
    group.add_argument("--auth-code", metavar="CODE", help="Exchange auth code for token")

    parser.add_argument("--client-id", help="Google OAuth2 client ID")
    parser.add_argument("--client-secret", help="Google OAuth2 client secret or path to client_secret.json")

    args = parser.parse_args()

    # The --client-secret flag can be either a raw secret string or a file path.
    # If it's a path to an existing file, use it directly.
    client_secret_path = None
    if args.client_secret:
        p = Path(args.client_secret)
        if p.exists():
            client_secret_path = p
        elif args.client_id:
            client_secret_path = _store_client_secret(args.client_id, args.client_secret)
        else:
            print("ERROR: --client-secret given as raw value; --client-id is also required.")
            sys.exit(1)
    elif args.client_id:
        print("ERROR: --client-id requires --client-secret.")
        sys.exit(1)

    if args.check:
        cmd_check()
    elif args.auth_url:
        if not client_secret_path:
            # Try to find an existing client secret
            existing = _client_secret_path()
            if existing.exists():
                client_secret_path = existing
            else:
                print("ERROR: Provide --client-secret with a path to client_secret.json")
                print("  Or pass --client-id and --client-secret directly.")
                sys.exit(1)
        cmd_auth_url(client_secret_path)
    elif args.auth_code:
        if not _client_secret_path().exists():
            print("ERROR: Run --auth-url first to set up the OAuth session.")
            sys.exit(1)
        cmd_exchange(args.auth_code)


if __name__ == "__main__":
    main()
