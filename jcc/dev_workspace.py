"""Development workspace scanner: safe read-only git status (shell=False)."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class RepoStatus:
    label: str
    path: str
    exists: bool
    is_git: bool = False
    branch: str = ""
    dirty_count: int = 0
    untracked_count: int = 0
    ahead: int = 0
    behind: int = 0
    last_commit: str = ""
    last_commit_rel: str = ""


def _git(repo_path: Path, args: list[str], timeout: float = 2.0) -> tuple[bool, str]:
    git_bin = shutil.which("git")
    if not git_bin:
        return False, ""
    try:
        res = subprocess.run(
            [git_bin, "-C", str(repo_path), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        return res.returncode == 0, res.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return False, ""


def inspect_folder(label: str, path_str: str) -> RepoStatus:
    p = Path(path_str).expanduser()
    if not p.is_dir():
        return RepoStatus(label=label, path=str(p), exists=False)

    ok_git, inside = _git(p, ["rev-parse", "--is-inside-work-tree"])
    if not ok_git or inside != "true":
        return RepoStatus(label=label, path=str(p), exists=True, is_git=False)

    _, branch = _git(p, ["rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch or "HEAD"

    dirty = 0
    untracked = 0
    ok_stat, stat_out = _git(p, ["status", "--porcelain"])
    if ok_stat and stat_out:
        for line in stat_out.splitlines():
            if line.startswith("??"):
                untracked += 1
            else:
                dirty += 1

    ahead = 0
    behind = 0
    ok_ab, ab_out = _git(p, ["rev-list", "--left-right", "--count", "@{upstream}...HEAD"])
    if ok_ab and ab_out:
        parts = ab_out.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            behind, ahead = int(parts[0]), int(parts[1])

    _, log_out = _git(p, ["log", "-1", "--pretty=format:%s%x1f%cr"])
    last_msg, last_rel = "", ""
    if "\x1f" in log_out:
        last_msg, last_rel = log_out.split("\x1f", 1)

    return RepoStatus(
        label=label,
        path=str(p),
        exists=True,
        is_git=True,
        branch=branch,
        dirty_count=dirty,
        untracked_count=untracked,
        ahead=ahead,
        behind=behind,
        last_commit=last_msg,
        last_commit_rel=last_rel,
    )


def list_changed_files(repo_path: str | Path, limit: int = 30) -> list[tuple[str, str]]:
    """Return [(status_code, relative_path), ...] safely via git status --porcelain."""
    p = Path(repo_path).expanduser()
    if not p.is_dir():
        return []
    ok, out = _git(p, ["status", "--porcelain"])
    if not ok or not out:
        return []
    files: list[tuple[str, str]] = []
    for line in out.splitlines()[:limit]:
        if len(line) >= 4:
            code = line[:2].strip() or "?"
            rel = line[3:].strip()
            files.append((code, rel))
    return files


def discover_child_repos(parent_dir: str | Path, max_repos: int = 8) -> list[Path]:
    """Find immediate child git repositories inside a workspace folder."""
    p = Path(parent_dir).expanduser()
    if not p.is_dir():
        return []
    found: list[Path] = []
    try:
        for child in sorted(p.iterdir()):
            if child.is_dir() and not child.name.startswith(".") and (child / ".git").exists():
                found.append(child)
                if len(found) >= max_repos:
                    break
    except OSError:
        pass
    return found
