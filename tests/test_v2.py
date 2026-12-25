"""V2 Ecosystem unit tests: branding, Supabase client, J&A 5-stage workflow, KB scope/versions, 10-section nav."""

from __future__ import annotations

import ast
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import jcc
from jcc.collab import TASK_WORKFLOW, CollabStore
from jcc.knowledge import KnowledgeBase
from jcc.storage import DEFAULT_SETTINGS, Store
from jcc.supabase_client import SupabaseClient, validate_supabase_url

ROOT = Path(__file__).resolve().parent.parent


class TestV2BrandingAndLayout(unittest.TestCase):
    def test_official_branding_constants(self) -> None:
        self.assertEqual(jcc.APP_NAME, "Javad & Amir")
        self.assertEqual(jcc.WORKSPACE_NAME, "J&A Workspace")
        self.assertEqual(jcc.APP_LINUX_NAME, "Javad & Amir for Linux")
        self.assertEqual(jcc.APP_WINDOWS_NAME, "Javad & Amir for Windows")
        self.assertEqual(jcc.VERSION, "2.0.0")

    def test_window_has_exact_ten_nav_sections(self) -> None:
        tree = ast.parse((ROOT / "jcc" / "window.py").read_text(encoding="utf-8"))
        nav_count = None
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "NAV_ITEMS" and isinstance(node.value, ast.List):
                        nav_count = len(node.value.elts)
        self.assertEqual(nav_count, 10)

    def test_storage_v2_defaults_keep_projects_private(self) -> None:
        self.assertEqual(DEFAULT_SETTINGS["supabase_url"], "")
        self.assertEqual(DEFAULT_SETTINGS["supabase_anon_key"], "")
        self.assertEqual(DEFAULT_SETTINGS["shared_project_flags"], {})
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "jcc.db")
            try:
                self.assertEqual(store.get_setting("shared_project_flags"), {})
                self.assertIn("collab", store.get_setting("pinned_nav"))
            finally:
                store.close()


class TestSupabaseClient(unittest.TestCase):
    def test_url_validation(self) -> None:
        self.assertTrue(validate_supabase_url("https://abc123.supabase.co")[0])
        self.assertTrue(validate_supabase_url("http://127.0.0.1:54321")[0])
        self.assertTrue(validate_supabase_url("http://localhost:54321")[0])
        self.assertFalse(validate_supabase_url("http://abc123.supabase.co")[0])
        self.assertFalse(validate_supabase_url("ftp://example.com")[0])
        self.assertFalse(validate_supabase_url("")[0])

    def test_unconfigured_client_fails_safely(self) -> None:
        cli = SupabaseClient("", "")
        self.assertFalse(cli.is_configured())
        ok, _data, msg = cli.list_workspaces()
        self.assertFalse(ok)
        self.assertIn("not configured", msg.lower())

    def test_optimistic_concurrency_conflict_detection(self) -> None:
        cli = SupabaseClient("https://demo.supabase.co", "anon-key-test")
        # Empty response simulates version mismatch (0 rows updated by PostgREST)
        with mock.patch.object(cli, "_request", return_value=(True, [], "")):
            ok, conflict, msg = cli.update_shared_note_safe("note-1", 2, "new body", "javad")
        self.assertFalse(ok)
        self.assertTrue(conflict)
        self.assertIn("conflict", msg.lower())

        with mock.patch.object(cli, "_request", return_value=(True, [{"id": "note-1", "version": 3}], "")):
            ok2, conflict2, msg2 = cli.update_shared_note_safe("note-1", 2, "new body", "javad")
        self.assertTrue(ok2)
        self.assertFalse(conflict2)
        self.assertIn("synced", msg2.lower())


class TestCollabV2Workflow(unittest.TestCase):
    def test_five_stage_workflow_versions_discussions_invites(self) -> None:
        self.assertEqual(TASK_WORKFLOW, ("backlog", "todo", "in_progress", "review", "done"))
        with tempfile.TemporaryDirectory() as tmp:
            cs = CollabStore(Path(tmp) / "collab.db")
            try:
                pid = cs.list_projects()[0]["id"]
                tid = cs.add_task(pid, "Wire Supabase RLS", assignee="amir", status="open", priority="high")
                tasks = cs.list_tasks(pid)
                created = next(t for t in tasks if t["id"] == tid)
                # Legacy 'open' normalizes to 'todo'
                self.assertEqual(created["status"], "todo")

                cs.set_task_status(tid, "review", actor="amir")
                updated = next(t for t in cs.list_tasks(pid) if t["id"] == tid)
                self.assertEqual(updated["status"], "review")

                nid = cs.add_note(pid, "javad", "Version 1 spec")
                cs.update_note(nid, "amir", "Version 2 spec")
                versions = cs.list_note_versions(nid)
                self.assertEqual(len(versions), 1)
                self.assertEqual(versions[0]["version"], 1)
                self.assertEqual(versions[0]["content"], "Version 1 spec")

                did = cs.add_discussion(pid, "javad", "Ready for PR review", "https://github.com/example/repo")
                self.assertGreater(did, 0)
                self.assertEqual(len(cs.list_discussions(pid)), 1)

                iid = cs.create_invitation("amir@example.com", role="member", invited_by="javad")
                self.assertGreater(iid, 0)
                self.assertEqual(cs.list_invitations()[0]["invited_email"], "amir@example.com")
            finally:
                cs.close()


class TestKnowledgeBaseV2ScopeAndVersions(unittest.TestCase):
    def test_scope_defaults_personal_and_archives_versions(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        try:
            kb = KnowledgeBase(conn)
            nid = kb.create_note("Local Secret Spec", content="v1 content")
            note = kb.get_note(nid)
            self.assertEqual(note["scope"], "personal")
            self.assertEqual(note["version"], 1)

            kb.update_note(nid, content="v2 content", scope="shared")
            note2 = kb.get_note(nid)
            self.assertEqual(note2["scope"], "shared")
            self.assertEqual(note2["version"], 2)

            vers = kb.list_note_versions(nid)
            self.assertEqual(len(vers), 1)
            self.assertEqual(vers[0]["content"], "v1 content")
        finally:
            conn.close()


class TestV2ArtifactsExist(unittest.TestCase):
    def test_packaging_docs_and_schema_present(self) -> None:
        expected = [
            "supabase/migrations/001_ja_workspace.sql",
            "assets/javad-and-amir.svg",
            "assets/javad-and-amir.ico",
            "windows/app.py",
            "requirements-windows.txt",
            "packaging/javad-and-amir-windows.spec",
            "packaging/javad-and-amir.iss",
            ".github/workflows/build-windows.yml",
            "docs/BACKEND_SUPABASE.md",
            "docs/MIGRATION_REPORT_V2.md",
        ]
        for rel in expected:
            self.assertTrue((ROOT / rel).is_file(), f"Missing deliverable: {rel}")


if __name__ == "__main__":
    unittest.main()
