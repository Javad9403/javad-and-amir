"""Safe Antigravity CLI & local Hub Web UI integration backend.

Security guarantees:
- Never disables Antigravity's permission system (never passes --dangerously-skip-permissions).
- Never exposes auth tokens, API keys, cookies, or bearer headers in UI or logs.
- Strictly validates loopback-only URLs (127.0.0.1 / localhost) for WebView embedding.
- Never spawns duplicate hub instances when a port is already listening.
- Never terminates external Antigravity sessions it did not start.
- Uses shell=False argv execution everywhere.
"""

from __future__ import annotations

import os
import re
import shutil
import signal
import socket
import subprocess
import threading
import time
import urllib.parse
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

# Aggressively redact potential credentials or tokens from logs/URLs before display.
_REDACT_PATTERNS = [
    re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s,;\"']+"),
    re.compile(r"(?i)(bearer\s+)[a-z0-9._\-]{12,}"),
    re.compile(r"(?i)((?:access_token|auth_token|id_token|refresh_token|api[_-]?key|secret|password|session[_-]?token|cookie|token)\s*[:=]\s*[\"']?)[^\s&;,\"']+"),
    re.compile(r"([?&](?:token|auth|key|code|secret|sig|session)=)[^&#\s]+", re.IGNORECASE),
    re.compile(r"\b(ya29\.[A-Za-z0-9_\-]{12,})\b"),
    re.compile(r"\b(AIza[0-9A-Za-z_\-]{20,})\b"),
]


def redact_sensitive(text: str) -> str:
    """Redact authentication tokens, keys, and cookies from any displayed text."""
    out = text
    for pat in _REDACT_PATTERNS:
        if pat.groups >= 1 and pat.pattern.startswith(r"\b("):
            out = pat.sub("[REDACTED]", out)
        else:
            out = pat.sub(r"\1[REDACTED]", out)
    return out


def is_safe_local_url(url: str) -> bool:
    """Allow only loopback HTTP URLs (prevents remote origins inside embedded WebView)."""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def check_webkit6_available() -> bool:
    try:
        import gi

        gi.require_version("WebKit", "6.0")
        from gi.repository import WebKit  # noqa: F401

        return True
    except Exception:
        return False


def check_vte_available() -> bool:
    try:
        import gi

        gi.require_version("Vte", "3.91")
        from gi.repository import Vte  # noqa: F401

        return True
    except Exception:
        return False


def is_port_listening(port: int, host: str = "127.0.0.1", timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


@dataclass
class AgyProbe:
    binary: str | None
    version: str
    supports_hub: bool
    supports_hub_port: bool
    webkit6_available: bool
    vte_available: bool
    server_status: str
    existing_cli_count: int


def _run_readonly(argv: list[str], timeout: float = 4.0) -> tuple[bool, str]:
    try:
        res = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
        )
        out = (res.stdout or "") + (res.stderr or "")
        return res.returncode == 0, redact_sensitive(out.strip())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, redact_sensitive(str(exc))


def count_existing_agy_processes() -> int:
    """Count running `agy` CLI processes cross-platform via psutil."""
    try:
        import psutil

        count = 0
        for p in psutil.process_iter(["name"]):
            try:
                name = str(p.info.get("name") or "").lower()
                if name in ("agy", "agy.exe"):
                    count += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return count
    except Exception:
        return 0


def probe_agy(check_server: bool = True) -> AgyProbe:
    """Inspect installed Antigravity CLI capabilities & optional GTK4 embed libraries."""
    binary = shutil.which("agy")
    if not binary:
        fallback = Path.home() / ".local" / "bin" / "agy"
        if fallback.is_file() and os.access(fallback, os.X_OK):
            binary = str(fallback)

    version = "Not installed"
    supports_hub = False
    supports_hub_port = False
    server_status = "Unavailable"

    if binary:
        ok_v, out_v = _run_readonly([binary, "--version"])
        if ok_v and out_v:
            version = out_v.splitlines()[0].strip()
        ok_h, out_h = _run_readonly([binary, "--help"])
        if ok_h or out_h:
            supports_hub = "--hub" in out_h
            supports_hub_port = "--hub-port" in out_h
        if check_server:
            _ok_s, out_s = _run_readonly([binary, "server", "status"], timeout=3.0)
            server_status = out_s.splitlines()[0].strip() if out_s else "Unknown"

    return AgyProbe(
        binary=binary,
        version=version,
        supports_hub=supports_hub,
        supports_hub_port=supports_hub_port,
        webkit6_available=check_webkit6_available(),
        vte_available=check_vte_available(),
        server_status=server_status,
        existing_cli_count=count_existing_agy_processes(),
    )


@dataclass
class HubStatus:
    state: str  # "offline" | "starting" | "online_managed" | "online_external" | "error"
    url: str
    port: int
    pid: int | None
    project_dir: str
    managed: bool
    message: str = ""


