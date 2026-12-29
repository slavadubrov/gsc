"""Helpers for text that goes to the terminal."""

import sys
from typing import NoReturn


def printable(value: object) -> str:
    """Escape control characters, so that remote text cannot control the terminal."""
    return "".join(
        character if character.isprintable() else f"\\x{ord(character):02x}"
        for character in str(value)
    )


def fail(message: object, *, exit_code: int = 1) -> NoReturn:
    print(f"ERROR: {printable(message)}", file=sys.stderr)
    sys.exit(exit_code)
