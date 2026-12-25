"""SQLite persistence layer for Javad & Amir (local-only, XDG/cross-platform compliant)."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from jcc.platform.paths import get_data_dir

DATA_DIR = get_data_dir()
DB_PATH = DATA_DIR / "jcc.db"

DEFAULT_SETTINGS: dict[str, Any] = {
    "user_name": "Javad",
    "accent": "cyan",  # cyan | blue | purple | magenta
    "layout": "spacious",  # spacious | compact
    "clock_24h": True,
    "temp_unit": "C",  # C | F
    "refresh_ms": 1500,
    "show_weather": True,
    "show_music": True,
    "show_tasks": True,
    "show_quick_launch": True,
    "show_dev": True,
    "weather_enabled": False,
    "weather_city": "",
    "weather_lat": None,
    "weather_lon": None,
    "editor_cmd": "",  # auto-detected if empty
    "terminal_cmd": "gnome-terminal",
    "autostart": False,
    "agy_hub_port": 4400,
    "agy_last_project": "",
    "agy_recent_projects": [],
    "github_links": {},  # {local_path: "owner/repo"}
    "github_last_project": "",
    "github_clone_dir": str(Path.home() / "dev"),
    "shared_project_flags": {},  # {local_path: bool} — explicit opt-in only, never auto-shared
    "supabase_url": "",
    "supabase_anon_key": "",
    "pinned_nav": ["overview", "collab", "dev", "antigravity", "github"],
    "hidden_nav": [],
}

DEFAULT_SHORTCUTS: list[dict[str, Any]] = [
    {"name": "Terminal", "command": "gnome-terminal", "icon": "utilities-terminal-symbolic", "category": "System", "sort_order": 0},
    {"name": "VS Code", "command": "code", "icon": "applications-engineering-symbolic", "category": "Dev", "sort_order": 1},
    {"name": "Files", "command": "nautilus", "icon": "system-file-manager-symbolic", "category": "System", "sort_order": 2},
    {"name": "Browser", "command": "firefox-esr", "icon": "web-browser-symbolic", "category": "Web", "sort_order": 3},
    {"name": "Settings", "command": "gnome-control-center", "icon": "preferences-system-symbolic", "category": "System", "sort_order": 4},
    {"name": "Calculator", "command": "gnome-calculator", "icon": "accessories-calculator-symbolic", "category": "Tools", "sort_order": 5},
    {"name": "Music", "command": "strawberry", "icon": "audio-x-generic-symbolic", "category": "Media", "sort_order": 6},
    {"name": "btop", "command": "gnome-terminal --title=btop -- btop", "icon": "utilities-system-monitor-symbolic", "category": "System", "sort_order": 7},
]


class Store:
    """Thread-safe-enough local SQLite store (GTK main thread writes)."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.db_path.parent, 0o700)
        except OSError:
            pass
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
        self._seed_defaults()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tasks (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                title      TEXT NOT NULL,
                notes      TEXT NOT NULL DEFAULT '',
                priority   TEXT NOT NULL DEFAULT 'normal', -- low | normal | high
                due_date   TEXT NOT NULL DEFAULT '',       -- YYYY-MM-DD or ''
                done       INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                key        TEXT PRIMARY KEY,               -- 'scratchpad' or 'day:YYYY-MM-DD'
                content    TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS shortcuts (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT NOT NULL,
                command    TEXT NOT NULL,
                icon       TEXT NOT NULL DEFAULT 'application-x-executable-symbolic',
                category   TEXT NOT NULL DEFAULT 'Custom',
                sort_order INTEGER NOT NULL DEFAULT 100
            );

            CREATE TABLE IF NOT EXISTS dev_folders (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                label    TEXT NOT NULL,
                path     TEXT NOT NULL UNIQUE,
                added_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS weather_cache (
                id         INTEGER PRIMARY KEY CHECK (id = 1),
                payload    TEXT NOT NULL,
                fetched_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS projects (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                name         TEXT NOT NULL,
                path         TEXT NOT NULL UNIQUE,
                languages    TEXT NOT NULL DEFAULT '[]',
                frameworks   TEXT NOT NULL DEFAULT '[]',
                github_slug  TEXT NOT NULL DEFAULT '',
                notes        TEXT NOT NULL DEFAULT '',
                last_opened  TEXT NOT NULL DEFAULT '',
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS project_activity (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                project_path TEXT NOT NULL,
                kind         TEXT NOT NULL,
                detail       TEXT NOT NULL,
                created_at   TEXT NOT NULL
            );
            """
        )
        # Safe additive column for tasks -> project association (ignore if already present)
        try:
            self.conn.execute("ALTER TABLE tasks ADD COLUMN project_path TEXT NOT NULL DEFAULT ''")
        except sqlite3.OperationalError:
            pass
        self.conn.commit()

    def _seed_defaults(self) -> None:
        for k, v in DEFAULT_SETTINGS.items():
            self.conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, json.dumps(v)),
            )

        if self.conn.execute("SELECT COUNT(*) FROM shortcuts").fetchone()[0] == 0:
            for s in DEFAULT_SHORTCUTS:
                # Prefer detected browser/player/terminal if defaults aren't on PATH
                self.conn.execute(
                    "INSERT INTO shortcuts (name, command, icon, category, sort_order) VALUES (?, ?, ?, ?, ?)",
                    (s["name"], s["command"], s["icon"], s["category"], s["sort_order"]),
                )

        if self.conn.execute("SELECT COUNT(*) FROM dev_folders").fetchone()[0] == 0:
            home = Path.home()
            candidates = [
                ("Dev Workspace", home / "dev"),
                ("Telegram AI Bot", home / "telegram-ai-bot"),
                ("NetM", home / "netm"),
                ("Antigravity Unlock", home / "antigravity-region-unlock"),
            ]
            now = datetime.now().isoformat(timespec="seconds")
            for label, path in candidates:
                if path.is_dir():
                    self.conn.execute(
                        "INSERT OR IGNORE INTO dev_folders (label, path, added_at) VALUES (?, ?, ?)",
                        (label, str(path), now),
                    )
        self.conn.commit()

    # ---------- Settings ----------
    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        if row is None:
            return DEFAULT_SETTINGS.get(key, default)
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return DEFAULT_SETTINGS.get(key, default)

    def set_setting(self, key: str, value: Any) -> None:
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(value)),
        )
        self.conn.commit()

    def get_all_settings(self) -> dict[str, Any]:
        out = dict(DEFAULT_SETTINGS)
        for row in self.conn.execute("SELECT key, value FROM settings").fetchall():
            try:
                out[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                pass
        return out

    # ---------- Tasks ----------
    def list_tasks(self, status: str = "all") -> list[dict[str, Any]]:
        if status == "active":
            rows = self.conn.execute(
                "SELECT * FROM tasks WHERE done = 0 ORDER BY "
                "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, "
                "id DESC"
            ).fetchall()
        elif status == "done":
            rows = self.conn.execute("SELECT * FROM tasks WHERE done = 1 ORDER BY updated_at DESC").fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM tasks ORDER BY done ASC, "
                "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, "
                "id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def list_tasks_for_date(self, iso_date: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM tasks WHERE due_date = ? ORDER BY done ASC, id DESC",
            (iso_date,),
        ).fetchall()
        return [dict(r) for r in rows]

    def task_dates(self) -> set[str]:
        rows = self.conn.execute(
            "SELECT DISTINCT due_date FROM tasks WHERE due_date != '' AND done = 0"
        ).fetchall()
        return {r["due_date"] for r in rows}

    def add_task(self, title: str, priority: str = "normal", due_date: str = "", notes: str = "") -> int:
        title = title.strip()
        if not title:
            raise ValueError("Task title cannot be empty.")
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO tasks (title, notes, priority, due_date, done, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 0, ?, ?)",
            (title, notes.strip(), priority if priority in ("low", "normal", "high") else "normal", due_date.strip(), now, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update_task(
        self,
        task_id: int,
        *,
        title: str | None = None,
        notes: str | None = None,
        priority: str | None = None,
        due_date: str | None = None,
        done: bool | None = None,
    ) -> None:
        fields: list[str] = []
        vals: list[Any] = []
        if title is not None:
            t = title.strip()
            if not t:
                raise ValueError("Task title cannot be empty.")
            fields.append("title = ?")
            vals.append(t)
        if notes is not None:
            fields.append("notes = ?")
            vals.append(notes.strip())
        if priority is not None and priority in ("low", "normal", "high"):
            fields.append("priority = ?")
            vals.append(priority)
        if due_date is not None:
            fields.append("due_date = ?")
            vals.append(due_date.strip())
        if done is not None:
            fields.append("done = ?")
            vals.append(1 if done else 0)
        if not fields:
            return
        fields.append("updated_at = ?")
        vals.append(datetime.now().isoformat(timespec="seconds"))
        vals.append(task_id)
        self.conn.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", vals)
        self.conn.commit()

    def delete_task(self, task_id: int) -> None:
        self.conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        self.conn.commit()

    def clear_completed_tasks(self) -> int:
        cur = self.conn.execute("DELETE FROM tasks WHERE done = 1")
        self.conn.commit()
        return cur.rowcount

    def task_counts(self) -> tuple[int, int]:
        active = self.conn.execute("SELECT COUNT(*) FROM tasks WHERE done = 0").fetchone()[0]
        done = self.conn.execute("SELECT COUNT(*) FROM tasks WHERE done = 1").fetchone()[0]
        return int(active), int(done)

    # ---------- Notes ----------
    def get_note(self, key: str) -> str:
        row = self.conn.execute("SELECT content FROM notes WHERE key = ?", (key,)).fetchone()
        return row["content"] if row else ""

    def set_note(self, key: str, content: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO notes (key, content, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET content = excluded.content, updated_at = excluded.updated_at",
            (key, content, now),
        )
        self.conn.commit()

    def note_dates(self) -> set[str]:
        rows = self.conn.execute(
            "SELECT key FROM notes WHERE key LIKE 'day:%' AND TRIM(content) != ''"
        ).fetchall()
        return {r["key"][4:] for r in rows}

    # ---------- Shortcuts ----------
    def list_shortcuts(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM shortcuts ORDER BY sort_order ASC, id ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    def add_shortcut(self, name: str, command: str, icon: str = "application-x-executable-symbolic", category: str = "Custom") -> int:
        name = name.strip()
        command = command.strip()
        if not name or not command:
            raise ValueError("Shortcut name and command are required.")
        max_order = self.conn.execute("SELECT COALESCE(MAX(sort_order), 0) FROM shortcuts").fetchone()[0]
        cur = self.conn.execute(
            "INSERT INTO shortcuts (name, command, icon, category, sort_order) VALUES (?, ?, ?, ?, ?)",
            (name, command, icon.strip() or "application-x-executable-symbolic", category.strip() or "Custom", max_order + 1),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def delete_shortcut(self, shortcut_id: int) -> None:
        self.conn.execute("DELETE FROM shortcuts WHERE id = ?", (shortcut_id,))
        self.conn.commit()

    # ---------- Dev folders ----------
    def list_dev_folders(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM dev_folders ORDER BY label COLLATE NOCASE ASC").fetchall()
        return [dict(r) for r in rows]

    def add_dev_folder(self, label: str, path: str) -> int:
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            raise ValueError(f"Directory does not exist: {p}")
        lbl = label.strip() or p.name
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO dev_folders (label, path, added_at) VALUES (?, ?, ?) "
            "ON CONFLICT(path) DO UPDATE SET label = excluded.label",
            (lbl, str(p), now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def delete_dev_folder(self, folder_id: int) -> None:
        self.conn.execute("DELETE FROM dev_folders WHERE id = ?", (folder_id,))
        self.conn.commit()

    # ---------- Weather cache ----------
    def get_weather_cache(self) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT payload, fetched_at FROM weather_cache WHERE id = 1").fetchone()
        if not row:
            return None
        try:
            data = json.loads(row["payload"])
            data["fetched_at"] = row["fetched_at"]
            return data
        except json.JSONDecodeError:
            return None

    def set_weather_cache(self, payload: dict[str, Any]) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO weather_cache (id, payload, fetched_at) VALUES (1, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET payload = excluded.payload, fetched_at = excluded.fetched_at",
            (json.dumps(payload), now),
        )
        self.conn.commit()

    # ---------- Project Intelligence ----------
    def upsert_project(
        self,
        name: str,
        path: str,
        *,
        languages: list[str] | None = None,
        frameworks: list[str] | None = None,
        github_slug: str | None = None,
    ) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        p = str(Path(path).expanduser().resolve())
        existing = self.conn.execute("SELECT id, languages, frameworks, github_slug FROM projects WHERE path = ?", (p,)).fetchone()
        if existing is None:
            cur = self.conn.execute(
                "INSERT INTO projects (name, path, languages, frameworks, github_slug, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    name.strip() or Path(p).name,
                    p,
                    json.dumps(languages or []),
                    json.dumps(frameworks or []),
                    (github_slug or "").strip(),
                    now,
                    now,
                ),
            )
            self.conn.commit()
            return int(cur.lastrowid)

        new_langs = json.dumps(languages) if languages is not None else existing["languages"]
        new_fws = json.dumps(frameworks) if frameworks is not None else existing["frameworks"]
        new_slug = github_slug.strip() if github_slug is not None else existing["github_slug"]
        self.conn.execute(
            "UPDATE projects SET name = ?, languages = ?, frameworks = ?, github_slug = ?, updated_at = ? WHERE id = ?",
            (name.strip() or Path(p).name, new_langs, new_fws, new_slug, now, existing["id"]),
        )
        self.conn.commit()
        return int(existing["id"])

    def list_projects(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM projects ORDER BY (last_opened = '') ASC, last_opened DESC, name COLLATE NOCASE ASC"
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["languages"] = json.loads(d["languages"] or "[]")
            except json.JSONDecodeError:
                d["languages"] = []
            try:
                d["frameworks"] = json.loads(d["frameworks"] or "[]")
            except json.JSONDecodeError:
                d["frameworks"] = []
            out.append(d)
        return out

    def get_project(self, path: str) -> dict[str, Any] | None:
        p = str(Path(path).expanduser().resolve())
        for proj in self.list_projects():
            if proj["path"] == p:
                return proj
        return None

    def set_project_notes(self, path: str, notes: str) -> None:
        p = str(Path(path).expanduser().resolve())
        now = datetime.now().isoformat(timespec="seconds")
        self.upsert_project(Path(p).name, p)
        self.conn.execute("UPDATE projects SET notes = ?, updated_at = ? WHERE path = ?", (notes, now, p))
        self.conn.commit()

    def touch_project_opened(self, path: str) -> None:
        p = str(Path(path).expanduser().resolve())
        now = datetime.now().isoformat(timespec="seconds")
        self.upsert_project(Path(p).name, p)
        self.conn.execute("UPDATE projects SET last_opened = ?, updated_at = ? WHERE path = ?", (now, now, p))
        self.conn.commit()

    def delete_project(self, path: str) -> None:
        p = str(Path(path).expanduser().resolve())
        self.conn.execute("DELETE FROM projects WHERE path = ?", (p,))
        self.conn.execute("DELETE FROM dev_folders WHERE path = ?", (p,))
        self.conn.commit()

    def add_project_activity(self, project_path: str, kind: str, detail: str) -> None:
        p = str(Path(project_path).expanduser().resolve())
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO project_activity (project_path, kind, detail, created_at) VALUES (?, ?, ?, ?)",
            (p, kind.strip()[:32], detail.strip()[:200], now),
        )
        # Cap history per project cleanly (keep latest 100 entries)
        self.conn.execute(
            "DELETE FROM project_activity WHERE project_path = ? AND id NOT IN ("
            "SELECT id FROM project_activity WHERE project_path = ? ORDER BY id DESC LIMIT 100)",
            (p, p),
        )
        self.conn.commit()

    def list_project_activity(self, project_path: str, limit: int = 20) -> list[dict[str, Any]]:
        p = str(Path(project_path).expanduser().resolve())
        rows = self.conn.execute(
            "SELECT * FROM project_activity WHERE project_path = ? ORDER BY id DESC LIMIT ?",
            (p, int(limit)),
        ).fetchall()
        return [dict(r) for r in rows]

    def list_tasks_for_project(self, project_path: str) -> list[dict[str, Any]]:
        p = str(Path(project_path).expanduser().resolve())
        rows = self.conn.execute(
            "SELECT * FROM tasks WHERE project_path = ? ORDER BY done ASC, "
            "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, id DESC",
            (p,),
        ).fetchall()
        return [dict(r) for r in rows]

    def add_project_task(self, project_path: str, title: str, priority: str = "normal", due_date: str = "") -> int:
        p = str(Path(project_path).expanduser().resolve())
        tid = self.add_task(title, priority=priority, due_date=due_date)
        self.conn.execute("UPDATE tasks SET project_path = ? WHERE id = ?", (p, tid))
        self.conn.commit()
        return tid

    def close(self) -> None:
        self.conn.close()
