"""Phase 8 tests: Productivity Center focus sessions, deadlines, and summary stats."""

from __future__ import annotations

import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.productivity import ProductivityStore
from jcc.storage import Store


class TestProductivity(unittest.TestCase):
    def test_focus_sessions_and_deadlines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "prod.db")
            try:
                ps = ProductivityStore(store.conn)
                ps.record_session("Deep Coding", "focus", 25 * 60)
                ps.record_session("Rest", "break", 5 * 60)
                self.assertEqual(ps.focus_minutes_today(), 25)
                self.assertEqual(ps.sessions_today(), 1)

                due_soon = (date.today() + timedelta(days=2)).isoformat()
                t1 = store.add_task("Ship release", priority="high", due_date=due_soon)
                t2 = store.add_task("Already done")
                store.update_task(t2, done=True)

                summ = ps.summary()
                self.assertEqual(summ["active"], 1)
                self.assertEqual(summ["done_today"], 1)
                self.assertEqual(len(summ["upcoming"]), 1)
                self.assertEqual(summ["upcoming"][0]["id"], t1)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
