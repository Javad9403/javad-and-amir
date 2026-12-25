"""Pure-Python Extension Architecture (ZERO `gi` imports, explicit permission manifests).

Security model:
- Every extension declares explicit permissions from ALLOWED_PERMISSIONS.
- Unknown or unrestricted permissions (e.g., '*', 'filesystem:write_all', 'shell:any') are rejected.
- External manifests are validated & inspected only — never auto-executed without explicit user opt-in.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from jcc.platform.paths import get_data_dir

EXTENSIONS_DIR = get_data_dir() / "extensions"
ALLOWED_PERMISSIONS = frozenset(
    {
        "probe:readonly",
        "filesystem:read",
        "network:outbound",
        "subprocess:allowlist",
        "ui:card",
    }
)


@dataclass
class ExtensionManifest:
    ext_id: str
    name: str
    version: str
    description: str
    permissions: list[str]
    builtin: bool = False
    status_text: str = "Not probed"
    available: bool = False
    warnings: list[str] = field(default_factory=list)


def validate_manifest(data: dict) -> tuple[ExtensionManifest | None, str]:
    """Validate an extension manifest strictly against the permission allowlist."""
    if not isinstance(data, dict):
        return None, "Manifest must be a JSON object."
    ext_id = str(data.get("id") or "").strip()
    name = str(data.get("name") or "").strip()
    version = str(data.get("version") or "0.1.0").strip()
    desc = str(data.get("description") or "").strip()
    perms = data.get("permissions")
    if not ext_id or not name:
        return None, "Manifest missing required 'id' or 'name'."
    if not isinstance(perms, list) or not all(isinstance(p, str) for p in perms):
        return None, "Manifest 'permissions' must be a list of strings."
    bad = [p for p in perms if p not in ALLOWED_PERMISSIONS]
    if bad:
        return None, f"Rejected disallowed permission(s): {', '.join(bad)}"
    return (
        ExtensionManifest(
            ext_id=ext_id,
            name=name,
            version=version,
            description=desc,
            permissions=sorted(set(perms)),
            builtin=False,
        ),
        "",
    )


def _which_list(names: tuple[str, ...]) -> list[str]:
    return [n for n in names if shutil.which(n)]


def _probe_version(binary: str, args: list[str]) -> str:
    exe = shutil.which(binary)
    if not exe:
        return ""
    try:
        res = subprocess.run([exe, *args], capture_output=True, text=True, timeout=2.5, shell=False)
        out = (res.stdout or res.stderr).strip().splitlines()
        return out[0][:80] if out else "installed"
    except (OSError, subprocess.TimeoutExpired):
        return "installed"


def _probe_docker() -> tuple[bool, str]:
    if not shutil.which("docker"):
        return False, "Docker CLI not installed"
    return True, _probe_version("docker", ["--version"])


def _probe_python_envs() -> tuple[bool, str]:
    tools = _which_list(("python3", "pip3", "pipx", "uv", "poetry"))
    venvs = 0
    dev = Path.home() / "dev"
    if dev.is_dir():
        for cand in (".venv", "venv"):
            if (dev / cand).is_dir():
                venvs += 1
        for child in dev.iterdir():
            if child.is_dir():
                for cand in (".venv", "venv"):
                    if (child / cand).is_dir():
                        venvs += 1
    return bool(tools), f"Tools: {', '.join(tools) or 'none'} · {venvs} dev venv(s)"


def _probe_editors() -> tuple[bool, str]:
    found = _which_list(("code", "codium", "cursor", "zed", "gnome-text-editor", "gedit", "nvim", "vim"))
    return bool(found), f"Found: {', '.join(found)}" if found else "No supported editor in PATH"


def _probe_databases() -> tuple[bool, str]:
    found = _which_list(("sqlite3", "psql", "mysql", "redis-cli", "mongosh"))
    return bool(found), f"Clients: {', '.join(found)}" if found else "No DB clients in PATH"


def _probe_ai_agents() -> tuple[bool, str]:
    found = _which_list(("agy", "claude-code", "aider", "hermes", "ollama"))
    return bool(found), f"Installed: {', '.join(found)}" if found else "No AI agent CLIs found"


BUILTIN_PROBES: list[tuple[ExtensionManifest, Callable[[], tuple[bool, str]]]] = [
    (
        ExtensionManifest(
            ext_id="builtin.docker",
            name="Docker Integration",
            version="1.0.0",
            description="Read-only Docker CLI availability and version probe.",
            permissions=["probe:readonly", "subprocess:allowlist", "ui:card"],
            builtin=True,
        ),
        _probe_docker,
    ),
    (
        ExtensionManifest(
            ext_id="builtin.python-envs",
            name="Python Environments",
            version="1.0.0",
            description="Detects Python tooling and local project virtual environments.",
            permissions=["probe:readonly", "filesystem:read", "ui:card"],
            builtin=True,
        ),
        _probe_python_envs,
    ),
    (
        ExtensionManifest(
            ext_id="builtin.editors",
            name="Editors & IDEs",
            version="1.0.0",
            description="Discovers installed code editors (VS Code, Codium, Cursor, Neovim, etc.).",
            permissions=["probe:readonly", "ui:card"],
            builtin=True,
        ),
        _probe_editors,
    ),
    (
        ExtensionManifest(
            ext_id="builtin.databases",
            name="Database Tools",
            version="1.0.0",
            description="Checks installed local database CLIs (sqlite3, psql, mysql, redis-cli).",
            permissions=["probe:readonly", "ui:card"],
            builtin=True,
        ),
        _probe_databases,
    ),
    (
        ExtensionManifest(
            ext_id="builtin.ai-agents",
            name="AI Coding Agents",
            version="1.0.0",
            description="Detects installed AI coding agents alongside Antigravity.",
            permissions=["probe:readonly", "ui:card"],
            builtin=True,
        ),
        _probe_ai_agents,
    ),
]


class ExtensionRegistry:
    def __init__(self, ext_dir: Path | None = None) -> None:
        self.ext_dir = Path(ext_dir) if ext_dir else EXTENSIONS_DIR
        self.ext_dir.mkdir(parents=True, exist_ok=True)

    def load_all(self, run_probes: bool = True) -> list[ExtensionManifest]:
        items: list[ExtensionManifest] = []
        for manifest, fn in BUILTIN_PROBES:
            m = ExtensionManifest(
                ext_id=manifest.ext_id,
                name=manifest.name,
                version=manifest.version,
                description=manifest.description,
                permissions=list(manifest.permissions),
                builtin=True,
            )
            if run_probes:
                try:
                    m.available, m.status_text = fn()
                except Exception as exc:
                    m.available, m.status_text = False, str(exc)
            items.append(m)

        # Validate external plugin.json manifests (never execute arbitrary code)
        for pjson in sorted(self.ext_dir.glob("*/plugin.json")):
            try:
                raw = json.loads(pjson.read_text(encoding="utf-8"))
                m, err = validate_manifest(raw)
                if m is not None:
                    m.available = True
                    m.status_text = "Manifest validated (execution disabled by default)"
                    items.append(m)
                else:
                    items.append(
                        ExtensionManifest(
                            ext_id=pjson.parent.name,
                            name=pjson.parent.name,
                            version="?",
                            description="Invalid or disallowed external manifest",
                            permissions=[],
                            available=False,
                            status_text=err,
                            warnings=[err],
                        )
                    )
            except Exception as exc:
                items.append(
                    ExtensionManifest(
                        ext_id=pjson.parent.name,
                        name=pjson.parent.name,
                        version="?",
                        description="Malformed manifest JSON",
                        permissions=[],
                        available=False,
                        status_text=str(exc),
                    )
                )
        return items
