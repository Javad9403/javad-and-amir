"""Safe subprocess application launcher (never invokes a shell)."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

from jcc.platform import os_ops


def command_exists(command: str) -> bool:
    """Return True if the executable for `command` resolves safely."""
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if not argv:
        return False
    exe = os.path.expanduser(argv[0])
    if os.path.sep in exe:
        return Path(exe).is_file() and os.access(exe, os.X_OK)
    return shutil.which(exe) is not None


def detect_editor(configured: str = "") -> str | None:
    """Pick the configured editor or the best installed editor/IDE."""
    if configured and command_exists(configured):
        return configured
    for candidate in ("code", "codium", "cursor", "zed", "gnome-text-editor", "gedit"):
        if shutil.which(candidate):
            return candidate
    return None


def launch_command(command: str, cwd: str | Path | None = None) -> tuple[bool, str]:
    """Safely launch a command string using argv tokenization (shell=False)."""
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        return False, f"Invalid command syntax: {exc}"
    if not argv:
        return False, "Empty command."

    argv[0] = os.path.expanduser(argv[0])
    resolved = argv[0] if os.path.sep in argv[0] else shutil.which(argv[0])
    if not resolved:
        return False, f"Application not found: {argv[0]}"
    argv[0] = resolved

    workdir = str(Path(cwd).expanduser()) if cwd else None
    try:
        subprocess.Popen(
            argv,
            cwd=workdir,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
        )
        return True, f"Launched {Path(argv[0]).name}"
    except OSError as exc:
        return False, f"Failed to launch: {exc}"


def open_directory(path: str | Path) -> tuple[bool, str]:
    """Open a directory in the platform file manager."""
    return os_ops.open_directory(path)


def open_terminal_in(path: str | Path, terminal_cmd: str = "") -> tuple[bool, str]:
    """Open a terminal emulator safely inside `path`."""
    return os_ops.open_terminal_in(path, terminal_cmd)
