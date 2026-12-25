"""Settings & Customization page."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc.launcher import command_exists
from jcc.theme import ACCENTS
from jcc.widgets import clear_box, make_card, make_page_scroll, make_section_label

AUTOSTART_PATH = Path.home() / ".config" / "autostart" / "javad-command-center.desktop"


def _write_autostart(enabled: bool) -> None:
    if not enabled:
        if AUTOSTART_PATH.exists():
            AUTOSTART_PATH.unlink()
        return
    AUTOSTART_PATH.parent.mkdir(parents=True, exist_ok=True)
    launcher = Path.home() / ".local" / "bin" / "jcc"
    exec_cmd = str(launcher) if launcher.exists() else f"python3 {Path.home() / 'javad-command-center' / 'jcc-launcher.py'}"
    AUTOSTART_PATH.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Javad & Amir\n"
        f"Exec={exec_cmd}\n"
        "Icon=javad-and-amir\n"
        "Terminal=false\n"
        "Categories=Development;\n"
        "X-GNOME-Autostart-enabled=true\n",
        encoding="utf-8",
    )


class SettingsPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        title = Gtk.Label(label="Settings & Customization", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.root.append(title)

        settings = self.store.get_all_settings()

        # ---- Appearance Card ----
        app_card = make_card(accent=True, spacing=12)
        app_card.append(make_section_label("Appearance & Profile"))

        name_row = self._pref_row("Display Name", "Used in the Overview greeting")
        self.entry_name = Gtk.Entry(text=str(settings.get("user_name", "Javad")))
        self.entry_name.set_width_chars(18)
        self.entry_name.connect("changed", lambda e: self.store.set_setting("user_name", e.get_text()))
        name_row.append(self.entry_name)
        app_card.append(name_row)

        accent_row = self._pref_row("Accent Color", "Tokyo Night neon highlight palette")
        sw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._swatches: dict[str, Gtk.Button] = {}
        current_accent = settings.get("accent", "cyan")
        for key, info in ACCENTS.items():
            b = Gtk.Button()
            b.set_tooltip_text(info["label"])
            b.add_css_class("jcc-swatch")
            prov = Gtk.CssProvider()
            prov.load_from_data(f"button {{ background-color: {info['primary']}; }}".encode("utf-8"))
            b.get_style_context().add_provider(prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)
            if key == current_accent:
                b.add_css_class("jcc-swatch-active")
            b.connect("clicked", lambda *_, k=key: self._set_accent(k))
            self._swatches[key] = b
            sw_box.append(b)
        accent_row.append(sw_box)
        app_card.append(accent_row)

        layout_row = self._pref_row("Dashboard Density", "Card padding and spacing")
        self.dd_layout = Gtk.DropDown.new_from_strings(["Spacious", "Compact"])
        self.dd_layout.set_selected(0 if settings.get("layout", "spacious") == "spacious" else 1)
        self.dd_layout.connect("notify::selected", self._on_layout_changed)
        layout_row.append(self.dd_layout)
        app_card.append(layout_row)

        clock_row = self._pref_row("24-Hour Clock", "Toggle between 24h and 12h AM/PM display")
        sw_clock = Gtk.Switch()
        sw_clock.set_active(bool(settings.get("clock_24h", True)))
        sw_clock.set_valign(Gtk.Align.CENTER)
        sw_clock.connect("state-set", lambda _s, state: self._save_bool("clock_24h", state))
        clock_row.append(sw_clock)
        app_card.append(clock_row)

        temp_row = self._pref_row("Temperature Unit", "Applies to CPU/GPU thermals and Weather")
        self.dd_temp = Gtk.DropDown.new_from_strings(["Celsius (°C)", "Fahrenheit (°F)"])
        self.dd_temp.set_selected(0 if settings.get("temp_unit", "C") == "C" else 1)
        self.dd_temp.connect("notify::selected", self._on_temp_changed)
        temp_row.append(self.dd_temp)
        app_card.append(temp_row)

        self.root.append(app_card)

        # ---- Refresh & Visible Widgets ----
        beh_card = make_card(spacing=10)
        beh_card.append(make_section_label("Performance, Startup & Visible Widgets"))

        ref_row = self._pref_row("Refresh Interval", "How often live metrics & MPRIS update")
        self._ref_opts = [1000, 1500, 2000, 3000, 5000]
        self.dd_refresh = Gtk.DropDown.new_from_strings(["1.0 sec", "1.5 sec", "2.0 sec", "3.0 sec", "5.0 sec"])
        cur_ref = int(settings.get("refresh_ms", 1500))
        self.dd_refresh.set_selected(self._ref_opts.index(cur_ref) if cur_ref in self._ref_opts else 1)
        self.dd_refresh.connect("notify::selected", self._on_refresh_changed)
        ref_row.append(self.dd_refresh)
        beh_card.append(ref_row)

        auto_row = self._pref_row("Launch on Login", "Creates ~/.config/autostart/javad-command-center.desktop")
        sw_auto = Gtk.Switch()
        sw_auto.set_active(bool(settings.get("autostart", False)))
        sw_auto.set_valign(Gtk.Align.CENTER)
        sw_auto.connect("state-set", self._on_autostart_changed)
        auto_row.append(sw_auto)
        beh_card.append(auto_row)

        for key, label in (
            ("show_weather", "Show Weather Pill on Overview"),
            ("show_music", "Show Music Card on Overview"),
            ("show_tasks", "Show Quick Tasks Card on Overview"),
            ("show_quick_launch", "Show Quick Launch Grid on Overview"),
            ("show_dev", "Show Development Summary on Overview"),
        ):
            r = self._pref_row(label, "")
            sw = Gtk.Switch()
            sw.set_active(bool(settings.get(key, True)))
            sw.set_valign(Gtk.Align.CENTER)
            sw.connect("state-set", lambda _s, state, k=key: self._save_widget_toggle(k, state))
            r.append(sw)
            beh_card.append(r)

        self.root.append(beh_card)

        # ---- Optional Weather (Open-Meteo, opt-in) ----
        w_card = make_card(spacing=10)
        w_card.append(make_section_label("Weather (Optional · Open-Meteo · No IP Tracking)"))

        wen_row = self._pref_row("Enable Online Weather", "Fetches weather only for the city you enter below")
        sw_w = Gtk.Switch()
        sw_w.set_active(bool(settings.get("weather_enabled", False)))
        sw_w.set_valign(Gtk.Align.CENTER)
        sw_w.connect("state-set", self._on_weather_toggle)
        wen_row.append(sw_w)
        w_card.append(wen_row)

        city_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry_city = Gtk.Entry(
            text=str(settings.get("weather_city", "")),
            placeholder_text="Enter city (e.g., Tokyo, Tehran, London)…",
        )
        self.entry_city.set_hexpand(True)
        btn_fetch = Gtk.Button(label="Save & Fetch")
        btn_fetch.add_css_class("jcc-btn-primary")
        btn_fetch.connect("clicked", self._on_fetch_weather)
        city_row.append(self.entry_city)
        city_row.append(btn_fetch)
        w_card.append(city_row)
        self.root.append(w_card)

        # ---- Dev Commands ----
        dev_card = make_card(spacing=10)
        dev_card.append(make_section_label("Developer Commands"))

        ed_row = self._pref_row("Editor Command", "Leave blank to auto-detect (code, codium, gnome-text-editor)")
        self.entry_editor = Gtk.Entry(text=str(settings.get("editor_cmd", "")), placeholder_text="auto")
        self.entry_editor.set_width_chars(20)
        self.entry_editor.connect("changed", lambda e: self.store.set_setting("editor_cmd", e.get_text().strip()))
        ed_row.append(self.entry_editor)
        dev_card.append(ed_row)

        term_row = self._pref_row("Terminal Command", "Used by Development Workspace launcher")
        self.entry_term = Gtk.Entry(text=str(settings.get("terminal_cmd", "gnome-terminal")))
        self.entry_term.set_width_chars(20)
        self.entry_term.connect("changed", lambda e: self.store.set_setting("terminal_cmd", e.get_text().strip() or "gnome-terminal"))
        term_row.append(self.entry_term)
        dev_card.append(term_row)
        self.root.append(dev_card)

        # ---- Quick Launch Manager ----
        sc_card = make_card(spacing=10)
        sc_card.append(make_section_label("Quick Launch Shortcuts"))
        add_sc = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.sc_name = Gtk.Entry(placeholder_text="Name")
        self.sc_name.set_width_chars(14)
        self.sc_cmd = Gtk.Entry(placeholder_text="Command (e.g., code, mpv)")
        self.sc_cmd.set_hexpand(True)
        self.sc_icon = Gtk.Entry(text="application-x-executable-symbolic", placeholder_text="icon-name")
        self.sc_icon.set_width_chars(20)
        btn_sc_add = Gtk.Button(label="Add")
        btn_sc_add.add_css_class("jcc-btn-primary")
        btn_sc_add.connect("clicked", self._on_add_shortcut)
        add_sc.append(self.sc_name)
        add_sc.append(self.sc_cmd)
        add_sc.append(self.sc_icon)
        add_sc.append(btn_sc_add)
        sc_card.append(add_sc)

        self.sc_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        sc_card.append(self.sc_list_box)
        self.root.append(sc_card)

        # ---- Dashboard Presets ----
        preset_card = make_card(spacing=8)
        preset_card.append(make_section_label("Overview Presets"))
        prow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for p_label, cfg in (
            ("Full Workstation", {"show_weather": True, "show_music": True, "show_tasks": True, "show_quick_launch": True, "show_dev": True}),
            ("Developer", {"show_weather": False, "show_music": True, "show_tasks": True, "show_quick_launch": True, "show_dev": True}),
            ("Minimal Focus", {"show_weather": False, "show_music": False, "show_tasks": True, "show_quick_launch": False, "show_dev": False}),
        ):
            b = Gtk.Button(label=p_label)
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, c=cfg, n=p_label: self._apply_preset(n, c))
            prow.append(b)
        preset_card.append(prow)
        self.root.append(preset_card)

        # ---- Supabase Cloud Sync (Optional, J&A Workspace) ----
        sb_card = make_card(spacing=10)
        sb_card.append(make_section_label("J&A Workspace Cloud Backend (Supabase)"))
        sb_desc = Gtk.Label(
            label=(
                "Optional online sync backend for Javad & Amir. Run supabase/migrations/001_ja_workspace.sql "
                "in your Supabase project, then enter your Project URL and public anon key below. "
                "Auth tokens are stored only in your OS keyring."
            ),
            xalign=0.0,
        )
        sb_desc.add_css_class("jcc-muted")
        sb_desc.set_wrap(True)
        sb_card.append(sb_desc)

        sb_url_row = self._pref_row("Supabase Project URL", "https://<project-ref>.supabase.co")
        self.entry_sb_url = Gtk.Entry(text=str(settings.get("supabase_url", "")), placeholder_text="https://xyzcompany.supabase.co")
        self.entry_sb_url.set_width_chars(30)
        sb_url_row.append(self.entry_sb_url)
        sb_card.append(sb_url_row)

        sb_key_row = self._pref_row("Supabase Anon Key", "Public anon/publishable key (never service_role!)")
        self.entry_sb_key = Gtk.Entry(text=str(settings.get("supabase_anon_key", "")), placeholder_text="eyJ...")
        self.entry_sb_key.set_visibility(False)
        self.entry_sb_key.set_width_chars(30)
        sb_key_row.append(self.entry_sb_key)
        sb_card.append(sb_key_row)

        sb_actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_sb_save = Gtk.Button(label="Save Backend Settings")
        btn_sb_save.add_css_class("jcc-btn-primary")
        btn_sb_save.connect("clicked", self._on_save_supabase)
        btn_sb_open = Gtk.Button(label="Open J&A Workspace")
        btn_sb_open.add_css_class("jcc-btn")
        btn_sb_open.connect("clicked", lambda *_: self.win.navigate("collab"))
        sb_actions.append(btn_sb_save)
        sb_actions.append(btn_sb_open)
        sb_card.append(sb_actions)
        self.root.append(sb_card)

        # ---- Customizable / Pinnable Sidebar ----
        nav_card = make_card(spacing=8)
        nav_card.append(make_section_label("Sidebar Navigation (Pin & Visibility)"))
        pinned_set = set(settings.get("pinned_nav", ["overview", "collab", "dev", "antigravity", "github"]) or [])
        hidden_set = set(settings.get("hidden_nav", []) or [])
        nav_grid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        from jcc.window import NAV_ITEMS

        for key, label, _icon in NAV_ITEMS:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            r.add_css_class("jcc-pref-row")
            nl = Gtk.Label(label=label, xalign=0.0)
            nl.set_hexpand(True)
            bp = Gtk.ToggleButton(label="Pinned" if key in pinned_set else "Pin")
            bp.add_css_class("jcc-btn")
            bp.set_active(key in pinned_set)
            bp.connect("toggled", lambda btn, k=key: self._toggle_pin(k, btn))
            r.append(nl)
            r.append(bp)
            if key not in ("overview", "settings"):
                bv = Gtk.Switch()
                bv.set_active(key not in hidden_set)
                bv.set_valign(Gtk.Align.CENTER)
                bv.set_tooltip_text("Show in sidebar")
                bv.connect("state-set", lambda _s, st, k=key: self._toggle_nav_visible(k, st))
                r.append(bv)
            nav_grid.append(r)
        nav_card.append(nav_grid)
        self.root.append(nav_card)

        # ---- Keyboard Shortcut Info ----
        kb_card = make_card(spacing=6)
        kb_card.append(make_section_label("Shortcuts & Storage"))
        kb_lbl = Gtk.Label(
            label="Recommended global launch shortcut: Super+Shift+Space (configured by scripts/install.sh).\n"
                  "Local SQLite databases: ~/.local/share/javad-command-center/jcc.db and collab.db",
            xalign=0.0,
        )
        kb_lbl.add_css_class("jcc-muted")
        kb_lbl.set_wrap(True)
        kb_card.append(kb_lbl)
        self.root.append(kb_card)

        self.widget = make_page_scroll(self.root)
        self.refresh_shortcuts()

    @staticmethod
    def _pref_row(title: str, subtitle: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.add_css_class("jcc-pref-row")
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        txt.set_hexpand(True)
        lbl = Gtk.Label(label=title, xalign=0.0)
        lbl.add_css_class("jcc-card-title")
        txt.append(lbl)
        if subtitle:
            sub = Gtk.Label(label=subtitle, xalign=0.0)
            sub.add_css_class("jcc-muted")
            sub.set_wrap(True)
            txt.append(sub)
        row.append(txt)
        return row

    def _set_accent(self, key: str) -> None:
        self.store.set_setting("accent", key)
        for k, b in self._swatches.items():
            if k == key:
                b.add_css_class("jcc-swatch-active")
            else:
                b.remove_css_class("jcc-swatch-active")
        self.win.apply_theme()
        self.win.notify(f"Accent set to {ACCENTS[key]['label']}")

    def _on_layout_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        val = "spacious" if dd.get_selected() == 0 else "compact"
        self.store.set_setting("layout", val)
        self.win.apply_theme()

    def _on_temp_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        self.store.set_setting("temp_unit", "C" if dd.get_selected() == 0 else "F")
        self.win.tick()

    def _on_refresh_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(self._ref_opts):
            ms = self._ref_opts[idx]
            self.store.set_setting("refresh_ms", ms)
            self.win.restart_timer()
            self.win.notify(f"Refresh interval set to {ms / 1000:.1f}s")

    def _save_bool(self, key: str, state: bool) -> bool:
        self.store.set_setting(key, bool(state))
        return False

    def _save_widget_toggle(self, key: str, state: bool) -> bool:
        self.store.set_setting(key, bool(state))
        self.win.overview_page.refresh_static()
        return False

    def _on_autostart_changed(self, _sw, state: bool) -> bool:
        self.store.set_setting("autostart", bool(state))
        _write_autostart(bool(state))
        self.win.notify("Autostart enabled" if state else "Autostart disabled")
        return False

    def _on_weather_toggle(self, _sw, state: bool) -> bool:
        self.store.set_setting("weather_enabled", bool(state))
        if state:
            self.win.refresh_weather_async(force=True)
        else:
            self.win.weather_data = None
            self.win.tick()
        return False

    def _on_fetch_weather(self, *_args) -> None:
        city = self.entry_city.get_text().strip()
        if not city:
            self.win.notify("⚠ Enter a city name first")
            return
        self.store.set_setting("weather_city", city)
        self.store.set_setting("weather_enabled", True)
        self.win.notify(f"Fetching weather for {city}…")
        self.win.refresh_weather_async(force=True, lookup_city=city)

    def refresh_shortcuts(self) -> None:
        clear_box(self.sc_list_box)
        for sc in self.store.list_shortcuts():
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("jcc-pref-row")
            ico = Gtk.Image.new_from_icon_name(sc["icon"])
            ico.set_pixel_size(18)
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            info.set_hexpand(True)
            n = Gtk.Label(label=sc["name"], xalign=0.0)
            n.add_css_class("jcc-card-title")
            c = Gtk.Label(label=sc["command"], xalign=0.0)
            c.add_css_class("jcc-muted")
            c.set_ellipsize(3)
            info.append(n)
            info.append(c)

            status = Gtk.Label(label="OK" if command_exists(sc["command"]) else "MISSING")
            status.add_css_class("jcc-pill-green" if command_exists(sc["command"]) else "jcc-pill-warn")

            rm = Gtk.Button(icon_name="user-trash-symbolic")
            rm.add_css_class("jcc-danger")
            rm.connect("clicked", lambda *_, sid=sc["id"]: self._delete_shortcut(sid))

            row.append(ico)
            row.append(info)
            row.append(status)
            row.append(rm)
            self.sc_list_box.append(row)

    def _on_add_shortcut(self, *_args) -> None:
        try:
            self.store.add_shortcut(
                self.sc_name.get_text().strip(),
                self.sc_cmd.get_text().strip(),
                self.sc_icon.get_text().strip() or "application-x-executable-symbolic",
            )
            self.sc_name.set_text("")
            self.sc_cmd.set_text("")
            self.refresh_shortcuts()
            self.win.overview_page.refresh_static()
            self.win.notify("Shortcut added")
        except ValueError as exc:
            self.win.notify(f"⚠ {exc}")

    def _delete_shortcut(self, sid: int) -> None:
        self.store.delete_shortcut(sid)
        self.refresh_shortcuts()
        self.win.overview_page.refresh_static()
        self.win.notify("Shortcut removed")

    def _apply_preset(self, name: str, cfg: dict[str, bool]) -> None:
        for k, v in cfg.items():
            self.store.set_setting(k, bool(v))
        self.win.overview_page.refresh_static()
        self.win.notify(f"Applied '{name}' Overview preset")

    def _on_save_supabase(self, *_args) -> None:
        from jcc.supabase_client import validate_supabase_url

        url = self.entry_sb_url.get_text().strip()
        key = self.entry_sb_key.get_text().strip()
        if url:
            ok, msg = validate_supabase_url(url)
            if not ok:
                self.win.notify(f"⚠ {msg}", duration_ms=3500)
                return
        self.store.set_setting("supabase_url", url)
        self.store.set_setting("supabase_anon_key", key)
        self.win.notify("Supabase backend settings saved" if url else "Supabase backend cleared (offline mode)")

    def _toggle_pin(self, key: str, btn: Gtk.ToggleButton) -> None:
        pinned = list(self.store.get_setting("pinned_nav", ["overview", "collab", "dev", "antigravity", "github"]) or [])
        if btn.get_active():
            if key not in pinned:
                pinned.append(key)
            btn.set_label("Pinned")
        else:
            pinned = [x for x in pinned if x != key]
            btn.set_label("Pin")
        self.store.set_setting("pinned_nav", pinned)
        self.win.refresh_sidebar_nav()

    def _toggle_nav_visible(self, key: str, visible: bool) -> bool:
        hidden = set(self.store.get_setting("hidden_nav", []) or [])
        if visible:
            hidden.discard(key)
        else:
            hidden.add(key)
        self.store.set_setting("hidden_nav", sorted(hidden))
        self.win.refresh_sidebar_nav()
        return False
