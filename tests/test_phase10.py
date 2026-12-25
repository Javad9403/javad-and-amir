"""Phase 10 tests: Isolated J&A Collaboration DB, tasks, notes, and bundle export/import."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.collab import CollabStore


class TestCollab(unittest.TestCase):
    def test_isolated_profiles_tasks_notes_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db1 = Path(tmp) / "javad_collab.db"
            db2 = Path(tmp) / "amir_collab.db"
            bundle = Path(tmp) / "share.json"

            c1 = CollabStore(db1)
            c2 = CollabStore(db2)
            try:
                pid = c1.add_project("ecosystem-sync", "Javad9403/demo", "Shared spec", actor="javad")
                tid = c1.add_task(pid, "Review Windows adapter", assignee="amir", actor="javad")
                c1.set_task_status(tid, "in_progress", actor="amir")
                c1.add_note(pid, "javad", "Use pure-Python core modules.")

                c1.export_bundle(bundle)
                text = bundle.read_text(encoding="utf-8")
                self.assertIn("jcc-ja-collab-v1", text)
                self.assertNotIn("gho_", text)

                imported = c2.import_bundle(bundle, actor="amir")
                self.assertGreaterEqual(imported, 1)
                projs = [p for p in c2.list_projects() if p["name"] == "ecosystem-sync"]
                self.assertEqual(len(projs), 1)
                tasks = c2.list_tasks(projs[0]["id"])
                self.assertEqual(tasks[0]["status"], "in_progress")
                self.assertEqual(tasks[0]["assignee"], "amir")
            finally:
                c1.close()
                c2.close()


if __name__ == "__main__":
    unittest.main()
