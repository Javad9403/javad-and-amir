"""Tests for Antigravity Workspace backend & security guarantees."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.antigravity import (
    AntigravityManager,
    is_safe_local_url,
    probe_agy,
    redact_sensitive,
)
from jcc.dev_workspace import list_changed_files
from jcc.storage import Store


class TestAntigravitySecurity(unittest.TestCase):
    def test_redacts_tokens_keys_and_query_params(self) -> None:
        samples = [
            "Authorization: Bearer abcdef1234567890xyz",
            "https://localhost:4400/?token=supersecret999&mode=hub",
            "api_key=AIzaSyDummyKeyValue123456789012345",
            "cookie=session_id=abcdef",
            "ya29.a0AfH6SMFakeOAuthTokenString12345",
        ]
        for s in samples:
            cleaned = redact_sensitive(s)
            self.assertIn("[REDACTED]", cleaned)
            self.assertNotIn("supersecret999", cleaned)
            self.assertNotIn("abcdef1234567890xyz", cleaned)
            self.assertNotIn("FakeOAuthTokenString", cleaned)

    def test_loopback_only_url_check(self) -> None:
        self.assertTrue(is_safe_local_url("http://127.0.0.1:4400"))
        self.assertTrue(is_safe_local_url("http://localhost:4400/chat"))
        self.assertTrue(is_safe_local_url("http://[::1]:4400"))
        self.assertFalse(is_safe_local_url("https://evil.example.com"))
        self.assertFalse(is_safe_local_url("file:///etc/passwd"))
        self.assertFalse(is_safe_local_url("javascript:alert(1)"))

    def test_stop_hub_does_not_affect_external(self) -> None:
        mgr = AntigravityManager(default_port=49991)
        ok, msg = mgr.stop_hub()
        self.assertFalse(ok)
        self.assertIn("external", msg.lower())


class TestAntigravityProbeAndGit(unittest.TestCase):
    def test_probe_detects_installed_agy(self) -> None:
        p = probe_agy(check_server=False)
        if p.binary:
            self.assertTrue(p.supports_hub)
            self.assertTrue(p.supports_hub_port)
            self.assertNotEqual(p.version, "Not installed")

    def test_cli_argv_preserves_permissions(self) -> None:
        mgr = AntigravityManager()
        argv = mgr.build_cli_argv(ROOT)
        if argv is not None:
            self.assertIn("--add-dir", argv)
            self.assertNotIn("--dangerously-skip-permissions", argv)

    def test_list_changed_files_handles_non_git(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(list_changed_files(tmp), [])

    def test_recent_projects_persist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "jcc.db")
            try:
                store.set_setting("agy_recent_projects", ["/home/mohammadjavad/dev"])
                store.set_setting("agy_last_project", "/home/mohammadjavad/dev")
                self.assertEqual(store.get_setting("agy_last_project"), "/home/mohammadjavad/dev")
                self.assertEqual(store.get_setting("agy_recent_projects"), ["/home/mohammadjavad/dev"])
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
