"""Pure-Python API Studio core (ZERO `gi` imports, secret-safe env vars & exports)."""

from __future__ import annotations

import json
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from jcc.antigravity import redact_sensitive
from jcc.platform import secrets as os_secrets

ALLOWED_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
_SECRET_HEADER_NAMES = {"authorization", "x-api-key", "api-key", "cookie", "set-cookie", "proxy-authorization", "x-auth-token"}
_VAR_RE = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_.\-]*)\s*\}\}")


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in headers.items():
        if k.strip().lower() in _SECRET_HEADER_NAMES:
            out[k] = "[REDACTED]"
        else:
            out[k] = redact_sensitive(str(v))
    return out


def substitute_vars(text: str, env_vars: dict[str, str]) -> str:
    if not text or "{{" not in text:
        return text

    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        return env_vars.get(key, match.group(0))

    return _VAR_RE.sub(repl, text)


def parse_headers_text(raw: str) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in raw.splitlines():
        ln = line.strip()
        if not ln or ":" not in ln:
            continue
        k, v = ln.split(":", 1)
        k = k.strip()
        if k:
            headers[k] = v.strip()
    return headers


def format_json_pretty(text: str) -> str:
    raw = text.strip()
    if not raw:
        return ""
    data = json.loads(raw)
    return json.dumps(data, indent=2, ensure_ascii=False)


@dataclass
class ApiResponse:
    ok: bool
    status_code: int
    reason: str
    elapsed_ms: float
    size_bytes: int
    headers: dict[str, str]
    body: str
    is_json: bool = False
    error: str = ""


