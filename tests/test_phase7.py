"""Phase 7 tests: Backup Center online backup, SHA-256 verification, and safe restore."""

from __future__ import annotations

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.backups import BackupManager
from jcc.storage import Store


class TestBackups(unittest.TestCase):
    def test_create_verify_restore_and_corrupt_reject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "jcc.db"
            bdir = Path(tmp) / "backups"
            store = Store(db)
            store.add_task("Original Task")
            store.close()

            mgr = BackupManager(db, bdir)
            info = mgr.create_backup("manual")
            self.assertTrue(info.path.is_file())
            ok, msg = mgr.verify_backup(info.path)
            self.assertTrue(ok, msg)

            # Mutate DB, then restore — must preserve pre-restore safety snapshot
            store2 = Store(db)
            store2.add_task("Newer Task")
            store2.close()

            ok_r, msg_r, safety = mgr.restore_backup(info.path)
            self.assertTrue(ok_r, msg_r)
            self.assertIsNotNone(safety)

            store3 = Store(db)
            titles = [t["title"] for t in store3.list_tasks("all")]
            store3.close()
            self.assertIn("Original Task", titles)
            self.assertNotIn("Newer Task", titles)

            # Corrupt archive must fail verification & refuse restore
            bad = bdir / "bad.zip"
            with zipfile.ZipFile(bad, "w") as zf:
                zf.writestr("jcc.db", b"not-a-db")
                zf.writestr("manifest.json", '{"db_sha256":"deadbeef"}')
            ok_bad, _ = mgr.verify_backup(bad)
            self.assertFalse(ok_bad)
            ok_rb, _, _ = mgr.restore_backup(bad)
            self.assertFalse(ok_rb)


if __name__ == "__main__":
    unittest.main()
