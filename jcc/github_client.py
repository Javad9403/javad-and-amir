"""Safe GitHub authentication & API client backed by `gh` OAuth + GNOME Keyring.

Security guarantees:
- Reuses existing `gh` CLI OAuth session (`gh api`) without ever reading or displaying raw tokens.
- Optional custom OAuth token storage uses GNOME Keyring (`libsecret` / `GI Secret 1`) only — never SQLite.
- Redacts all potential tokens/headers via `redact_sensitive()`.
- Requests minimum required OAuth scopes (`repo,read:org,workflow`).
- Uses shell=False argv execution and explicit timeouts everywhere.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from jcc.antigravity import redact_sensitive
from jcc.platform import secrets as os_secrets

DEFAULT_MIN_SCOPES = "repo,read:org,workflow"
GITHUB_SECRET_SERVICE = "github-token"


def store_keyring_token(token: str) -> tuple[bool, str]:
    """Store an optional GitHub OAuth/App token securely in OS keyring."""
    ok, msg = os_secrets.store_secret(
        GITHUB_SECRET_SERVICE,
        token,
        label="Javad & Amir GitHub Token",
    )
    return ok, redact_sensitive(msg)


def load_keyring_token() -> str | None:
    return os_secrets.load_secret(GITHUB_SECRET_SERVICE)


def clear_keyring_token() -> bool:
    return os_secrets.clear_secret(GITHUB_SECRET_SERVICE)


def has_keyring_support() -> bool:
    return os_secrets.has_keyring_support()


@dataclass
class AuthInfo:
    connected: bool
    method: str  # "gh-oauth" | "keyring" | "none"
    login: str = ""
    name: str = ""
    avatar_url: str = ""
    scopes: str = ""
    message: str = ""
    gh_installed: bool = False
    keyring_available: bool = False


class GitHubClient:
    """Thread-safe GitHub REST client preferring `gh` OAuth session, with Keyring fallback."""

    def __init__(self) -> None:
        self.gh_bin = shutil.which("gh")

    def _run_gh(self, args: list[str], timeout: float = 15.0) -> tuple[bool, str, str]:
        if not self.gh_bin:
            return False, "", "GitHub CLI (`gh`) is not installed."
        try:
            res = subprocess.run(
                [self.gh_bin, *args],
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,
            )
            return res.returncode == 0, res.stdout, redact_sensitive(res.stderr.strip())
        except (OSError, subprocess.TimeoutExpired) as exc:
            return False, "", redact_sensitive(str(exc))

    def _api(
        self,
        method: str,
        endpoint: str,
        payload: dict[str, Any] | None = None,
        accept: str = "application/vnd.github+json",
        raw_text: bool = False,
        timeout: float = 15.0,
    ) -> tuple[bool, Any, str]:
        ep = endpoint.lstrip("/")
        # 1. Prefer `gh api` when available and authenticated (zero raw token exposure in Python).
        if self.gh_bin:
            cmd = [self.gh_bin, "api", "-X", method.upper(), "-H", f"Accept: {accept}", ep]
            stdin_data = None
            if payload is not None:
                cmd.extend(["--input", "-"])
                stdin_data = json.dumps(payload)
            try:
                res = subprocess.run(
                    cmd,
                    input=stdin_data,
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    shell=False,
                )
                if res.returncode == 0:
                    if raw_text:
                        return True, redact_sensitive(res.stdout), ""
                    body = res.stdout.strip()
                    if not body:
                        return True, {}, ""
                    return True, json.loads(body), ""
                err_msg = redact_sensitive((res.stderr or res.stdout).strip())
                if "auth login" not in err_msg.lower() and "not logged" not in err_msg.lower():
                    return False, None, err_msg
            except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
                return False, None, redact_sensitive(str(exc))

        # 2. Fallback: token stored inside GNOME Keyring (never plaintext files/SQLite).
        token = load_keyring_token()
        if not token:
            return False, None, "Not connected to GitHub. Click Connect to sign in via OAuth."

        url = f"https://api.github.com/{ep}"
        headers = {
            "Accept": accept,
            "Authorization": f"Bearer {token}",
            "User-Agent": "JavadCommandCenter/1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                if raw_text:
                    return True, redact_sensitive(raw), ""
                return True, (json.loads(raw) if raw.strip() else {}), ""
        except urllib.error.HTTPError as exc:
            err = redact_sensitive(exc.read().decode("utf-8", errors="replace")[:400])
            return False, None, f"HTTP {exc.code}: {err}"
        except Exception as exc:
            return False, None, redact_sensitive(str(exc))

    # ---------- Authentication ----------
    def auth_status(self) -> AuthInfo:
        kr_avail = has_keyring_support()
        gh_ok = self.gh_bin is not None
        scopes = ""
        method = "none"

        if gh_ok:
            ok, out, err = self._run_gh(["auth", "status", "-h", "github.com"], timeout=8.0)
            combined = f"{out}\n{err}"
            if ok:
                method = "gh-oauth"
                for line in combined.splitlines():
                    low = line.lower()
                    if "scopes:" in low:
                        scopes = line.split("scopes:", 1)[-1].strip()
                        break

        if method == "none" and load_keyring_token():
            method = "keyring"

        if method == "none":
            return AuthInfo(
                connected=False,
                method="none",
                gh_installed=gh_ok,
                keyring_available=kr_avail,
                message="Not connected to GitHub",
            )

        ok_u, user, err_u = self._api("GET", "user")
        if not ok_u or not isinstance(user, dict):
            return AuthInfo(
                connected=False,
                method=method,
                scopes=scopes,
                gh_installed=gh_ok,
                keyring_available=kr_avail,
                message=err_u or "Failed to verify GitHub session",
            )
        return AuthInfo(
            connected=True,
            method=method,
            login=str(user.get("login") or ""),
            name=str(user.get("name") or user.get("login") or ""),
            avatar_url=str(user.get("avatar_url") or ""),
            scopes=scopes or "keyring-scoped",
            gh_installed=gh_ok,
            keyring_available=kr_avail,
            message=f"Connected as {user.get('login')}",
        )

    def launch_oauth_login(self, terminal_cmd: str = "gnome-terminal") -> tuple[bool, str]:
        """Launch official `gh auth login --web` OAuth flow in user's terminal."""
        if not self.gh_bin:
            return False, "Install `gh` (`sudo apt install gh`) for one-click OAuth login."
        term = shutil.which(terminal_cmd) or shutil.which("gnome-terminal")
        if not term:
            return False, "No terminal emulator found to run `gh auth login --web`."
        argv = [
            term,
            "--",
            self.gh_bin,
            "auth",
            "login",
            "--hostname",
            "github.com",
            "--git-protocol",
            "https",
            "--web",
            "--scopes",
            DEFAULT_MIN_SCOPES,
        ]
        try:
            subprocess.Popen(
                argv,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                shell=False,
            )
            return True, "Opened official GitHub OAuth sign-in in terminal."
        except OSError as exc:
            return False, redact_sensitive(str(exc))

    def disconnect(self) -> tuple[bool, str]:
        """Disconnect GitHub session cleanly (clears keyring and/or gh auth)."""
        msgs: list[str] = []
        if clear_keyring_token():
            msgs.append("cleared GNOME Keyring token")
        if self.gh_bin:
            ok, _out, err = self._run_gh(["auth", "logout", "-h", "github.com"], timeout=10.0)
            if ok:
                msgs.append("logged out of gh CLI")
            elif err:
                msgs.append(err)
        if not msgs:
            return False, "No active GitHub session found."
        return True, "Disconnected: " + "; ".join(msgs)

    # ---------- Repositories ----------
    def list_repos(self, per_page: int = 50) -> tuple[bool, list[dict[str, Any]], str]:
        q = urllib.parse.urlencode({"sort": "updated", "per_page": min(100, per_page), "affiliation": "owner,collaborator,organization_member"})
        ok, data, err = self._api("GET", f"user/repos?{q}")
        if not ok or not isinstance(data, list):
            return False, [], err or "Failed to load repositories."
        return True, data, ""

    def create_repo(self, name: str, description: str = "", private: bool = True) -> tuple[bool, dict[str, Any], str]:
        name = name.strip()
        if not name:
            return False, {}, "Repository name is required."
        ok, data, err = self._api(
            "POST",
            "user/repos",
            {"name": name, "description": description.strip(), "private": bool(private), "auto_init": False},
        )
        return ok, (data if isinstance(data, dict) else {}), err

    # ---------- Issues ----------
    def list_issues(self, owner: str, repo: str, state: str = "open") -> tuple[bool, list[dict[str, Any]], str]:
        q = urllib.parse.urlencode({"state": state, "per_page": 40})
        ok, data, err = self._api("GET", f"repos/{owner}/{repo}/issues?{q}")
        if not ok or not isinstance(data, list):
            return False, [], err
        # GitHub returns PRs inside /issues — filter them out cleanly.
        issues = [item for item in data if "pull_request" not in item]
        return True, issues, ""

    def create_issue(self, owner: str, repo: str, title: str, body: str = "") -> tuple[bool, dict[str, Any], str]:
        if not title.strip():
            return False, {}, "Issue title is required."
        ok, data, err = self._api(
            "POST",
            f"repos/{owner}/{repo}/issues",
            {"title": title.strip(), "body": body.strip()},
        )
        return ok, (data if isinstance(data, dict) else {}), err

    def update_issue(
        self,
        owner: str,
        repo: str,
        number: int,
        *,
        title: str | None = None,
        body: str | None = None,
        state: str | None = None,
    ) -> tuple[bool, dict[str, Any], str]:
        payload: dict[str, Any] = {}
        if title is not None:
            payload["title"] = title.strip()
        if body is not None:
            payload["body"] = body.strip()
        if state in ("open", "closed"):
            payload["state"] = state
        ok, data, err = self._api("PATCH", f"repos/{owner}/{repo}/issues/{int(number)}", payload)
        return ok, (data if isinstance(data, dict) else {}), err

    # ---------- Pull Requests ----------
    def list_prs(self, owner: str, repo: str, state: str = "open") -> tuple[bool, list[dict[str, Any]], str]:
        q = urllib.parse.urlencode({"state": state, "per_page": 30})
        ok, data, err = self._api("GET", f"repos/{owner}/{repo}/pulls?{q}")
        if not ok or not isinstance(data, list):
            return False, [], err
        return True, data, ""

    def get_pr_details(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        ok_p, pr, _ = self._api("GET", f"repos/{owner}/{repo}/pulls/{int(number)}")
        ok_f, files, _ = self._api("GET", f"repos/{owner}/{repo}/pulls/{int(number)}/files?per_page=50")
        ok_c, comments, _ = self._api("GET", f"repos/{owner}/{repo}/issues/{int(number)}/comments?per_page=30")
        ok_r, reviews, _ = self._api("GET", f"repos/{owner}/{repo}/pulls/{int(number)}/comments?per_page=30")
        return {
            "pr": pr if ok_p and isinstance(pr, dict) else {},
            "files": files if ok_f and isinstance(files, list) else [],
            "comments": comments if ok_c and isinstance(comments, list) else [],
            "review_comments": reviews if ok_r and isinstance(reviews, list) else [],
        }

    def create_pr(self, owner: str, repo: str, title: str, head: str, base: str, body: str = "") -> tuple[bool, dict[str, Any], str]:
        if not title.strip() or not head.strip() or not base.strip():
            return False, {}, "Title, head branch, and base branch are required."
        ok, data, err = self._api(
            "POST",
            f"repos/{owner}/{repo}/pulls",
            {"title": title.strip(), "head": head.strip(), "base": base.strip(), "body": body.strip()},
        )
        return ok, (data if isinstance(data, dict) else {}), err

    def merge_pr(self, owner: str, repo: str, number: int, method: str = "squash") -> tuple[bool, dict[str, Any], str]:
        if method not in ("merge", "squash", "rebase"):
            method = "squash"
        ok, data, err = self._api(
            "PUT",
            f"repos/{owner}/{repo}/pulls/{int(number)}/merge",
            {"merge_method": method},
        )
        return ok, (data if isinstance(data, dict) else {}), err

    # ---------- GitHub Actions ----------
    def list_workflow_runs(self, owner: str, repo: str, per_page: int = 20) -> tuple[bool, list[dict[str, Any]], str]:
        ok, data, err = self._api("GET", f"repos/{owner}/{repo}/actions/runs?per_page={min(50, per_page)}")
        if not ok or not isinstance(data, dict):
            return False, [], err
        return True, list(data.get("workflow_runs") or []), ""

    def get_workflow_logs(self, owner: str, repo: str, run_id: int) -> tuple[bool, str, str]:
        if self.gh_bin:
            ok, out, err = self._run_gh(
                ["run", "view", str(int(run_id)), "--repo", f"{owner}/{repo}", "--log"],
                timeout=20.0,
            )
            if ok:
                lines = redact_sensitive(out).splitlines()
                tail = "\n".join(lines[-220:])
                return True, tail or "No log output returned.", ""
            return False, "", err or "Could not fetch workflow logs."
        return False, "", "Fetching workflow logs requires `gh` CLI."

    def rerun_failed_workflow(self, owner: str, repo: str, run_id: int) -> tuple[bool, str]:
        ok, _data, err = self._api("POST", f"repos/{owner}/{repo}/actions/runs/{int(run_id)}/rerun-failed-jobs")
        return ok, ("Triggered rerun of failed jobs." if ok else err)

    # ---------- Activity Overview ----------
    def get_recent_events(self, login: str, per_page: int = 12) -> list[dict[str, Any]]:
        if not login:
            return []
        ok, data, _ = self._api("GET", f"users/{login}/events?per_page={min(30, per_page)}")
        return data if ok and isinstance(data, list) else []