def execute_request(
    method: str,
    url: str,
    headers: dict[str, str] | None = None,
    body: str = "",
    timeout: float = 15.0,
) -> ApiResponse:
    """Execute an HTTP/HTTPS request safely using urllib (no shell, strict scheme check)."""
    m = method.upper().strip()
    if m not in ALLOWED_METHODS:
        return ApiResponse(False, 0, "Invalid Method", 0.0, 0, {}, "", error=f"Unsupported method: {m}")
    clean_url = url.strip()
    parsed = urllib.parse.urlparse(clean_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ApiResponse(False, 0, "Invalid URL", 0.0, 0, {}, "", error="Only http:// and https:// URLs are allowed.")

    req_headers = {"User-Agent": "JavadCommandCenter-APIStudio/1.0"}
    for k, v in (headers or {}).items():
        if k.strip():
            req_headers[k.strip()] = str(v)

    data: bytes | None = None
    if m in ("POST", "PUT", "PATCH", "DELETE") and body.strip():
        data = body.encode("utf-8")
        if not any(hk.lower() == "content-type" for hk in req_headers):
            req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(clean_url, data=data, headers=req_headers, method=m)
    host_low = (parsed.hostname or "").lower()
    opener = (
        urllib.request.build_opener(urllib.request.ProxyHandler({}))
        if host_low in ("127.0.0.1", "localhost", "::1")
        else urllib.request.build_opener()
    )
    t0 = time.monotonic()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read(2 * 1024 * 1024)
            elapsed = (time.monotonic() - t0) * 1000.0
            resp_headers = {k: v for k, v in resp.headers.items()}
            text = raw.decode("utf-8", errors="replace")
            is_json = False
            ctype = resp_headers.get("Content-Type", "").lower()
            if "json" in ctype or (text.lstrip().startswith(("{", "[")) and text.rstrip().endswith(("}", "]"))):
                try:
                    text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
                    is_json = True
                except json.JSONDecodeError:
                    pass
            return ApiResponse(
                ok=200 <= resp.status < 400,
                status_code=int(resp.status),
                reason=str(resp.reason or ""),
                elapsed_ms=elapsed,
                size_bytes=len(raw),
                headers=resp_headers,
                body=text,
                is_json=is_json,
            )
    except urllib.error.HTTPError as exc:
        elapsed = (time.monotonic() - t0) * 1000.0
        raw = exc.read(1 * 1024 * 1024)
        text = raw.decode("utf-8", errors="replace")
        is_json = False
        try:
            text = json.dumps(json.loads(text), indent=2, ensure_ascii=False)
            is_json = True
        except Exception:
            pass
        return ApiResponse(
            ok=False,
            status_code=int(exc.code),
            reason=str(exc.reason or ""),
            elapsed_ms=elapsed,
            size_bytes=len(raw),
            headers={k: v for k, v in exc.headers.items()} if exc.headers else {},
            body=text,
            is_json=is_json,
        )
    except Exception as exc:
        elapsed = (time.monotonic() - t0) * 1000.0
        return ApiResponse(False, 0, "Error", elapsed, 0, {}, "", error=redact_sensitive(str(exc)))


def init_api_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS api_collections (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS api_requests (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            collection_id INTEGER NOT NULL,
            name          TEXT NOT NULL,
            method        TEXT NOT NULL DEFAULT 'GET',
            url           TEXT NOT NULL,
            headers_json  TEXT NOT NULL DEFAULT '{}',
            body          TEXT NOT NULL DEFAULT '',
            updated_at    TEXT NOT NULL,
            FOREIGN KEY (collection_id) REFERENCES api_collections(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS api_history (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            method           TEXT NOT NULL,
            url              TEXT NOT NULL,
            status_code      INTEGER NOT NULL,
            elapsed_ms       REAL NOT NULL,
            size_bytes       INTEGER NOT NULL,
            headers_redacted TEXT NOT NULL DEFAULT '{}',
            created_at       TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS api_envs (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            env_name  TEXT NOT NULL,
            var_key   TEXT NOT NULL,
            var_value TEXT NOT NULL DEFAULT '',
            is_secret INTEGER NOT NULL DEFAULT 0,
            UNIQUE(env_name, var_key)
        );
        """
    )
    conn.commit()


class ApiStudioStore:
    """SQLite + OS keyring manager for API collections, history, and environments."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn
        init_api_schema(conn)
        if self.conn.execute("SELECT COUNT(*) FROM api_collections").fetchone()[0] == 0:
            cid = self.create_collection("Default")
            self.save_request(
                cid,
                "GitHub Zen (Demo)",
                "GET",
                "https://api.github.com/zen",
                {"Accept": "text/plain"},
                "",
            )
            self.set_env_var("default", "base_url", "http://127.0.0.1:8000", is_secret=False)

    # ---------- Collections & Requests ----------
    def create_collection(self, name: str) -> int:
        nm = name.strip() or "Collection"
        now = datetime.now().isoformat(timespec="seconds")
        row = self.conn.execute("SELECT id FROM api_collections WHERE name = ?", (nm,)).fetchone()
        if row:
            return int(row["id"])
        cur = self.conn.execute("INSERT INTO api_collections (name, created_at) VALUES (?, ?)", (nm, now))
        self.conn.commit()
        return int(cur.lastrowid)

    def list_collections(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM api_collections ORDER BY name COLLATE NOCASE ASC").fetchall()
        return [dict(r) for r in rows]

    def save_request(
        self,
        collection_id: int,
        name: str,
        method: str,
        url: str,
        headers: dict[str, str],
        body: str,
    ) -> int:
        now = datetime.now().isoformat(timespec="seconds")
        # Never persist secret header values plaintext in saved collections if clearly Bearer tokens
        safe_headers = redact_headers(headers) if any(
            k.lower() in _SECRET_HEADER_NAMES and not v.strip().startswith("{{")
            for k, v in headers.items()
        ) else headers
        cur = self.conn.execute(
            "INSERT INTO api_requests (collection_id, name, method, url, headers_json, body, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (int(collection_id), name.strip() or url.strip()[:40], method.upper(), url.strip(), json.dumps(safe_headers), body, now),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def list_requests(self, collection_id: int | None = None) -> list[dict[str, Any]]:
        if collection_id is not None:
            rows = self.conn.execute(
                "SELECT * FROM api_requests WHERE collection_id = ? ORDER BY updated_at DESC",
                (int(collection_id),),
            ).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM api_requests ORDER BY updated_at DESC").fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            try:
                d["headers"] = json.loads(d.get("headers_json") or "{}")
            except json.JSONDecodeError:
                d["headers"] = {}
            out.append(d)
        return out

    def delete_request(self, req_id: int) -> None:
        self.conn.execute("DELETE FROM api_requests WHERE id = ?", (int(req_id),))
        self.conn.commit()

    # ---------- History (always redacted) ----------
    def record_history(self, method: str, url: str, headers: dict[str, str], resp: ApiResponse) -> None:
        now = datetime.now().isoformat(timespec="seconds")
        self.conn.execute(
            "INSERT INTO api_history (method, url, status_code, elapsed_ms, size_bytes, headers_redacted, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                method.upper(),
                redact_sensitive(url),
                int(resp.status_code),
                float(resp.elapsed_ms),
                int(resp.size_bytes),
                json.dumps(redact_headers(headers)),
                now,
            ),
        )
        self.conn.execute(
            "DELETE FROM api_history WHERE id NOT IN (SELECT id FROM api_history ORDER BY id DESC LIMIT 100)"
        )
        self.conn.commit()

    def list_history(self, limit: int = 40) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM api_history ORDER BY id DESC LIMIT ?", (int(limit),)).fetchall()
        return [dict(r) for r in rows]

    def clear_history(self) -> None:
        self.conn.execute("DELETE FROM api_history")
        self.conn.commit()

    # ---------- Environments (secret values go to OS keyring) ----------
    def list_env_names(self) -> list[str]:
        rows = self.conn.execute("SELECT DISTINCT env_name FROM api_envs ORDER BY env_name ASC").fetchall()
        names = [str(r["env_name"]) for r in rows]
        return names or ["default"]

    def set_env_var(self, env_name: str, key: str, value: str, is_secret: bool = False) -> None:
        en = env_name.strip() or "default"
        vk = key.strip()
        if not vk:
            raise ValueError("Variable key is required.")
        stored_val = ""
        if is_secret:
            svc = f"api-env:{en}:{vk}"
            ok, _msg = os_secrets.store_secret(svc, value, label=f"JCC API Secret ({en}/{vk})")
            stored_val = "[KEYRING]" if ok else "[UNAVAILABLE]"
        else:
            stored_val = value
        self.conn.execute(
            "INSERT INTO api_envs (env_name, var_key, var_value, is_secret) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(env_name, var_key) DO UPDATE SET var_value = excluded.var_value, is_secret = excluded.is_secret",
            (en, vk, stored_val, int(is_secret)),
        )
        self.conn.commit()

    def list_env_vars(self, env_name: str, include_secrets: bool = False) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM api_envs WHERE env_name = ? ORDER BY var_key ASC",
            (env_name,),
        ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            d["is_secret"] = bool(d["is_secret"])
            if d["is_secret"]:
                if include_secrets:
                    d["var_value"] = os_secrets.load_secret(f"api-env:{env_name}:{d['var_key']}") or ""
                else:
                    d["var_value"] = "[SECRET]"
            out.append(d)
        return out

    def get_env_map(self, env_name: str) -> dict[str, str]:
        return {v["var_key"]: v["var_value"] for v in self.list_env_vars(env_name, include_secrets=True)}

    def delete_env_var(self, env_name: str, key: str) -> None:
        os_secrets.clear_secret(f"api-env:{env_name}:{key}")
        self.conn.execute("DELETE FROM api_envs WHERE env_name = ? AND var_key = ?", (env_name, key))
        self.conn.commit()

    def export_collections_json(self, dest_path: str | Path) -> Path:
        """Export collections & non-secret env metadata (never exports secret values)."""
        dest = Path(dest_path).expanduser()
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": "jcc-api-studio-v1",
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "collections": [
                {
                    "name": col["name"],
                    "requests": [
                        {
                            "name": r["name"],
                            "method": r["method"],
                            "url": redact_sensitive(r["url"]),
                            "headers": redact_headers(r["headers"]),
                            "body": r["body"],
                        }
                        for r in self.list_requests(col["id"])
                    ],
                }
                for col in self.list_collections()
            ],
            "environments": {
                en: [
                    {"key": v["var_key"], "value": "[REDACTED]" if v["is_secret"] else v["var_value"], "is_secret": v["is_secret"]}
                    for v in self.list_env_vars(en, include_secrets=False)
                ]
                for en in self.list_env_names()
            },
        }
        dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        return dest
