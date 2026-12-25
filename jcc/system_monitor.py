"""Lightweight real-time system monitoring via psutil + Linux sysfs."""

from __future__ import annotations

import platform
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from jcc.platform import sensors as os_sensors

EXCLUDED_NET_IFACES = {"lo"}
EXCLUDED_NET_PREFIXES = ("docker", "veth", "br-", "virbr")


def format_bytes_rate(bytes_per_sec: float) -> str:
    """Human-readable transfer rate (e.g. '2.4 MB/s')."""
    if bytes_per_sec < 1024:
        return f"{bytes_per_sec:.0f} B/s"
    if bytes_per_sec < 1024**2:
        return f"{bytes_per_sec / 1024:.1f} KB/s"
    if bytes_per_sec < 1024**3:
        return f"{bytes_per_sec / 1024**2:.1f} MB/s"
    return f"{bytes_per_sec / 1024**3:.2f} GB/s"


def format_temp(celsius: float | None, unit: str = "C") -> str:
    if celsius is None:
        return "N/A"
    if unit.upper() == "F":
        return f"{celsius * 9.0 / 5.0 + 32.0:.0f}°F"
    return f"{celsius:.0f}°C"


def format_uptime(seconds: float) -> str:
    secs = int(max(0, seconds))
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins, _ = divmod(rem, 60)
    if days > 0:
        return f"{days}d {hours}h {mins}m"
    if hours > 0:
        return f"{hours}h {mins}m"
    return f"{mins}m"


@dataclass
class SystemSnapshot:
    cpu_percent: float = 0.0
    cpu_per_core: list[float] = field(default_factory=list)
    cpu_freq_mhz: float = 0.0
    ram_percent: float = 0.0
    ram_used_gb: float = 0.0
    ram_total_gb: float = 0.0
    swap_percent: float = 0.0
    swap_used_gb: float = 0.0
    swap_total_gb: float = 0.0
    disk_percent: float = 0.0
    disk_used_gb: float = 0.0
    disk_total_gb: float = 0.0
    disks: list[tuple[str, str, float, float, float]] = field(default_factory=list)
    cpu_temp_c: float | None = None
    gpu_temp_c: float | None = None
    net_rx_bps: float = 0.0
    net_tx_bps: float = 0.0
    net_iface: str = "—"
    disk_read_bps: float = 0.0
    disk_write_bps: float = 0.0
    battery_percent: float | None = None
    battery_status: str = "Desktop"
    battery_plugged: bool | None = None
    load_avg: tuple[float, float, float] = (0.0, 0.0, 0.0)
    uptime_s: float = 0.0
    hostname: str = ""
    kernel: str = ""
    top_processes: list[tuple[int, str, float, float]] = field(default_factory=list)


def check_alerts(
    snap: SystemSnapshot,
    *,
    cpu_warn: float = 90.0,
    ram_warn: float = 90.0,
    temp_warn_c: float = 85.0,
) -> list[str]:
    """Return concise human-readable alerts when real thresholds are exceeded."""
    alerts: list[str] = []
    if snap.cpu_percent >= cpu_warn:
        alerts.append(f"High CPU load: {snap.cpu_percent:.0f}%")
    if snap.ram_percent >= ram_warn:
        alerts.append(f"High RAM usage: {snap.ram_percent:.0f}%")
    if snap.cpu_temp_c is not None and snap.cpu_temp_c >= temp_warn_c:
        alerts.append(f"Elevated CPU temp: {snap.cpu_temp_c:.0f}°C")
    return alerts


