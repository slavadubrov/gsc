"""The command line of `gsc-auth`: get a token with Google's OAuth consent page.

The redirect goes to http://localhost:1, where nothing listens. The person copies
the address of that page, and this program takes the code out of it.
"""

import argparse
import json
import os
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import Flow
from oauthlib.oauth2 import OAuth2Error

from gsc_cli.config import TOKEN_FILE, write_private_json
from gsc_cli.output import fail

SCOPES = ["https://www.googleapis.com/auth/webmasters"]  # read and write
REDIRECT_URI = "http://localhost:1"


def main() -> None:
    args = _build_parser().parse_args()
    try:
        if args.check:
            check_token()
        elif args.auth_url:
            print_consent_url(args.client_secret)
        else:
            exchange_response(args.auth_response, args.client_secret)
    except (GoogleAuthError, OAuth2Error, OSError, ValueError) as error:
        fail(error)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gsc-auth", description="Get a Google token for gsc"
    )
    step = parser.add_mutually_exclusive_group(required=True)
    step.add_argument(
        "--auth-url", action="store_true", help="step 1: print the consent page"
    )
    step.add_argument(
        "--auth-response",
        "--auth-code",
        metavar="URL",
        help="step 2: the address of the page that does not load",
    )
    step.add_argument("--check", action="store_true", help="is the token valid?")
    parser.add_argument(
        "--client-secret",
        type=Path,
        default=Path("client_secret.json"),
        metavar="FILE",
        help="the OAuth client file from Google Cloud (default: client_secret.json)",
    )
    return parser


def token_path() -> Path:
    return Path(os.environ.get("GSC_TOKEN_PATH", TOKEN_FILE)).expanduser().absolute()


def pending_path() -> Path:
    """Between the two steps, the state waits next to the future token."""
    return token_path().with_name(".gsc_oauth_pending.json")


def check_token() -> None:
    path = token_path()
    if not path.exists():
        fail(f"NO_TOKEN: {path} does not exist.")
    credentials = Credentials.from_authorized_user_file(str(path))
    if credentials.valid:
        print(f"VALID: {path}")
    elif credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        write_private_json(path, json.loads(credentials.to_json()))
        print(f"REFRESHED: {path}")
    else:
        fail(f"INVALID: {path}. Sign in again.")


def print_consent_url(client_secret: Path) -> None:
    flow = Flow.from_client_secrets_file(
        str(client_secret.expanduser()),
        scopes=SCOPES,
        redirect_uri=REDIRECT_URI,
        autogenerate_code_verifier=True,
    )
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    write_private_json(
        pending_path(), {"state": state, "code_verifier": flow.code_verifier}
    )
    print(url)


def exchange_response(response_url: str, client_secret: Path) -> None:
    try:
        pending = json.loads(pending_path().read_text(encoding="utf-8"))
        code = authorization_code(response_url, pending["state"])
        flow = Flow.from_client_secrets_file(
            str(client_secret.expanduser()),
            scopes=SCOPES,
            redirect_uri=REDIRECT_URI,
            state=pending["state"],
            code_verifier=pending["code_verifier"],
        )
        flow.fetch_token(code=code)
    finally:
        # A state is good for one attempt.
        pending_path().unlink(missing_ok=True)

    path = token_path()
    token = {"type": "authorized_user", **json.loads(flow.credentials.to_json())}
    write_private_json(path, token)
    print(f"OK: Token saved to {path}")


def authorization_code(response_url: str, expected_state: str) -> str:
    """Check that the address belongs to this sign-in and return its code."""
    parsed = urlparse(response_url)
    if (
        f"{parsed.scheme}://{parsed.netloc}" != REDIRECT_URI
        or parsed.path not in {"", "/"}
        or parsed.fragment
    ):
        raise ValueError(f"the address must start with {REDIRECT_URI}")

    parameters = parse_qs(parsed.query, keep_blank_values=True)
    if error := parameters.get("error"):
        reason = parameters.get("error_description", error)[0]
        raise ValueError(f"Google refused: {reason}")
    codes, states = parameters.get("code", []), parameters.get("state", [])
    if len(codes) != 1 or not codes[0]:
        raise ValueError("the address does not contain exactly one code")
    if len(states) != 1 or not secrets.compare_digest(states[0], expected_state):
        raise ValueError("the state does not match, start again with --auth-url")
    return codes[0]


if __name__ == "__main__":
    main()
