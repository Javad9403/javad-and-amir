"""OS-level file manager, terminal, and URL openers (safe shell=False execution)."""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import urllib.parse
from pathlib import Path

from jcc.platform.paths import is_windows


def default_terminal_cmd() -> str:
    if is_windows():
        return "wt.exe" if shutil.which("wt.exe") else "powershell.exe"
    for cand in ("gnome-terminal", "kitty", "alacritty", "xterm"):
        if shutil.which(cand):
            return cand
    return "gnome-terminal"


def open_url(url: str) -> tuple[bool, str]:
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False, "Invalid URL."
    if parsed.scheme not in ("http", "https"):
        return False, f"Blocked URL scheme: {parsed.scheme}"
    if is_windows():
        try:
            os.startfile(url)  # type: ignore[attr-defined]
            return True, "Opened in browser."
        except OSError as exc:
            return False, str(exc)
    opener = shutil.which("xdg-open")
    if not opener:
        return False, "xdg-open not found."
    try:
        subprocess.Popen(
            [opener, url],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
        )
        return True, "Opened in browser."
    except OSError as exc:
        return False, str(exc)


def open_directory(path: str | Path) -> tuple[bool, str]:
    p = Path(path).expanduser()
    if not p.exists():
        return False, f"Path not found: {p}"
    if is_windows():
        try:
            os.startfile(str(p))  # type: ignore[attr-defined]
            return True, f"Opened {p.name}"
        except OSError as exc:
            return False, str(exc)
    opener = shutil.which("nautilus") or shutil.which("xdg-open")
    if not opener:
        return False, "No file manager found."
    try:
        subprocess.Popen(
            [opener, str(p)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
        )
        return True, f"Opened {p.name}"
    except OSError as exc:
        return False, str(exc)


def open_terminal_in(path: str | Path, terminal_cmd: str = "") -> tuple[bool, str]:
    p = Path(path).expanduser()
    if not p.is_dir():
        return False, f"Folder not found: {p}"
    cmd_str = terminal_cmd.strip() or default_terminal_cmd()
    try:
        base = shlex.split(cmd_str)
    except ValueError:
        base = [default_terminal_cmd()]
    exe = shutil.which(base[0]) or shutil.which(default_terminal_cmd())
    if not exe:
        return False, "No terminal emulator found."
    name = Path(exe).name.lower()
    if name == "gnome-terminal":
        argv = [exe, f"--working-directory={p}"]
    elif name == "kitty":
        argv = [exe, "--directory", str(p)]
    elif name == "alacritty":
        argv = [exe, "--working-directory", str(p)]
    elif name == "wt.exe":
        argv = [exe, "-d", str(p)]
    else:
        argv = [exe]
    try:
        subprocess.Popen(
            argv,
            cwd=str(p),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
            shell=False,
        )
        return True, f"Terminal opened in {p.name}"
    except OSError as exc:
        return False, str(exc)
