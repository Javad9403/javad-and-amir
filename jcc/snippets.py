"""Pure-Python Code Snippet Manager core (ZERO `gi` imports, cross-platform)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


def detect_language(code: str) -> str:
    """Lightweight heuristic language detector."""
    txt = (code or "").strip()
    if not txt:
        return "python"
    low = txt.lower()
    if any(k in txt for k in ("def ", "import ", "from ", "elif ", "self.")):
        return "python"
    if any(k in txt for k in ("fn ", "let mut ", "println!", "impl ")):
        return "rust"
    if any(k in low for k in ("select ", "create table", "insert into", "where ")) and ";" in txt:
        return "sql"
    if any(k in txt for k in ("const ", "function ", "export ", "=>", "console.log")):
        return "javascript"
    if txt.startswith("#!/") or any(k in txt for k in ("sudo ", "echo ", "export ", "fi\n")):
        return "bash"
    return "python"


def init_snippets_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS snippets (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            title        TEXT NOT NULL,
            language     TEXT NOT NULL DEFAULT 'python',
            category     TEXT NOT NULL DEFAULT 'General',
            tags         TEXT NOT NULL DEFAULT '[]',
            code         TEXT NOT NULL DEFAULT '',
            project_path TEXT NOT NULL DEFAULT '',
            created_at   TEXT NOT NULL,
            updated_at   TEXT NOT NULL
        )
        """
    )
    conn.commit()


def _row_to_snippet(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    try:
        d["tags"] = json.loads(d.get("tags") or "[]")
    except json.JSONDecodeError:
        d["tags"] = []
    return d


class SnippetStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        init_snippets_schema(conn)
        if self.conn.execute("SELECT COUNT(*) FROM snippets").fetchone()[0] == 0:
            self.create(
                title="Cross-Platform UTF-8 File Read",
                language="python",
                category="Python",
                tags=["pathlib", "io"],
                code="from pathlib import Path\n\ndef read_utf8(path: str) -> str:\n    return Path(path).expanduser().read_text(encoding='utf-8')\n",
            )
            self.create(
                title="Git Safe Fast-Forward Pull",
                language="bash",
                category="Git",
                tags=["git", "safe"],
                code="git fetch --prune && git pull --ff-only\n",
            )

    def create(
        self,
        title: str,
        code: str = "",
        language: str = "",
        category: str = "General",
        tags: list[str] | None = None,
        project_path: str = "",
    ) -> int:
        lang = (language.strip().lower() if language else "") or detect_language(code)
        clean_tags = sorted({t.strip().lower() for t in (tags or []) if t.strip()})
        proj = str(Path(project_path).expanduser().resolve()) if project_path.strip() else ""
        now = datetime.now().isoformat(timespec="seconds")
        cur = self.conn.execute(
            "INSERT INTO snippets (title, language, category, tags, code, project_path, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (title.strip() or "Untitled Snippet", lang, category.strip() or "General", json.dumps(clean_tags), code, proj, now, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def update(
        self,
        snippet_id: int,
        *,
        title: str | None = None,
        code: str | None = None,
        language: str | None = None,
        category: str | None = None,
        tags: list[str] | None = None,
        project_path: str | None = None,
    ) -> None:
        fields: list[str] = []
        vals: list[Any] = []
        if title is not None:
            fields.append("title = ?")
            vals.append(title.strip() or "Untitled Snippet")
        if code is not None:
            fields.append("code = ?")
            vals.append(code)
        if language is not None:
            fields.append("language = ?")
            vals.append(language.strip().lower() or "python")
        if category is not None:
            fields.append("category = ?")
            vals.append(category.strip() or "General")
        if tags is not None:
            fields.append("tags = ?")
            vals.append(json.dumps(sorted({t.strip().lower() for t in tags if t.strip()})))
        if project_path is not None:
            fields.append("project_path = ?")
            vals.append(str(Path(project_path).expanduser().resolve()) if project_path.strip() else "")
        if not fields:
            return
        fields.append("updated_at = ?")
        vals.append(datetime.now().isoformat(timespec="seconds"))
        vals.append(int(snippet_id))
        self.conn.execute(f"UPDATE snippets SET {', '.join(fields)} WHERE id = ?", vals)
        self.conn.commit()

    def delete(self, snippet_id: int) -> None:
        self.conn.execute("DELETE FROM snippets WHERE id = ?", (int(snippet_id),))
        self.conn.commit()

    def get(self, snippet_id: int) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM snippets WHERE id = ?", (int(snippet_id),)).fetchone()
        return _row_to_snippet(row) if row else None

    def list_snippets(self, query: str = "", language: str = "All", category: str = "All") -> list[dict[str, Any]]:
        where: list[str] = []
        params: list[Any] = []
        q = query.strip()
        if q:
            like = f"%{q}%"
            where.append("(title LIKE ? OR code LIKE ? OR tags LIKE ? OR category LIKE ?)")
            params.extend([like, like, like, like])
        if language and language != "All":
            where.append("language = ?")
            params.append(language.lower())
        if category and category != "All":
            where.append("category = ?")
            params.append(category)
        sql = "SELECT * FROM snippets"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY updated_at DESC"
        return [_row_to_snippet(r) for r in self.conn.execute(sql, params).fetchall()]

    def list_languages(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT language FROM snippets ORDER BY language ASC").fetchall()
        return [str(r["language"]) for r in rows if r["language"]]

    def list_categories(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT category FROM snippets ORDER BY category COLLATE NOCASE ASC").fetchall()
        return [str(r["category"]) for r in rows if r["category"]]
