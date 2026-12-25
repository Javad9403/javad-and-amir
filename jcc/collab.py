"""Isolated two-user J&A Collaboration module (ZERO `gi` imports, separate SQLite DB).

Isolation & privacy guarantees:
- Stored in its own database (`collab.db`), completely separate from local `jcc.db`.
- Stores ONLY explicitly entered shared metadata, tasks, notes, and GitHub repo references.
- Never reads, syncs, or exports local file paths, environment variables, or credentials.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from jcc.platform.paths import get_data_dir

COLLAB_DB_PATH = get_data_dir() / "collab.db"


TASK_WORKFLOW = ("backlog", "todo", "in_progress", "review", "done")


class CollabStore:
    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else COLLAB_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()
        self._seed_defaults()

    def _init_schema(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS collab_profiles (
                handle       TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                role         TEXT NOT NULL DEFAULT 'Developer',
                github_login TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS collab_projects (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL UNIQUE,
                github_repo TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                updated_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS collab_tasks (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                title      TEXT NOT NULL,
                assignee   TEXT NOT NULL DEFAULT 'javad',
                status     TEXT NOT NULL DEFAULT 'open', -- open | in_progress | done
                updated_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES collab_projects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS collab_notes (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                author     TEXT NOT NULL,
                content    TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES collab_projects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS collab_activity (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                actor      TEXT NOT NULL,
                action     TEXT NOT NULL,
                detail     TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS collab_note_versions (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                note_id    INTEGER NOT NULL,
                version    INTEGER NOT NULL,
                author     TEXT NOT NULL,
                content    TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (note_id) REFERENCES collab_notes(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS collab_discussions (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                author     TEXT NOT NULL,
                body       TEXT NOT NULL,
                link_url   TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (project_id) REFERENCES collab_projects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS collab_invitations (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                invited_email TEXT NOT NULL,
                role          TEXT NOT NULL DEFAULT 'member',
                status        TEXT NOT NULL DEFAULT 'pending',
                invited_by    TEXT NOT NULL DEFAULT 'javad',
                created_at    TEXT NOT NULL
            );
            """
        )
        # Safe additive columns for existing V1 collab.db
        for alter in (
            "ALTER TABLE collab_tasks ADD COLUMN description TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE collab_tasks ADD COLUMN priority TEXT NOT NULL DEFAULT 'normal'",
            "ALTER TABLE collab_tasks ADD COLUMN due_date TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE collab_notes ADD COLUMN version INTEGER NOT NULL DEFAULT 1",
            "ALTER TABLE collab_notes ADD COLUMN category TEXT NOT NULL DEFAULT 'General'",
        ):
            try:
                self.conn.execute(alter)
            except sqlite3.OperationalError:
                pass
        # Normalize legacy 'open' status cleanly into 'todo'
        self.conn.execute("UPDATE collab_tasks SET status = 'todo' WHERE status = 'open'")
        self.conn.commit()

    def _seed_defaults(self) -> None:
        if self.conn.execute("SELECT COUNT(*) FROM collab_profiles").fetchone()[0] == 0:
            self.upsert_profile("javad", "Javad", "Lead / Linux Workstation", "Javad9403")
            self.upsert_profile("amir", "Amir", "Collaborator / Windows", "")
        if self.conn.execute("SELECT COUNT(*) FROM collab_projects").fetchone()[0] == 0:
            self.add_project(
                "javad-amir-portfolio",
                github_repo="",
                description="Shared portfolio metadata (no local paths or credentials stored).",
                actor="javad",
            )

    def _log(self, actor: str, action: str, detail: str) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO collab_activity (actor, action, detail, created_at) VALUES (?, ?, ?, ?)",
            (actor, action, detail[:200], now),
        )
        self.conn.commit()

    # ---------- Profiles ----------
    def upsert_profile(self, handle: str, display_name: str, role: str = "Developer", github_login: str = "") -> None:
        h = handle.strip().lower()
        if not h:
            raise ValueError("Handle is required.")
        self.conn.execute(
            "INSERT INTO collab_profiles (handle, display_name, role, github_login) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(handle) DO UPDATE SET display_name = excluded.display_name, role = excluded.role, github_login = excluded.github_login",
            (h, display_name.strip() or h, role.strip(), github_login.strip()),
        )
        self.conn.commit()

    def list_profiles(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM collab_profiles ORDER BY handle ASC").fetchall()]

    # ---------- Shared Projects ----------
    def add_project(self, name: str, github_repo: str = "", description: str = "", actor: str = "javad") -> int:
        nm = name.strip()
        if not nm:
            raise ValueError("Project name is required.")
        now = datetime.now().isoformat(timespec="seconds")
        existing = self.conn.execute("SELECT id FROM collab_projects WHERE name = ?", (nm,)).fetchone()
        if existing:
            self.conn.execute(
                "UPDATE collab_projects SET github_repo = ?, description = ?, updated_at = ? WHERE id = ?",
                (github_repo.strip(), description.strip(), now, existing["id"]),
            )
            self.conn.commit()
            return int(existing["id"])
        cur = self.conn.execute(
            "INSERT INTO collab_projects (name, github_repo, description, updated_at) VALUES (?, ?, ?, ?)",
            (nm, github_repo.strip(), description.strip(), now),
        )
        self.conn.commit()
        self._log(actor, "project", f"Added shared project: {nm}")
        return int(cur.lastrowid)

    def list_projects(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM collab_projects ORDER BY updated_at DESC").fetchall()]

    # ---------- Shared Tasks ----------
    def add_task(
        self,
        project_id: int,
        title: str,
        assignee: str = "javad",
        actor: str = "javad",
        *,
        status: str = "todo",
        priority: str = "normal",
        description: str = "",
        due_date: str = "",
    ) -> int:
        t = title.strip()
        if not t:
            raise ValueError("Task title is required.")
        st = "todo" if status == "open" else (status if status in TASK_WORKFLOW else "todo")
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO collab_tasks (project_id, title, description, priority, due_date, assignee, status, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (int(project_id), t, description.strip(), priority, due_date.strip(), assignee.strip().lower() or "javad", st, now),
        )
        self.conn.commit()
        self._log(actor, "task", f"Assigned '{t}' to @{assignee}")
        return int(cur.lastrowid)

    def set_task_status(self, task_id: int, status: str, actor: str = "javad") -> None:
        st = "todo" if status == "open" else status
        if st not in TASK_WORKFLOW:
            return
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute("UPDATE collab_tasks SET status = ?, updated_at = ? WHERE id = ?", (st, now, int(task_id)))
        self.conn.commit()
        self._log(actor, "status", f"Task #{task_id} -> {st}")

    def list_tasks(self, project_id: int) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM collab_tasks WHERE project_id = ? ORDER BY status ASC, id DESC",
                (int(project_id),),
            ).fetchall()
        ]

    # ---------- Shared Notes + Version History ----------
    def add_note(self, project_id: int, author: str, content: str, category: str = "General") -> int:
        txt = content.strip()
        if not txt:
            raise ValueError("Note content cannot be empty.")
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO collab_notes (project_id, author, content, category, version, created_at) VALUES (?, ?, ?, ?, 1, ?)",
            (int(project_id), author.strip().lower() or "javad", txt, category.strip() or "General", now),
        )
        self.conn.commit()
        self._log(author, "note", f"Added shared note on project #{project_id}")
        return int(cur.lastrowid)

    def update_note(self, note_id: int, author: str, content: str) -> None:
        row = self.conn.execute("SELECT * FROM collab_notes WHERE id = ?", (int(note_id),)).fetchone()
        if not row:
            return
        old_ver = int(row["version"] or 1)
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO collab_note_versions (note_id, version, author, content, created_at) VALUES (?, ?, ?, ?, ?)",
            (int(note_id), old_ver, str(row["author"]), str(row["content"]), now),
        )
        self.conn.execute(
            "UPDATE collab_notes SET content = ?, author = ?, version = ? WHERE id = ?",
            (content.strip(), author.strip().lower() or "javad", old_ver + 1, int(note_id)),
        )
        self.conn.commit()
        self._log(author, "note", f"Edited shared note #{note_id} (v{old_ver + 1})")

    def list_note_versions(self, note_id: int) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM collab_note_versions WHERE note_id = ? ORDER BY version DESC",
                (int(note_id),),
            ).fetchall()
        ]

    # ---------- Project Discussions ----------
    def add_discussion(self, project_id: int, author: str, body: str, link_url: str = "") -> int:
        txt = body.strip()
        if not txt:
            raise ValueError("Message cannot be empty.")
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO collab_discussions (project_id, author, body, link_url, created_at) VALUES (?, ?, ?, ?, ?)",
            (int(project_id), author.strip().lower() or "javad", txt, link_url.strip(), now),
        )
        self.conn.commit()
        self._log(author, "discuss", f"Posted in project #{project_id}")
        return int(cur.lastrowid)

    def list_discussions(self, project_id: int) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM collab_discussions WHERE project_id = ? ORDER BY id DESC LIMIT 50",
                (int(project_id),),
            ).fetchall()
        ]

    # ---------- Invitations ----------
    def create_invitation(self, email: str, role: str = "member", invited_by: str = "javad") -> int:
        em = email.strip().lower()
        if "@" not in em:
            raise ValueError("Valid email address is required.")
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO collab_invitations (invited_email, role, status, invited_by, created_at) VALUES (?, ?, 'pending', ?, ?)",
            (em, "member" if role != "owner" else "owner", invited_by, now),
        )
        self.conn.commit()
        self._log(invited_by, "invite", f"Prepared invite for {em}")
        return int(cur.lastrowid)

    def list_invitations(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.conn.execute("SELECT * FROM collab_invitations ORDER BY id DESC").fetchall()]

    def list_notes(self, project_id: int) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute(
                "SELECT * FROM collab_notes WHERE project_id = ? ORDER BY id DESC",
                (int(project_id),),
            ).fetchall()
        ]

    def list_activity(self, limit: int = 20) -> list[dict[str, Any]]:
        return [
            dict(r)
            for r in self.conn.execute("SELECT * FROM collab_activity ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        ]

    # ---------- Safe Metadata Bundle Export / Import ----------
    def export_bundle(self, dest_path: str | Path) -> Path:
        dest = Path(dest_path).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        projects_out = []
        for p in self.list_projects():
            pid = p["id"]
            projects_out.append(
                {
                    "name": p["name"],
                    "github_repo": p["github_repo"],
                    "description": p["description"],
                    "tasks": [
                        {"title": t["title"], "assignee": t["assignee"], "status": t["status"]}
                        for t in self.list_tasks(pid)
                    ],
                    "notes": [
                        {"author": n["author"], "content": n["content"]}
                        for n in self.list_notes(pid)
                    ],
                }
            )
        payload = {
            "format": "jcc-ja-collab-v1",
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "privacy": "Contains shared metadata only — zero local files or credentials.",
            "profiles": self.list_profiles(),
            "projects": projects_out,
        }
        dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return dest

    def import_bundle(self, src_path: str | Path, actor: str = "javad") -> int:
        data = json.loads(Path(src_path).expanduser().read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("format") != "jcc-ja-collab-v1":
            raise ValueError("Invalid J&A collaboration bundle.")
        for prof in data.get("profiles") or []:
            if isinstance(prof, dict) and prof.get("handle"):
                self.upsert_profile(
                    str(prof["handle"]),
                    str(prof.get("display_name") or prof["handle"]),
                    str(prof.get("role") or "Developer"),
                    str(prof.get("github_login") or ""),
                )
        imported = 0
        for p in data.get("projects") or []:
            if not isinstance(p, dict) or not p.get("name"):
                continue
            pid = self.add_project(
                str(p["name"]),
                str(p.get("github_repo") or ""),
                str(p.get("description") or ""),
                actor=actor,
            )
            existing_titles = {t["title"] for t in self.list_tasks(pid)}
            for t in p.get("tasks") or []:
                if isinstance(t, dict) and t.get("title") and t["title"] not in existing_titles:
                    tid = self.add_task(pid, str(t["title"]), str(t.get("assignee") or "javad"), actor=actor)
                    if t.get("status") in ("in_progress", "done"):
                        self.set_task_status(tid, t["status"], actor=actor)
            existing_notes = {n["content"] for n in self.list_notes(pid)}
            for n in p.get("notes") or []:
                if isinstance(n, dict) and n.get("content") and n["content"] not in existing_notes:
                    self.add_note(pid, str(n.get("author") or "amir"), str(n["content"]))
            imported += 1
        return imported

    def close(self) -> None:
        self.conn.close()
