"""Overview home dashboard page."""

from __future__ import annotations

from datetime import datetime

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc.launcher import command_exists, launch_command
from jcc.mpris import MprisState
from jcc.system_monitor import SystemSnapshot, format_bytes_rate, format_temp
from jcc.theme import ACCENTS
from jcc.widgets import RingGauge, clear_box, make_card, make_page_scroll, make_section_label


def _greeting_for_hour(hour: int) -> str:
    if 5 <= hour < 12:
        return "Good morning"
    if 12 <= hour < 17:
        return "Good afternoon"
    if 17 <= hour < 22:
        return "Good evening"
    return "Good night"


class OverviewPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        # ---- Hero Header Card ----
        self.hero = make_card(accent=True, spacing=8)
        hero_top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

        left_hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        left_hero.set_hexpand(True)
        self.lbl_greeting = Gtk.Label(xalign=0.0)
        self.lbl_greeting.add_css_class("jcc-greeting")
        self.lbl_date = Gtk.Label(xalign=0.0)
        self.lbl_date.add_css_class("jcc-muted")
        left_hero.append(self.lbl_greeting)
        left_hero.append(self.lbl_date)

        right_hero = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        right_hero.set_halign(Gtk.Align.END)
        self.lbl_clock = Gtk.Label(xalign=1.0)
        self.lbl_clock.add_css_class("jcc-hero-clock")

        pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pills.set_halign(Gtk.Align.END)
        self.lbl_weather = Gtk.Label(label="Weather: Off")
        self.lbl_weather.add_css_class("jcc-pill-purple")
        self.lbl_battery = Gtk.Label(label="AC Power")
        self.lbl_battery.add_css_class("jcc-pill")
        pills.append(self.lbl_weather)
        pills.append(self.lbl_battery)

        right_hero.append(self.lbl_clock)
        right_hero.append(pills)
        hero_top.append(left_hero)
        hero_top.append(right_hero)
        self.hero.append(hero_top)
        self.root.append(self.hero)

        # ---- Live System Telemetry Row ----
        self.root.append(make_section_label("Live Telemetry"))
        gauges_grid = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        gauges_grid.set_homogeneous(True)

        accent = ACCENTS.get(self.store.get_setting("accent", "cyan"), ACCENTS["cyan"])
        self.gauge_cpu = RingGauge("CPU", accent["primary"])
        self.gauge_ram = RingGauge("RAM", accent["secondary"])
        self.gauge_disk = RingGauge("DISK", "#7aa2f7")
        self.gauge_temp = RingGauge("TEMP", "#e0af68")

        self.sub_cpu = Gtk.Label(label="—", xalign=0.5)
        self.sub_cpu.add_css_class("jcc-muted")
        self.sub_ram = Gtk.Label(label="—", xalign=0.5)
        self.sub_ram.add_css_class("jcc-muted")
        self.sub_disk = Gtk.Label(label="—", xalign=0.5)
        self.sub_disk.add_css_class("jcc-muted")
        self.sub_net = Gtk.Label(label="↓ 0 B/s  ↑ 0 B/s", xalign=0.5)
        self.sub_net.add_css_class("jcc-muted")

        for gauge, sub in (
            (self.gauge_cpu, self.sub_cpu),
            (self.gauge_ram, self.sub_ram),
            (self.gauge_disk, self.sub_disk),
            (self.gauge_temp, self.sub_net),
        ):
            card = make_card(spacing=4)
            gauge.set_halign(Gtk.Align.CENTER)
            card.append(gauge)
            card.append(sub)
            gauges_grid.append(card)
        self.root.append(gauges_grid)

        # ---- Two-Column Middle Section: Music + Quick Tasks ----
        self.mid_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.mid_row.set_homogeneous(True)

        # Mini Music Card
        self.music_card = make_card(spacing=10)
        m_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        m_title_lbl = make_section_label("Now Playing")
        m_title_lbl.set_hexpand(True)
        m_open = Gtk.Button(label="Open")
        m_open.add_css_class("jcc-btn")
        m_open.connect("clicked", lambda *_: self.win.navigate("music"))
        m_hdr.append(m_title_lbl)
        m_hdr.append(m_open)
        self.music_card.append(m_hdr)

        self.lbl_track = Gtk.Label(label="No active media player", xalign=0.0)
        self.lbl_track.add_css_class("jcc-card-title")
        self.lbl_track.set_ellipsize(3)
        self.lbl_artist = Gtk.Label(label="Launch Strawberry, Rhythmbox, or play in browser", xalign=0.0)
        self.lbl_artist.add_css_class("jcc-muted")
        self.lbl_artist.set_ellipsize(3)
        self.music_prog = Gtk.ProgressBar()
        self.music_prog.set_fraction(0.0)

        m_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        m_ctrl.set_halign(Gtk.Align.START)
        self.btn_prev = Gtk.Button(icon_name="media-skip-backward-symbolic")
        self.btn_prev.add_css_class("jcc-icon-btn")
        self.btn_play = Gtk.Button(icon_name="media-playback-start-symbolic")
        self.btn_play.add_css_class("jcc-icon-btn")
        self.btn_next = Gtk.Button(icon_name="media-skip-forward-symbolic")
        self.btn_next.add_css_class("jcc-icon-btn")
        self.lbl_player_badge = Gtk.Label(label="MPRIS")
        self.lbl_player_badge.add_css_class("jcc-pill-purple")

        self.btn_prev.connect("clicked", lambda *_: self.win.mpris_action("prev"))
        self.btn_play.connect("clicked", lambda *_: self.win.mpris_action("play_pause"))
        self.btn_next.connect("clicked", lambda *_: self.win.mpris_action("next"))

        m_ctrl.append(self.btn_prev)
        m_ctrl.append(self.btn_play)
        m_ctrl.append(self.btn_next)
        m_ctrl.append(self.lbl_player_badge)

        self.music_card.append(self.lbl_track)
        self.music_card.append(self.lbl_artist)
        self.music_card.append(self.music_prog)
        self.music_card.append(m_ctrl)

        # Quick Tasks Card
        self.tasks_card = make_card(spacing=10)
        t_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        t_lbl = make_section_label("Quick Tasks")
        t_lbl.set_hexpand(True)
        t_open = Gtk.Button(label="Manage")
        t_open.add_css_class("jcc-btn")
        t_open.connect("clicked", lambda *_: self.win.navigate("tasks"))
        t_hdr.append(t_lbl)
        t_hdr.append(t_open)
        self.tasks_card.append(t_hdr)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.quick_task_entry = Gtk.Entry(placeholder_text="Add a quick task…")
        self.quick_task_entry.set_hexpand(True)
        self.quick_task_entry.connect("activate", self._on_quick_add)
        add_btn = Gtk.Button(icon_name="list-add-symbolic")
        add_btn.add_css_class("jcc-btn-primary")
        add_btn.connect("clicked", self._on_quick_add)
        add_row.append(self.quick_task_entry)
        add_row.append(add_btn)
        self.tasks_card.append(add_row)

        self.tasks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.tasks_card.append(self.tasks_box)

        self.mid_row.append(self.music_card)
        self.mid_row.append(self.tasks_card)
        self.root.append(self.mid_row)

        # ---- Quick Launch Grid ----
        self.ql_section = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        ql_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ql_lbl = make_section_label("Quick Launch")
        ql_lbl.set_hexpand(True)
        ql_cfg = Gtk.Button(label="Customize")
        ql_cfg.add_css_class("jcc-btn")
        ql_cfg.connect("clicked", lambda *_: self.win.navigate("settings"))
        ql_hdr.append(ql_lbl)
        ql_hdr.append(ql_cfg)
        self.ql_section.append(ql_hdr)

        self.ql_flow = Gtk.FlowBox()
        self.ql_flow.set_selection_mode(Gtk.SelectionMode.NONE)
        self.ql_flow.set_max_children_per_line(6)
        self.ql_flow.set_min_children_per_line(3)
        self.ql_flow.set_column_spacing(10)
        self.ql_flow.set_row_spacing(10)
        self.ql_flow.set_homogeneous(True)
        self.ql_section.append(self.ql_flow)
        self.root.append(self.ql_section)

        # ---- Workspace Pulse Bar ----
        self.dev_card = make_card(spacing=8)
        d_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        d_lbl = make_section_label("Workspace & AI")
        d_lbl.set_hexpand(True)
        d_ja = Gtk.Button(label="J&A Workspace")
        d_ja.add_css_class("jcc-btn")
        d_ja.connect("clicked", lambda *_: self.win.navigate("collab"))
        d_open = Gtk.Button(label="My Projects")
        d_open.add_css_class("jcc-btn")
        d_open.connect("clicked", lambda *_: self.win.navigate("dev"))
        d_gh = Gtk.Button(label="GitHub")
        d_gh.add_css_class("jcc-btn")
        d_gh.connect("clicked", lambda *_: self.win.navigate("github"))
        d_agy = Gtk.Button(label="AI Workspace")
        d_agy.add_css_class("jcc-btn-primary")
        d_agy.connect("clicked", lambda *_: self.win.navigate("antigravity"))
        d_hdr.append(d_lbl)
        d_hdr.append(d_ja)
        d_hdr.append(d_open)
        d_hdr.append(d_gh)
        d_hdr.append(d_agy)
        self.dev_card.append(d_hdr)
        self.dev_summary = Gtk.Label(xalign=0.0)
        self.dev_summary.add_css_class("jcc-muted")
        self.dev_card.append(self.dev_summary)
        self.root.append(self.dev_card)

        self.widget = make_page_scroll(self.root)
        self.refresh_static()

    def apply_accent(self, accent_key: str) -> None:
        acc = ACCENTS.get(accent_key, ACCENTS["cyan"])
        self.gauge_cpu.set_color(acc["primary"])
        self.gauge_ram.set_color(acc["secondary"])

    def refresh_static(self) -> None:
        settings = self.store.get_all_settings()
        self.lbl_weather.set_visible(bool(settings.get("show_weather", True)))
        self.music_card.set_visible(bool(settings.get("show_music", True)))
        self.tasks_card.set_visible(bool(settings.get("show_tasks", True)))
        self.mid_row.set_visible(
            bool(settings.get("show_music", True)) or bool(settings.get("show_tasks", True))
        )
        self.ql_section.set_visible(bool(settings.get("show_quick_launch", True)))
        self.dev_card.set_visible(bool(settings.get("show_dev", True)))

        # Quick tasks list
        clear_box(self.tasks_box)
        active = self.store.list_tasks("active")[:4]
        if not active:
            empty = Gtk.Label(label="All clear — add a task above.", xalign=0.0)
            empty.add_css_class("jcc-muted")
            self.tasks_box.append(empty)
        else:
            for t in active:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                cb = Gtk.CheckButton()
                cb.set_active(False)
                tid = t["id"]
                cb.connect("toggled", lambda btn, i=tid: self._toggle_task(i, btn.get_active()))
                lbl = Gtk.Label(label=t["title"], xalign=0.0)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(3)
                row.append(cb)
                row.append(lbl)
                if t["priority"] == "high":
                    badge = Gtk.Label(label="HIGH")
                    badge.add_css_class("jcc-pill-red")
                    row.append(badge)
                self.tasks_box.append(row)

        # Quick launch tiles
        child = self.ql_flow.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.ql_flow.remove(child)
            child = nxt

        for sc in self.store.list_shortcuts():
            btn = Gtk.Button()
            btn.add_css_class("jcc-launch-tile")
            inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            inner.set_halign(Gtk.Align.CENTER)
            ico = Gtk.Image.new_from_icon_name(sc["icon"])
            ico.set_pixel_size(24)
            lbl = Gtk.Label(label=sc["name"])
            lbl.set_ellipsize(3)
            if not command_exists(sc["command"]):
                btn.set_tooltip_text(f"Not installed: {sc['command']}")
                lbl.add_css_class("jcc-muted")
            else:
                btn.set_tooltip_text(f"Launch: {sc['command']}")
            inner.append(ico)
            inner.append(lbl)
            btn.set_child(inner)
            btn.connect("clicked", lambda *_, cmd=sc["command"]: self._launch(cmd))
            self.ql_flow.append(btn)

        # Dev summary
        folders = self.store.list_dev_folders()
        self.dev_summary.set_text(
            f"{len(folders)} tracked project folders · jump straight to J&A Workspace, GitHub, or AI Workspace."
        )

    def update_clock_and_weather(self, weather: dict | None) -> None:
        settings = self.store.get_all_settings()
        now = datetime.now()
        name = str(settings.get("user_name") or "Javad").strip()
        self.lbl_greeting.set_text(f"{_greeting_for_hour(now.hour)}, {name}")
        self.lbl_date.set_text(now.strftime("%A, %B %d, %Y"))
        fmt = "%H:%M:%S" if settings.get("clock_24h", True) else "%I:%M:%S %p"
        self.lbl_clock.set_text(now.strftime(fmt))

        unit = settings.get("temp_unit", "C")
        if weather and "temp_c" in weather:
            t_str = format_temp(weather["temp_c"], unit)
            city = weather.get("city", "")
            cond = weather.get("condition", "")
            self.lbl_weather.set_text(f"{city}: {t_str} · {cond}" if city else f"{t_str} · {cond}")
        elif settings.get("weather_enabled") and settings.get("weather_city"):
            self.lbl_weather.set_text(f"Weather: {settings['weather_city']} (offline)")
        else:
            self.lbl_weather.set_text("Weather: Offline mode")

    def update_system(self, snap: SystemSnapshot) -> None:
        unit = self.store.get_setting("temp_unit", "C")
        self.gauge_cpu.set_value(snap.cpu_percent)
        freq = f"{snap.cpu_freq_mhz / 1000.0:.2f} GHz" if snap.cpu_freq_mhz else "CPU"
        self.sub_cpu.set_text(f"{freq} · Load {snap.load_avg[0]:.2f}")

        self.gauge_ram.set_value(snap.ram_percent)
        self.sub_ram.set_text(f"{snap.ram_used_gb:.1f} / {snap.ram_total_gb:.1f} GiB")

        self.gauge_disk.set_value(snap.disk_percent)
        self.sub_disk.set_text(f"/ · {snap.disk_used_gb:.0f} / {snap.disk_total_gb:.0f} GiB")

        if snap.cpu_temp_c is not None:
            pct = min(100.0, max(0.0, (snap.cpu_temp_c - 20.0) / 80.0 * 100.0))
            self.gauge_temp.set_value(pct, format_temp(snap.cpu_temp_c, unit))
        else:
            self.gauge_temp.set_value(0.0, "N/A")
        self.sub_net.set_text(f"↓ {format_bytes_rate(snap.net_rx_bps)}  ↑ {format_bytes_rate(snap.net_tx_bps)}")

        if snap.battery_percent is not None:
            self.lbl_battery.set_text(f"Battery {snap.battery_percent:.0f}% · {snap.battery_status}")
        else:
            self.lbl_battery.set_text("AC Power")

    def update_mpris(self, state: MprisState) -> None:
        if not state.available:
            self.lbl_track.set_text("No active media player")
            self.lbl_artist.set_text("Launch Strawberry, Rhythmbox, or play in browser")
            self.lbl_player_badge.set_text("Idle")
            self.btn_play.set_icon_name("media-playback-start-symbolic")
            self.music_prog.set_fraction(0.0)
            return

        self.lbl_track.set_text(state.title or "Unknown Title")
        self.lbl_artist.set_text(state.artist or state.player_name)
        self.lbl_player_badge.set_text(state.player_name)
        icon = "media-playback-pause-symbolic" if state.playback_status == "Playing" else "media-playback-start-symbolic"
        self.btn_play.set_icon_name(icon)
        frac = (state.position_us / state.length_us) if state.length_us > 0 else 0.0
        self.music_prog.set_fraction(max(0.0, min(1.0, frac)))

    def _on_quick_add(self, *_args) -> None:
        text = self.quick_task_entry.get_text().strip()
        if not text:
            return
        self.store.add_task(text)
        self.quick_task_entry.set_text("")
        self.win.notify("Task added")
        self.win.refresh_tasks_everywhere()

    def _toggle_task(self, task_id: int, done: bool) -> None:
        self.store.update_task(task_id, done=done)
        self.win.notify("Task completed" if done else "Task reopened")
        self.win.refresh_tasks_everywhere()

    def _launch(self, command: str) -> None:
        ok, msg = launch_command(command)
        self.win.notify(msg if ok else f"⚠ {msg}")
