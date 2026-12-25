"""Pure-Python Backup Center core (ZERO `gi` imports, safe SQLite online backup + SHA-256).

Security & safety guarantees:
- Uses sqlite3 Connection.backup() so backups are atomic & consistent even while running.
- Stores SHA-256 checksum inside manifest.json for every backup archive.
- Never silently overwrites user data during restore: ALWAYS creates a pre-restore safety snapshot first.
- Never includes OS keyring secrets in backup archives.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from jcc.platform.paths import get_data_dir

BACKUP_STORE_DIR = get_data_dir() / "app-backups"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class BackupInfo:
    filename: str
    path: Path
    size_bytes: int
    created_at: str
    label: str
    sha256_ok: bool | None = None
    db_tables: list[str] | None = None


class BackupManager:
    def __init__(self, db_path: Path, backup_dir: Path | None = None) -> None:
        self.db_path = Path(db_path)
        self.backup_dir = Path(backup_dir) if backup_dir else BACKUP_STORE_DIR
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(self, label: str = "manual") -> BackupInfo:
        if not self.db_path.is_file():
            raise FileNotFoundError(f"Database not found: {self.db_path}")
        safe_label = "".join(c if c.isalnum() or c in "-_" else "-" for c in label.strip().lower()).strip("-") or "backup"
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        archive_path = self.backup_dir / f"jcc-{ts}-{safe_label}.zip"
        # Ensure unique filename if two backups occur in the same second
        counter = 1
        while archive_path.exists():
            archive_path = self.backup_dir / f"jcc-{ts}-{safe_label}-{counter}.zip"
            counter += 1

        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / "jcc.db"
            # Consistent SQLite online backup
            src_conn = sqlite3.connect(str(self.db_path))
            dst_conn = sqlite3.connect(str(tmp_db))
            try:
                src_conn.backup(dst_conn)
                tables = [
                    r[0]
                    for r in dst_conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()
                ]
            finally:
                dst_conn.close()
                src_conn.close()

            db_sha = _sha256_file(tmp_db)
            manifest = {
                "format": "jcc-backup-v1",
                "label": label,
                "created_at": datetime.now().isoformat(timespec="seconds"),
                "db_sha256": db_sha,
                "tables": tables,
                "note": "OS keyring secrets are excluded for security.",
            }
            manifest_path = Path(tmp) / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.write(tmp_db, arcname="jcc.db")
                zf.write(manifest_path, arcname="manifest.json")

        return BackupInfo(
            filename=archive_path.name,
            path=archive_path,
            size_bytes=archive_path.stat().st_size,
            created_at=manifest["created_at"],
            label=label,
            sha256_ok=True,
            db_tables=tables,
        )

    def list_backups(self) -> list[BackupInfo]:
        out: list[BackupInfo] = []
        for zp in sorted(self.backup_dir.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True):
            created_at = datetime.fromtimestamp(zp.stat().st_mtime).isoformat(timespec="seconds")
            label = "backup"
            tables: list[str] = []
            try:
                with zipfile.ZipFile(zp, "r") as zf:
                    if "manifest.json" in zf.namelist():
                        m = json.loads(zf.read("manifest.json").decode("utf-8"))
                        created_at = str(m.get("created_at") or created_at)
                        label = str(m.get("label") or label)
                        tables = list(m.get("tables") or [])
            except Exception:
                pass
            out.append(
                BackupInfo(
                    filename=zp.name,
                    path=zp,
                    size_bytes=zp.stat().st_size,
                    created_at=created_at,
                    label=label,
                    db_tables=tables,
                )
            )
        return out

    def verify_backup(self, archive_path: str | Path) -> tuple[bool, str]:
        zp = Path(archive_path)
        if not zp.is_file():
            return False, "Backup archive not found."
        try:
            with zipfile.ZipFile(zp, "r") as zf:
                names = set(zf.namelist())
                if "jcc.db" not in names or "manifest.json" not in names:
                    return False, "Archive missing jcc.db or manifest.json."
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                expected = str(manifest.get("db_sha256") or "")
                with tempfile.TemporaryDirectory() as tmp:
                    extracted = Path(tmp) / "jcc.db"
                    extracted.write_bytes(zf.read("jcc.db"))
                    actual = _sha256_file(extracted)
                    if expected and actual != expected:
                        return False, "SHA-256 checksum mismatch — archive may be corrupted."
                    conn = sqlite3.connect(str(extracted))
                    try:
                        res = conn.execute("PRAGMA integrity_check").fetchone()
                        if not res or str(res[0]).lower() != "ok":
                            return False, f"SQLite integrity check failed: {res}"
                    finally:
                        conn.close()
            return True, "Verified OK (SHA-256 + SQLite PRAGMA integrity_check passed)."
        except Exception as exc:
            return False, f"Verification error: {exc}"

    def restore_backup(self, archive_path: str | Path) -> tuple[bool, str, BackupInfo | None]:
        """Verify archive, create a safety snapshot of current DB, then restore cleanly."""
        ok, msg = self.verify_backup(archive_path)
        if not ok:
            return False, f"Restore aborted (verification failed): {msg}", None

        safety = self.create_backup(label="pre-restore-safety")
        zp = Path(archive_path)
        try:
            with zipfile.ZipFile(zp, "r") as zf:
                with tempfile.TemporaryDirectory() as tmp:
                    extracted = Path(tmp) / "jcc.db"
                    extracted.write_bytes(zf.read("jcc.db"))
                    shutil.copy2(extracted, self.db_path)
            return True, f"Restored {zp.name}. Safety snapshot saved as {safety.filename}.", safety
        except Exception as exc:
            return False, f"Restore failed (safety snapshot preserved at {safety.filename}): {exc}", safety

    def export_backup(self, archive_path: str | Path, dest_path: str | Path) -> Path:
        src = Path(archive_path)
        dst = Path(dest_path).expanduser()
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return dst

    def import_backup(self, src_path: str | Path) -> tuple[bool, str]:
        src = Path(src_path).expanduser()
        ok, msg = self.verify_backup(src)
        if not ok:
            return False, f"Import rejected: {msg}"
        dst = self.backup_dir / src.name
        if dst.exists():
            ts = datetime.now().strftime("%H%M%S")
            dst = self.backup_dir / f"{src.stem}-imp-{ts}.zip"
        shutil.copy2(src, dst)
        return True, f"Imported verified backup: {dst.name}"

    def should_run_scheduled(self, last_iso: str, interval_hours: int) -> bool:
        if interval_hours <= 0:
            return False
        if not last_iso:
            return True
        try:
            last = datetime.fromisoformat(last_iso)
        except ValueError:
            return True
        return (datetime.now() - last).total_seconds() >= interval_hours * 3600

    def delete_backup(self, archive_path: str | Path) -> None:
        p = Path(archive_path)
        if p.is_file() and p.parent.resolve() == self.backup_dir.resolve():
            p.unlink()
