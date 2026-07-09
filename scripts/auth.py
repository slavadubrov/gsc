#!/usr/bin/env python3
"""
Google OAuth2 helper — obtain a token for the Google Search Console CLI.

This script walks you through the OAuth2 flow to get a token file that
the gsc CLI can use. Create a Desktop OAuth client in Google Cloud first,
then pass the downloaded client JSON file to both authorization steps.

Usage:
  # Generate an authorization URL from a downloaded client JSON file
  python scripts/auth.py --client-secret /path/to/client_secret.json --auth-url

  # Paste the entire localhost redirect URL after approving consent
  python scripts/auth.py --client-secret /path/to/client_secret.json \
      --auth-response 'http://localhost:1/?code=...&state=...'

  # Check if an existing token is still valid
  python scripts/auth.py --check

Scopes requested:
  https://www.googleapis.com/auth/webmasters  (read/write Search Console access)
"""

import argparse
import json
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from gsc_storage import write_private_json

SCOPES = [
    "https://www.googleapis.com/auth/webmasters",
]
REDIRECT_URI = "http://localhost:1"


def _token_path():
    default = Path.cwd() / "google_token.json"
    return Path(os.environ.get("GSC_TOKEN_PATH", default)).expanduser()


def cmd_check():
    path = _token_path()
    if not path.exists():
        print(f"NO_TOKEN: {path} does not exist.")
        sys.exit(1)

    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    try:
        creds = Credentials.from_authorized_user_file(str(path))
        if creds.valid:
            print(f"VALID: {path}")
            sys.exit(0)
        if creds.expired and creds.refresh_token:
            creds.refresh(Request())
            write_private_json(path, json.loads(creds.to_json()))
            print(f"REFRESHED: {path}")
            sys.exit(0)
        print(f"INVALID: {path} — re-authentication needed.")
        sys.exit(1)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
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
    write_private_json(_pending_path(), pending)
    print(auth_url)


def _pending_path():
    return Path(__file__).resolve().parent.parent / ".gsc_oauth_pending.json"


def _client_secret_path(value):
    path = Path(value).expanduser()
    if not path.is_file():
        raise ValueError(f"OAuth client file does not exist: {path}")
    return path


def _parse_authorization_response(response_url, expected_state):
    """Validate the pasted loopback redirect and return its authorization code."""
    parsed = urlparse(response_url)
    expected = urlparse(REDIRECT_URI)
    if (
        parsed.scheme != expected.scheme
        or parsed.hostname != expected.hostname
        or parsed.port != expected.port
        or parsed.path not in {"", "/"}
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError(f"authorization response must redirect to {REDIRECT_URI}")

    parameters = parse_qs(parsed.query, keep_blank_values=True)
    if parameters.get("error"):
        description = parameters.get("error_description", [parameters["error"][0]])[0]
        raise ValueError(f"Google authorization failed: {description}")
    codes = parameters.get("code", [])
    states = parameters.get("state", [])
    if len(codes) != 1 or not codes[0]:
        raise ValueError("authorization response does not contain exactly one code")
    if len(states) != 1 or not secrets.compare_digest(states[0], expected_state):
        raise ValueError(
            "authorization response state does not match this OAuth session"
        )
    return codes[0]


def cmd_exchange(response_url, client_secret_path):
    from google_auth_oauthlib.flow import Flow

    pending_path = _pending_path()
    try:
        pending = json.loads(pending_path.read_text(encoding="utf-8"))
        code = _parse_authorization_response(response_url, pending["state"])
        flow = Flow.from_client_secrets_file(
            str(client_secret_path),
            scopes=SCOPES,
            redirect_uri=pending["redirect_uri"],
            state=pending["state"],
            code_verifier=pending["code_verifier"],
        )
        flow.fetch_token(code=code)

        creds = flow.credentials
        token_payload = json.loads(creds.to_json())
        token_payload["scopes"] = SCOPES
        token_payload.setdefault("type", "authorized_user")

        token_path = _token_path()
        write_private_json(token_path, token_payload)
    finally:
        pending_path.unlink(missing_ok=True)

    print(f"OK: Token saved to {token_path}")
    print(f"Set GSC_TOKEN_PATH={token_path} or move it to your project root.")


def main():
    parser = argparse.ArgumentParser(description="OAuth2 helper for gsc CLI")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Check if token is valid")
    group.add_argument("--auth-url", action="store_true", help="Generate auth URL")
    group.add_argument(
        "--auth-response",
        "--auth-code",
        dest="auth_response",
        metavar="URL",
        help="Exchange a full localhost redirect URL for a token",
    )

    parser.add_argument(
        "--client-secret",
        metavar="PATH",
        help="Path to a downloaded Google OAuth client JSON file",
    )

    args = parser.parse_args()

    if args.check:
        cmd_check()
    elif args.auth_url:
        if not args.client_secret:
            parser.error("--auth-url requires --client-secret PATH")
        try:
            cmd_auth_url(_client_secret_path(args.client_secret))
        except ValueError as error:
            parser.error(str(error))
    elif args.auth_response:
        if not args.client_secret:
            parser.error("--auth-response requires --client-secret PATH")
        try:
            cmd_exchange(args.auth_response, _client_secret_path(args.client_secret))
        except (OSError, ValueError) as error:
            print(f"ERROR: {error}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
