"""Advanced real-time System Monitor page (sparklines, disk I/O, thermals, alerts, proc filter)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc.launcher import launch_command
from jcc.system_monitor import (
    SystemMonitor,
    SystemSnapshot,
    check_alerts,
    format_bytes_rate,
    format_temp,
    format_uptime,
)
from jcc.theme import ACCENTS
from jcc.widgets import SparklineGraph, clear_box, make_card, make_page_scroll, make_section_label


class SystemPage:
    def __init__(self, app_win, monitor: SystemMonitor) -> None:
        self.win = app_win
        self.store = app_win.store
        self.monitor = monitor
        self._proc_sort = "mem"  # mem | cpu | name
        self._ref_opts = [1000, 1500, 2000, 3000, 5000]
        self._suppress_ref = False

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        title = Gtk.Label(label="System Monitor", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.lbl_host = Gtk.Label(label="—", xalign=0.0)
        self.lbl_host.add_css_class("jcc-muted")
        title_box.append(title)
        title_box.append(self.lbl_host)

        self.dd_refresh = Gtk.DropDown.new_from_strings(["1.0s", "1.5s", "2.0s", "3.0s", "5.0s"])
        cur_ref = int(self.store.get_setting("refresh_ms", 1500))
        self.dd_refresh.set_selected(self._ref_opts.index(cur_ref) if cur_ref in self._ref_opts else 1)
        self.dd_refresh.set_tooltip_text("Polling interval")
        self.dd_refresh.connect("notify::selected", self._on_refresh_changed)

        btn_btop = Gtk.Button(label="Open btop")
        btn_btop.add_css_class("jcc-btn")
        btn_btop.connect("clicked", lambda *_: launch_command("gnome-terminal --title=btop -- btop"))
        hdr.append(title_box)
        hdr.append(self.dd_refresh)
        hdr.append(btn_btop)
        self.root.append(hdr)

        # Conditional Threshold Alert Banner
        self.alert_banner = Gtk.Label(label="", xalign=0.0)
        self.alert_banner.add_css_class("jcc-pill-warn")
        self.alert_banner.set_visible(False)
        self.root.append(self.alert_banner)

        accent = ACCENTS.get(self.store.get_setting("accent", "cyan"), ACCENTS["cyan"])

        # Sparklines Row 1: CPU & RAM
        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row1.set_homogeneous(True)

        cpu_card = make_card(spacing=8)
        ch = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cl = make_section_label("CPU Utilization")
        cl.set_hexpand(True)
        self.lbl_cpu_val = Gtk.Label(label="0%")
        self.lbl_cpu_val.add_css_class("jcc-big-value")
        ch.append(cl)
        ch.append(self.lbl_cpu_val)
        self.cpu_graph = SparklineGraph(accent["primary"], max_value=100.0, height=90)
        self.lbl_cpu_meta = Gtk.Label(label="—", xalign=0.0)
        self.lbl_cpu_meta.add_css_class("jcc-muted")
        cpu_card.append(ch)
        cpu_card.append(self.cpu_graph)
        cpu_card.append(self.lbl_cpu_meta)

        ram_card = make_card(spacing=8)
        rh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rl = make_section_label("Memory & Swap")
        rl.set_hexpand(True)
        self.lbl_ram_val = Gtk.Label(label="0%")
        self.lbl_ram_val.add_css_class("jcc-big-value")
        rh.append(rl)
        rh.append(self.lbl_ram_val)
        self.ram_graph = SparklineGraph(accent["secondary"], max_value=100.0, height=90)
        self.lbl_ram_meta = Gtk.Label(label="—", xalign=0.0)
        self.lbl_ram_meta.add_css_class("jcc-muted")
        ram_card.append(rh)
        ram_card.append(self.ram_graph)
        ram_card.append(self.lbl_ram_meta)

        row1.append(cpu_card)
        row1.append(ram_card)
        self.root.append(row1)

        # Sparklines Row 2: Network & Disk I/O + Thermal Trend
        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row2.set_homogeneous(True)

        net_card = make_card(spacing=8)
        nh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        nl = make_section_label("Network Throughput")
        nl.set_hexpand(True)
        self.lbl_iface = Gtk.Label(label="—")
        self.lbl_iface.add_css_class("jcc-pill")
        nh.append(nl)
        nh.append(self.lbl_iface)
        self.rx_graph = SparklineGraph("#7dcfff", max_value=None, height=74)
        self.lbl_net_vals = Gtk.Label(label="↓ 0 B/s   ↑ 0 B/s", xalign=0.0)
        self.lbl_net_vals.add_css_class("jcc-mono")
        net_card.append(nh)
        net_card.append(self.rx_graph)
        net_card.append(self.lbl_net_vals)

        io_card = make_card(spacing=8)
        ioh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        iol = make_section_label("Disk I/O & Thermals")
        iol.set_hexpand(True)
        self.lbl_temp_pill = Gtk.Label(label="N/A")
        self.lbl_temp_pill.add_css_class("jcc-pill-purple")
        ioh.append(iol)
        ioh.append(self.lbl_temp_pill)
        self.disk_io_graph = SparklineGraph("#bb9af7", max_value=None, height=74)
        self.lbl_disk_io = Gtk.Label(label="R 0 B/s   W 0 B/s", xalign=0.0)
        self.lbl_disk_io.add_css_class("jcc-mono")
        io_card.append(ioh)
        io_card.append(self.disk_io_graph)
        io_card.append(self.lbl_disk_io)

        row2.append(net_card)
        row2.append(io_card)
        self.root.append(row2)

        # Per-core & Storage side-by-side
        row3 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        row3.set_homogeneous(True)

        core_card = make_card(spacing=8)
        core_card.append(make_section_label("Per-Core Load & Battery"))
        self.cores_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.lbl_thermals = Gtk.Label(label="CPU Temp: N/A", xalign=0.0)
        self.lbl_thermals.add_css_class("jcc-muted")
        core_card.append(self.cores_box)
        core_card.append(self.lbl_thermals)

        disk_card = make_card(spacing=8)
        disk_card.append(make_section_label("Mounted Storage"))
        self.disks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        disk_card.append(self.disks_box)

        row3.append(core_card)
        row3.append(disk_card)
        self.root.append(row3)

        # Interactive Top Processes Card
        proc_card = make_card(spacing=8)
        phdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pl = make_section_label("Running Processes")
        pl.set_hexpand(True)
        self.proc_search = Gtk.Entry(placeholder_text="Filter by name or PID…")
        self.proc_search.set_width_chars(20)
        self.proc_search.connect("changed", lambda *_: self.win.tick())
        self._sort_btns: dict[str, Gtk.Button] = {}
        for k, label in (("mem", "RAM"), ("cpu", "CPU"), ("name", "Name")):
            b = Gtk.Button(label=label)
            b.add_css_class("jcc-btn-primary" if k == "mem" else "jcc-btn")
            b.connect("clicked", lambda *_, sk=k: self._set_sort(sk))
            self._sort_btns[k] = b
            phdr.append(b)
        phdr.insert_child_after(pl, None)
        phdr.insert_child_after(self.proc_search, pl)
        proc_card.append(phdr)

        self.procs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        proc_card.append(self.procs_box)
        self.root.append(proc_card)

        self.widget = make_page_scroll(self.root)

    def get_proc_params(self) -> tuple[str, str]:
        return self._proc_sort, self.proc_search.get_text().strip()

    def _set_sort(self, key: str) -> None:
        self._proc_sort = key
        for k, b in self._sort_btns.items():
            if k == key:
                b.remove_css_class("jcc-btn")
                b.add_css_class("jcc-btn-primary")
            else:
                b.remove_css_class("jcc-btn-primary")
                b.add_css_class("jcc-btn")
        self.win.tick()

    def _on_refresh_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_ref:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self._ref_opts):
            ms = self._ref_opts[idx]
            self.store.set_setting("refresh_ms", ms)
            self.win.restart_timer()
            self.win.notify(f"Polling set to {ms / 1000:.1f}s")

    def apply_accent(self, accent_key: str) -> None:
        acc = ACCENTS.get(accent_key, ACCENTS["cyan"])
        self.cpu_graph.set_color(acc["primary"])
        self.ram_graph.set_color(acc["secondary"])

    def update(self, snap: SystemSnapshot) -> None:
        unit = self.store.get_setting("temp_unit", "C")
        self.lbl_host.set_text(
            f"{snap.hostname}  ·  Kernel {snap.kernel}  ·  Uptime {format_uptime(snap.uptime_s)}  ·  Load {snap.load_avg[0]:.2f} / {snap.load_avg[1]:.2f} / {snap.load_avg[2]:.2f}"
        )

        alerts = check_alerts(snap)
        if alerts:
            self.alert_banner.set_text("⚠  " + "  ·  ".join(alerts))
            self.alert_banner.set_visible(True)
        else:
            self.alert_banner.set_visible(False)

        self.lbl_cpu_val.set_text(f"{snap.cpu_percent:.0f}%")
        self.cpu_graph.set_values(self.monitor.cpu_history)
        freq = f"{snap.cpu_freq_mhz:.0f} MHz" if snap.cpu_freq_mhz else "—"
        self.lbl_cpu_meta.set_text(f"{len(snap.cpu_per_core)} logical cores · {freq}")

        self.lbl_ram_val.set_text(f"{snap.ram_percent:.0f}%")
        self.ram_graph.set_values(self.monitor.ram_history)
        self.lbl_ram_meta.set_text(
            f"RAM {snap.ram_used_gb:.2f} / {snap.ram_total_gb:.2f} GiB  ·  Swap {snap.swap_used_gb:.2f} / {snap.swap_total_gb:.2f} GiB ({snap.swap_percent:.0f}%)"
        )

        self.lbl_iface.set_text(snap.net_iface)
        self.rx_graph.set_values(self.monitor.rx_history)
        self.lbl_net_vals.set_text(
            f"↓ {format_bytes_rate(snap.net_rx_bps)}     ↑ {format_bytes_rate(snap.net_tx_bps)}"
        )

        cpu_t = format_temp(snap.cpu_temp_c, unit)
        gpu_t = format_temp(snap.gpu_temp_c, unit)
        self.lbl_temp_pill.set_text(f"CPU {cpu_t}")
        self.disk_io_graph.set_values(self.monitor.disk_io_history)
        self.lbl_disk_io.set_text(
            f"R {format_bytes_rate(snap.disk_read_bps)}     W {format_bytes_rate(snap.disk_write_bps)}"
        )

        clear_box(self.cores_box)
        for idx, val in enumerate(snap.cpu_per_core):
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            lbl = Gtk.Label(label=f"C{idx}", xalign=0.0)
            lbl.set_size_request(28, -1)
            lbl.add_css_class("jcc-mono")
            pb = Gtk.ProgressBar()
            pb.set_hexpand(True)
            pb.set_valign(Gtk.Align.CENTER)
            pb.set_fraction(max(0.0, min(1.0, val / 100.0)))
            pct_lbl = Gtk.Label(label=f"{val:3.0f}%", xalign=1.0)
            pct_lbl.set_size_request(42, -1)
            pct_lbl.add_css_class("jcc-mono")
            row.append(lbl)
            row.append(pb)
            row.append(pct_lbl)
            self.cores_box.append(row)

        bat = (
            f"Battery: {snap.battery_percent:.0f}% ({snap.battery_status})"
            if snap.battery_percent is not None
            else "AC Power"
        )
        self.lbl_thermals.set_text(f"CPU: {cpu_t}   ·   GPU: {gpu_t}   ·   {bat}")

        clear_box(self.disks_box)
        for mount, dev, used, total, pct in snap.disks:
            blk = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            ml = Gtk.Label(label=f"{mount}  ({dev})", xalign=0.0)
            ml.set_hexpand(True)
            ml.add_css_class("jcc-mono")
            ul = Gtk.Label(label=f"{used:.1f} / {total:.1f} GiB  ({pct:.0f}%)", xalign=1.0)
            ul.add_css_class("jcc-muted")
            top.append(ml)
            top.append(ul)
            pb = Gtk.ProgressBar()
            pb.set_fraction(max(0.0, min(1.0, pct / 100.0)))
            blk.append(top)
            blk.append(pb)
            self.disks_box.append(blk)

        clear_box(self.procs_box)
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        for txt, width, align in (("PID", 66, 0.0), ("PROCESS", -1, 0.0), ("CPU", 68, 1.0), ("RAM", 68, 1.0)):
            l = Gtk.Label(label=txt, xalign=align)
            if width > 0:
                l.set_size_request(width, -1)
            else:
                l.set_hexpand(True)
            l.add_css_class("jcc-section-title")
            hdr.append(l)
        self.procs_box.append(hdr)
        if not snap.top_processes:
            m = Gtk.Label(label="No matching processes.", xalign=0.0)
            m.add_css_class("jcc-muted")
            self.procs_box.append(m)
        else:
            for pid, name, cpu, mem in snap.top_processes:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                p_pid = Gtk.Label(label=str(pid), xalign=0.0)
                p_pid.set_size_request(66, -1)
                p_pid.add_css_class("jcc-muted")
                p_name = Gtk.Label(label=name, xalign=0.0)
                p_name.set_hexpand(True)
                p_name.set_ellipsize(3)
                p_name.add_css_class("jcc-mono")
                p_cpu = Gtk.Label(label=f"{cpu:.1f}%", xalign=1.0)
                p_cpu.set_size_request(68, -1)
                p_cpu.add_css_class("jcc-mono")
                p_mem = Gtk.Label(label=f"{mem:.1f}%", xalign=1.0)
                p_mem.set_size_request(68, -1)
                p_mem.add_css_class("jcc-mono")
                row.append(p_pid)
                row.append(p_name)
                row.append(p_cpu)
                row.append(p_mem)
                self.procs_box.append(row)
