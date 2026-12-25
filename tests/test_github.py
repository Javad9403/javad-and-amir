"""Tests for GitHub client, Git operations, safety guards, and Antigravity handoff."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.git_ops import (
    clone_repo,
    commit_selected,
    create_branch,
    delete_branch,
    get_commit_log,
    get_diff,
    get_full_status,
    parse_github_remote,
    switch_branch,
)
from jcc.github_client import GitHubClient, has_keyring_support
from jcc.storage import Store


class TestGitOpsLifecycle(unittest.TestCase):
    def test_remote_url_parser(self) -> None:
        self.assertEqual(parse_github_remote("https://github.com/Javad9403/demo.git"), ("Javad9403", "demo"))
        self.assertEqual(parse_github_remote("git@github.com:Javad9403/demo.git"), ("Javad9403", "demo"))
        self.assertIsNone(parse_github_remote("https://evil.example.com/a/b"))
        self.assertIsNone(parse_github_remote("file:///tmp/repo"))

    def test_clone_rejects_non_github_url(self) -> None:
        ok, msg, dest = clone_repo("https://evil.example.com/x/y", "/tmp")
        self.assertFalse(ok)
        self.assertIsNone(dest)
        self.assertIn("github", msg.lower())

    def test_full_local_git_workflow_and_safety(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "sample"
            repo.mkdir()
            subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=repo, check=True)
            subprocess.run(["git", "config", "user.name", "Test User"], cwd=repo, check=True)

            f1 = repo / "app.py"
            f1.write_text("print('v1')\n", encoding="utf-8")
            ok, msg = commit_selected(repo, "initial commit", ["app.py"])
            self.assertTrue(ok, msg)

            st = get_full_status(repo)
            self.assertTrue(st.is_git)
            self.assertEqual(st.branch, "main")
            self.assertEqual(len(st.files), 0)

            log = get_commit_log(repo)
            self.assertEqual(log[0]["subject"], "initial commit")

            # Dirty working tree must refuse silent branch switch
            f1.write_text("print('v2')\n", encoding="utf-8")
            self.assertIn("v2", get_diff(repo, file_path="app.py"))
            ok_br, _ = create_branch(repo, "feature/test", checkout=False)
            self.assertTrue(ok_br)
            ok_sw, sw_msg = switch_branch(repo, "feature/test")
            self.assertFalse(ok_sw)
            self.assertIn("uncommitted", sw_msg.lower())

            # Commit selected file, then switch & delete cleanly
            ok_c2, _ = commit_selected(repo, "update app", ["app.py"])
            self.assertTrue(ok_c2)
            ok_sw2, _ = switch_branch(repo, "feature/test")
            self.assertTrue(ok_sw2)
            ok_sw3, _ = switch_branch(repo, "main")
            self.assertTrue(ok_sw3)
            ok_del, _ = delete_branch(repo, "feature/test")
            self.assertTrue(ok_del)


class TestGitHubClient(unittest.TestCase):
    def test_keyring_and_client_init(self) -> None:
        self.assertIsInstance(has_keyring_support(), bool)
        c = GitHubClient()
        st = c.auth_status()
        self.assertIsInstance(st.connected, bool)
        # Never expose raw token strings in auth message
        self.assertNotIn("gho_", st.message)
        self.assertNotIn("ghp_", st.message)

    def test_github_links_setting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "jcc.db")
            try:
                store.set_setting("github_links", {"/tmp/demo": "Javad9403/demo"})
                self.assertEqual(store.get_setting("github_links")["/tmp/demo"], "Javad9403/demo")
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
