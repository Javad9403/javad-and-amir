"""Pure-Python Project Intelligence engine (ZERO `gi` imports, cross-platform)."""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from jcc.dev_workspace import RepoStatus, discover_child_repos, inspect_folder
from jcc.git_ops import parse_github_remote

SKIP_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "target",
    "dist",
    "build",
    ".next",
    ".cache",
    ".pytest_cache",
}

EXT_TO_LANG: dict[str, str] = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".rs": "Rust",
    ".go": "Go",
    ".c": "C",
    ".h": "C/C++",
    ".cpp": "C++",
    ".ino": "Arduino",
    ".html": "HTML",
    ".css": "CSS",
    ".scss": "SCSS",
    ".sql": "SQL",
    ".sh": "Shell",
    ".ps1": "PowerShell",
    ".md": "Markdown",
    ".json": "JSON",
    ".yml": "YAML",
    ".yaml": "YAML",
    ".toml": "TOML",
}


def detect_stack(project_dir: str | Path, max_files: int = 350) -> tuple[list[str], list[str]]:
    """Detect primary programming languages and frameworks fast and safely."""
    p = Path(project_dir).expanduser()
    if not p.is_dir():
        return [], []

    lang_counts: Counter[str] = Counter()
    frameworks: list[str] = []
    seen_fw: set[str] = set()

    def add_fw(name: str) -> None:
        if name not in seen_fw:
            seen_fw.add(name)
            frameworks.append(name)

    scanned = 0
    for root, dirs, files in os.walk(p):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        # Limit traversal depth to 3 for snappy performance
        rel_depth = len(Path(root).relative_to(p).parts)
        if rel_depth > 3:
            dirs[:] = []
            continue
        for fname in files:
            scanned += 1
            if scanned > max_files:
                break
            ext = Path(fname).suffix.lower()
            if ext in EXT_TO_LANG and ext not in (".json", ".md", ".yml", ".yaml", ".toml"):
                lang_counts[EXT_TO_LANG[ext]] += 1
        if scanned > max_files:
            break

    # Manifest-based framework detection
    pkg_json = p / "package.json"
    if pkg_json.is_file():
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8", errors="ignore"))
            deps = {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}
            if "next" in deps:
                add_fw("Next.js")
            if "react" in deps:
                add_fw("React")
            if "vite" in deps:
                add_fw("Vite")
            if "tailwindcss" in deps:
                add_fw("Tailwind")
            if "typescript" in deps:
                lang_counts["TypeScript"] += 5
            if "@playwright/test" in deps or "playwright" in deps:
                add_fw("Playwright")
            if "express" in deps:
                add_fw("Express")
            if "prisma" in deps or "@prisma/client" in deps:
                add_fw("Prisma")
            if "grammy" in deps or "telegraf" in deps:
                add_fw("Telegram Bot")
        except Exception:
            pass

    for py_manifest in (p / "pyproject.toml", p / "requirements.txt"):
        if py_manifest.is_file():
            try:
                txt = py_manifest.read_text(encoding="utf-8", errors="ignore").lower()
                if "fastapi" in txt:
                    add_fw("FastAPI")
                if "flask" in txt:
                    add_fw("Flask")
                if "django" in txt:
                    add_fw("Django")
                if "aiogram" in txt or "python-telegram-bot" in txt:
                    add_fw("Telegram Bot")
                if "torch" in txt:
                    add_fw("PyTorch")
                if "scikit-learn" in txt or "sklearn" in txt:
                    add_fw("scikit-learn")
                if "pygobject" in txt or "gtk" in txt:
                    add_fw("GTK4")
                if "pytest" in txt:
                    add_fw("pytest")
            except OSError:
                pass

    if (p / "Cargo.toml").is_file():
        lang_counts["Rust"] += 5
        add_fw("Cargo")
    if (p / "go.mod").is_file():
        lang_counts["Go"] += 5
    if (p / "Dockerfile").is_file() or (p / "docker-compose.yml").is_file() or (p / "compose.yml").is_file():
        add_fw("Docker")
    if (p / ".github" / "workflows").is_dir():
        add_fw("GitHub Actions")
    if (p / "jcc").is_dir() and (p / "jcc-launcher.py").is_file():
        add_fw("GTK4/Libadwaita")

    languages = [name for name, _cnt in lang_counts.most_common(4)]
    return languages, frameworks[:6]


