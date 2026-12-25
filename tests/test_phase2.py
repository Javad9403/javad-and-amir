"""Phase 2 tests: Platform adapters + Project Intelligence core engine."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.platform import os_ops, paths, secrets, sensors
from jcc.projects import build_project_profile, detect_stack
from jcc.storage import Store


class TestPlatformAdapters(unittest.TestCase):
    def test_paths_and_os_ops(self) -> None:
        self.assertTrue(str(paths.get_data_dir()).endswith("javad-command-center"))
        self.assertTrue(str(paths.get_config_dir()).endswith("javad-command-center"))
        self.assertTrue(isinstance(os_ops.default_terminal_cmd(), str))
        ok, _msg = os_ops.open_url("file:///etc/passwd")
        self.assertFalse(ok)
        self.assertIsInstance(secrets.has_keyring_support(), bool)

    def test_sensors_adapter(self) -> None:
        _cpu_p, _gpu_p = sensors.discover_hwmon_temps()
        pct, status, _plugged = sensors.read_battery()
        self.assertTrue(pct is None or (0.0 <= pct <= 100.0))
        self.assertIsInstance(status, str)


class TestProjectIntelligence(unittest.TestCase):
    def test_stack_detection_python_and_node(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "app.py").write_text("print('hi')\n", encoding="utf-8")
            (p / "requirements.txt").write_text("fastapi\npytest\n", encoding="utf-8")
            (p / "package.json").write_text(
                json.dumps({"dependencies": {"next": "14.0.0", "react": "18.2.0"}}),
                encoding="utf-8",
            )
            (p / "Dockerfile").write_text("FROM python:3.11\n", encoding="utf-8")
            langs, fws = detect_stack(p)
            self.assertIn("Python", langs)
            self.assertIn("FastAPI", fws)
            self.assertIn("Next.js", fws)
            self.assertIn("Docker", fws)

    def test_project_profile_notes_tasks_activity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "p2.db")
            try:
                proj_dir = Path(tmp) / "demo_app"
                proj_dir.mkdir()
                (proj_dir / "main.py").write_text("x = 1\n", encoding="utf-8")

                prof = build_project_profile("Demo App", str(proj_dir), store, agy_active_project=str(proj_dir))
                self.assertTrue(prof.exists)
                self.assertIn("Python", prof.languages)
                self.assertTrue(prof.agy_active)

                store.set_project_notes(str(proj_dir), "Architecture notes v1")
                self.assertEqual(store.get_project(str(proj_dir))["notes"], "Architecture notes v1")

                tid = store.add_project_task(str(proj_dir), "Write API tests", priority="high")
                self.assertEqual(len(store.list_tasks_for_project(str(proj_dir))), 1)
                store.update_task(tid, done=True)
                self.assertEqual(store.list_tasks_for_project(str(proj_dir))[0]["done"], 1)

                store.add_project_activity(str(proj_dir), "open", "Opened workspace")
                acts = store.list_project_activity(str(proj_dir))
                self.assertEqual(acts[0]["kind"], "open")
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
