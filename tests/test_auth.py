import os
import stat
import tempfile
import unittest
from pathlib import Path

from gsc_storage import write_private_json
from scripts.auth import _parse_authorization_response


class OAuthResponseTests(unittest.TestCase):
    def test_accepts_matching_loopback_response(self):
        self.assertEqual(
            _parse_authorization_response(
                "http://localhost:1/?code=authorization-code&state=expected-state",
                "expected-state",
            ),
            "authorization-code",
        )

    def test_rejects_mismatched_state(self):
        with self.assertRaisesRegex(ValueError, "state does not match"):
            _parse_authorization_response(
                "http://localhost:1/?code=authorization-code&state=other-state",
                "expected-state",
            )

    def test_rejects_unexpected_redirect_target(self):
        with self.assertRaisesRegex(ValueError, "must redirect"):
            _parse_authorization_response(
                "https://attacker.example/?code=authorization-code&state=expected-state",
                "expected-state",
            )


class PrivateStorageTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX file modes are not available on Windows")
    def test_private_json_is_owner_read_write_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "token.json"
            write_private_json(path, {"refresh_token": "secret"})
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
