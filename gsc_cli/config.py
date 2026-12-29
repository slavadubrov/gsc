"""Where the token and the default property are stored."""

import json
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

TOKEN_FILE = "google_token.json"
SITE_FILE = "gsc-site"


def find_token() -> Path | None:
    """Look in GSC_TOKEN_PATH, then the current folder, then ~/.config/gsc."""
    if env_path := os.environ.get("GSC_TOKEN_PATH"):
        return Path(env_path).expanduser()
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    for path in (Path.cwd() / TOKEN_FILE, config_home / "gsc" / TOKEN_FILE):
        if path.exists():
            return path
    return None


def find_site() -> str | None:
    """Look in GSC_SITE, then in the file gsc-site of the current folder."""
    if env_site := os.environ.get("GSC_SITE"):
        return env_site.strip()
    path = Path.cwd() / SITE_FILE
    return path.read_text(encoding="utf-8").strip() if path.exists() else None


def save_site(site: str) -> Path:
    path = Path.cwd() / SITE_FILE
    path.write_text(site, encoding="utf-8")
    return path


def validate_site(value: str) -> str:
    """Return a property name as Search Console spells it, or raise ValueError."""
    site = value.strip()
    if site.startswith("sc-domain:"):
        domain = site.removeprefix("sc-domain:")
        if domain and "/" not in domain and "@" not in domain:
            return site
        raise ValueError("domain properties must use sc-domain:example.com")

    validate_http_url(site)
    parsed = urlparse(site)
    if parsed.query:
        raise ValueError("a property has no query string")
    return site if parsed.path else f"{site}/"


def validate_http_url(value: str) -> str:
    """Return the URL without spaces around it, or raise ValueError."""
    url = value.strip()
    parsed = urlparse(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise ValueError(
            "URL must be an absolute http(s) URL without credentials or a fragment"
        )
    return url


def write_private_json(path: Path, payload: Mapping[str, Any]) -> None:
    """Replace the file in one step; on POSIX only its owner can read it."""
    path = path.expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp creates the file with mode 0600.
    descriptor, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
