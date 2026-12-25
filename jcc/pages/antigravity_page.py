"""Native AI Workspace (Antigravity) page for Javad & Amir (GTK 4.8 compatible).

Supports:
- Embedded local `agy --hub` Web UI via WebKit 6.0 (loopback-only policy)
- Embedded interactive Tokyo Night terminal via Vte 3.91 (shell or `agy` CLI)
- Graceful, fully functional fallbacks when WebKit 6.0 / Vte 3.91 aren't installed yet
- Project selector, recent projects, live Git status + changed files, redacted session logs
"""

from __future__ import annotations

import shutil
import subprocess
import threading
import urllib.parse
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("GLib", "2.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gdk, GLib, Gtk, Pango

from jcc.antigravity import (
    AntigravityManager,
    AgyProbe,
    HubStatus,
    is_safe_local_url,
    probe_agy,
)
from jcc.dev_workspace import RepoStatus, inspect_folder, list_changed_files
from jcc.launcher import detect_editor, launch_command, open_directory, open_terminal_in
from jcc.widgets import clear_box, make_card, make_section_label

INSTALL_EMBED_CMD = "sudo apt install -y gir1.2-webkit-6.0 gir1.2-vte-3.91"

# Exact Tokyo Night terminal palette (matches user's GNOME Terminal profile)
TN_PALETTE_HEX = [
    "#15161e", "#f7768e", "#9ece6a", "#e0af68",
    "#7aa2f7", "#bb9af7", "#7dcfff", "#a9b1d6",
    "#414868", "#ff899d", "#9fe044", "#faba4a",
    "#8db0ff", "#c7a9ff", "#a4daff", "#c0caf5",
]


def _open_external_url(url: str) -> None:
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return
        opener = shutil.which("xdg-open")
        if opener:
            subprocess.Popen(
                [opener, url],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                shell=False,
            )
    except Exception:
        pass


class AntigravityPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        default_port = int(self.store.get_setting("agy_hub_port", 4400) or 4400)
        self.manager = AntigravityManager(default_port=default_port)
        self.probe: AgyProbe = probe_agy(check_server=False)
        self._webview = None
        self._loaded_hub_url = ""
        self._vte = None
        self._vte_spawned = False
        self._project_paths: list[str] = []
        self._selected_project = self._resolve_initial_project()
        self._subview = "hub"
        self._last_log_count = -1
        self._git_scanning = False
        self._file_dialog = None

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.add_css_class("jcc-content")
        self.root.set_vexpand(True)
        self.root.set_hexpand(True)

        # ---- Top Header + Live Status ----
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        t_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label="Antigravity Workspace", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.lbl_ver = Gtk.Label(label=f"agy {self.probe.version}")
        self.lbl_ver.add_css_class("jcc-pill-purple")
        self.lbl_status = Gtk.Label(label="● Offline")
        self.lbl_status.add_css_class("jcc-pill")
        t_row.append(title)
        t_row.append(self.lbl_ver)
        t_row.append(self.lbl_status)

        self.lbl_subtitle = Gtk.Label(
            label="Native local workspace · auth & permissions remain managed by Antigravity",
            xalign=0.0,
        )
        self.lbl_subtitle.add_css_class("jcc-muted")
        title_box.append(t_row)
        title_box.append(self.lbl_subtitle)
        hdr.append(title_box)

        # Action Controls
        self.btn_start = Gtk.Button(label="Start Hub")
        self.btn_start.add_css_class("jcc-btn-primary")
        self.btn_start.connect("clicked", self._on_start_hub)

        self.btn_stop = Gtk.Button(label="Stop Hub")
        self.btn_stop.add_css_class("jcc-danger")
        self.btn_stop.set_sensitive(False)
        self.btn_stop.connect("clicked", self._on_stop_hub)

        self.btn_browser = Gtk.Button(icon_name="web-browser-symbolic")
        self.btn_browser.add_css_class("jcc-icon-btn")
        self.btn_browser.set_tooltip_text("Open local Hub URL in browser")
        self.btn_browser.connect("clicked", self._on_open_browser)

        self.btn_pop_cli = Gtk.Button(label="Pop Out CLI")
        self.btn_pop_cli.add_css_class("jcc-btn")
        self.btn_pop_cli.connect("clicked", self._on_pop_out_cli)

        hdr.append(self.btn_start)
        hdr.append(self.btn_stop)
        hdr.append(self.btn_browser)
        hdr.append(self.btn_pop_cli)
        self.root.append(hdr)

        # ---- Project & View Switcher Toolbar ----
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.add_css_class("jcc-agy-toolbar")

        proj_lbl = Gtk.Label(label="PROJECT")
        proj_lbl.add_css_class("jcc-section-title")
        self.proj_combo = Gtk.DropDown.new_from_strings(["No project"])
        self.proj_combo.set_hexpand(True)
        self.proj_combo.connect("notify::selected", self._on_project_combo_changed)

        btn_browse = Gtk.Button(label="Browse…")
        btn_browse.add_css_class("jcc-btn")
        btn_browse.connect("clicked", self._on_browse_project)

        self.tab_buttons: dict[str, Gtk.Button] = {}
        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for key, label in (
            ("hub", "Web Hub"),
            ("terminal", "Terminal"),
            ("git", "Project & Git"),
            ("logs", "Session Logs"),
        ):
            b = Gtk.Button(label=label)
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, k=key: self._set_subview(k))
            self.tab_buttons[key] = b
            tab_box.append(b)

        bar.append(proj_lbl)
        bar.append(self.proj_combo)
        bar.append(btn_browse)
        bar.append(tab_box)
        self.root.append(bar)

        # ---- Inner Stack ----
        self.inner_stack = Gtk.Stack()
        self.inner_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.inner_stack.set_transition_duration(140)
        self.inner_stack.set_vexpand(True)
        self.inner_stack.set_hexpand(True)

        self.hub_container = self._build_hub_view()
        self.term_container = self._build_terminal_view()
        self.git_container = self._build_git_view()
        self.logs_container = self._build_logs_view()

        self.inner_stack.add_named(self.hub_container, "hub")
        self.inner_stack.add_named(self.term_container, "terminal")
        self.inner_stack.add_named(self.git_container, "git")
        self.inner_stack.add_named(self.logs_container, "logs")
        self.root.append(self.inner_stack)

        # ---- Compact Footer Bar ----
        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self.lbl_foot_proj = Gtk.Label(label="—", xalign=0.0)
        self.lbl_foot_proj.add_css_class("jcc-muted")
        self.lbl_foot_proj.set_hexpand(True)
        self.lbl_foot_proj.set_ellipsize(3)
        self.lbl_foot_port = Gtk.Label(label=f"Port {default_port}")
        self.lbl_foot_port.add_css_class("jcc-mono")
        self.lbl_foot_sessions = Gtk.Label(label="")
        self.lbl_foot_sessions.add_css_class("jcc-muted")
        foot.append(self.lbl_foot_proj)
        foot.append(self.lbl_foot_sessions)
        foot.append(self.lbl_foot_port)
        self.root.append(foot)

        self.widget = self.root
        self._populate_projects()
        self._set_subview("hub")
        self.refresh_status()
        self._probe_server_async()

    # ---------- Project helpers ----------
    def _resolve_initial_project(self) -> str:
        last = str(self.store.get_setting("agy_last_project", "") or "")
        if last and Path(last).is_dir():
            return last
        dev = Path.home() / "dev"
        if dev.is_dir():
            return str(dev)
        return str(Path.home())

    def _collect_project_paths(self) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []

        def add(path_str: str) -> None:
            if not path_str:
                return
            p = str(Path(path_str).expanduser())
            if p not in seen and Path(p).is_dir():
                seen.add(p)
                out.append(p)

        add(self._selected_project)
        for p in self.store.get_setting("agy_recent_projects", []) or []:
            add(str(p))
        for f in self.store.list_dev_folders():
            add(str(f["path"]))
        add(str(Path.home() / "dev"))
        add(str(Path.home()))
        return out

    def _populate_projects(self) -> None:
        self._project_paths = self._collect_project_paths()
        labels = [f"{Path(p).name}  —  {p}" for p in self._project_paths]
        self._suppress_combo = True
        self.proj_combo.set_model(Gtk.StringList.new(labels))
        if self._selected_project in self._project_paths:
            self.proj_combo.set_selected(self._project_paths.index(self._selected_project))
        self._suppress_combo = False
        self.lbl_foot_proj.set_text(f"Scope: {self._selected_project}")

    def _select_project(self, path_str: str) -> None:
        p = str(Path(path_str).expanduser().resolve())
        if not Path(p).is_dir():
            self.win.notify(f"⚠ Folder not found: {p}")
            return
        self._selected_project = p
        self.store.set_setting("agy_last_project", p)
        recent = [str(x) for x in (self.store.get_setting("agy_recent_projects", []) or []) if str(x) != p]
        recent.insert(0, p)
        self.store.set_setting("agy_recent_projects", recent[:10])
        self._populate_projects()
        self.refresh_git_async()
        self.win.notify(f"Project set: {Path(p).name}")

    def _on_project_combo_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if getattr(self, "_suppress_combo", False):
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self._project_paths):
            chosen = self._project_paths[idx]
            if chosen != self._selected_project:
                self._select_project(chosen)

    def _on_browse_project(self, *_args) -> None:
        dlg = Gtk.FileChooserNative.new(
            "Select Antigravity Project Directory",
            self.win,
            Gtk.FileChooserAction.SELECT_FOLDER,
            "Select",
            "Cancel",
        )
        self._file_dialog = dlg

        def on_resp(_d, resp) -> None:
            if resp == Gtk.ResponseType.ACCEPT:
                gfile = dlg.get_file()
                if gfile and gfile.get_path():
                    self._select_project(gfile.get_path())
            self._file_dialog = None

        dlg.connect("response", on_resp)
        dlg.show()

    # ---------- View builders ----------
    def _build_hub_view(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_vexpand(True)
        box.set_hexpand(True)

        if self.probe.webkit6_available:
            gi.require_version("WebKit", "6.0")
            from gi.repository import WebKit

            sub_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.lbl_hub_url = Gtk.Label(label="Hub not started", xalign=0.0)
            self.lbl_hub_url.add_css_class("jcc-muted")
            self.lbl_hub_url.set_hexpand(True)
            btn_reload = Gtk.Button(icon_name="view-refresh-symbolic")
            btn_reload.add_css_class("jcc-icon-btn")
            btn_reload.set_tooltip_text("Reload embedded Hub")
            btn_reload.connect("clicked", lambda *_: self._reload_webview())
            sub_bar.append(self.lbl_hub_url)
            sub_bar.append(btn_reload)
            box.append(sub_bar)

            wv = WebKit.WebView()
            wv.set_vexpand(True)
            wv.set_hexpand(True)
            wv.add_css_class("jcc-agy-surface")
            # Restrict navigation strictly to loopback URLs; open external auth/docs in browser.
            wv.connect("decide-policy", self._on_webview_policy)
            self._webview = wv
            self._show_hub_placeholder()
            box.append(wv)
            return box

        # Graceful fallback when gir1.2-webkit-6.0 is not installed yet
        card = make_card(accent=True, spacing=14)
        card.set_valign(Gtk.Align.CENTER)
        card.set_halign(Gtk.Align.CENTER)
        card.set_size_request(620, -1)
        card.append(make_section_label("Embedded WebView Setup"))

        h = Gtk.Label(label="Ready to Connect to Antigravity Hub", xalign=0.0)
        h.add_css_class("jcc-greeting")
        card.append(h)

        desc = Gtk.Label(
            label=(
                f"Detected agy CLI {self.probe.version} with --hub support.\n"
                "To embed the live Antigravity Web UI (and an integrated Tokyo Night terminal) "
                "directly inside Javad & Amir, install the two tiny Debian 12 GTK4 bindings "
                "(libwebkitgtk-6.0-4 is already installed):"
            ),
            xalign=0.0,
        )
        desc.set_wrap(True)
        desc.add_css_class("jcc-muted")
        card.append(desc)

        cmd_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cmd_entry = Gtk.Entry(text=INSTALL_EMBED_CMD)
        cmd_entry.set_editable(False)
        cmd_entry.set_hexpand(True)
        cmd_entry.add_css_class("jcc-mono")
        btn_copy = Gtk.Button(label="Copy")
        btn_copy.add_css_class("jcc-btn")
        btn_copy.connect("clicked", lambda *_: self._copy_text(INSTALL_EMBED_CMD, "Install command copied"))
        cmd_row.append(cmd_entry)
        cmd_row.append(btn_copy)
        card.append(cmd_row)

        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        b_start = Gtk.Button(label="Start Hub & Open in Browser")
        b_start.add_css_class("jcc-btn-primary")
        b_start.connect("clicked", self._on_start_and_open_browser)
        b_cli = Gtk.Button(label="Launch agy CLI in Terminal")
        b_cli.add_css_class("jcc-btn")
        b_cli.connect("clicked", self._on_pop_out_cli)
        actions.append(b_start)
        actions.append(b_cli)
        card.append(actions)

        wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        wrapper.set_vexpand(True)
        wrapper.set_hexpand(True)
        wrapper.set_valign(Gtk.Align.CENTER)
        wrapper.append(card)
        box.append(wrapper)
        return box

    def _build_terminal_view(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_vexpand(True)
        box.set_hexpand(True)

        tbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl = make_section_label("Integrated Project Terminal")
        lbl.set_hexpand(True)
        btn_shell = Gtk.Button(label="New Shell")
        btn_shell.add_css_class("jcc-btn")
        btn_shell.connect("clicked", lambda *_: self._spawn_vte(run_agy=False))
        btn_agy = Gtk.Button(label="Run agy in Project")
        btn_agy.add_css_class("jcc-btn-primary")
        btn_agy.connect("clicked", self._confirm_and_run_agy_in_vte)
        tbar.append(lbl)
        tbar.append(btn_shell)
        tbar.append(btn_agy)
        box.append(tbar)

        if self.probe.vte_available:
            gi.require_version("Vte", "3.91")
            from gi.repository import Vte

            term = Vte.Terminal()
            term.set_vexpand(True)
            term.set_hexpand(True)
            term.set_scrollback_lines(10000)
            term.set_cursor_blink_mode(Vte.CursorBlinkMode.ON)
            font_desc = Pango.FontDescription.from_string("JetBrainsMono Nerd Font Mono 10.5")
            term.set_font(font_desc)

            bg = Gdk.RGBA()
            bg.parse("#1a1b26")
            fg = Gdk.RGBA()
            fg.parse("#c0caf5")
            palette = []
            for h in TN_PALETTE_HEX:
                c = Gdk.RGBA()
                c.parse(h)
                palette.append(c)
            term.set_colors(fg, bg, palette)

            sw = Gtk.ScrolledWindow()
            sw.set_vexpand(True)
            sw.set_hexpand(True)
            sw.add_css_class("jcc-agy-surface")
            sw.set_child(term)
            self._vte = term
            box.append(sw)
            return box

        card = make_card(spacing=12)
        card.set_valign(Gtk.Align.CENTER)
        card.set_halign(Gtk.Align.CENTER)
        card.set_size_request(560, -1)
        card.append(make_section_label("Integrated Terminal Fallback"))
        desc = Gtk.Label(
            label=(
                "Install `gir1.2-vte-3.91` to embed a native Tokyo Night terminal right inside this tab. "
                "Meanwhile, you can launch your existing Tokyo Night GNOME Terminal directly:"
            ),
            xalign=0.0,
        )
        desc.set_wrap(True)
        desc.add_css_class("jcc-muted")
        card.append(desc)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        b_term = Gtk.Button(label="Open Terminal in Project")
        b_term.add_css_class("jcc-btn")
        b_term.connect("clicked", lambda *_: self._open_ext_terminal())
        b_agy = Gtk.Button(label="Launch agy CLI")
        b_agy.add_css_class("jcc-btn-primary")
        b_agy.connect("clicked", self._on_pop_out_cli)
        btns.append(b_term)
        btns.append(b_agy)
        card.append(btns)

        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        wrap.set_vexpand(True)
        wrap.set_valign(Gtk.Align.CENTER)
        wrap.append(card)
        box.append(wrap)
        return box

    def _build_git_view(self) -> Gtk.Widget:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        # Selected Project Card
        self.proj_card = make_card(accent=True, spacing=10)
        p_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        p_lbl = make_section_label("Selected Project & Git Status")
        p_lbl.set_hexpand(True)
        btn_ref = Gtk.Button(label="Refresh")
        btn_ref.add_css_class("jcc-btn")
        btn_ref.connect("clicked", lambda *_: self.refresh_git_async())
        p_hdr.append(p_lbl)
        p_hdr.append(btn_ref)
        self.proj_card.append(p_hdr)

        self.lbl_git_title = Gtk.Label(label="—", xalign=0.0)
        self.lbl_git_title.add_css_class("jcc-card-title")
        self.lbl_git_path = Gtk.Label(label="—", xalign=0.0)
        self.lbl_git_path.add_css_class("jcc-muted")
        self.lbl_git_path.set_ellipsize(3)
        self.git_badges_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_git_commit = Gtk.Label(label="", xalign=0.0)
        self.lbl_git_commit.add_css_class("jcc-muted")
        self.lbl_git_commit.set_wrap(True)

        p_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_dir = Gtk.Button(label="Open Folder")
        b_dir.add_css_class("jcc-btn")
        b_dir.connect("clicked", lambda *_: self._open_ext_dir())
        b_term = Gtk.Button(label="Open Terminal")
        b_term.add_css_class("jcc-btn")
        b_term.connect("clicked", lambda *_: self._open_ext_terminal())
        b_ed = Gtk.Button(label="Open Editor")
        b_ed.add_css_class("jcc-btn")
        b_ed.connect("clicked", lambda *_: self._open_ext_editor())
        b_gh = Gtk.Button(label="Review & Commit in GitHub")
        b_gh.add_css_class("jcc-btn-primary")
        b_gh.connect("clicked", lambda *_: self.win.open_github_review(self._selected_project))
        p_btns.append(b_dir)
        p_btns.append(b_term)
        p_btns.append(b_ed)
        p_btns.append(b_gh)

        self.proj_card.append(self.lbl_git_title)
        self.proj_card.append(self.lbl_git_path)
        self.proj_card.append(self.git_badges_box)
        self.proj_card.append(self.lbl_git_commit)
        self.proj_card.append(p_btns)
        body.append(self.proj_card)

        # Changed Files
        chg_card = make_card(spacing=8)
        chg_card.append(make_section_label("Changed Files"))
        self.changed_files_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        chg_card.append(self.changed_files_box)
        body.append(chg_card)

        # Recent Projects
        rec_card = make_card(spacing=8)
        rec_card.append(make_section_label("Recent Projects"))
        self.recent_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        rec_card.append(self.recent_box)
        body.append(rec_card)

        sw.set_child(body)
        return sw

    def _build_logs_view(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_vexpand(True)

        lbar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_server_info = Gtk.Label(label="Server: checking…", xalign=0.0)
        self.lbl_server_info.add_css_class("jcc-muted")
        self.lbl_server_info.set_hexpand(True)

        b_ref = Gtk.Button(label="Check Server")
        b_ref.add_css_class("jcc-btn")
        b_ref.connect("clicked", lambda *_: self._probe_server_async())
        b_copy = Gtk.Button(label="Copy")
        b_copy.add_css_class("jcc-btn")
        b_copy.connect("clicked", self._on_copy_logs)
        b_clr = Gtk.Button(label="Clear")
        b_clr.add_css_class("jcc-danger")
        b_clr.connect("clicked", self._on_clear_logs)

        lbar.append(self.lbl_server_info)
        lbar.append(b_ref)
        lbar.append(b_copy)
        lbar.append(b_clr)
        box.append(lbar)

        note = Gtk.Label(
            label="Security filter active: auth tokens, API keys, cookies, and bearer headers are automatically redacted.",
            xalign=0.0,
        )
        note.add_css_class("jcc-muted")
        box.append(note)

        self.log_buf = Gtk.TextBuffer()
        tv = Gtk.TextView(buffer=self.log_buf)
        tv.set_editable(False)
        tv.set_cursor_visible(False)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.add_css_class("jcc-agy-log")
        tv.set_left_margin(12)
        tv.set_right_margin(12)
        tv.set_top_margin(10)
        tv.set_bottom_margin(10)

        sw = Gtk.ScrolledWindow()
        sw.set_vexpand(True)
        sw.add_css_class("jcc-agy-surface")
        sw.set_child(tv)
        box.append(sw)
        return box

    # ---------- Navigation & WebView policy ----------
    def _set_subview(self, key: str) -> None:
        self._subview = key
        self.inner_stack.set_visible_child_name(key)
        for k, b in self.tab_buttons.items():
            if k == key:
                b.remove_css_class("jcc-btn")
                b.add_css_class("jcc-btn-primary")
            else:
                b.remove_css_class("jcc-btn-primary")
                b.add_css_class("jcc-btn")
        if key == "git":
            self.refresh_git_async()
        elif key == "logs":
            self._render_logs()
        elif key == "terminal" and self._vte is not None and not self._vte_spawned:
            self._spawn_vte(run_agy=False)

    def _show_hub_placeholder(self) -> None:
        if self._webview is None:
            return
        html = """<!doctype html><html><body style="background:#0f111a;color:#c0caf5;font-family:Inter,sans-serif;display:flex;align-items:center;justify-content:center;height:100vh;margin:0;">
        <div style="text-align:center;max-width:460px;padding:32px;border:1px solid rgba(125,207,255,0.28);border-radius:18px;background:#161824;">
          <div style="color:#bb9af7;font-size:11px;letter-spacing:2px;font-weight:700;margin-bottom:8px;">ANTIGRAVITY WORKSPACE</div>
          <h2 style="margin:0 0 10px 0;color:#eef2ff;">Local Hub Is Stopped</h2>
          <p style="margin:0;color:#7982a9;font-size:13px;line-height:1.5;">
            Select a project directory above and click <strong style="color:#7dcfff;">Start Hub</strong> to launch the real Antigravity Web UI on localhost inside this panel.
          </p>
        </div></body></html>"""
        self._webview.load_html(html, "http://127.0.0.1/")

    def _on_webview_policy(self, _webview, decision, decision_type) -> bool:
        try:
            gi.require_version("WebKit", "6.0")
            from gi.repository import WebKit

            if decision_type in (
                WebKit.PolicyDecisionType.NAVIGATION_ACTION,
                WebKit.PolicyDecisionType.NEW_WINDOW_ACTION,
            ):
                nav = decision.get_navigation_action()
                uri = nav.get_request().get_uri() or ""
                if uri.startswith("data:") or uri == "about:blank" or is_safe_local_url(uri):
                    return False
                # Route external links (OAuth, docs) safely to the system browser.
                _open_external_url(uri)
                decision.ignore()
                self.win.notify("Opened external link in browser")
                return True
        except Exception:
            pass
        return False

    def _reload_webview(self) -> None:
        if self._webview is not None and self._loaded_hub_url and is_safe_local_url(self._loaded_hub_url):
            self._webview.reload()

    # ---------- Hub / CLI actions ----------
    def _on_start_hub(self, *_args) -> None:
        port = int(self.store.get_setting("agy_hub_port", 4400) or 4400)
        ok, msg = self.manager.start_hub(
            self._selected_project,
            port=port,
            on_ready=lambda st: GLib.idle_add(self._on_hub_ready, st),
        )
        self.win.notify(msg if ok else f"⚠ {msg}")
        self.refresh_status()
        self._render_logs()

    def _on_start_and_open_browser(self, *_args) -> None:
        port = int(self.store.get_setting("agy_hub_port", 4400) or 4400)
        ok, msg = self.manager.start_hub(
            self._selected_project,
            port=port,
            on_ready=lambda st: GLib.idle_add(self._on_hub_ready_open_browser, st),
        )
        self.win.notify(msg if ok else f"⚠ {msg}")
        self.refresh_status()

    def _on_hub_ready(self, st: HubStatus) -> bool:
        self.refresh_status()
        if st.url and is_safe_local_url(st.url):
            self._load_hub_url(st.url)
            self.win.notify(f"Antigravity Hub ready at {st.url}")
        return False

    def _on_hub_ready_open_browser(self, st: HubStatus) -> bool:
        self._on_hub_ready(st)
        if st.url and is_safe_local_url(st.url):
            _open_external_url(st.url)
        return False

    def _load_hub_url(self, url: str) -> None:
        if self._webview is None or not is_safe_local_url(url):
            return
        if url != self._loaded_hub_url:
            self._loaded_hub_url = url
            self._webview.load_uri(url)
            if hasattr(self, "lbl_hub_url"):
                self.lbl_hub_url.set_text(url)

    def _on_stop_hub(self, *_args) -> None:
        ok, msg = self.manager.stop_hub()
        self._loaded_hub_url = ""
        if self._webview is not None:
            self._show_hub_placeholder()
            if hasattr(self, "lbl_hub_url"):
                self.lbl_hub_url.set_text("Hub stopped")
        self.win.notify(msg if ok else f"⚠ {msg}")
        self.refresh_status()
        self._render_logs()

    def _on_open_browser(self, *_args) -> None:
        st = self.manager.status()
        if st.url and is_safe_local_url(st.url):
            _open_external_url(st.url)
            self.win.notify(f"Opened {st.url}")
        else:
            self.win.notify("Start the Hub first to open it in browser")

    def _on_pop_out_cli(self, *_args) -> None:
        argv = self.manager.build_cli_argv(self._selected_project)
        if not argv:
            self.win.notify("⚠ `agy` CLI not found")
            return
        ok, msg = launch_command(f"gnome-terminal --working-directory={self._selected_project} -- {argv[0]} --add-dir {self._selected_project}")
        self.win.notify(msg if ok else f"⚠ {msg}")

    # ---------- VTE Terminal helpers ----------
    def _spawn_vte(self, run_agy: bool) -> None:
        if self._vte is None:
            return
        proj = self._selected_project
        if run_agy:
            argv = self.manager.build_cli_argv(proj)
            if not argv:
                self.win.notify("⚠ `agy` CLI not found")
                return
        else:
            shell = shutil.which("zsh") or shutil.which("bash") or "/bin/sh"
            argv = [shell]

        try:
            self._vte.spawn_async(
                0,  # Vte.PtyFlags.DEFAULT
                proj,
                argv,
                None,
                GLib.SpawnFlags.DEFAULT,
                None,
                None,
                -1,
                None,
                lambda _term, _pid, err: self._on_vte_spawned(err, run_agy),
            )
            self._vte_spawned = True
        except Exception as exc:
            self.win.notify(f"⚠ Terminal spawn failed: {exc}")

    def _on_vte_spawned(self, err, run_agy: bool) -> None:
        if err is not None:
            self.win.notify(f"⚠ Terminal error: {err.message}")
        else:
            self.win.notify("agy CLI started in workspace terminal" if run_agy else "Shell started in project")

    def _confirm_and_run_agy_in_vte(self, *_args) -> None:
        if self._vte is None:
            self._on_pop_out_cli()
            return
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Launch Antigravity CLI")
        dlg.set_default_size(420, -1)
        dlg.add_css_class("jcc-window")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)

        lbl = Gtk.Label(
            label=f"Launch `agy --add-dir` inside:\n{self._selected_project}\n\nAntigravity's native permission prompts remain active.",
            xalign=0.0,
        )
        lbl.set_wrap(True)
        box.append(lbl)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)
        b_cancel = Gtk.Button(label="Cancel")
        b_cancel.add_css_class("jcc-btn")
        b_cancel.connect("clicked", lambda *_: dlg.destroy())
        b_go = Gtk.Button(label="Launch agy")
        b_go.add_css_class("jcc-btn-primary")

        def go(*_a) -> None:
            dlg.destroy()
            self._spawn_vte(run_agy=True)

        b_go.connect("clicked", go)
        btns.append(b_cancel)
        btns.append(b_go)
        box.append(btns)
        dlg.set_child(box)
        dlg.present()

    # ---------- Status / Git / Logs ----------
    def refresh_status(self) -> None:
        st = self.manager.status()
        if st.state == "online_managed":
            self.lbl_status.set_text(f"● Online (PID {st.pid})")
            self.btn_stop.set_sensitive(True)
            self.btn_start.set_sensitive(False)
            self.btn_browser.set_sensitive(True)
            if self._webview is not None and not self._loaded_hub_url:
                self._load_hub_url(st.url)
        elif st.state == "online_external":
            self.lbl_status.set_text("● Attached (External)")
            self.btn_stop.set_sensitive(False)
            self.btn_start.set_sensitive(False)
            self.btn_browser.set_sensitive(True)
            if self._webview is not None and not self._loaded_hub_url:
                self._load_hub_url(st.url)
        elif st.state == "starting":
            self.lbl_status.set_text("● Starting…")
            self.btn_stop.set_sensitive(True)
            self.btn_start.set_sensitive(False)
            self.btn_browser.set_sensitive(False)
        elif st.state == "error":
            self.lbl_status.set_text("● Error")
            self.btn_stop.set_sensitive(False)
            self.btn_start.set_sensitive(True)
            self.btn_browser.set_sensitive(False)
        else:
            self.lbl_status.set_text("● Offline")
            self.btn_stop.set_sensitive(False)
            self.btn_start.set_sensitive(True)
            self.btn_browser.set_sensitive(False)

        self.lbl_foot_port.set_text(f"Port {st.port}")
        if self._subview == "logs":
            self._render_logs()

    def _probe_server_async(self) -> None:
        def worker() -> None:
            p = probe_agy(check_server=True)
            GLib.idle_add(self._apply_probe, p)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_probe(self, p: AgyProbe) -> bool:
        if getattr(self.win, "_closing", False):
            return False
        self.probe = p
        self.lbl_ver.set_text(f"agy {p.version}")
        self.lbl_server_info.set_text(f"Shared CLI server: {p.server_status}  ·  Existing agy CLI sessions: {p.existing_cli_count}")
        self.lbl_foot_sessions.set_text(f"{p.existing_cli_count} CLI session(s)")
        return False

    def refresh_git_async(self) -> None:
        if self._git_scanning:
            return
        self._git_scanning = True
        proj = self._selected_project

        def worker() -> None:
            st = inspect_folder(Path(proj).name, proj)
            changed = list_changed_files(proj) if st.is_git else []
            GLib.idle_add(self._render_git, st, changed)

        threading.Thread(target=worker, daemon=True).start()

    def _render_git(self, st: RepoStatus, changed: list[tuple[str, str]]) -> bool:
        self._git_scanning = False
        if getattr(self.win, "_closing", False):
            return False
        self.lbl_git_title.set_text(st.label)
        self.lbl_git_path.set_text(st.path)
        clear_box(self.git_badges_box)

        if not st.exists:
            b = Gtk.Label(label="MISSING")
            b.add_css_class("jcc-pill-red")
            self.git_badges_box.append(b)
            self.lbl_git_commit.set_text("")
        elif st.is_git:
            br = Gtk.Label(label=f"branch: {st.branch}")
            br.add_css_class("jcc-pill")
            self.git_badges_box.append(br)
            if st.dirty_count or st.untracked_count:
                d = Gtk.Label(label=f"{st.dirty_count} modified · {st.untracked_count} untracked")
                d.add_css_class("jcc-pill-warn")
                self.git_badges_box.append(d)
            else:
                c = Gtk.Label(label="CLEAN")
                c.add_css_class("jcc-pill-green")
                self.git_badges_box.append(c)
            if st.ahead or st.behind:
                ab = Gtk.Label(label=f"↑{st.ahead} ↓{st.behind}")
                ab.add_css_class("jcc-pill-purple")
                self.git_badges_box.append(ab)
            self.lbl_git_commit.set_text(
                f"Last commit ({st.last_commit_rel}): {st.last_commit}" if st.last_commit else "No commits yet."
            )
        else:
            b = Gtk.Label(label="Not a Git repository")
            b.add_css_class("jcc-pill-purple")
            self.git_badges_box.append(b)
            self.lbl_git_commit.set_text("")

        clear_box(self.changed_files_box)
        if not changed:
            lbl = Gtk.Label(
                label="Working tree clean." if st.is_git else "Select a Git repository to view changed files.",
                xalign=0.0,
            )
            lbl.add_css_class("jcc-muted")
            self.changed_files_box.append(lbl)
        else:
            for code, rel in changed:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                badge = Gtk.Label(label=code)
                badge.add_css_class("jcc-pill-warn" if code != "??" else "jcc-pill-purple")
                badge.set_size_request(34, -1)
                fp = Gtk.Label(label=rel, xalign=0.0)
                fp.add_css_class("jcc-mono")
                fp.set_ellipsize(3)
                fp.set_hexpand(True)
                row.append(badge)
                row.append(fp)
                self.changed_files_box.append(row)

        clear_box(self.recent_box)
        recent = [str(x) for x in (self.store.get_setting("agy_recent_projects", []) or [])]
        if not recent:
            lbl = Gtk.Label(label="Switch projects above to build your recent list.", xalign=0.0)
            lbl.add_css_class("jcc-muted")
            self.recent_box.append(lbl)
        else:
            for p in recent[:6]:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                lbl = Gtk.Label(label=f"{Path(p).name}  —  {p}", xalign=0.0)
                lbl.add_css_class("jcc-mono")
                lbl.set_hexpand(True)
                lbl.set_ellipsize(3)
                btn = Gtk.Button(label="Use")
                btn.add_css_class("jcc-btn")
                btn.connect("clicked", lambda *_, path=p: self._select_project(path))
                row.append(lbl)
                row.append(btn)
                self.recent_box.append(row)
        return False

    def _render_logs(self) -> None:
        lines = self.manager.get_logs()
        if len(lines) == self._last_log_count:
            return
        self._last_log_count = len(lines)
        self.log_buf.set_text("\n".join(lines) if lines else "No managed Hub session logs yet.")

    def _on_copy_logs(self, *_args) -> None:
        self._copy_text("\n".join(self.manager.get_logs()), "Session logs copied")

    def _on_clear_logs(self, *_args) -> None:
        self.manager.clear_logs()
        self._last_log_count = -1
        self._render_logs()

    def _copy_text(self, text: str, ok_msg: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(text)
            self.win.notify(ok_msg)

    def _open_ext_dir(self) -> None:
        ok, msg = open_directory(self._selected_project)
        self.win.notify(msg if ok else f"⚠ {msg}")

    def _open_ext_terminal(self) -> None:
        ok, msg = open_terminal_in(self._selected_project, str(self.store.get_setting("terminal_cmd", "gnome-terminal")))
        self.win.notify(msg if ok else f"⚠ {msg}")

    def _open_ext_editor(self) -> None:
        ed = detect_editor(str(self.store.get_setting("editor_cmd", "")))
        if not ed:
            self.win.notify("⚠ No editor found — configure in Settings")
            return
        ok, msg = launch_command(f"{ed} {self._selected_project}")
        self.win.notify(msg if ok else f"⚠ {msg}")

    def shutdown(self) -> None:
        """Stop ONLY JCC-managed Hub process on app exit."""
        if self.manager.status().managed:
            self.manager.stop_hub()
