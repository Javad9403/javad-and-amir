"""Automated backend & integration tests for JAVAD Command Center."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.dev_workspace import discover_child_repos, inspect_folder
from jcc.launcher import command_exists, detect_editor, launch_command
from jcc.storage import Store
from jcc.system_monitor import SystemMonitor, format_bytes_rate, format_temp, format_uptime
from jcc.theme import ACCENTS, build_css
from jcc.weather import WMO_CODES


class TestStorage(unittest.TestCase):
    def test_tasks_notes_settings_shortcuts_crud(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "test.db")
            try:
                # Settings
                store.set_setting("accent", "purple")
                self.assertEqual(store.get_setting("accent"), "purple")
                store.set_setting("clock_24h", False)
                self.assertFalse(store.get_setting("clock_24h"))

                # Tasks CRUD
                tid = store.add_task("Finish IE report", priority="high", due_date="2026-12-26", notes="Chapter 3")
                active = store.list_tasks("active")
                self.assertEqual(len(active), 1)
                self.assertEqual(active[0]["title"], "Finish IE report")
                self.assertIn("2026-12-26", store.task_dates())

                store.update_task(tid, title="Finish IE OR report", done=True)
                self.assertEqual(store.task_counts(), (0, 1))
                self.assertEqual(store.list_tasks("done")[0]["title"], "Finish IE OR report")

                self.assertEqual(store.clear_completed_tasks(), 1)
                self.assertEqual(store.task_counts(), (0, 0))

                # Notes
                store.set_note("scratchpad", "Hello Tokyo Night")
                self.assertEqual(store.get_note("scratchpad"), "Hello Tokyo Night")
                store.set_note("day:2026-12-25", "Built JCC")
                self.assertIn("2026-12-25", store.note_dates())

                # Shortcuts
                sid = store.add_shortcut("TestApp", "python3 --version", "utilities-terminal-symbolic")
                self.assertTrue(any(s["id"] == sid for s in store.list_shortcuts()))
                store.delete_shortcut(sid)
                self.assertFalse(any(s["id"] == sid for s in store.list_shortcuts()))

                # Weather cache
                store.set_weather_cache({"city": "Tokyo", "temp_c": 11.5, "condition": "Clear"})
                cached = store.get_weather_cache()
                self.assertIsNotNone(cached)
                assert cached is not None
                self.assertEqual(cached["city"], "Tokyo")
                self.assertIn("fetched_at", cached)
            finally:
                store.close()


class TestSystemMonitor(unittest.TestCase):
    def test_real_snapshot(self) -> None:
        mon = SystemMonitor(history_len=10)
        snap = mon.sample(include_processes=True)
        self.assertGreater(snap.ram_total_gb, 0.5)
        self.assertGreater(snap.disk_total_gb, 0.5)
        self.assertGreaterEqual(len(snap.cpu_per_core), 1)
        self.assertGreaterEqual(len(snap.top_processes), 1)
        self.assertEqual(len(mon.cpu_history), 10)
        self.assertTrue(format_bytes_rate(1536).endswith("KB/s"))
        self.assertEqual(format_temp(25.0, "F"), "77°F")
        self.assertIn("m", format_uptime(3700))


class TestLauncherAndDev(unittest.TestCase):
    def test_safe_launcher_checks(self) -> None:
        self.assertTrue(command_exists("python3"))
        self.assertFalse(command_exists("definitely_not_a_real_binary_xyz"))
        ok, msg = launch_command("definitely_not_a_real_binary_xyz")
        self.assertFalse(ok)
        self.assertIn("not found", msg.lower())
        # Should gracefully detect installed editor or None without raising
        ed = detect_editor("")
        self.assertTrue(ed is None or isinstance(ed, str))

    def test_dev_workspace_missing_and_real(self) -> None:
        st_missing = inspect_folder("Missing", "/tmp/does-not-exist-jcc-999")
        self.assertFalse(st_missing.exists)
        st_root = inspect_folder("JCC", str(ROOT))
        self.assertTrue(st_root.exists)
        repos = discover_child_repos(Path.home() / "dev")
        self.assertIsInstance(repos, list)


class TestThemeAndWeather(unittest.TestCase):
    def test_all_accents_generate_css(self) -> None:
        for key in ACCENTS:
            css = build_css(key, "spacious")
            self.assertIn(ACCENTS[key]["primary"], css)
            css_compact = build_css(key, "compact")
            self.assertIn("padding: 12px;", css_compact)
        self.assertIn(0, WMO_CODES)


if __name__ == "__main__":
    unittest.main()
