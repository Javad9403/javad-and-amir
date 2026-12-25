"""Pure-Python Productivity Center core (ZERO `gi` imports): focus sessions, deadlines, stats."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from typing import Any


def init_productivity_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS focus_sessions (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            label        TEXT NOT NULL DEFAULT 'Deep Work',
            mode         TEXT NOT NULL DEFAULT 'focus', -- focus | break
            duration_sec INTEGER NOT NULL,
            completed_at TEXT NOT NULL
        )
        """
    )
    conn.commit()


class ProductivityStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        init_productivity_schema(conn)

    def record_session(self, label: str, mode: str, duration_sec: int) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO focus_sessions (label, mode, duration_sec, completed_at) VALUES (?, ?, ?, ?)",
            (label.strip() or "Deep Work", "break" if mode == "break" else "focus", int(duration_sec), now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def focus_minutes_today(self) -> int:
        today_prefix = date.today().isoformat()
        row = self.conn.execute(
            "SELECT COALESCE(SUM(duration_sec), 0) FROM focus_sessions WHERE mode = 'focus' AND completed_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()
        return int((row[0] or 0) // 60)

    def sessions_today(self) -> int:
        today_prefix = date.today().isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) FROM focus_sessions WHERE mode = 'focus' AND completed_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()
        return int(row[0] or 0)

    def tasks_completed_today(self) -> int:
        today_prefix = date.today().isoformat()
        row = self.conn.execute(
            "SELECT COUNT(*) FROM tasks WHERE done = 1 AND updated_at LIKE ?",
            (f"{today_prefix}%",),
        ).fetchone()
        return int(row[0] or 0)

    def upcoming_deadlines(self, days: int = 7) -> list[dict[str, Any]]:
        today = date.today().isoformat()
        end = (date.today() + timedelta(days=days)).isoformat()
        rows = self.conn.execute(
            "SELECT id, title, priority, due_date FROM tasks "
            "WHERE done = 0 AND due_date != '' AND due_date >= ? AND due_date <= ? "
            "ORDER BY due_date ASC, id ASC LIMIT 8",
            (today, end),
        ).fetchall()
        return [dict(r) for r in rows]

    def summary(self) -> dict[str, Any]:
        active = int(self.conn.execute("SELECT COUNT(*) FROM tasks WHERE done = 0").fetchone()[0])
        done = int(self.conn.execute("SELECT COUNT(*) FROM tasks WHERE done = 1").fetchone()[0])
        total = active + done
        return {
            "active": active,
            "done": done,
            "done_today": self.tasks_completed_today(),
            "completion_pct": (done / total * 100.0) if total > 0 else 0.0,
            "focus_min_today": self.focus_minutes_today(),
            "sessions_today": self.sessions_today(),
            "upcoming": self.upcoming_deadlines(7),
        }
