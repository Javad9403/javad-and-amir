"""GitHub Command Center page: Auth, Repos, Git & Review, Issues, PRs, Actions."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from jcc.git_ops import (
    GitFullStatus,
    clone_repo,
    commit_selected,
    create_branch,
    delete_branch,
    fetch,
    get_commit_log,
    get_diff,
    get_full_status,
    link_remote_origin,
    pull_safe,
    push,
    switch_branch,
)
from jcc.github_client import AuthInfo, GitHubClient
from jcc.widgets import clear_box, make_card, make_section_label


class GitHubPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.client = GitHubClient()

        self._auth = AuthInfo(connected=False, method="none")
        self._repos: list[dict] = []
        self._local_paths: list[str] = []
        self._selected_local = self._initial_local_project()
        self._active_slug = ""  # owner/repo for Issues/PRs/Actions
        self._file_checks: dict[str, Gtk.CheckButton] = {}
        self._git_status = GitFullStatus()
        self._subview = "repos"
        self._suppress_local = False
        self._suppress_branch = False
        self._issue_state = "open"
        self._pr_state = "open"
        self._selected_pr: dict | None = None
        self._selected_run_id: int | None = None
        self._initialized = False

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.add_css_class("jcc-content")
        self.root.set_vexpand(True)
        self.root.set_hexpand(True)

        # ---- Header ----
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tbox.set_hexpand(True)
        trow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label="GitHub Command Center", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.lbl_auth = Gtk.Label(label="● Checking auth…")
        self.lbl_auth.add_css_class("jcc-pill")
        self.lbl_slug = Gtk.Label(label="No repo linked")
        self.lbl_slug.add_css_class("jcc-pill-purple")
        trow.append(title)
        trow.append(self.lbl_auth)
        trow.append(self.lbl_slug)

        self.lbl_sub = Gtk.Label(
            label="OAuth / gh session · tokens never displayed · explicit review before commit, merge, or rerun",
            xalign=0.0,
        )
        self.lbl_sub.add_css_class("jcc-muted")
        tbox.append(trow)
        tbox.append(self.lbl_sub)
        hdr.append(tbox)

        self.btn_auth = Gtk.Button(label="Connect OAuth")
        self.btn_auth.add_css_class("jcc-btn-primary")
        self.btn_auth.connect("clicked", self._on_auth_button)

        btn_refresh = Gtk.Button(icon_name="view-refresh-symbolic")
        btn_refresh.add_css_class("jcc-icon-btn")
        btn_refresh.set_tooltip_text("Refresh GitHub & Git status")
        btn_refresh.connect("clicked", lambda *_: self.refresh_all_async())

        hdr.append(self.btn_auth)
        hdr.append(btn_refresh)
        self.root.append(hdr)

        # ---- Subview Toolbar ----
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        bar.add_css_class("jcc-agy-toolbar")

        plbl = Gtk.Label(label="LOCAL")
        plbl.add_css_class("jcc-section-title")
        self.local_combo = Gtk.DropDown.new_from_strings(["Select project"])
        self.local_combo.set_hexpand(True)
        self.local_combo.connect("notify::selected", self._on_local_combo_changed)

        self.tab_buttons: dict[str, Gtk.Button] = {}
        tgroup = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for key, label in (
            ("repos", "Repos"),
            ("git", "Git & Review"),
            ("issues", "Issues"),
            ("prs", "Pull Requests"),
            ("actions", "Actions"),
        ):
            b = Gtk.Button(label=label)
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, k=key: self.set_subview(k))
            self.tab_buttons[key] = b
            tgroup.append(b)

        bar.append(plbl)
        bar.append(self.local_combo)
        bar.append(tgroup)
        self.root.append(bar)

        # ---- Inner Stack ----
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(140)
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)

        self.stack.add_named(self._build_repos_view(), "repos")
        self.stack.add_named(self._build_git_view(), "git")
        self.stack.add_named(self._build_issues_view(), "issues")
        self.stack.add_named(self._build_prs_view(), "prs")
        self.stack.add_named(self._build_actions_view(), "actions")
        self.root.append(self.stack)

        self.widget = self.root
        self._populate_local_projects()
        self.set_subview("repos")

    # ---------- External entrypoints ----------
    def ensure_loaded(self) -> None:
        if not self._initialized:
            self._initialized = True
            self.refresh_all_async()

    def open_project_for_review(self, path_str: str) -> None:
        p = str(Path(path_str).expanduser().resolve())
        if Path(p).is_dir():
            self._selected_local = p
            self.store.set_setting("github_last_project", p)
            self._populate_local_projects()
        self.ensure_loaded()
        self.set_subview("git")
        self.refresh_git_async()

    def set_subview(self, key: str) -> None:
        self._subview = key
        self.stack.set_visible_child_name(key)
        for k, b in self.tab_buttons.items():
            if k == key:
                b.remove_css_class("jcc-btn")
                b.add_css_class("jcc-btn-primary")
            else:
                b.remove_css_class("jcc-btn-primary")
                b.add_css_class("jcc-btn")
        if key == "git":
            self.refresh_git_async()
        elif key == "issues":
            self.refresh_issues_async()
        elif key == "prs":
            self.refresh_prs_async()
        elif key == "actions":
            self.refresh_actions_async()

    # ---------- Helpers ----------
    def _initial_local_project(self) -> str:
        last = str(self.store.get_setting("github_last_project", "") or "")
        if last and Path(last).is_dir():
            return last
        dev = Path.home() / "dev"
        if dev.is_dir():
            return str(dev)
        return str(Path.home())

    def _populate_local_projects(self) -> None:
        seen: set[str] = set()
        paths: list[str] = []

        def add(ps: str) -> None:
            if not ps:
                return
            p = str(Path(ps).expanduser())
            if p not in seen and Path(p).is_dir():
                seen.add(p)
                paths.append(p)

        add(self._selected_local)
        for p in self.store.get_setting("agy_recent_projects", []) or []:
            add(str(p))
        for f in self.store.list_dev_folders():
            add(str(f["path"]))
        self._local_paths = paths
        labels = [f"{Path(p).name}  —  {p}" for p in paths]
        self._suppress_local = True
        self.local_combo.set_model(Gtk.StringList.new(labels))
        if self._selected_local in paths:
            self.local_combo.set_selected(paths.index(self._selected_local))
        self._suppress_local = False

        links = self.store.get_setting("github_links", {}) or {}
        if self._selected_local in links:
            self._set_active_slug(links[self._selected_local])

    def _set_active_slug(self, slug: str) -> None:
        self._active_slug = slug.strip()
        self.lbl_slug.set_text(self._active_slug if self._active_slug else "No repo linked")

    def _split_slug(self) -> tuple[str, str] | None:
        if "/" in self._active_slug:
            o, r = self._active_slug.split("/", 1)
            if o and r:
                return o, r
        return None

    def _on_local_combo_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_local:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self._local_paths):
            self._selected_local = self._local_paths[idx]
            self.store.set_setting("github_last_project", self._selected_local)
            links = self.store.get_setting("github_links", {}) or {}
            if self._selected_local in links:
                self._set_active_slug(links[self._selected_local])
            self.refresh_git_async()

    def _confirm(self, title: str, body: str, confirm_label: str, on_confirm: Callable[[], None], danger: bool = False) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title=title)
        dlg.set_default_size(430, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        lbl = Gtk.Label(label=body, xalign=0.0)
        lbl.set_wrap(True)
        box.append(lbl)
        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)
        bc = Gtk.Button(label="Cancel")
        bc.add_css_class("jcc-btn")
        bc.connect("clicked", lambda *_: dlg.destroy())
        bo = Gtk.Button(label=confirm_label)
        bo.add_css_class("jcc-danger" if danger else "jcc-btn-primary")
        bo.connect("clicked", lambda *_: (dlg.destroy(), on_confirm()))
        btns.append(bc)
        btns.append(bo)
        box.append(btns)
        dlg.set_child(box)
        dlg.present()

    # ---------- View 1: Overview & Repos ----------
    def _build_repos_view(self) -> Gtk.Widget:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        # Stats strip
        stats = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        stats.set_homogeneous(True)
        self.stat_total = self._stat_card("REPOSITORIES", "—")
        self.stat_private = self._stat_card("PRIVATE", "—")
        self.stat_public = self._stat_card("PUBLIC", "—")
        self.stat_scopes = self._stat_card("AUTH METHOD", "—")
        for c, _ in (self.stat_total, self.stat_private, self.stat_public, self.stat_scopes):
            stats.append(c)
        body.append(stats)

        # Activity + Filter bar
        act_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.repo_search = Gtk.Entry(placeholder_text="Filter repositories…")
        self.repo_search.set_hexpand(True)
        self.repo_search.connect("changed", lambda *_: self._render_repos())
        btn_new = Gtk.Button(label="+ New Repo")
        btn_new.add_css_class("jcc-btn-primary")
        btn_new.connect("clicked", lambda *_: self._open_new_repo_dialog())
        act_row.append(self.repo_search)
        act_row.append(btn_new)
        body.append(act_row)

        self.repos_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.append(self.repos_box)

        # Recent GitHub activity
        ev_card = make_card(spacing=8)
        ev_card.append(make_section_label("Recent GitHub Activity"))
        self.events_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        ev_card.append(self.events_box)
        body.append(ev_card)

        sw.set_child(body)
        return sw

    @staticmethod
    def _stat_card(label: str, value: str) -> tuple[Gtk.Box, Gtk.Label]:
        c = make_card(spacing=4)
        c.append(make_section_label(label))
        v = Gtk.Label(label=value, xalign=0.0)
        v.add_css_class("jcc-big-value")
        c.append(v)
        return c, v

    # ---------- View 2: Git & Review ----------
    def _build_git_view(self) -> Gtk.Widget:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_vexpand(True)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # Branch & Remote Toolbar
        top_card = make_card(accent=True, spacing=10)
        br_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        blbl = Gtk.Label(label="BRANCH")
        blbl.add_css_class("jcc-section-title")
        self.branch_combo = Gtk.DropDown.new_from_strings(["—"])
        self.branch_combo.connect("notify::selected", self._on_branch_selected)

        btn_new_br = Gtk.Button(label="+ Branch")
        btn_new_br.add_css_class("jcc-btn")
        btn_new_br.connect("clicked", lambda *_: self._open_new_branch_dialog())

        btn_del_br = Gtk.Button(label="Delete Branch")
        btn_del_br.add_css_class("jcc-danger")
        btn_del_br.connect("clicked", self._on_delete_branch)

        sp = Gtk.Box()
        sp.set_hexpand(True)

        self.lbl_git_sync = Gtk.Label(label="—")
        self.lbl_git_sync.add_css_class("jcc-pill")
        btn_agy = Gtk.Button(label="Open in Antigravity")
        btn_agy.add_css_class("jcc-btn-primary")
        btn_agy.connect("clicked", lambda *_: self.win.open_in_antigravity(self._selected_local))

        br_row.append(blbl)
        br_row.append(self.branch_combo)
        br_row.append(btn_new_br)
        br_row.append(btn_del_br)
        br_row.append(sp)
        br_row.append(self.lbl_git_sync)
        br_row.append(btn_agy)
        top_card.append(br_row)

        ops_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_fetch = Gtk.Button(label="Fetch")
        b_fetch.add_css_class("jcc-btn")
        b_fetch.connect("clicked", lambda *_: self._run_git_op("Fetch", lambda: fetch(self._selected_local)))
        b_pull = Gtk.Button(label="Pull (ff-only)")
        b_pull.add_css_class("jcc-btn")
        b_pull.connect("clicked", lambda *_: self._run_git_op("Pull", lambda: pull_safe(self._selected_local)))
        b_push = Gtk.Button(label="Push")
        b_push.add_css_class("jcc-btn-primary")
        b_push.connect("clicked", self._confirm_push)
        self.lbl_git_remote = Gtk.Label(label="", xalign=1.0)
        self.lbl_git_remote.add_css_class("jcc-muted")
        self.lbl_git_remote.set_hexpand(True)
        self.lbl_git_remote.set_ellipsize(3)
        ops_row.append(b_fetch)
        ops_row.append(b_pull)
        ops_row.append(b_push)
        ops_row.append(self.lbl_git_remote)
        top_card.append(ops_row)
        body.append(top_card)

        # Split: Files+Commit on left, Diff viewer on right
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

        left_card = make_card(spacing=8)
        left_card.set_size_request(360, -1)
        fhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        fl = make_section_label("Working Tree (Review & Select)")
        fl.set_hexpand(True)
        b_all = Gtk.Button(label="All")
        b_all.add_css_class("jcc-btn")
        b_all.connect("clicked", lambda *_: self._set_all_checks(True))
        b_none = Gtk.Button(label="None")
        b_none.add_css_class("jcc-btn")
        b_none.connect("clicked", lambda *_: self._set_all_checks(False))
        fhdr.append(fl)
        fhdr.append(b_all)
        fhdr.append(b_none)
        left_card.append(fhdr)

        self.files_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        fsw = Gtk.ScrolledWindow()
        fsw.set_min_content_height(190)
        fsw.set_child(self.files_box)
        left_card.append(fsw)

        self.commit_entry = Gtk.Entry(placeholder_text="Commit message for selected files…")
        btn_commit = Gtk.Button(label="Commit Selected")
        btn_commit.add_css_class("jcc-btn-primary")
        btn_commit.connect("clicked", self._on_commit_selected)
        left_card.append(self.commit_entry)
        left_card.append(btn_commit)

        diff_card = make_card(spacing=8)
        diff_card.set_hexpand(True)
        self.lbl_diff_title = make_section_label("Diff / Commit Preview")
        diff_card.append(self.lbl_diff_title)
        self.diff_buf = Gtk.TextBuffer()
        tv = Gtk.TextView(buffer=self.diff_buf)
        tv.set_editable(False)
        tv.set_cursor_visible(False)
        tv.add_css_class("jcc-diff-view")
        tv.set_left_margin(10)
        tv.set_right_margin(10)
        tv.set_top_margin(8)
        tv.set_bottom_margin(8)
        dsw = Gtk.ScrolledWindow()
        dsw.set_min_content_height(260)
        dsw.set_vexpand(True)
        dsw.set_child(tv)
        diff_card.append(dsw)

        split.append(left_card)
        split.append(diff_card)
        body.append(split)

        # Commit History
        hist_card = make_card(spacing=8)
        hist_card.append(make_section_label("Commit History (click to inspect diff)"))
        self.commits_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        hist_card.append(self.commits_box)
        body.append(hist_card)

        sw.set_child(body)
        return sw

    # ---------- View 3: Issues ----------
    def _build_issues_view(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for st in ("open", "closed", "all"):
            b = Gtk.Button(label=st.capitalize())
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, s=st: (setattr(self, "_issue_state", s), self.refresh_issues_async()))
            bar.append(b)
        sp = Gtk.Box()
        sp.set_hexpand(True)
        btn_new = Gtk.Button(label="+ New Issue")
        btn_new.add_css_class("jcc-btn-primary")
        btn_new.connect("clicked", lambda *_: self._open_issue_dialog(None))
        bar.append(sp)
        bar.append(btn_new)
        box.append(bar)

        sw = Gtk.ScrolledWindow()
        sw.set_vexpand(True)
        self.issues_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        sw.set_child(self.issues_box)
        box.append(sw)
        return box

    # ---------- View 4: Pull Requests ----------
    def _build_prs_view(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for st in ("open", "closed", "all"):
            b = Gtk.Button(label=st.capitalize())
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, s=st: (setattr(self, "_pr_state", s), self.refresh_prs_async()))
            bar.append(b)
        sp = Gtk.Box()
        sp.set_hexpand(True)
        btn_new = Gtk.Button(label="+ New Pull Request")
        btn_new.add_css_class("jcc-btn-primary")
        btn_new.connect("clicked", lambda *_: self._open_new_pr_dialog())
        bar.append(sp)
        bar.append(btn_new)
        box.append(bar)

        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        split.set_vexpand(True)

        lsw = Gtk.ScrolledWindow()
        lsw.set_size_request(360, -1)
        self.prs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lsw.set_child(self.prs_box)

        dcard = make_card(spacing=10)
        dcard.set_hexpand(True)
        dhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_pr_title = make_section_label("Select a Pull Request")
        self.lbl_pr_title.set_hexpand(True)
        self.btn_merge_pr = Gtk.Button(label="Merge PR")
        self.btn_merge_pr.add_css_class("jcc-btn-primary")
        self.btn_merge_pr.set_sensitive(False)
        self.btn_merge_pr.connect("clicked", self._confirm_merge_pr)
        dhdr.append(self.lbl_pr_title)
        dhdr.append(self.btn_merge_pr)
        dcard.append(dhdr)

        self.pr_detail_buf = Gtk.TextBuffer()
        ptv = Gtk.TextView(buffer=self.pr_detail_buf)
        ptv.set_editable(False)
        ptv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        ptv.add_css_class("jcc-diff-view")
        psw = Gtk.ScrolledWindow()
        psw.set_vexpand(True)
        psw.set_child(ptv)
        dcard.append(psw)

        split.append(lsw)
        split.append(dcard)
        box.append(split)
        return box

    # ---------- View 5: Actions ----------
    def _build_actions_view(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        split.set_vexpand(True)

        lsw = Gtk.ScrolledWindow()
        lsw.set_size_request(380, -1)
        self.runs_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lsw.set_child(self.runs_box)

        log_card = make_card(spacing=10)
        log_card.set_hexpand(True)
        lhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_run_title = make_section_label("Workflow Logs")
        self.lbl_run_title.set_hexpand(True)
        self.btn_rerun = Gtk.Button(label="Rerun Failed Jobs")
        self.btn_rerun.add_css_class("jcc-danger")
        self.btn_rerun.set_sensitive(False)
        self.btn_rerun.connect("clicked", self._confirm_rerun_workflow)
        lhdr.append(self.lbl_run_title)
        lhdr.append(self.btn_rerun)
        log_card.append(lhdr)

        self.run_log_buf = Gtk.TextBuffer()
        rtv = Gtk.TextView(buffer=self.run_log_buf)
        rtv.set_editable(False)
        rtv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        rtv.add_css_class("jcc-agy-log")
        rsw = Gtk.ScrolledWindow()
        rsw.set_vexpand(True)
        rsw.set_child(rtv)
        log_card.append(rsw)

        split.append(lsw)
        split.append(log_card)
        box.append(split)
        return box

    # ---------- Async loaders ----------
    def refresh_all_async(self) -> None:
        self.refresh_git_async()

        def worker() -> None:
            auth = self.client.auth_status()
            repos: list[dict] = []
            events: list[dict] = []
            if auth.connected:
                ok, r, _ = self.client.list_repos(per_page=50)
                if ok:
                    repos = r
                events = self.client.get_recent_events(auth.login, per_page=10)
            GLib.idle_add(self._apply_auth_and_repos, auth, repos, events)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_auth_and_repos(self, auth: AuthInfo, repos: list[dict], events: list[dict]) -> bool:
        self._auth = auth
        self._repos = repos
        if auth.connected:
            self.lbl_auth.set_text(f"● {auth.login} ({auth.scopes or auth.method})")
            self.btn_auth.set_label("Disconnect")
            self.btn_auth.remove_css_class("jcc-btn-primary")
            self.btn_auth.add_css_class("jcc-danger")
        else:
            self.lbl_auth.set_text("● Disconnected")
            self.btn_auth.set_label("Connect OAuth")
            self.btn_auth.remove_css_class("jcc-danger")
            self.btn_auth.add_css_class("jcc-btn-primary")

        priv = sum(1 for r in repos if r.get("private"))
        pub = len(repos) - priv
        self.stat_total[1].set_text(str(len(repos)))
        self.stat_private[1].set_text(str(priv))
        self.stat_public[1].set_text(str(pub))
        self.stat_scopes[1].set_text(auth.method.upper() if auth.connected else "OFFLINE")

        self._render_repos()
        clear_box(self.events_box)
        if not events:
            self.events_box.append(Gtk.Label(label="No recent GitHub activity.", xalign=0.0))
        else:
            for ev in events[:8]:
                etype = str(ev.get("type", "")).replace("Event", "")
                rname = str((ev.get("repo") or {}).get("name", ""))
                ts = str(ev.get("created_at", ""))[:10]
                lbl = Gtk.Label(label=f"{ts}  ·  {etype}  →  {rname}", xalign=0.0)
                lbl.add_css_class("jcc-mono")
                self.events_box.append(lbl)
        return False

    def _render_repos(self) -> None:
        clear_box(self.repos_box)
        if not self._auth.connected:
            c = make_card(spacing=8)
            c.append(Gtk.Label(label="Connect via GitHub OAuth (`gh auth login --web`) to browse and manage repositories.", xalign=0.0))
            self.repos_box.append(c)
            return

        filt = self.repo_search.get_text().strip().lower()
        shown = [
            r for r in self._repos
            if not filt or filt in str(r.get("full_name", "")).lower() or filt in str(r.get("description") or "").lower()
        ]
        if not shown:
            self.repos_box.append(Gtk.Label(label="No matching repositories.", xalign=0.0))
            return

        for r in shown[:30]:
            full = str(r.get("full_name", ""))
            vis = "PRIVATE" if r.get("private") else "PUBLIC"
            lang = str(r.get("language") or "—")
            upd = str(r.get("updated_at") or "")[:10]
            desc = str(r.get("description") or "No description")
            clone_url = str(r.get("clone_url") or "")

            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            card.add_css_class("jcc-repo-card")
            info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            info.set_hexpand(True)

            tl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            nl = Gtk.Label(label=full, xalign=0.0)
            nl.add_css_class("jcc-card-title")
            vb = Gtk.Label(label=vis)
            vb.add_css_class("jcc-pill-warn" if r.get("private") else "jcc-pill-green")
            lb = Gtk.Label(label=lang)
            lb.add_css_class("jcc-pill-purple")
            tl.append(nl)
            tl.append(vb)
            tl.append(lb)

            dl = Gtk.Label(label=f"{desc}  ·  Updated {upd}", xalign=0.0)
            dl.add_css_class("jcc-muted")
            dl.set_ellipsize(3)
            info.append(tl)
            info.append(dl)

            btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            btns.set_valign(Gtk.Align.CENTER)
            b_sel = Gtk.Button(label="Inspect")
            b_sel.add_css_class("jcc-btn")
            b_sel.connect("clicked", lambda *_, s=full: self._select_remote_repo(s))
            b_link = Gtk.Button(label="Link Local")
            b_link.add_css_class("jcc-btn")
            b_link.connect("clicked", lambda *_, s=full, u=clone_url: self._link_local_to_repo(s, u))
            b_clone = Gtk.Button(label="Clone")
            b_clone.add_css_class("jcc-btn-primary")
            b_clone.connect("clicked", lambda *_, u=clone_url, s=full: self._clone_repo_async(u, s))
            btns.append(b_sel)
            btns.append(b_link)
            btns.append(b_clone)

            card.append(info)
            card.append(btns)
            self.repos_box.append(card)

    def _select_remote_repo(self, slug: str) -> None:
        self._set_active_slug(slug)
        self.win.notify(f"Active GitHub repo: {slug}")
        self.set_subview("issues")

    def _link_local_to_repo(self, slug: str, clone_url: str) -> None:
        target = self._selected_local

        def go() -> None:
            links = dict(self.store.get_setting("github_links", {}) or {})
            links[target] = slug
            self.store.set_setting("github_links", links)
            ok, msg = link_remote_origin(target, clone_url)
            self._set_active_slug(slug)
            self.win.notify(msg if ok else f"⚠ {msg}")
            self.refresh_git_async()

        self._confirm(
            "Link Local Project",
            f"Link '{Path(target).name}' ({target}) to GitHub repository '{slug}'?\nThis sets `origin` remote and stores the link locally.",
            "Link Project",
            go,
        )

    def _clone_repo_async(self, clone_url: str, slug: str) -> None:
        dest_parent = str(self.store.get_setting("github_clone_dir", str(Path.home() / "dev")))
        self.win.notify(f"Cloning {slug} into {dest_parent}…")

        def worker() -> None:
            ok, msg, dest = clone_repo(clone_url, dest_parent)
            if ok and dest is not None:
                GLib.idle_add(self._on_cloned, slug, str(dest), msg)
            else:
                GLib.idle_add(self.win.notify, f"⚠ {msg}")

        threading.Thread(target=worker, daemon=True).start()

    def _on_cloned(self, slug: str, dest: str, msg: str) -> bool:
        try:
            self.store.add_dev_folder(Path(dest).name, dest)
        except ValueError:
            pass
        links = dict(self.store.get_setting("github_links", {}) or {})
        links[dest] = slug
        self.store.set_setting("github_links", links)
        self._selected_local = dest
        self._populate_local_projects()
        self.win.notify(msg)
        self.set_subview("git")
        return False

    # ---------- Git operations ----------
    def refresh_git_async(self) -> None:
        proj = self._selected_local

        def worker() -> None:
            st = get_full_status(proj)
            commits = get_commit_log(proj, limit=20) if st.is_git else []
            GLib.idle_add(self._render_git, st, commits)

        threading.Thread(target=worker, daemon=True).start()

    def _render_git(self, st: GitFullStatus, commits: list[dict[str, str]]) -> bool:
        self._git_status = st
        if st.github_slug:
            self._set_active_slug(st.github_slug)

        self._suppress_branch = True
        self.branch_combo.set_model(Gtk.StringList.new(st.branches or ["—"]))
        if st.branch in st.branches:
            self.branch_combo.set_selected(st.branches.index(st.branch))
        self._suppress_branch = False

        if not st.is_git:
            self.lbl_git_sync.set_text("Not a Git repo")
            self.lbl_git_remote.set_text("")
        else:
            sync = f"↑{st.ahead} ↓{st.behind}" if st.upstream else "no upstream"
            self.lbl_git_sync.set_text(f"{st.branch} · {sync}")
            self.lbl_git_remote.set_text(st.remote_url or "No remote origin")

        clear_box(self.files_box)
        self._file_checks = {}
        if not st.files:
            self.files_box.append(Gtk.Label(label="Working tree clean." if st.is_git else "Select a Git repo.", xalign=0.0))
        else:
            for fe in st.files:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                cb = Gtk.CheckButton()
                cb.set_active(False)  # Never auto-select unreviewed agent changes!
                self._file_checks[fe.path] = cb
                badge = Gtk.Label(label=fe.code)
                badge.add_css_class(
                    "jcc-pill-green" if fe.code == "A"
                    else "jcc-pill-red" if fe.code == "D"
                    else "jcc-pill-purple" if fe.code == "??"
                    else "jcc-pill-warn"
                )
                badge.set_size_request(34, -1)
                fb = Gtk.Button(label=fe.path)
                fb.add_css_class("jcc-btn")
                fb.set_hexpand(True)
                fb.connect("clicked", lambda *_, p=fe.path: self._show_diff(file_path=p))
                row.append(cb)
                row.append(badge)
                row.append(fb)
                self.files_box.append(row)

        clear_box(self.commits_box)
        for c in commits[:15]:
            b = Gtk.Button()
            b.add_css_class("jcc-btn")
            lbl = Gtk.Label(label=f"{c['short']}  ·  {c['subject']}  ({c['author']}, {c['when']})", xalign=0.0)
            lbl.set_ellipsize(3)
            lbl.add_css_class("jcc-mono")
            b.set_child(lbl)
            b.connect("clicked", lambda *_, h=c["hash"], s=c["short"]: self._show_diff(commit_hash=h, title=f"Commit {s}"))
            self.commits_box.append(b)
        return False

    def _set_all_checks(self, state: bool) -> None:
        for cb in self._file_checks.values():
            cb.set_active(state)

    def _show_diff(self, file_path: str | None = None, commit_hash: str | None = None, title: str | None = None) -> None:
        self.lbl_diff_title.set_text((title or f"Diff · {file_path or 'working tree'}").upper())
        txt = get_diff(self._selected_local, file_path=file_path, commit_hash=commit_hash)
        self.diff_buf.set_text(txt if txt.strip() else "No diff output.")

    def _on_commit_selected(self, *_args) -> None:
        selected = [p for p, cb in self._file_checks.items() if cb.get_active()]
        msg = self.commit_entry.get_text().strip()
        if not selected or not msg:
            self.win.notify("⚠ Select reviewed file(s) and enter a commit message")
            return
        ok, res = commit_selected(self._selected_local, msg, selected)
        if ok:
            self.commit_entry.set_text("")
            self.win.notify(res)
            self.refresh_git_async()
        else:
            self.win.notify(f"⚠ {res}")

    def _run_git_op(self, label: str, fn: Callable[[], tuple[bool, str]]) -> None:
        self.win.notify(f"{label}…")

        def worker() -> None:
            ok, msg = fn()
            GLib.idle_add(self._on_git_op_done, ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_git_op_done(self, ok: bool, msg: str) -> bool:
        self.win.notify(msg if ok else f"⚠ {msg}")
        self.refresh_git_async()
        return False

    def _confirm_push(self, *_args) -> None:
        self._confirm(
            "Push to Remote",
            f"Push branch '{self._git_status.branch}' from '{Path(self._selected_local).name}' to remote?\nOnly commit & push changes you have reviewed.",
            "Push",
            lambda: self._run_git_op("Push", lambda: push(self._selected_local)),
        )

    def _on_branch_selected(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_branch:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self._git_status.branches):
            target = self._git_status.branches[idx]
            if target != self._git_status.branch:
                ok, msg = switch_branch(self._selected_local, target)
                self.win.notify(msg if ok else f"⚠ {msg}")
                self.refresh_git_async()

    def _open_new_branch_dialog(self) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Create Branch")
        dlg.set_default_size(380, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        ent = Gtk.Entry(placeholder_text="feature/my-change")
        box.append(make_section_label("New Branch Name"))
        box.append(ent)
        b = Gtk.Button(label="Create & Switch")
        b.add_css_class("jcc-btn-primary")
        def go(*_a):
            ok, msg = create_branch(self._selected_local, ent.get_text(), checkout=True)
            dlg.destroy()
            self.win.notify(msg if ok else f"⚠ {msg}")
            self.refresh_git_async()
        b.connect("clicked", go)
        box.append(b)
        dlg.set_child(box)
        dlg.present()

    def _on_delete_branch(self, *_args) -> None:
        br = self._git_status.branch
        if len(self._git_status.branches) < 2:
            self.win.notify("⚠ No other branch to delete")
            return
        others = [x for x in self._git_status.branches if x != br]
        target = others[0]
        self._confirm(
            "Delete Branch",
            f"Delete local branch '{target}' (safe -d, fails if unmerged)?",
            "Delete Branch",
            lambda: self._run_git_op("Delete", lambda: delete_branch(self._selected_local, target)),
            danger=True,
        )

    # ---------- Auth ----------
    def _on_auth_button(self, *_args) -> None:
        if self._auth.connected:
            self._confirm(
                "Disconnect GitHub",
                f"Sign out of GitHub ({self._auth.login})?\nThis clears the local OAuth session/keyring entry.",
                "Disconnect",
                lambda: self._do_disconnect(),
                danger=True,
            )
        else:
            ok, msg = self.client.launch_oauth_login(str(self.store.get_setting("terminal_cmd", "gnome-terminal")))
            self.win.notify(msg if ok else f"⚠ {msg}")

    def _do_disconnect(self) -> None:
        ok, msg = self.client.disconnect()
        self.win.notify(msg if ok else f"⚠ {msg}")
        self.refresh_all_async()

    # ---------- Issues ----------
    def refresh_issues_async(self) -> None:
        pair = self._split_slug()
        if not pair:
            clear_box(self.issues_box)
            self.issues_box.append(Gtk.Label(label="Select or link a GitHub repository first.", xalign=0.0))
            return
        owner, repo = pair

        def worker() -> None:
            ok, items, err = self.client.list_issues(owner, repo, state=self._issue_state)
            GLib.idle_add(self._render_issues, ok, items, err)

        threading.Thread(target=worker, daemon=True).start()

    def _render_issues(self, ok: bool, items: list[dict], err: str) -> bool:
        clear_box(self.issues_box)
        if not ok:
            self.issues_box.append(Gtk.Label(label=f"⚠ {err}", xalign=0.0))
            return False
        if not items:
            self.issues_box.append(Gtk.Label(label=f"No {self._issue_state} issues.", xalign=0.0))
            return False
        for it in items:
            card = make_card(spacing=6)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tl = Gtk.Label(label=f"#{it['number']}  {it['title']}", xalign=0.0)
            tl.add_css_class("jcc-card-title")
            tl.set_hexpand(True)
            tl.set_ellipsize(3)
            st_lbl = Gtk.Label(label=str(it.get("state", "")).upper())
            st_lbl.add_css_class("jcc-pill-green" if it.get("state") == "open" else "jcc-pill-purple")
            b_edit = Gtk.Button(label="Edit")
            b_edit.add_css_class("jcc-btn")
            b_edit.connect("clicked", lambda *_, item=it: self._open_issue_dialog(item))
            top.append(tl)
            top.append(st_lbl)
            top.append(b_edit)
            body = Gtk.Label(label=str(it.get("body") or "(No description)")[:220], xalign=0.0)
            body.add_css_class("jcc-muted")
            body.set_wrap(True)
            card.append(top)
            card.append(body)
            self.issues_box.append(card)
        return False

    def _open_issue_dialog(self, issue: dict | None) -> None:
        pair = self._split_slug()
        if not pair:
            self.win.notify("⚠ Link or select a repository first")
            return
        owner, repo = pair
        is_edit = issue is not None
        dlg = Gtk.Window(transient_for=self.win, modal=True, title=f"Edit Issue #{issue['number']}" if is_edit else "New Issue")
        dlg.set_default_size(460, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        et = Gtk.Entry(text=issue["title"] if is_edit else "", placeholder_text="Issue title")
        buf = Gtk.TextBuffer()
        if is_edit:
            buf.set_text(str(issue.get("body") or ""))
        tv = Gtk.TextView(buffer=buf)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        sw = Gtk.ScrolledWindow()
        sw.set_min_content_height(140)
        sw.set_child(tv)
        box.append(make_section_label("Title"))
        box.append(et)
        box.append(make_section_label("Description"))
        box.append(sw)

        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)
        if is_edit:
            new_state = "closed" if issue.get("state") == "open" else "open"
            btog = Gtk.Button(label="Close Issue" if new_state == "closed" else "Reopen Issue")
            btog.add_css_class("jcc-danger" if new_state == "closed" else "jcc-btn")
            def tog(*_a):
                ok, _d, err = self.client.update_issue(owner, repo, issue["number"], state=new_state)
                dlg.destroy()
                self.win.notify(f"Issue {new_state}" if ok else f"⚠ {err}")
                self.refresh_issues_async()
            btog.connect("clicked", tog)
            btns.append(btog)
        bs = Gtk.Button(label="Save" if is_edit else "Create Issue")
        bs.add_css_class("jcc-btn-primary")
        def save(*_a):
            s, e = buf.get_bounds()
            txt = buf.get_text(s, e, True)
            if is_edit:
                ok, _d, err = self.client.update_issue(owner, repo, issue["number"], title=et.get_text(), body=txt)
            else:
                ok, _d, err = self.client.create_issue(owner, repo, et.get_text(), txt)
            dlg.destroy()
            self.win.notify("Issue saved" if ok else f"⚠ {err}")
            self.refresh_issues_async()
        bs.connect("clicked", save)
        btns.append(bs)
        box.append(btns)
        dlg.set_child(box)
        dlg.present()

    # ---------- Pull Requests ----------
    def refresh_prs_async(self) -> None:
        pair = self._split_slug()
        if not pair:
            clear_box(self.prs_box)
            self.prs_box.append(Gtk.Label(label="Select or link a GitHub repository first.", xalign=0.0))
            return
        owner, repo = pair

        def worker() -> None:
            ok, items, err = self.client.list_prs(owner, repo, state=self._pr_state)
            GLib.idle_add(self._render_prs, ok, items, err)

        threading.Thread(target=worker, daemon=True).start()

    def _render_prs(self, ok: bool, items: list[dict], err: str) -> bool:
        clear_box(self.prs_box)
        if not ok:
            self.prs_box.append(Gtk.Label(label=f"⚠ {err}", xalign=0.0))
            return False
        if not items:
            self.prs_box.append(Gtk.Label(label=f"No {self._pr_state} pull requests.", xalign=0.0))
            return False
        for pr in items:
            card = make_card(spacing=4)
            tl = Gtk.Label(label=f"#{pr['number']}  {pr['title']}", xalign=0.0)
            tl.add_css_class("jcc-card-title")
            tl.set_ellipsize(3)
            head = (pr.get("head") or {}).get("ref", "?")
            base = (pr.get("base") or {}).get("ref", "?")
            meta = Gtk.Label(label=f"{head} → {base}  ·  {pr.get('state', '').upper()}", xalign=0.0)
            meta.add_css_class("jcc-muted")
            b = Gtk.Button(label="Inspect Changes & Discussion")
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, p=pr: self._inspect_pr_async(p))
            card.append(tl)
            card.append(meta)
            card.append(b)
            self.prs_box.append(card)
        return False

    def _inspect_pr_async(self, pr: dict) -> None:
        pair = self._split_slug()
        if not pair:
            return
        owner, repo = pair
        self._selected_pr = pr
        self.lbl_pr_title.set_text(f"PR #{pr['number']} · {pr['title']}")
        self.btn_merge_pr.set_sensitive(pr.get("state") == "open")
        self.pr_detail_buf.set_text("Loading PR details…")

        def worker() -> None:
            details = self.client.get_pr_details(owner, repo, pr["number"])
            GLib.idle_add(self._render_pr_details, details)

        threading.Thread(target=worker, daemon=True).start()

    def _render_pr_details(self, details: dict) -> bool:
        lines: list[str] = []
        pr = details.get("pr") or {}
        if pr.get("body"):
            lines.append(str(pr["body"]))
            lines.append("\n" + "─" * 50)
        files = details.get("files") or []
        lines.append(f"CHANGED FILES ({len(files)}):")
        for f in files[:30]:
            lines.append(f"  {f.get('status', '?'):8s} +{f.get('additions', 0)}/-{f.get('deletions', 0)}  {f.get('filename', '')}")
        comments = (details.get("comments") or []) + (details.get("review_comments") or [])
        lines.append(f"\nDISCUSSION ({len(comments)}):")
        for c in comments[:20]:
            user = (c.get("user") or {}).get("login", "?")
            body = str(c.get("body") or "").strip()
            lines.append(f"  @{user}: {body[:260]}")
        self.pr_detail_buf.set_text("\n".join(lines))
        return False

    def _confirm_merge_pr(self, *_args) -> None:
        pair = self._split_slug()
        if not pair or not self._selected_pr:
            return
        owner, repo = pair
        num = self._selected_pr["number"]
        title = self._selected_pr["title"]
        def _do_merge() -> tuple[bool, str]:
            ok, _d, err = self.client.merge_pr(owner, repo, num, method="squash")
            return ok, ("PR merged." if ok else err)

        self._confirm(
            f"Merge PR #{num}",
            f"Confirm squash-merge of PR #{num} ('{title}') into its base branch on {owner}/{repo}?",
            "Confirm Merge",
            lambda: self._run_git_op("Merge PR", _do_merge),
        )

    def _open_new_pr_dialog(self) -> None:
        pair = self._split_slug()
        if not pair:
            self.win.notify("⚠ Link or select a repository first")
            return
        owner, repo = pair
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Create Pull Request")
        dlg.set_default_size(450, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        et = Gtk.Entry(placeholder_text="PR Title")
        eh = Gtk.Entry(text=self._git_status.branch or "", placeholder_text="Head branch")
        eb = Gtk.Entry(text="main", placeholder_text="Base branch")
        ebd = Gtk.Entry(placeholder_text="Description (optional)")
        box.append(make_section_label("Title & Branches"))
        box.append(et)
        box.append(eh)
        box.append(eb)
        box.append(ebd)
        bs = Gtk.Button(label="Create Pull Request")
        bs.add_css_class("jcc-btn-primary")
        def go(*_a):
            ok, _d, err = self.client.create_pr(owner, repo, et.get_text(), eh.get_text(), eb.get_text(), ebd.get_text())
            dlg.destroy()
            self.win.notify("Pull request created" if ok else f"⚠ {err}")
            self.refresh_prs_async()
        bs.connect("clicked", go)
        box.append(bs)
        dlg.set_child(box)
        dlg.present()

    # ---------- GitHub Actions ----------
    def refresh_actions_async(self) -> None:
        pair = self._split_slug()
        if not pair:
            clear_box(self.runs_box)
            self.runs_box.append(Gtk.Label(label="Select or link a GitHub repository first.", xalign=0.0))
            return
        owner, repo = pair

        def worker() -> None:
            ok, runs, err = self.client.list_workflow_runs(owner, repo)
            GLib.idle_add(self._render_runs, ok, runs, err)

        threading.Thread(target=worker, daemon=True).start()

    def _render_runs(self, ok: bool, runs: list[dict], err: str) -> bool:
        clear_box(self.runs_box)
        if not ok:
            self.runs_box.append(Gtk.Label(label=f"⚠ {err}", xalign=0.0))
            return False
        if not runs:
            self.runs_box.append(Gtk.Label(label="No workflow runs found.", xalign=0.0))
            return False
        for r in runs:
            card = make_card(spacing=4)
            concl = str(r.get("conclusion") or r.get("status") or "unknown").upper()
            tl = Gtk.Label(label=f"#{r.get('run_number', '?')} · {r.get('name', 'Workflow')}", xalign=0.0)
            tl.add_css_class("jcc-card-title")
            badge = Gtk.Label(label=concl)
            badge.add_css_class(
                "jcc-pill-green" if concl == "SUCCESS"
                else "jcc-pill-red" if concl == "FAILURE"
                else "jcc-pill-warn"
            )
            meta = Gtk.Label(label=f"{r.get('head_branch', '?')} · {r.get('event', '')} · {str(r.get('updated_at', ''))[:10]}", xalign=0.0)
            meta.add_css_class("jcc-muted")
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            tl.set_hexpand(True)
            row.append(tl)
            row.append(badge)
            bv = Gtk.Button(label="View Logs")
            bv.add_css_class("jcc-btn")
            bv.connect("clicked", lambda *_, run=r: self._load_run_logs_async(run))
            card.append(row)
            card.append(meta)
            card.append(bv)
            self.runs_box.append(card)
        return False

    def _load_run_logs_async(self, run: dict) -> None:
        pair = self._split_slug()
        if not pair:
            return
        owner, repo = pair
        self._selected_run_id = int(run["id"])
        self.lbl_run_title.set_text(f"LOGS · #{run.get('run_number', '?')} {run.get('name', '')}")
        self.btn_rerun.set_sensitive(str(run.get("conclusion") or "").lower() == "failure")
        self.run_log_buf.set_text("Fetching redacted workflow logs…")

        def worker() -> None:
            ok, text, err = self.client.get_workflow_logs(owner, repo, int(run["id"]))
            GLib.idle_add(lambda: (self.run_log_buf.set_text(text if ok else f"⚠ {err}"), False)[1])

        threading.Thread(target=worker, daemon=True).start()

    def _confirm_rerun_workflow(self, *_args) -> None:
        pair = self._split_slug()
        if not pair or self._selected_run_id is None:
            return
        owner, repo = pair
        rid = self._selected_run_id
        self._confirm(
            "Rerun Failed Jobs",
            f"Rerun failed jobs for workflow run ID {rid} on {owner}/{repo}?",
            "Rerun Failed",
            lambda: self._run_git_op("Rerun", lambda: self.client.rerun_failed_workflow(owner, repo, rid)),
        )

    def _open_new_repo_dialog(self) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Create GitHub Repository")
        dlg.set_default_size(420, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        en = Gtk.Entry(placeholder_text="repository-name")
        ed = Gtk.Entry(placeholder_text="Description (optional)")
        sw_priv = Gtk.Switch()
        sw_priv.set_active(True)
        prow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        pl = Gtk.Label(label="Private repository", xalign=0.0)
        pl.set_hexpand(True)
        prow.append(pl)
        prow.append(sw_priv)
        box.append(make_section_label("Repository Details"))
        box.append(en)
        box.append(ed)
        box.append(prow)
        bs = Gtk.Button(label="Create Repository")
        bs.add_css_class("jcc-btn-primary")
        def go(*_a):
            ok, data, err = self.client.create_repo(en.get_text(), ed.get_text(), sw_priv.get_active())
            dlg.destroy()
            if ok:
                self._set_active_slug(str(data.get("full_name", "")))
                self.win.notify(f"Created {data.get('full_name')}")
                self.refresh_all_async()
            else:
                self.win.notify(f"⚠ {err}")
        bs.connect("clicked", go)
        box.append(bs)
        dlg.set_child(box)
        dlg.present()