class AntigravityManager:
    """Manages at most one JCC-owned `agy --hub` process cleanly and safely."""

    def __init__(self, default_port: int = 4400) -> None:
        self.default_port = int(default_port)
        self._proc: subprocess.Popen[str] | None = None
        self._managed_port: int | None = None
        self._project_dir: str = ""
        self._started_at: float = 0.0
        self._logs: deque[str] = deque(maxlen=400)
        self._lock = threading.Lock()
        self._last_error: str = ""

    def _append_log(self, line: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        clean = redact_sensitive(line.rstrip("\r\n"))
        if not clean:
            return
        with self._lock:
            self._logs.append(f"[{ts}] {clean}")

    def get_logs(self) -> list[str]:
        with self._lock:
            return list(self._logs)

    def clear_logs(self) -> None:
        with self._lock:
            self._logs.clear()

    def _reap_if_exited(self) -> None:
        if self._proc is not None and self._proc.poll() is not None:
            rc = self._proc.returncode
            self._append_log(f"Hub process exited (code {rc}).")
            self._proc = None
            self._managed_port = None

    def status(self, port: int | None = None) -> HubStatus:
        target_port = int(port or self._managed_port or self.default_port)
        self._reap_if_exited()

        if self._proc is not None and self._managed_port is not None:
            p = self._managed_port
            url = f"http://127.0.0.1:{p}"
            if is_port_listening(p):
                return HubStatus(
                    state="online_managed",
                    url=url,
                    port=p,
                    pid=self._proc.pid,
                    project_dir=self._project_dir,
                    managed=True,
                    message=f"Hub active on {url} (PID {self._proc.pid})",
                )
            return HubStatus(
                state="starting",
                url=url,
                port=p,
                pid=self._proc.pid,
                project_dir=self._project_dir,
                managed=True,
                message=f"Starting Hub on port {p}…",
            )

        if is_port_listening(target_port):
            url = f"http://127.0.0.1:{target_port}"
            return HubStatus(
                state="online_external",
                url=url,
                port=target_port,
                pid=None,
                project_dir=self._project_dir,
                managed=False,
                message=f"Attached to existing Hub on {url} (external session)",
            )

        if self._last_error:
            return HubStatus(
                state="error",
                url="",
                port=target_port,
                pid=None,
                project_dir=self._project_dir,
                managed=False,
                message=self._last_error,
            )

        return HubStatus(
            state="offline",
            url="",
            port=target_port,
            pid=None,
            project_dir=self._project_dir,
            managed=False,
            message="Hub is stopped",
        )

    def start_hub(
        self,
        project_dir: str | Path,
        port: int | None = None,
        on_ready: Callable[[HubStatus], None] | None = None,
    ) -> tuple[bool, str]:
        """Start `agy --hub` scoped strictly to `project_dir`, unless already running."""
        probe = probe_agy(check_server=False)
        if not probe.binary:
            msg = "Antigravity CLI (`agy`) not found in PATH."
            self._last_error = msg
            return False, msg
        if not probe.supports_hub:
            msg = f"Installed agy ({probe.version}) does not support --hub mode (requires >= 1.6.0)."
            self._last_error = msg
            return False, msg

        target_port = int(port or self.default_port)
        if not (1024 <= target_port <= 65535):
            return False, "Hub port must be between 1024 and 65535."

        proj = Path(project_dir).expanduser().resolve()
        if not proj.is_dir():
            return False, f"Project directory does not exist: {proj}"

        self._reap_if_exited()
        # Prevent spawning duplicate hub servers.
        if self._proc is not None:
            return True, f"Managed Hub is already running on port {self._managed_port}."
        if is_port_listening(target_port):
            self._project_dir = str(proj)
            self._last_error = ""
            msg = f"Existing Hub detected on http://127.0.0.1:{target_port} — attached safely."
            self._append_log(msg)
            if on_ready is not None:
                on_ready(self.status(target_port))
            return True, msg

        argv = [probe.binary, "--hub"]
        if probe.supports_hub_port:
            argv.extend(["--hub-port", str(target_port)])
        argv.extend(["--add-dir", str(proj)])

        self._last_error = ""
        self._project_dir = str(proj)
        self._managed_port = target_port
        self._started_at = time.monotonic()
        self._append_log(f"Launching: agy --hub --hub-port {target_port} --add-dir {proj}")

        try:
            proc = subprocess.Popen(
                argv,
                cwd=str(proj),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                start_new_session=True,
                shell=False,
            )
        except OSError as exc:
            self._managed_port = None
            self._last_error = f"Failed to start Hub: {exc}"
            self._append_log(self._last_error)
            return False, self._last_error

        self._proc = proc

        def read_output() -> None:
            assert proc.stdout is not None
            try:
                for line in proc.stdout:
                    self._append_log(line)
            except Exception:
                pass

        threading.Thread(target=read_output, daemon=True).start()

        if on_ready is not None:
            def wait_ready() -> None:
                deadline = time.monotonic() + 20.0
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        break
                    if is_port_listening(target_port):
                        on_ready(self.status(target_port))
                        return
                    time.sleep(0.35)
                on_ready(self.status(target_port))

            threading.Thread(target=wait_ready, daemon=True).start()

        return True, f"Starting Antigravity Hub on port {target_port}…"

    def stop_hub(self) -> tuple[bool, str]:
        """Gracefully stop ONLY the Hub process owned by this manager."""
        self._reap_if_exited()
        if self._proc is None:
            return False, "No JCC-managed Hub process to stop (external sessions are untouched)."

        proc = self._proc
        self._append_log(f"Stopping managed Hub (PID {proc.pid})…")
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
            try:
                proc.wait(timeout=4.0)
            except subprocess.TimeoutExpired:
                os.killpg(pgid, signal.SIGKILL)
                proc.wait(timeout=2.0)
        except ProcessLookupError:
            pass
        except OSError as exc:
            return False, f"Failed to stop Hub: {exc}"
        finally:
            self._proc = None
            self._managed_port = None
            self._append_log("Managed Hub stopped.")

        return True, "Managed Hub stopped."

    def build_cli_argv(self, project_dir: str | Path) -> list[str] | None:
        """Build safe argv for launching interactive `agy` CLI in `project_dir`."""
        probe = probe_agy(check_server=False)
        if not probe.binary:
            return None
        proj = Path(project_dir).expanduser().resolve()
        if not proj.is_dir():
            return None
        return [probe.binary, "--add-dir", str(proj)]