@dataclass
class ProjectProfile:
    name: str
    path: str
    exists: bool
    languages: list[str] = field(default_factory=list)
    frameworks: list[str] = field(default_factory=list)
    git: RepoStatus | None = None
    github_slug: str = ""
    notes: str = ""
    open_tasks: int = 0
    done_tasks: int = 0
    last_opened: str = ""
    agy_active: bool = False


def scan_project_fs(name: str, path_str: str) -> dict:
    """Thread-safe filesystem & Git scan (NO SQLite access)."""
    p = Path(path_str).expanduser().resolve()
    exists = p.is_dir()
    langs, fws = detect_stack(p) if exists else ([], [])
    git_st = inspect_folder(name, str(p)) if exists else RepoStatus(label=name, path=str(p), exists=False)
    remote_slug = ""
    if git_st.is_git:
        from jcc.git_ops import get_full_status

        full = get_full_status(p)
        remote_slug = full.github_slug
        if not remote_slug and full.remote_url:
            parsed = parse_github_remote(full.remote_url)
            if parsed:
                remote_slug = f"{parsed[0]}/{parsed[1]}"
    return {
        "name": name or p.name,
        "path": str(p),
        "exists": exists,
        "languages": langs,
        "frameworks": fws,
        "git": git_st,
        "remote_slug": remote_slug,
    }


def hydrate_project_profile(scan: dict, store, agy_active_project: str = "") -> ProjectProfile:
    """Merge a filesystem scan dict with SQLite metadata (call on main thread)."""
    p = Path(scan["path"])
    links = store.get_setting("github_links", {}) or {}
    slug = str(links.get(str(p)) or scan.get("remote_slug") or "")

    rec = store.get_project(str(p)) or {}
    notes = str(rec.get("notes") or "")
    last_opened = str(rec.get("last_opened") or "")

    store.upsert_project(
        scan["name"],
        str(p),
        languages=scan["languages"],
        frameworks=scan["frameworks"],
        github_slug=slug or None,
    )

    proj_tasks = store.list_tasks_for_project(str(p))
    open_t = sum(1 for t in proj_tasks if not t.get("done"))
    done_t = sum(1 for t in proj_tasks if t.get("done"))
    agy_on = bool(agy_active_project and Path(agy_active_project).expanduser().resolve() == p)

    return ProjectProfile(
        name=scan["name"],
        path=str(p),
        exists=scan["exists"],
        languages=scan["languages"],
        frameworks=scan["frameworks"],
        git=scan["git"],
        github_slug=slug,
        notes=notes,
        open_tasks=open_t,
        done_tasks=done_t,
        last_opened=last_opened,
        agy_active=agy_on,
    )


def build_project_profile(
    name: str,
    path_str: str,
    store,
    agy_active_project: str = "",
) -> ProjectProfile:
    return hydrate_project_profile(scan_project_fs(name, path_str), store, agy_active_project)


def sync_dev_folders_to_projects(store) -> list[tuple[str, str]]:
    """Collect tracked dev folders + immediate child git repos inside them."""
    seen: set[str] = set()
    items: list[tuple[str, str]] = []

    def add(label: str, path_str: str) -> None:
        p = str(Path(path_str).expanduser().resolve())
        if p not in seen and Path(p).is_dir():
            seen.add(p)
            items.append((label, p))

    for f in store.list_dev_folders():
        add(f["label"], f["path"])
        # Auto-discover child git repos under container folders like ~/dev
        if not (Path(f["path"]) / ".git").exists():
            for child in discover_child_repos(f["path"], max_repos=12):
                add(child.name, str(child))
    for pr in store.list_projects():
        add(pr["name"], pr["path"])
    return items
