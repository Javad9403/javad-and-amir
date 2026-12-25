"""Safe local Git operations module (shell=False, never silently overwrites changes)."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from jcc.antigravity import redact_sensitive

_GH_HTTPS_RE = re.compile(r"^https://github\.com/([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", re.IGNORECASE)
_GH_SSH_RE = re.compile(r"^git@github\.com:([^/\s]+)/([^/\s]+?)(?:\.git)?$", re.IGNORECASE)
_SAFE_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/\-]{1,100}$")


def parse_github_remote(url: str) -> tuple[str, str] | None:
    """Extract (owner, repo) from a GitHub HTTPS or SSH remote URL."""
    u = url.strip()
    m = _GH_HTTPS_RE.match(u) or _GH_SSH_RE.match(u)
    if m:
        return m.group(1), m.group(2)
    return None


def _run_git(repo_path: Path, args: list[str], timeout: float = 15.0) -> tuple[bool, str, str]:
    git_bin = shutil.which("git")
    if not git_bin:
        return False, "", "Git is not installed."
    try:
        res = subprocess.run(
            [git_bin, "-C", str(repo_path), *args],
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        return res.returncode == 0, res.stdout, redact_sensitive(res.stderr.strip())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, "", redact_sensitive(str(exc))


@dataclass
class GitFileEntry:
    code: str  # M, A, D, R, ??
    path: str
    staged: bool
    unstaged: bool


@dataclass
class GitFullStatus:
    is_git: bool = False
    exists: bool = False
    branch: str = ""
    upstream: str = ""
    ahead: int = 0
    behind: int = 0
    remote_url: str = ""
    github_slug: str = ""  # owner/repo
    files: list[GitFileEntry] = field(default_factory=list)
    branches: list[str] = field(default_factory=list)
    error: str = ""


def get_full_status(repo_path: str | Path) -> GitFullStatus:
    p = Path(repo_path).expanduser()
    if not p.is_dir():
        return GitFullStatus(exists=False, error="Directory does not exist.")
    ok, inside, _ = _run_git(p, ["rev-parse", "--is-inside-work-tree"], timeout=4.0)
    if not ok or inside.strip() != "true":
        return GitFullStatus(exists=True, is_git=False)

    _, br_out, _ = _run_git(p, ["rev-parse", "--abbrev-ref", "HEAD"], timeout=4.0)
    branch = br_out.strip() or "HEAD"

    _, up_out, _ = _run_git(p, ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"], timeout=4.0)
    upstream = up_out.strip()

    ahead = behind = 0
    if upstream:
        ok_ab, ab_out, _ = _run_git(p, ["rev-list", "--left-right", "--count", "@{upstream}...HEAD"], timeout=4.0)
        if ok_ab and ab_out.strip():
            parts = ab_out.strip().split()
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                behind, ahead = int(parts[0]), int(parts[1])

    _, rem_out, _ = _run_git(p, ["remote", "get-url", "origin"], timeout=4.0)
    remote_url = rem_out.strip()
    parsed = parse_github_remote(remote_url) if remote_url else None
    slug = f"{parsed[0]}/{parsed[1]}" if parsed else ""

    files: list[GitFileEntry] = []
    ok_st, st_out, _ = _run_git(p, ["status", "--porcelain=v1"], timeout=5.0)
    if ok_st and st_out:
        for line in st_out.splitlines():
            if len(line) < 4:
                continue
            x, y = line[0], line[1]
            rel = line[3:].strip()
            if x == "?" and y == "?":
                files.append(GitFileEntry(code="??", path=rel, staged=False, unstaged=True))
            else:
                code = (x if x != " " else y).strip() or "M"
                files.append(GitFileEntry(code=code, path=rel, staged=(x != " "), unstaged=(y != " ")))

    _, brs_out, _ = _run_git(p, ["branch", "--format=%(refname:short)"], timeout=4.0)
    branches = [ln.strip() for ln in brs_out.splitlines() if ln.strip()]

    return GitFullStatus(
        is_git=True,
        exists=True,
        branch=branch,
        upstream=upstream,
        ahead=ahead,
        behind=behind,
        remote_url=remote_url,
        github_slug=slug,
        files=files,
        branches=branches,
    )


def get_commit_log(repo_path: str | Path, limit: int = 25) -> list[dict[str, str]]:
    p = Path(repo_path).expanduser()
    ok, out, _ = _run_git(
        p,
        ["log", f"-n{int(limit)}", "--pretty=format:%H%x1f%h%x1f%an%x1f%cr%x1f%s"],
        timeout=5.0,
    )
    if not ok or not out:
        return []
    commits: list[dict[str, str]] = []
    for line in out.splitlines():
        parts = line.split("\x1f")
        if len(parts) == 5:
            commits.append(
                {"hash": parts[0], "short": parts[1], "author": parts[2], "when": parts[3], "subject": parts[4]}
            )
    return commits


def get_diff(repo_path: str | Path, file_path: str | None = None, commit_hash: str | None = None, staged: bool = False) -> str:
    p = Path(repo_path).expanduser()
    if commit_hash:
        ok, out, err = _run_git(p, ["show", "--stat", "--patch", "--no-color", commit_hash], timeout=8.0)
        return out if ok else err
    args = ["diff", "--no-color"]
    if staged:
        args.append("--cached")
    if file_path:
        args.extend(["--", file_path])
    ok, out, err = _run_git(p, args, timeout=8.0)
    if ok and not out.strip() and file_path:
        # Show untracked file preview safely if applicable
        target = (p / file_path).resolve()
        try:
            if target.is_file() and str(target).startswith(str(p.resolve())):
                content = target.read_text(encoding="utf-8", errors="replace")[:8000]
                return f"--- /dev/null\n+++ b/{file_path}\n(untracked file preview)\n\n{content}"
        except OSError:
            pass
    return out if ok else err


def commit_selected(repo_path: str | Path, message: str, paths: list[str]) -> tuple[bool, str]:
    """Stage ONLY explicitly reviewed/selected files and commit safely."""
    msg = message.strip()
    if not msg:
        return False, "Commit message cannot be empty."
    if not paths:
        return False, "Select at least one reviewed file to commit."
    p = Path(repo_path).expanduser()
    ok_add, _o, err_add = _run_git(p, ["add", "--", *paths], timeout=10.0)
    if not ok_add:
        return False, f"git add failed: {err_add}"
    ok_c, out_c, err_c = _run_git(p, ["commit", "-m", msg], timeout=10.0)
    if not ok_c:
        return False, err_c or out_c or "git commit failed."
    return True, out_c.splitlines()[0].strip() if out_c else "Committed changes."


def fetch(repo_path: str | Path) -> tuple[bool, str]:
    ok, out, err = _run_git(Path(repo_path).expanduser(), ["fetch", "--prune"], timeout=30.0)
    return ok, (err or out or "Fetched remote updates.")


def pull_safe(repo_path: str | Path) -> tuple[bool, str]:
    """Pull using --ff-only so local changes are never silently overwritten or merged."""
    ok, out, err = _run_git(Path(repo_path).expanduser(), ["pull", "--ff-only"], timeout=30.0)
    if ok:
        return True, out.strip() or "Already up to date."
    return False, f"Fast-forward pull stopped safely (no local changes overwritten): {err or out}"


def push(repo_path: str | Path) -> tuple[bool, str]:
    p = Path(repo_path).expanduser()
    st = get_full_status(p)
    args = ["push"] if st.upstream else ["push", "-u", "origin", st.branch]
    ok, out, err = _run_git(p, args, timeout=35.0)
    return ok, (out.strip() or err or "Pushed to remote.")


def create_branch(repo_path: str | Path, name: str, checkout: bool = True) -> tuple[bool, str]:
    br = name.strip()
    if not _SAFE_BRANCH_RE.match(br) or ".." in br or br.startswith("-"):
        return False, "Invalid branch name."
    args = ["checkout", "-b", br] if checkout else ["branch", br]
    ok, out, err = _run_git(Path(repo_path).expanduser(), args, timeout=8.0)
    return ok, (f"Created branch '{br}'." if ok else (err or out))


def switch_branch(repo_path: str | Path, name: str) -> tuple[bool, str]:
    p = Path(repo_path).expanduser()
    br = name.strip()
    if not _SAFE_BRANCH_RE.match(br) or ".." in br or br.startswith("-"):
        return False, "Invalid branch name."
    st = get_full_status(p)
    if any(not f.code == "??" for f in st.files):
        return False, "Working tree has uncommitted changes. Commit or stash before switching branches."
    ok, out, err = _run_git(p, ["switch", br], timeout=8.0)
    return ok, (f"Switched to '{br}'." if ok else (err or out))


def delete_branch(repo_path: str | Path, name: str, force: bool = False) -> tuple[bool, str]:
    p = Path(repo_path).expanduser()
    br = name.strip()
    st = get_full_status(p)
    if br == st.branch:
        return False, "Cannot delete the currently checked-out branch."
    flag = "-D" if force else "-d"
    ok, out, err = _run_git(p, ["branch", flag, br], timeout=8.0)
    return ok, (f"Deleted branch '{br}'." if ok else (err or out))


def clone_repo(clone_url: str, dest_parent: str | Path) -> tuple[bool, str, Path | None]:
    if not parse_github_remote(clone_url):
        return False, "Only valid GitHub HTTPS/SSH URLs are allowed.", None
    git_bin = shutil.which("git")
    if not git_bin:
        return False, "Git is not installed.", None
    parent = Path(dest_parent).expanduser().resolve()
    parent.mkdir(parents=True, exist_ok=True)
    parsed = parse_github_remote(clone_url)
    assert parsed is not None
    dest = parent / parsed[1]
    if dest.exists():
        return False, f"Destination already exists: {dest}", None
    try:
        res = subprocess.run(
            [git_bin, "clone", "--", clone_url, str(dest)],
            capture_output=True,
            text=True,
            timeout=120.0,
            shell=False,
        )
        if res.returncode == 0:
            return True, f"Cloned to {dest}", dest
        return False, redact_sensitive((res.stderr or res.stdout).strip()), None
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, redact_sensitive(str(exc)), None


def link_remote_origin(repo_path: str | Path, remote_url: str) -> tuple[bool, str]:
    if not parse_github_remote(remote_url):
        return False, "Invalid GitHub URL."
    p = Path(repo_path).expanduser()
    st = get_full_status(p)
    if not st.is_git:
        ok_init, _, err_init = _run_git(p, ["init"], timeout=6.0)
        if not ok_init:
            return False, f"git init failed: {err_init}"
    args = ["remote", "set-url", "origin", remote_url] if st.remote_url else ["remote", "add", "origin", remote_url]
    ok, _o, err = _run_git(p, args, timeout=6.0)
    return ok, (f"Linked origin to {remote_url}" if ok else err)
