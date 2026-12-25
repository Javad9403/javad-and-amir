"""Pure-Python Supabase Auth & PostgREST client for J&A Workspace (ZERO `gi` imports).

Security guarantees:
- Never hardcodes credentials or URLs.
- Stores access & refresh tokens exclusively in OS keyring (`jcc.platform.secrets`).
- Enforces HTTPS for remote Supabase endpoints (allows loopback for local self-hosted dev).
- Uses optimistic concurrency (`version=eq.<n>`) when updating shared notes to prevent silent overwrites.
- Redacts tokens from all error messages.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from jcc.antigravity import redact_sensitive
from jcc.platform import secrets as os_secrets

ACCESS_KEY = "supabase-access-token"
REFRESH_KEY = "supabase-refresh-token"


def _is_valid_supabase_url(url: str) -> bool:
    try:
        p = urllib.parse.urlparse(url.strip())
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    if p.scheme == "https" and host:
        return True
    if p.scheme == "http" and host in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def validate_supabase_url(url: str) -> tuple[bool, str]:
    if not url.strip():
        return False, "Supabase URL cannot be empty."
    if not _is_valid_supabase_url(url):
        return False, "Use https:// for remote Supabase URLs (or http://localhost for local dev)."
    return True, "Valid Supabase URL."


@dataclass
class SupabaseSession:
    connected: bool
    user_id: str = ""
    email: str = ""
    display_name: str = ""
    expires_at: float = 0.0
    message: str = ""


class SupabaseClient:
    """Lightweight stdlib Supabase client supporting Auth, RBAC REST API, and conflict-safe updates."""

    def __init__(self, url: str = "", anon_key: str = "") -> None:
        self.url = url.strip().rstrip("/")
        self.anon_key = anon_key.strip()

    def is_configured(self) -> bool:
        return bool(self.url and self.anon_key and _is_valid_supabase_url(self.url))

    def _opener_for(self, target_url: str):
        host = (urllib.parse.urlparse(target_url).hostname or "").lower()
        if host in ("127.0.0.1", "localhost", "::1"):
            return urllib.request.build_opener(urllib.request.ProxyHandler({}))
        return urllib.request.build_opener()

    def _request(
        self,
        method: str,
        path: str,
        *,
        payload: dict[str, Any] | list[Any] | None = None,
        bearer: str | None = None,
        extra_headers: dict[str, str] | None = None,
        timeout: float = 12.0,
    ) -> tuple[bool, Any, str]:
        if not self.is_configured():
            return False, None, "Supabase URL & anon key not configured."
        full_url = f"{self.url}/{path.lstrip('/')}"
        headers = {
            "apikey": self.anon_key,
            "Content-Type": "application/json",
            "User-Agent": "JavadAndAmir/2.0",
        }
        tok = bearer if bearer is not None else os_secrets.load_secret(ACCESS_KEY)
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        if extra_headers:
            headers.update(extra_headers)
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(full_url, data=data, headers=headers, method=method.upper())
        try:
            with self._opener_for(full_url).open(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return True, (json.loads(raw) if raw.strip() else {}), ""
        except urllib.error.HTTPError as exc:
            err = redact_sensitive(exc.read().decode("utf-8", errors="replace")[:350])
            return False, None, f"HTTP {exc.code}: {err}"
        except Exception as exc:
            return False, None, redact_sensitive(str(exc))

    # ---------- Authentication ----------
    def sign_in(self, email: str, password: str) -> tuple[bool, SupabaseSession, str]:
        ok, data, err = self._request(
            "POST",
            "auth/v1/token?grant_type=password",
            payload={"email": email.strip(), "password": password},
            bearer="",
        )
        if not ok or not isinstance(data, dict) or not data.get("access_token"):
            return False, SupabaseSession(False, message=err or "Sign-in failed"), err or "Sign-in failed"
        os_secrets.store_secret(ACCESS_KEY, str(data["access_token"]), "Javad & Amir Supabase Session")
        if data.get("refresh_token"):
            os_secrets.store_secret(REFRESH_KEY, str(data["refresh_token"]), "Javad & Amir Supabase Refresh")
        user = data.get("user") or {}
        sess = SupabaseSession(
            connected=True,
            user_id=str(user.get("id") or ""),
            email=str(user.get("email") or email),
            display_name=str((user.get("user_metadata") or {}).get("display_name") or email.split("@")[0]),
            expires_at=time.time() + float(data.get("expires_in") or 3600),
            message="Signed in",
        )
        return True, sess, "Signed in to J&A Workspace"

    def sign_up(self, email: str, password: str, display_name: str) -> tuple[bool, str]:
        ok, _data, err = self._request(
            "POST",
            "auth/v1/signup",
            payload={
                "email": email.strip(),
                "password": password,
                "data": {"display_name": display_name.strip()},
            },
            bearer="",
        )
        return ok, ("Account created — check your email or sign in." if ok else err)

    def sign_out(self) -> tuple[bool, str]:
        self._request("POST", "auth/v1/logout")
        os_secrets.clear_secret(ACCESS_KEY)
        os_secrets.clear_secret(REFRESH_KEY)
        return True, "Signed out of J&A Workspace."

    def get_session(self) -> SupabaseSession:
        if not self.is_configured():
            return SupabaseSession(False, message="Offline mode — configure Supabase in Settings")
        tok = os_secrets.load_secret(ACCESS_KEY)
        if not tok:
            return SupabaseSession(False, message="Not signed in")
        ok, user, err = self._request("GET", "auth/v1/user", bearer=tok)
        if not ok or not isinstance(user, dict) or not user.get("id"):
            return SupabaseSession(False, message=err or "Session expired")
        return SupabaseSession(
            connected=True,
            user_id=str(user["id"]),
            email=str(user.get("email") or ""),
            display_name=str((user.get("user_metadata") or {}).get("display_name") or str(user.get("email") or "").split("@")[0]),
            message="Online",
        )

    # ---------- Shared Workspace REST operations ----------
    def list_workspaces(self) -> tuple[bool, list[dict[str, Any]], str]:
        ok, data, err = self._request("GET", "rest/v1/workspaces?select=*&order=created_at.asc")
        return ok, (data if ok and isinstance(data, list) else []), err

    def list_shared_projects(self, workspace_id: str) -> tuple[bool, list[dict[str, Any]], str]:
        q = urllib.parse.urlencode({"workspace_id": f"eq.{workspace_id}", "select": "*", "order": "updated_at.desc"})
        ok, data, err = self._request("GET", f"rest/v1/shared_projects?{q}")
        return ok, (data if ok and isinstance(data, list) else []), err

    def list_shared_tasks(self, workspace_id: str) -> tuple[bool, list[dict[str, Any]], str]:
        q = urllib.parse.urlencode({"workspace_id": f"eq.{workspace_id}", "select": "*", "order": "updated_at.desc"})
        ok, data, err = self._request("GET", f"rest/v1/shared_tasks?{q}")
        return ok, (data if ok and isinstance(data, list) else []), err

    def create_shared_task(self, payload: dict[str, Any]) -> tuple[bool, dict[str, Any], str]:
        ok, data, err = self._request(
            "POST",
            "rest/v1/shared_tasks",
            payload=payload,
            extra_headers={"Prefer": "return=representation"},
        )
        row = data[0] if ok and isinstance(data, list) and data else {}
        return ok, row, err

    def update_task_status(self, task_id: str, status: str) -> tuple[bool, str]:
        if status not in ("backlog", "todo", "in_progress", "review", "done"):
            return False, "Invalid status."
        ok, _d, err = self._request("PATCH", f"rest/v1/shared_tasks?id=eq.{task_id}", payload={"status": status})
        return ok, ("Updated task." if ok else err)

    def update_shared_note_safe(
        self,
        note_id: str,
        expected_version: int,
        content: str,
        updated_by: str,
    ) -> tuple[bool, bool, str]:
        """Optimistic concurrency update. Returns (ok, conflict, message)."""
        q = f"rest/v1/shared_notes?id=eq.{note_id}&version=eq.{int(expected_version)}"
        ok, data, err = self._request(
            "PATCH",
            q,
            payload={"content": content, "updated_by": updated_by},
            extra_headers={"Prefer": "return=representation"},
        )
        if not ok:
            return False, False, err
        if isinstance(data, list) and len(data) == 0:
            return False, True, "Conflict detected: another collaborator edited this note. Reload to compare versions."
        return True, False, "Note saved & synced."
