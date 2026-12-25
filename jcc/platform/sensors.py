"""Hardware sensor adapter (Linux sysfs active + pure psutil fallback)."""

from __future__ import annotations

from pathlib import Path

import psutil


def discover_hwmon_temps() -> tuple[Path | None, Path | None]:
    """Discover CPU and GPU temperature sysfs files on Linux."""
    cpu_p: Path | None = None
    gpu_p: Path | None = None
    fallback_p: Path | None = None
    hwmon = Path("/sys/class/hwmon")
    if not hwmon.is_dir():
        return None, None
    for entry in sorted(hwmon.iterdir()):
        name_file = entry / "name"
        temp_file = entry / "temp1_input"
        if not name_file.is_file() or not temp_file.is_file():
            continue
        try:
            name = name_file.read_text(encoding="utf-8").strip().lower()
        except OSError:
            continue
        if name in ("k10temp", "coretemp", "zenpower", "cpu_thermal") and cpu_p is None:
            cpu_p = temp_file
        elif name in ("radeon", "amdgpu", "nouveau") and gpu_p is None:
            gpu_p = temp_file
        elif name == "acpitz" and fallback_p is None:
            fallback_p = temp_file
    return cpu_p or fallback_p, gpu_p


def read_temp_c(path: Path | None) -> float | None:
    if path is None:
        return None
    try:
        raw = path.read_text(encoding="utf-8").strip()
        val = float(raw) / 1000.0
        if -20.0 <= val <= 130.0:
            return val
    except (OSError, ValueError):
        pass
    return None


def read_battery() -> tuple[float | None, str, bool | None]:
    """Read battery percentage, status label, and plugged state."""
    ps_dir = Path("/sys/class/power_supply")
    if ps_dir.is_dir():
        for bat in sorted(ps_dir.glob("BAT*")):
            cap_file = bat / "capacity"
            stat_file = bat / "status"
            if cap_file.is_file():
                try:
                    pct = float(cap_file.read_text(encoding="utf-8").strip())
                    status = stat_file.read_text(encoding="utf-8").strip() if stat_file.is_file() else "Unknown"
                    plugged = status.lower() in ("charging", "full", "not charging")
                    return pct, status, plugged
                except (OSError, ValueError):
                    pass
    try:
        b = psutil.sensors_battery()
        if b is not None:
            status = "Charging" if b.power_plugged else "Discharging"
            if b.power_plugged and b.percent >= 99.0:
                status = "Full"
            return float(b.percent), status, bool(b.power_plugged)
    except Exception:
        pass
    return None, "AC Power", None
