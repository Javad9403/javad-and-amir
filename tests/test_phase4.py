"""Phase 4 tests: Disk I/O, thermal history, process filter/sort, threshold alerts."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.system_monitor import SystemMonitor, SystemSnapshot, check_alerts


class TestAdvancedSystemMonitor(unittest.TestCase):
    def test_disk_io_temp_histories_and_proc_sort(self) -> None:
        mon = SystemMonitor(history_len=12)
        snap = mon.sample(include_processes=True, proc_sort="cpu")
        self.assertEqual(len(mon.disk_io_history), 12)
        self.assertEqual(len(mon.temp_history), 12)
        self.assertGreaterEqual(snap.disk_read_bps, 0.0)
        self.assertGreaterEqual(snap.disk_write_bps, 0.0)
        self.assertGreaterEqual(len(snap.top_processes), 1)

        snap_filtered = mon.sample(include_processes=True, proc_sort="name", proc_query="python")
        for _pid, name, _c, _m in snap_filtered.top_processes:
            self.assertIn("python", name.lower())

    def test_threshold_alerts(self) -> None:
        calm = SystemSnapshot(cpu_percent=20.0, ram_percent=40.0, cpu_temp_c=50.0)
        self.assertEqual(check_alerts(calm), [])

        hot = SystemSnapshot(cpu_percent=95.0, ram_percent=92.0, cpu_temp_c=88.0)
        alerts = check_alerts(hot)
        self.assertEqual(len(alerts), 3)


if __name__ == "__main__":
    unittest.main()
