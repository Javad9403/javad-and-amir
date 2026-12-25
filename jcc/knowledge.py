"""Pure-Python Knowledge Base engine with SQLite FTS5 search & Markdown parser.

ZERO `gi` imports — 100% cross-platform core logic reusable on Linux and Windows.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any


def has_fts5(conn: sqlite3.Connection) -> bool:
    try:
        opts = {row[0] for row in conn.execute("PRAGMA compile_options").fetchall()}
        return any("FTS5" in o.upper() for o in opts)
    except sqlite3.Error:
        return False


def _sanitize_fts_query(raw: str) -> str:
    tokens = re.findall(r"[\w\-]+", raw.strip(), flags=re.UNICODE)
    if not tokens:
        return ""
    return " ".join(f'"{t}"*' for t in tokens[:8])


def init_kb_schema(conn: sqlite3.Connection) -> bool:
    """Create kb_notes table and FTS5 index (returns True if FTS5 active)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS kb_notes (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            title        TEXT NOT NULL,
            content      TEXT NOT NULL DEFAULT '',
            category     TEXT NOT NULL DEFAULT 'General',
            tags         TEXT NOT NULL DEFAULT '[]',
            project_path TEXT NOT NULL DEFAULT '',
            pinned       INTEGER NOT NULL DEFAULT 0,
            favorite     INTEGER NOT NULL DEFAULT 0,
            created_at   TEXT NOT NULL,
            updated_at   TEXT NOT NULL
        )
        """
    )
    fts_ok = has_fts5(conn)
    if fts_ok:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS kb_notes_fts USING fts5(
                title, content, category, tags,
                content='kb_notes', content_rowid='id'
            )
            """
        )
        conn.executescript(
            """
            CREATE TRIGGER IF NOT EXISTS kb_notes_ai AFTER INSERT ON kb_notes BEGIN
                INSERT INTO kb_notes_fts(rowid, title, content, category, tags)
                VALUES (new.id, new.title, new.content, new.category, new.tags);
            END;
            CREATE TRIGGER IF NOT EXISTS kb_notes_ad AFTER DELETE ON kb_notes BEGIN
                INSERT INTO kb_notes_fts(kb_notes_fts, rowid, title, content, category, tags)
                VALUES ('delete', old.id, old.title, old.content, old.category, old.tags);
            END;
            CREATE TRIGGER IF NOT EXISTS kb_notes_au AFTER UPDATE ON kb_notes BEGIN
                INSERT INTO kb_notes_fts(kb_notes_fts, rowid, title, content, category, tags)
                VALUES ('delete', old.id, old.title, old.content, old.category, old.tags);
                INSERT INTO kb_notes_fts(rowid, title, content, category, tags)
                VALUES (new.id, new.title, new.content, new.category, new.tags);
            END;
            """
        )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS kb_note_versions (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            note_id    INTEGER NOT NULL,
            version    INTEGER NOT NULL,
            title      TEXT NOT NULL,
            content    TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (note_id) REFERENCES kb_notes(id) ON DELETE CASCADE
        )
        """
    )
    try:
        conn.execute("ALTER TABLE kb_notes ADD COLUMN scope TEXT NOT NULL DEFAULT 'personal'")
    except sqlite3.OperationalError:
        pass
    try:
        conn.execute("ALTER TABLE kb_notes ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
    except sqlite3.OperationalError:
        pass
    conn.commit()
    return fts_ok


def _row_to_note(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    try:
        d["tags"] = json.loads(d.get("tags") or "[]")
    except json.JSONDecodeError:
        d["tags"] = []
    d["pinned"] = bool(d.get("pinned"))
    d["favorite"] = bool(d.get("favorite"))
    d["scope"] = d.get("scope") if d.get("scope") in ("personal", "shared") else "personal"
    d["version"] = int(d.get("version") or 1)
    return d


class KnowledgeBase:
    """Local Knowledge Base manager sharing Store's SQLite connection."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        self.fts_enabled = init_kb_schema(conn)
        self._seed_welcome_note()

    def _seed_welcome_note(self) -> None:
        count = self.conn.execute("SELECT COUNT(*) FROM kb_notes").fetchone()[0]
        if count == 0:
            self.create_note(
                title="Welcome to Your Knowledge Base",
                category="Getting Started",
                tags=["tokyo-night", "docs", "markdown"],
                pinned=True,
                content=(
                    "# Developer Knowledge Base\n\n"
                    "Store architecture decisions, study notes, debugging playbooks, and project documentation locally.\n\n"
                    "## Quick Features\n"
                    "- **Full-text search** powered by SQLite FTS5\n"
                    "- **Project-linked notes** tied to your tracked repositories\n"
                    "- **Fenced code blocks** with Tokyo Night syntax highlighting\n"
                    "- **Export & Import** as JSON or Markdown bundles\n\n"
                    "```python\n"
                    "def optimize_workflow(focus: bool = True) -> str:\n"
                    '    return "Deep work in Tokyo Night" if focus else "Review tasks"\n'
                    "```\n\n"
                    "> All notes stay strictly local inside `~/.local/share/javad-command-center/jcc.db`.\n"
                ),
            )

    def create_note(
        self,
        title: str,
        content: str = "",
        category: str = "General",
        tags: list[str] | None = None,
        project_path: str = "",
        pinned: bool = False,
        favorite: bool = False,
        scope: str = "personal",
    ) -> int:
        clean_title = title.strip() or "Untitled Note"
        clean_cat = category.strip() or "General"
        clean_tags = sorted({t.strip().lower() for t in (tags or []) if t.strip()})
        proj = str(Path(project_path).expanduser().resolve()) if project_path.strip() else ""
        clean_scope = scope if scope in ("personal", "shared") else "personal"
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO kb_notes (title, content, category, tags, project_path, pinned, favorite, scope, version, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (clean_title, content, clean_cat, json.dumps(clean_tags), proj, int(pinned), int(favorite), clean_scope, now, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update_note(
        self,
        note_id: int,
        *,
        title: str | None = None,
        content: str | None = None,
        category: str | None = None,
        tags: list[str] | None = None,
        project_path: str | None = None,
        pinned: bool | None = None,
        favorite: bool | None = None,
        scope: str | None = None,
    ) -> None:
        existing = self.conn.execute("SELECT title, content, version FROM kb_notes WHERE id = ?", (int(note_id),)).fetchone()
        fields: list[str] = []
        vals: list[Any] = []
        if existing and content is not None and content != existing["content"]:
            old_v = int(existing["version"] or 1)
            self.conn.execute(
                "INSERT INTO kb_note_versions (note_id, version, title, content, created_at) VALUES (?, ?, ?, ?, ?)",
                (int(note_id), old_v, str(existing["title"]), str(existing["content"]), datetime.now().isoformat(timespec="seconds")),
            )
            fields.append("version = ?")
            vals.append(old_v + 1)
        if scope in ("personal", "shared"):
            fields.append("scope = ?")
            vals.append(scope)
        if title is not None:
            fields.append("title = ?")
            vals.append(title.strip() or "Untitled Note")
        if content is not None:
            fields.append("content = ?")
            vals.append(content)
        if category is not None:
            fields.append("category = ?")
            vals.append(category.strip() or "General")
        if tags is not None:
            clean_tags = sorted({t.strip().lower() for t in tags if t.strip()})
            fields.append("tags = ?")
            vals.append(json.dumps(clean_tags))
        if project_path is not None:
            fields.append("project_path = ?")
            vals.append(str(Path(project_path).expanduser().resolve()) if project_path.strip() else "")
        if pinned is not None:
            fields.append("pinned = ?")
            vals.append(int(pinned))
        if favorite is not None:
            fields.append("favorite = ?")
            vals.append(int(favorite))
        if not fields:
            return
        fields.append("updated_at = ?")
        vals.append(datetime.now().isoformat(timespec="seconds"))
        vals.append(int(note_id))
        self.conn.execute(f"UPDATE kb_notes SET {', '.join(fields)} WHERE id = ?", vals)
        self.conn.commit()

    def delete_note(self, note_id: int) -> None:
        self.conn.execute("DELETE FROM kb_notes WHERE id = ?", (int(note_id),))
        self.conn.commit()

    def get_note(self, note_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM kb_notes WHERE id = ?", (int(note_id),)).fetchone()
        return _row_to_note(row) if row else None

    def list_note_versions(self, note_id: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM kb_note_versions WHERE note_id = ? ORDER BY version DESC",
            (int(note_id),),
        ).fetchall()
        return [dict(r) for r in rows]

    def list_notes(
        self,
        *,
        query: str = "",
        category: str = "",
        tag: str = "",
        project_path: str = "",
        favorites_only: bool = False,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        q = query.strip()
        join_fts = False

        if q:
            if self.fts_enabled:
                fts_q = _sanitize_fts_query(q)
                if fts_q:
                    join_fts = True
                    where.append("kb_notes_fts MATCH ?")
                    params.append(fts_q)
            else:
                like = f"%{q}%"
                where.append("(n.title LIKE ? OR n.content LIKE ? OR n.tags LIKE ? OR n.category LIKE ?)")
                params.extend([like, like, like, like])

        if category and category != "All":
            where.append("n.category = ?")
            params.append(category)
        if tag:
            where.append("n.tags LIKE ?")
            params.append(f'%"{tag.strip().lower()}"%')
        if project_path and project_path != "All":
            where.append("n.project_path = ?")
            params.append(str(Path(project_path).expanduser().resolve()))
        if favorites_only:
            where.append("n.favorite = 1")

        sql = "SELECT n.* FROM kb_notes n"
        if join_fts:
            sql += " JOIN kb_notes_fts ON kb_notes_fts.rowid = n.id"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY n.pinned DESC, n.favorite DESC, n.updated_at DESC LIMIT ?"
        params.append(int(limit))

        try:
            rows = self.conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            # Fallback to LIKE if malformed FTS query ever slips through
            like = f"%{q}%"
            rows = self.conn.execute(
                "SELECT * FROM kb_notes WHERE title LIKE ? OR content LIKE ? ORDER BY pinned DESC, updated_at DESC LIMIT ?",
                (like, like, int(limit)),
            ).fetchall()
        return [_row_to_note(r) for r in rows]

    def list_categories(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT category FROM kb_notes ORDER BY category COLLATE NOCASE ASC").fetchall()
        return [str(r["category"]) for r in rows if r["category"]]

    def list_tags(self) -> list[str]:
        tags: set[str] = set()
        for row in self.conn.execute("SELECT tags FROM kb_notes").fetchall():
            try:
                for t in json.loads(row["tags"] or "[]"):
                    tags.add(str(t))
            except json.JSONDecodeError:
                pass
        return sorted(tags)

    def count_notes(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM kb_notes").fetchone()[0])

    # ---------- Export & Import (non-destructive) ----------
    def export_json(self, dest_path: str | Path) -> Path:
        dest = Path(dest_path).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": "jcc-knowledge-base-v1",
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "notes": [
                {
                    "title": n["title"],
                    "content": n["content"],
                    "category": n["category"],
                    "tags": n["tags"],
                    "project_path": n["project_path"],
                    "pinned": n["pinned"],
                    "favorite": n["favorite"],
                    "scope": n.get("scope", "personal"),
                    "version": int(n.get("version") or 1),
                }
                for n in self.list_notes(limit=2000)
            ],
        }
        dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return dest

    def import_json(self, src_path: str | Path) -> int:
        src = Path(src_path).expanduser()
        data = json.loads(src.read_text(encoding="utf-8"))
        notes = data.get("notes") if isinstance(data, dict) else None
        if not isinstance(notes, list):
            raise ValueError("Invalid Knowledge Base JSON bundle.")
        imported = 0
        for item in notes:
            if not isinstance(item, dict) or not item.get("title"):
                continue
            self.create_note(
                title=str(item["title"]),
                content=str(item.get("content") or ""),
                category=str(item.get("category") or "Imported"),
                tags=[str(t) for t in (item.get("tags") or [])],
                project_path=str(item.get("project_path") or ""),
                pinned=bool(item.get("pinned", False)),
                favorite=bool(item.get("favorite", False)),
                scope=str(item.get("scope") or "personal"),
            )
            imported += 1
        return imported

    def export_markdown_dir(self, dest_dir: str | Path) -> int:
        out = Path(dest_dir).expanduser()
        out.mkdir(parents=True, exist_ok=True)
        count = 0
        for n in self.list_notes(limit=2000):
            slug = re.sub(r"[^a-zA-Z0-9._\-]+", "-", n["title"]).strip("-").lower() or f"note-{n['id']}"
            target = out / f"{n['id']:03d}-{slug[:60]}.md"
            front = (
                f"---\n"
                f"title: {json.dumps(n['title'], ensure_ascii=False)}\n"
                f"category: {json.dumps(n['category'], ensure_ascii=False)}\n"
                f"tags: {json.dumps(n['tags'], ensure_ascii=False)}\n"
                f"updated_at: {n['updated_at']}\n"
                f"---\n\n"
            )
            target.write_text(front + n["content"] + "\n", encoding="utf-8")
            count += 1
        return count


@dataclass
class MdBlock:
    kind: str  # "h1" | "h2" | "h3" | "code" | "quote" | "bullet" | "para"
    text: str
    lang: str = ""


def parse_markdown_blocks(markdown_text: str) -> list[MdBlock]:
    """Lightweight Markdown block parser for GTK4 preview rendering."""
    blocks: list[MdBlock] = []
    lines = markdown_text.splitlines()
    in_code = False
    code_lang = ""
    code_buf: list[str] = []
    para_buf: list[str] = []

    def flush_para() -> None:
        if para_buf:
            blocks.append(MdBlock("para", " ".join(para_buf).strip()))
            para_buf.clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            flush_para()
            if not in_code:
                in_code = True
                code_lang = stripped[3:].strip().lower()
                code_buf = []
            else:
                blocks.append(MdBlock("code", "\n".join(code_buf), lang=code_lang))
                in_code = False
                code_lang = ""
                code_buf = []
            continue
        if in_code:
            code_buf.append(line)
            continue
        if not stripped:
            flush_para()
            continue
        if stripped.startswith("### "):
            flush_para()
            blocks.append(MdBlock("h3", stripped[4:]))
        elif stripped.startswith("## "):
            flush_para()
            blocks.append(MdBlock("h2", stripped[3:]))
        elif stripped.startswith("# "):
            flush_para()
            blocks.append(MdBlock("h1", stripped[2:]))
        elif stripped.startswith("> "):
            flush_para()
            blocks.append(MdBlock("quote", stripped[2:]))
        elif stripped.startswith(("- ", "* ")):
            flush_para()
            blocks.append(MdBlock("bullet", stripped[2:]))
        else:
            para_buf.append(stripped)

    if in_code and code_buf:
        blocks.append(MdBlock("code", "\n".join(code_buf), lang=code_lang))
    flush_para()
    return blocks