class SystemMonitor:
    """Efficient real-data system monitor with rolling sparkline histories."""

    def __init__(self, history_len: int = 60) -> None:
        self.history_len = history_len
        self.cpu_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)
        self.ram_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)
        self.rx_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)
        self.tx_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)
        self.disk_io_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)
        self.temp_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)

        self._hostname = platform.node() or "debian"
        self._kernel = platform.release()
        self._last_net_ts = time.monotonic()
        self._last_net_rx, self._last_net_tx, self._active_iface = self._sum_net_bytes()
        self._last_disk_r, self._last_disk_w = self._read_disk_io_bytes()

        # Prime psutil delta counters so first sample is meaningful
        psutil.cpu_percent(interval=None)
        psutil.cpu_percent(interval=None, percpu=True)

        # Discover hwmon paths once for minimal overhead
        self._cpu_temp_path, self._gpu_temp_path = self._discover_hwmon_temps()

    @staticmethod
    def _discover_hwmon_temps() -> tuple[Path | None, Path | None]:
        return os_sensors.discover_hwmon_temps()

    @staticmethod
    def _read_temp(path: Path | None) -> float | None:
        return os_sensors.read_temp_c(path)

    @staticmethod
    def _sum_net_bytes() -> tuple[int, int, str]:
        rx_total = 0
        tx_total = 0
        best_iface = "—"
        best_bytes = -1
        try:
            counters = psutil.net_io_counters(pernic=True)
        except Exception:
            return 0, 0, "—"
        for iface, stat in counters.items():
            if iface in EXCLUDED_NET_IFACES or iface.startswith(EXCLUDED_NET_PREFIXES):
                continue
            total = stat.bytes_recv + stat.bytes_sent
            rx_total += stat.bytes_recv
            tx_total += stat.bytes_sent
            if total > best_bytes:
                best_bytes = total
                best_iface = iface
        return rx_total, tx_total, best_iface

    @staticmethod
    def _read_battery() -> tuple[float | None, str, bool | None]:
        return os_sensors.read_battery()

    @staticmethod
    def _read_disks() -> list[tuple[str, str, float, float, float]]:
        seen_mounts: set[str] = set()
        disks: list[tuple[str, str, float, float, float]] = []
        skip_fstypes = {"squashfs", "tmpfs", "devtmpfs", "overlay", "proc", "sysfs", "cgroup2"}
        for part in psutil.disk_partitions(all=False):
            if part.fstype in skip_fstypes or part.mountpoint in seen_mounts:
                continue
            if part.mountpoint.startswith(("/snap", "/run", "/sys", "/proc", "/boot/efi")):
                continue
            try:
                usage = psutil.disk_usage(part.mountpoint)
            except OSError:
                continue
            seen_mounts.add(part.mountpoint)
            disks.append(
                (
                    part.mountpoint,
                    part.device,
                    usage.used / 1024**3,
                    usage.total / 1024**3,
                    float(usage.percent),
                )
            )
        if not disks:
            usage = psutil.disk_usage("/")
            disks.append(("/", "/", usage.used / 1024**3, usage.total / 1024**3, float(usage.percent)))
        return disks

    @staticmethod
    def _read_disk_io_bytes() -> tuple[int, int]:
        try:
            io = psutil.disk_io_counters()
            if io is not None:
                return int(io.read_bytes), int(io.write_bytes)
        except Exception:
            pass
        return 0, 0

    @staticmethod
    def _read_top_processes(limit: int = 16, sort_by: str = "mem", query: str = "") -> list[tuple[int, str, float, float]]:
        procs: list[tuple[int, str, float, float]] = []
        q = query.strip().lower()
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
            try:
                info = p.info
                name = str(info.get("name") or "?")
                if q and q not in name.lower() and q not in str(info["pid"]):
                    continue
                procs.append(
                    (
                        int(info["pid"]),
                        name,
                        float(info.get("cpu_percent") or 0.0),
                        float(info.get("memory_percent") or 0.0),
                    )
                )
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        if sort_by == "cpu":
            procs.sort(key=lambda item: (item[2], item[3]), reverse=True)
        elif sort_by == "name":
            procs.sort(key=lambda item: item[1].lower())
        else:
            procs.sort(key=lambda item: (item[3], item[2]), reverse=True)
        return procs[:limit]

    def sample(
        self,
        include_processes: bool = False,
        proc_sort: str = "mem",
        proc_query: str = "",
    ) -> SystemSnapshot:
        cpu_pct = float(psutil.cpu_percent(interval=None))
        per_core = [float(x) for x in psutil.cpu_percent(interval=None, percpu=True)]
        freq = psutil.cpu_freq()
        cpu_freq_mhz = float(freq.current) if freq else 0.0

        mem = psutil.virtual_memory()
        swap = psutil.swap_memory()
        disks = self._read_disks()
        root_disk = next((d for d in disks if d[0] == "/"), disks[0])

        now = time.monotonic()
        dt = max(0.05, now - self._last_net_ts)
        rx_now, tx_now, active_iface = self._sum_net_bytes()
        rx_bps = max(0.0, (rx_now - self._last_net_rx) / dt)
        tx_bps = max(0.0, (tx_now - self._last_net_tx) / dt)

        dr_now, dw_now = self._read_disk_io_bytes()
        dr_bps = max(0.0, (dr_now - self._last_disk_r) / dt)
        dw_bps = max(0.0, (dw_now - self._last_disk_w) / dt)

        self._last_net_ts = now
        self._last_net_rx = rx_now
        self._last_net_tx = tx_now
        self._last_disk_r = dr_now
        self._last_disk_w = dw_now
        self._active_iface = active_iface

        cpu_temp_c = self._read_temp(self._cpu_temp_path)
        gpu_temp_c = self._read_temp(self._gpu_temp_path)

        bat_pct, bat_status, bat_plugged = self._read_battery()
        try:
            load_avg = tuple(round(x, 2) for x in psutil.getloadavg())  # type: ignore[assignment]
        except Exception:
            load_avg = (0.0, 0.0, 0.0)

        uptime_s = max(0.0, time.time() - psutil.boot_time())

        self.cpu_history.append(cpu_pct)
        self.ram_history.append(float(mem.percent))
        self.rx_history.append(rx_bps)
        self.tx_history.append(tx_bps)
        self.disk_io_history.append(dr_bps + dw_bps)
        self.temp_history.append(cpu_temp_c if cpu_temp_c is not None else 0.0)

        return SystemSnapshot(
            cpu_percent=cpu_pct,
            cpu_per_core=per_core,
            cpu_freq_mhz=cpu_freq_mhz,
            ram_percent=float(mem.percent),
            ram_used_gb=mem.used / 1024**3,
            ram_total_gb=mem.total / 1024**3,
            swap_percent=float(swap.percent),
            swap_used_gb=swap.used / 1024**3,
            swap_total_gb=swap.total / 1024**3,
            disk_percent=root_disk[4],
            disk_used_gb=root_disk[2],
            disk_total_gb=root_disk[3],
            disks=disks,
            cpu_temp_c=cpu_temp_c,
            gpu_temp_c=gpu_temp_c,
            net_rx_bps=rx_bps,
            net_tx_bps=tx_bps,
            net_iface=active_iface,
            disk_read_bps=dr_bps,
            disk_write_bps=dw_bps,
            battery_percent=bat_pct,
            battery_status=bat_status,
            battery_plugged=bat_plugged,
            load_avg=load_avg,
            uptime_s=uptime_s,
            hostname=self._hostname,
            kernel=self._kernel,
            top_processes=(
                self._read_top_processes(limit=16, sort_by=proc_sort, query=proc_query)
                if include_processes
                else []
            ),
        )
