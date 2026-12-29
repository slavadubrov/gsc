import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from gsc_cli import auth
from gsc_cli.config import write_private_json


class AuthorizationCodeTests(unittest.TestCase):
    def test_returns_the_code_of_this_sign_in(self):
        code = auth.authorization_code(
            "http://localhost:1/?code=the-code&state=expected", "expected"
        )
        self.assertEqual(code, "the-code")

    def test_rejects_other_addresses(self):
        for address, message in {
            "http://localhost:1/?code=the-code&state=other": "state does not match",
            "https://attacker.example/?code=the-code&state=expected": "must start",
            "http://user@localhost:1/?code=the-code&state=expected": "must start",
            "http://localhost:1/?state=expected": "exactly one code",
            "http://localhost:1/?error=access_denied": "refused: access_denied",
        }.items():
            with (
                self.subTest(address),
                self.assertRaisesRegex(ValueError, message),
            ):
                auth.authorization_code(address, "expected")


class SignInTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.token = Path(directory.name) / "google_token.json"
        environment = patch.dict(os.environ, {"GSC_TOKEN_PATH": str(self.token)})
        environment.start()
        self.addCleanup(environment.stop)

    def test_the_two_steps_share_a_file_next_to_the_token(self):
        flow = Mock(code_verifier="verifier")
        flow.authorization_url.return_value = ("https://consent.example", "state-1")
        flow.credentials.to_json.return_value = '{"refresh_token": "secret"}'
        with (
            patch.object(auth.Flow, "from_client_secrets_file", return_value=flow),
            patch("builtins.print"),
        ):
            auth.print_consent_url(Path("client_secret.json"))
            pending = self.token.with_name(".gsc_oauth_pending.json")
            self.assertEqual(
                json.loads(pending.read_text()),
                {"state": "state-1", "code_verifier": "verifier"},
            )
            auth.exchange_response(
                "http://localhost:1/?code=the-code&state=state-1",
                Path("client_secret.json"),
            )
        flow.fetch_token.assert_called_once_with(code="the-code")
        self.assertEqual(json.loads(self.token.read_text())["refresh_token"], "secret")
        self.assertFalse(pending.exists())

    @unittest.skipIf(os.name == "nt", "Windows has no POSIX file modes")
    def test_only_the_owner_can_read_the_token(self):
        write_private_json(self.token, {"refresh_token": "secret"})
        self.assertEqual(stat.S_IMODE(self.token.stat().st_mode), 0o600)
