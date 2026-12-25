"""Main Adw.ApplicationWindow for Javad & Amir for Linux (V2 10-section layout)."""

from __future__ import annotations

import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, Gtk

from jcc import APP_LINUX_NAME, APP_NAME, VERSION, WORKSPACE_NAME
from jcc.mpris import MprisClient, MprisState
from jcc.pages.about_page import AboutPage
from jcc.pages.antigravity_page import AntigravityPage
from jcc.pages.api_studio_page import ApiStudioPage
from jcc.pages.backups_page import BackupsPage
from jcc.pages.calendar_page import CalendarPage
from jcc.pages.collab_page import CollabPage
from jcc.pages.dev_page import DevPage
from jcc.pages.extensions_page import ExtensionsPage
from jcc.pages.github_page import GitHubPage
from jcc.pages.hub_page import HubPage
from jcc.pages.knowledge_page import KnowledgePage
from jcc.pages.music_page import MusicPage
from jcc.pages.overview import OverviewPage
from jcc.pages.settings_page import SettingsPage
from jcc.pages.snippets_page import SnippetsPage
from jcc.pages.system_page import SystemPage
from jcc.pages.tasks_page import TasksPage
from jcc.storage import Store
from jcc.system_monitor import SystemMonitor, format_uptime
from jcc.theme import build_css
from jcc.weather import fetch_weather, geocode_city

# Exact V2 10-section primary navigation
NAV_ITEMS = [
    ("overview", "Home", "go-home-symbolic"),
    ("collab", WORKSPACE_NAME, "system-users-symbolic"),
    ("dev", "My Projects", "applications-engineering-symbolic"),
    ("antigravity", "AI Workspace", "applications-development-symbolic"),
    ("github", "GitHub", "emblem-shared-symbolic"),
    ("tools", "Developer Tools", "preferences-other-symbolic"),
    ("knowledge", "Knowledge Base", "accessories-dictionary-symbolic"),
    ("productivity", "Productivity", "x-office-calendar-symbolic"),
    ("system", "System Monitor", "utilities-system-monitor-symbolic"),
    ("settings", "Settings", "preferences-system-symbolic"),
]

# Legacy/child route -> (top_nav_key, hub_tab_key)
CHILD_ROUTES: dict[str, tuple[str, str]] = {
    "api": ("tools", "api"),
    "snippets": ("tools", "snippets"),
    "extensions": ("tools", "extensions"),
    "tasks": ("productivity", "tasks"),
    "calendar": ("productivity", "calendar"),
    "music": ("productivity", "music"),
    "general": ("settings", "general"),
    "backups": ("settings", "backups"),
    "about": ("settings", "about"),
}


class CommandCenterWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(1200, 780)
        self.set_size_request(920, 620)
        self.add_css_class("jcc-window")

        self.store = Store()
        self.monitor = SystemMonitor(history_len=60)
        self.mpris = MprisClient()
        self.weather_data: dict | None = self.store.get_weather_cache()
        self._last_mpris = MprisState()
        self._current_page = "overview"
        self._timer_id: int | None = None
        self._toast_timer_id: int | None = None
        self._closing = False

        self._css_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display,
                self._css_provider,
                Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
            )
        self.apply_theme()

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.header = Adw.HeaderBar()
        self.header.add_css_class("jcc-header")
        hdr_title = Adw.WindowTitle(title=APP_NAME, subtitle=f"{WORKSPACE_NAME} · Tokyo Night")
        self.header.set_title_widget(hdr_title)
        outer.append(self.header)

        overlay = Gtk.Overlay()
        overlay.set_vexpand(True)
        overlay.set_hexpand(True)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        body.set_vexpand(True)
        body.set_hexpand(True)

        # Sidebar
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        sidebar.add_css_class("jcc-sidebar")
        sidebar.set_size_request(224, -1)

        brand = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        brand.set_margin_start(6)
        brand.set_margin_bottom(4)
        b_title = Gtk.Label(label="JAVAD & AMIR", xalign=0.0)
        b_title.add_css_class("jcc-brand-title")
        b_sub = Gtk.Label(label=f"{WORKSPACE_NAME.upper()} v{VERSION}", xalign=0.0)
        b_sub.add_css_class("jcc-brand-sub")
        brand.append(b_title)
        brand.append(b_sub)
        sidebar.append(brand)

        self.nav_list = Gtk.ListBox()
        self.nav_list.add_css_class("jcc-nav-list")
        self.nav_list.set_selection_mode(Gtk.SelectionMode.SINGLE)
        self._nav_keys: list[str] = []
        self._rebuild_sidebar_nav()
        self.nav_list.connect("row-selected", self._on_nav_selected)

        nav_scroll = Gtk.ScrolledWindow()
        nav_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        nav_scroll.set_vexpand(True)
        nav_scroll.set_child(self.nav_list)
        sidebar.append(nav_scroll)

        # Sidebar status footer
        footer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        footer.add_css_class("jcc-sidebar-footer")
        self.lbl_side_up = Gtk.Label(label="Uptime: —", xalign=0.0)
        self.lbl_side_up.add_css_class("jcc-mono")
        self.lbl_side_tasks = Gtk.Label(label="Tasks: 0 active", xalign=0.0)
        self.lbl_side_tasks.add_css_class("jcc-muted")
        self.lbl_side_ed = Gtk.Label(label=APP_LINUX_NAME, xalign=0.0)
        self.lbl_side_ed.add_css_class("jcc-muted")
        footer.append(self.lbl_side_up)
        footer.append(self.lbl_side_tasks)
        footer.append(self.lbl_side_ed)
        sidebar.append(footer)

        # Stack of 10 V2 sections
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(150)
        self.stack.set_hexpand(True)
        self.stack.set_vexpand(True)

        self.overview_page = OverviewPage(self)
        self.collab_page = CollabPage(self)
        self.dev_page = DevPage(self)
        self.antigravity_page = AntigravityPage(self)
        self.github_page = GitHubPage(self)
        self.knowledge_page = KnowledgePage(self)
        self.system_page = SystemPage(self, self.monitor)

        # Child pages hosted inside 3 consolidated HubPages
        self.api_page = ApiStudioPage(self)
        self.snippets_page = SnippetsPage(self)
        self.extensions_page = ExtensionsPage(self)
        self.tools_hub = HubPage(
            "Developer Tools",
            "API testing, syntax-highlighted code snippets & permissioned extensions",
            [
                ("api", "API Studio", self.api_page.widget),
                ("snippets", "Code Snippets", self.snippets_page.widget),
                ("extensions", "Extensions", self.extensions_page.widget),
            ],
        )

        self.tasks_page = TasksPage(self)
        self.calendar_page = CalendarPage(self)
        self.music_page = MusicPage(self)
        self.productivity_hub = HubPage(
            "Productivity",
            "Personal tasks, focus timer, calendar notes & MPRIS media controls",
            [
                ("tasks", "Tasks & Focus", self.tasks_page.widget),
                ("calendar", "Calendar & Notes", self.calendar_page.widget),
                ("music", "Music", self.music_page.widget),
            ],
        )

        self.settings_page = SettingsPage(self)
        self.backups_page = BackupsPage(self)
        self.about_page = AboutPage(self)
        self.settings_hub = HubPage(
            "Settings",
            f"Preferences, Supabase sync backend, backups & {APP_NAME} edition info",
            [
                ("general", "General", self.settings_page.widget),
                ("backups", "Backups", self.backups_page.widget),
                ("about", f"About {APP_NAME}", self.about_page.widget),
            ],
        )

        self.stack.add_named(self.overview_page.widget, "overview")
        self.stack.add_named(self.collab_page.widget, "collab")
        self.stack.add_named(self.dev_page.widget, "dev")
        self.stack.add_named(self.antigravity_page.widget, "antigravity")
        self.stack.add_named(self.github_page.widget, "github")
        self.stack.add_named(self.tools_hub.widget, "tools")
        self.stack.add_named(self.knowledge_page.widget, "knowledge")
        self.stack.add_named(self.productivity_hub.widget, "productivity")
        self.stack.add_named(self.system_page.widget, "system")
        self.stack.add_named(self.settings_hub.widget, "settings")

        body.append(sidebar)
        body.append(self.stack)
        overlay.set_child(body)

        self.toast_lbl = Gtk.Label(label="")
        self.toast_lbl.add_css_class("jcc-toast")
        self.toast_lbl.set_halign(Gtk.Align.CENTER)
        self.toast_lbl.set_valign(Gtk.Align.END)
        self.toast_lbl.set_margin_bottom(22)
        self.toast_lbl.set_visible(False)
        overlay.add_overlay(self.toast_lbl)

        outer.append(overlay)
        self.set_content(outer)

        self.nav_list.select_row(self.nav_list.get_row_at_index(0))

        self.tick()
        self.restart_timer()
        if self.store.get_setting("weather_enabled", False):
            self.refresh_weather_async()

        self.connect("close-request", self._on_close)

    def apply_theme(self) -> None:
        accent = str(self.store.get_setting("accent", "cyan"))
        layout = str(self.store.get_setting("layout", "spacious"))
        self._css_provider.load_from_data(build_css(accent, layout).encode("utf-8"))
        if hasattr(self, "overview_page"):
            self.overview_page.apply_accent(accent)
        if hasattr(self, "system_page"):
            self.system_page.apply_accent(accent)

    def _rebuild_sidebar_nav(self) -> None:
        """Rebuild sidebar placing user-pinned modules first and hiding unselected ones."""
        from jcc.widgets import clear_listbox

        clear_listbox(self.nav_list)
        self._nav_keys = []
        valid_keys = {k for k, _, _ in NAV_ITEMS}
        pinned = {
            k for k in (self.store.get_setting("pinned_nav", ["overview", "collab", "dev", "antigravity", "github"]) or [])
            if k in valid_keys
        }
        hidden = set(self.store.get_setting("hidden_nav", []) or [])
        hidden.discard("overview")
        hidden.discard("settings")

        pinned_items = [it for it in NAV_ITEMS if it[0] in pinned and it[0] not in hidden]
        other_items = [it for it in NAV_ITEMS if it[0] not in pinned and it[0] not in hidden]

        for group in (pinned_items, other_items):
            for key, label, icon_name in group:
                row = Gtk.ListBoxRow()
                rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                ico = Gtk.Image.new_from_icon_name(icon_name)
                ico.set_pixel_size(18)
                lbl = Gtk.Label(label=label, xalign=0.0)
                lbl.set_hexpand(True)
                rbox.append(ico)
                rbox.append(lbl)
                if key in pinned:
                    pin = Gtk.Label(label="•")
                    pin.add_css_class("jcc-section-title")
                    rbox.append(pin)
                row.set_child(rbox)
                self.nav_list.append(row)
                self._nav_keys.append(key)

    def refresh_sidebar_nav(self) -> None:
        current = self._current_page
        self._rebuild_sidebar_nav()
        if current in self._nav_keys:
            idx = self._nav_keys.index(current)
            self.nav_list.select_row(self.nav_list.get_row_at_index(idx))

    def navigate(self, page_key: str) -> None:
        hub_tab = None
        target = page_key
        if page_key in CHILD_ROUTES:
            target, hub_tab = CHILD_ROUTES[page_key]

        if target in self._nav_keys:
            idx = self._nav_keys.index(target)
            self.nav_list.select_row(self.nav_list.get_row_at_index(idx))
        elif target in {k for k, _, _ in NAV_ITEMS}:
            self._current_page = target
            self.stack.set_visible_child_name(target)
            self._on_page_entered(target)

        if hub_tab:
            if target == "tools":
                self.tools_hub.select(hub_tab)
                if hub_tab == "snippets":
                    self.snippets_page.refresh_all()
            elif target == "productivity":
                self.productivity_hub.select(hub_tab)
                if hub_tab == "calendar":
                    self.calendar_page.refresh()
                elif hub_tab == "tasks":
                    self.tasks_page.refresh()
                elif hub_tab == "music":
                    self.poll_mpris_now()
            elif target == "settings":
                self.settings_hub.select(hub_tab)
                if hub_tab == "backups":
                    self.backups_page.refresh()

    def open_github_review(self, project_path: str) -> None:
        self.store.touch_project_opened(project_path)
        self.store.add_project_activity(project_path, "github", "Opened in GitHub Review")
        self.navigate("github")
        self.github_page.open_project_for_review(project_path)

    def open_in_antigravity(self, project_path: str) -> None:
        self.store.touch_project_opened(project_path)
        self.store.add_project_activity(project_path, "agy", "Opened in AI Workspace")
        self.navigate("antigravity")
        self.antigravity_page._select_project(project_path)

    def _on_page_entered(self, key: str) -> None:
        if key == "system":
            psort, pq = self.system_page.get_proc_params()
            self.system_page.update(self.monitor.sample(include_processes=True, proc_sort=psort, proc_query=pq))
        elif key == "antigravity":
            self.antigravity_page.refresh_status()
        elif key == "github":
            self.github_page.ensure_loaded()
        elif key == "knowledge":
            self.knowledge_page.refresh_all()
        elif key == "tools":
            self.snippets_page.refresh_all()
        elif key == "dev":
            self.dev_page.refresh_async()
        elif key == "productivity":
            self.calendar_page.refresh()
            self.tasks_page.refresh()
            self.poll_mpris_now()
        elif key == "settings":
            self.backups_page.refresh()

    def _on_nav_selected(self, _lb: Gtk.ListBox, row: Gtk.ListBoxRow | None) -> None:
        if row is None:
            return
        idx = row.get_index()
        if 0 <= idx < len(self._nav_keys):
            key = self._nav_keys[idx]
            self._current_page = key
            self.stack.set_visible_child_name(key)
            self._on_page_entered(key)

    def restart_timer(self) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None
        ms = max(1000, int(self.store.get_setting("refresh_ms", 1500)))
        self._timer_id = GLib.timeout_add(ms, self._on_timer)

    def _on_timer(self) -> bool:
        self.tick()
        return True

    def tick(self) -> None:
        on_sys = self._current_page == "system"
        psort, pq = self.system_page.get_proc_params() if on_sys else ("mem", "")
        snap = self.monitor.sample(include_processes=on_sys, proc_sort=psort, proc_query=pq)
        self.lbl_side_up.set_text(f"Up {format_uptime(snap.uptime_s)}")
        active_n, _done_n = self.store.task_counts()
        self.lbl_side_tasks.set_text(f"Tasks: {active_n} active")

        self.overview_page.update_clock_and_weather(self.weather_data)
        self.overview_page.update_system(snap)
        if self._current_page == "system":
            self.system_page.update(snap)
        elif self._current_page == "antigravity":
            self.antigravity_page.refresh_status()

        self.poll_mpris_now()

    def poll_mpris_now(self) -> None:
        state = self.mpris.poll()
        self._last_mpris = state
        self.overview_page.update_mpris(state)
        self.music_page.update(state)

    def mpris_action(self, action: str) -> None:
        if not self._last_mpris.available:
            self.notify("No active MPRIS media player")
            return
        bus = self._last_mpris.bus_name
        if action == "play_pause":
            self.mpris.play_pause(bus)
        elif action == "next":
            self.mpris.next_track(bus)
        elif action == "prev":
            self.mpris.prev_track(bus)
        GLib.timeout_add(160, lambda: (self.poll_mpris_now(), False)[1])

    def refresh_tasks_everywhere(self) -> None:
        self.overview_page.refresh_static()
        self.tasks_page.refresh()
        self.calendar_page.refresh()
        active_n, _ = self.store.task_counts()
        self.lbl_side_tasks.set_text(f"Tasks: {active_n} active")

    def refresh_weather_async(self, force: bool = False, lookup_city: str | None = None) -> None:
        def worker() -> None:
            try:
                lat = self.store.get_setting("weather_lat")
                lon = self.store.get_setting("weather_lon")
                city = str(self.store.get_setting("weather_city", "")).strip()
                if lookup_city or lat is None or lon is None:
                    target = lookup_city or city
                    if not target:
                        return
                    geo = geocode_city(target)
                    city = geo["city"]
                    lat, lon = geo["lat"], geo["lon"]
                    GLib.idle_add(self._save_geo, city, lat, lon)
                data = fetch_weather(float(lat), float(lon), city_label=city)
                GLib.idle_add(self._on_weather_ok, data)
            except Exception as exc:
                if force:
                    GLib.idle_add(self.notify, f"⚠ Weather unavailable: {exc}")

        threading.Thread(target=worker, daemon=True).start()

    def _save_geo(self, city: str, lat: float, lon: float) -> bool:
        self.store.set_setting("weather_city", city)
        self.store.set_setting("weather_lat", lat)
        self.store.set_setting("weather_lon", lon)
        return False

    def _on_weather_ok(self, data: dict) -> bool:
        if self._closing:
            return False
        self.weather_data = data
        self.store.set_weather_cache(data)
        self.overview_page.update_clock_and_weather(data)
        self.notify(f"Weather updated: {data.get('city', '')}")
        return False

    def notify(self, message: str, duration_ms: int = 2400) -> None:
        if self._closing:
            return
        self.toast_lbl.set_text(message)
        self.toast_lbl.set_visible(True)
        if self._toast_timer_id is not None:
            GLib.source_remove(self._toast_timer_id)
        self._toast_timer_id = GLib.timeout_add(duration_ms, self._hide_toast)

    def _hide_toast(self) -> bool:
        if self._closing:
            return False
        self.toast_lbl.set_visible(False)
        self._toast_timer_id = None
        return False

    def _on_close(self, *_args) -> bool:
        self._closing = True
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None
        if self._toast_timer_id is not None:
            GLib.source_remove(self._toast_timer_id)
            self._toast_timer_id = None
        if hasattr(self, "tasks_page"):
            self.tasks_page._stop_timer_source()
        if hasattr(self, "collab_page"):
            self.collab_page.shutdown()
        if hasattr(self, "antigravity_page"):
            self.antigravity_page.shutdown()
        self.store.close()
        return False
