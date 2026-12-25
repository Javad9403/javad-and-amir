"""Project Intelligence Workspace (extends existing Development view)."""

from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from jcc.launcher import detect_editor, launch_command, open_directory, open_terminal_in
from jcc.projects import (
    ProjectProfile,
    hydrate_project_profile,
    scan_project_fs,
    sync_dev_folders_to_projects,
)
from jcc.widgets import clear_box, make_card, make_section_label


class DevPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self._scanning = False
        self._profiles: list[ProjectProfile] = []
        self._selected_path: str = ""

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.add_css_class("jcc-content")
        self.root.set_vexpand(True)
        self.root.set_hexpand(True)

        # ---- Header ----
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        title = Gtk.Label(label="Project Intelligence", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.lbl_editor = Gtk.Label(label="Detecting editor…", xalign=0.0)
        self.lbl_editor.add_css_class("jcc-muted")
        title_box.append(title)
        title_box.append(self.lbl_editor)

        btn_refresh = Gtk.Button(label="Rescan")
        btn_refresh.add_css_class("jcc-btn")
        btn_refresh.connect("clicked", lambda *_: self.refresh_async())
        hdr.append(title_box)
        hdr.append(btn_refresh)
        self.root.append(hdr)

        # ---- Stats Strip ----
        stats = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        stats.set_homogeneous(True)
        self.st_total = self._stat_card("TRACKED PROJECTS", "—")
        self.st_git = self._stat_card("GIT REPOS", "—")
        self.st_dirty = self._stat_card("DIRTY TREES", "—")
        self.st_gh = self._stat_card("GITHUB LINKED", "—")
        for c, _ in (self.st_total, self.st_git, self.st_dirty, self.st_gh):
            stats.append(c)
        self.root.append(stats)

        # ---- Track + Search Bar ----
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("jcc-agy-toolbar")
        self.entry_search = Gtk.Entry(placeholder_text="Filter projects, languages, frameworks…")
        self.entry_search.set_hexpand(True)
        self.entry_search.connect("changed", lambda *_: self._render_list())
        self.entry_label = Gtk.Entry(placeholder_text="Label")
        self.entry_label.set_width_chars(12)
        self.entry_path = Gtk.Entry(placeholder_text="Add folder (e.g., ~/dev/app)")
        self.entry_path.set_width_chars(24)
        self.entry_path.connect("activate", self._on_add_folder)
        btn_add = Gtk.Button(label="+ Track")
        btn_add.add_css_class("jcc-btn-primary")
        btn_add.connect("clicked", self._on_add_folder)
        bar.append(self.entry_search)
        bar.append(self.entry_label)
        bar.append(self.entry_path)
        bar.append(btn_add)
        self.root.append(bar)

        # ---- Two-Pane Workspace ----
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        split.set_vexpand(True)
        split.set_hexpand(True)

        # Left: Project cards list
        lsw = Gtk.ScrolledWindow()
        lsw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        lsw.set_size_request(355, -1)
        lsw.set_vexpand(True)
        self.projects_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lsw.set_child(self.projects_box)

        # Right: Dedicated Project Workspace
        rsw = Gtk.ScrolledWindow()
        rsw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        rsw.set_hexpand(True)
        rsw.set_vexpand(True)
        self.detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        rsw.set_child(self.detail_box)

        split.append(lsw)
        split.append(rsw)
        self.root.append(split)

        self.widget = self.root
        self.refresh_async()

    @staticmethod
    def _stat_card(label: str, value: str) -> tuple[Gtk.Box, Gtk.Label]:
        c = make_card(spacing=2)
        c.append(make_section_label(label))
        v = Gtk.Label(label=value, xalign=0.0)
        v.add_css_class("jcc-big-value")
        c.append(v)
        return c, v

    def _update_editor_label(self) -> None:
        ed = detect_editor(str(self.store.get_setting("editor_cmd", "")))
        term = self.store.get_setting("terminal_cmd", "gnome-terminal")
        if ed:
            self.lbl_editor.set_text(f"Editor: {ed}  ·  Terminal: {term}  ·  Stack & Git auto-detected")
        else:
            self.lbl_editor.set_text(f"Editor: auto (none installed)  ·  Terminal: {term}  ·  Stack & Git auto-detected")

    def _agy_active_project(self) -> str:
        try:
            st = self.win.antigravity_page.manager.status()
            if st.state in ("online_managed", "online_external", "starting"):
                return st.project_dir
        except Exception:
            pass
        return ""

    def refresh_async(self) -> None:
        self._update_editor_label()
        if self._scanning:
            return
        self._scanning = True
        items = sync_dev_folders_to_projects(self.store)
        agy_proj = self._agy_active_project()

        def worker() -> None:
            # Filesystem + Git only off-thread; SQLite stays on GTK main thread.
            scans = [scan_project_fs(lbl, p) for lbl, p in items]
            GLib.idle_add(self._on_scanned, scans, agy_proj)

        threading.Thread(target=worker, daemon=True).start()

    def _on_scanned(self, scans: list[dict], agy_proj: str) -> bool:
        self._scanning = False
        if getattr(self.win, "_closing", False):
            return False
        profiles = [hydrate_project_profile(s, self.store, agy_proj) for s in scans]
        self._profiles = profiles
        if profiles and not any(p.path == self._selected_path for p in profiles):
            self._selected_path = profiles[0].path

        total = len(profiles)
        git_n = sum(1 for p in profiles if p.git and p.git.is_git)
        dirty_n = sum(1 for p in profiles if p.git and (p.git.dirty_count or p.git.untracked_count))
        gh_n = sum(1 for p in profiles if p.github_slug)
        self.st_total[1].set_text(str(total))
        self.st_git[1].set_text(str(git_n))
        self.st_dirty[1].set_text(str(dirty_n))
        self.st_gh[1].set_text(str(gh_n))

        self._render_list()
        self._render_detail()
        return False

    def _render_list(self) -> None:
        clear_box(self.projects_box)
        q = self.entry_search.get_text().strip().lower()
        shown = []
        for p in self._profiles:
            hay = " ".join([p.name, p.path, p.github_slug, *p.languages, *p.frameworks]).lower()
            if not q or q in hay:
                shown.append(p)

        if not shown:
            lbl = Gtk.Label(label="No matching projects.", xalign=0.0)
            lbl.add_css_class("jcc-muted")
            self.projects_box.append(lbl)
            return

        for prof in shown:
            card = make_card(accent=(prof.path == self._selected_path), spacing=6)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            nl = Gtk.Label(label=prof.name, xalign=0.0)
            nl.add_css_class("jcc-card-title")
            nl.set_hexpand(True)
            nl.set_ellipsize(3)
            top.append(nl)

            if prof.agy_active:
                ab = Gtk.Label(label="● AGY")
                ab.add_css_class("jcc-pill-green")
                top.append(ab)
            shared_flags = dict(self.store.get_setting("shared_project_flags", {}) or {})
            is_shared = bool(shared_flags.get(prof.path, False))
            vb = Gtk.Label(label="J&A SHARED" if is_shared else "PRIVATE")
            vb.add_css_class("jcc-pill-purple" if is_shared else "jcc-pill")
            top.append(vb)
            card.append(top)

            pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            for tag in (*prof.languages[:2], *prof.frameworks[:2]):
                t = Gtk.Label(label=tag)
                t.add_css_class("jcc-pill-purple")
                pills.append(t)
            if prof.git and prof.git.is_git:
                gb = Gtk.Label(label=prof.git.branch)
                gb.add_css_class("jcc-pill-warn" if (prof.git.dirty_count or prof.git.untracked_count) else "jcc-pill-green")
                pills.append(gb)
            card.append(pills)

            meta_parts = []
            if prof.github_slug:
                meta_parts.append(prof.github_slug)
            if prof.open_tasks:
                meta_parts.append(f"{prof.open_tasks} open task(s)")
            if not meta_parts:
                meta_parts.append(prof.path)
            ml = Gtk.Label(label=" · ".join(meta_parts), xalign=0.0)
            ml.add_css_class("jcc-muted")
            ml.set_ellipsize(3)
            card.append(ml)

            btn_open = Gtk.Button(label="Open Workspace" if prof.path != self._selected_path else "Active")
            btn_open.add_css_class("jcc-btn-primary" if prof.path == self._selected_path else "jcc-btn")
            btn_open.connect("clicked", lambda *_, p=prof.path: self._select_project(p))
            card.append(btn_open)
            self.projects_box.append(card)

    def _select_project(self, path_str: str) -> None:
        self._selected_path = path_str
        self.store.touch_project_opened(path_str)
        self.store.add_project_activity(path_str, "open", "Opened project workspace")
        self._render_list()
        self._render_detail()

    def _render_detail(self) -> None:
        clear_box(self.detail_box)
        prof = next((p for p in self._profiles if p.path == self._selected_path), None)
        if prof is None:
            card = make_card()
            card.append(Gtk.Label(label="Select a project on the left or track a folder above.", xalign=0.0))
            self.detail_box.append(card)
            return

        # Hero Card
        hero = make_card(accent=True, spacing=10)
        tl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        name_lbl = Gtk.Label(label=prof.name, xalign=0.0)
        name_lbl.add_css_class("jcc-greeting")
        name_lbl.set_hexpand(True)
        tl.append(name_lbl)
        if prof.agy_active:
            ab = Gtk.Label(label="● Antigravity Active")
            ab.add_css_class("jcc-pill-green")
            tl.append(ab)
        elif prof.github_slug:
            gb = Gtk.Label(label=prof.github_slug)
            gb.add_css_class("jcc-pill-purple")
            tl.append(gb)
        hero.append(tl)

        path_lbl = Gtk.Label(label=prof.path, xalign=0.0)
        path_lbl.add_css_class("jcc-mono")
        path_lbl.set_ellipsize(3)
        hero.append(path_lbl)

        # Stack Pills
        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for lang in prof.languages:
            l = Gtk.Label(label=lang)
            l.add_css_class("jcc-pill")
            srow.append(l)
        for fw in prof.frameworks:
            l = Gtk.Label(label=fw)
            l.add_css_class("jcc-pill-purple")
            srow.append(l)
        if not prof.languages and not prof.frameworks:
            srow.append(Gtk.Label(label="Stack not detected", xalign=0.0))
        hero.append(srow)

        # Git summary line
        if prof.git and prof.git.is_git:
            g_state = (
                f"{prof.git.dirty_count} modified · {prof.git.untracked_count} untracked"
                if (prof.git.dirty_count or prof.git.untracked_count)
                else "working tree clean"
            )
            cmt = f" · last: {prof.git.last_commit}" if prof.git.last_commit else ""
            gl = Gtk.Label(label=f"Git: {prof.git.branch} ({g_state}){cmt}", xalign=0.0)
            gl.add_css_class("jcc-muted")
            gl.set_ellipsize(3)
            hero.append(gl)

        # Action Buttons
        arow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        b_agy = Gtk.Button(label="AI Workspace")
        b_agy.add_css_class("jcc-btn-primary")
        b_agy.connect("clicked", lambda *_, p=prof.path: self._launch_agy(p))
        shared_flags = dict(self.store.get_setting("shared_project_flags", {}) or {})
        is_shared = bool(shared_flags.get(prof.path, False))
        b_vis = Gtk.ToggleButton(label="Shared J&A" if is_shared else "Private")
        b_vis.add_css_class("jcc-btn")
        b_vis.set_active(is_shared)
        b_vis.set_tooltip_text("Explicitly opt in or out of marking this project as Shared in J&A Workspace")
        b_vis.connect("toggled", lambda btn, p=prof.path: self._toggle_shared(p, btn.get_active()))
        b_gh = Gtk.Button(label="GitHub Review")
        b_gh.add_css_class("jcc-btn")
        b_gh.connect("clicked", lambda *_, p=prof.path: self._launch_gh(p))
        b_term = Gtk.Button(label="Terminal")
        b_term.add_css_class("jcc-btn")
        b_term.connect("clicked", lambda *_, p=prof.path: self._open_term(p))
        b_ed = Gtk.Button(label="Editor")
        b_ed.add_css_class("jcc-btn")
        b_ed.connect("clicked", lambda *_, p=prof.path: self._open_editor(p))
        b_dir = Gtk.Button(icon_name="folder-open-symbolic")
        b_dir.add_css_class("jcc-icon-btn")
        b_dir.set_tooltip_text("Open folder")
        b_dir.connect("clicked", lambda *_, p=prof.path: self._open_dir(p))
        b_rm = Gtk.Button(icon_name="user-trash-symbolic")
        b_rm.add_css_class("jcc-danger")
        b_rm.set_tooltip_text("Remove from tracking (keeps files on disk)")
        b_rm.connect("clicked", lambda *_, p=prof.path: self._remove_project(p))
        for b in (b_agy, b_vis, b_gh, b_term, b_ed, b_dir, b_rm):
            arow.append(b)
        hero.append(arow)
        self.detail_box.append(hero)

        # Project Notes Card
        ncard = make_card(spacing=8)
        nh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        nl = make_section_label("Project Notes")
        nl.set_hexpand(True)
        btn_save_note = Gtk.Button(label="Save Notes")
        btn_save_note.add_css_class("jcc-btn-primary")
        nh.append(nl)
        nh.append(btn_save_note)
        ncard.append(nh)

        nbuf = Gtk.TextBuffer()
        nbuf.set_text(prof.notes)
        ntv = Gtk.TextView(buffer=nbuf)
        ntv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        ntv.set_left_margin(10)
        ntv.set_right_margin(10)
        ntv.set_top_margin(8)
        ntv.set_bottom_margin(8)
        nsw = Gtk.ScrolledWindow()
        nsw.set_min_content_height(110)
        nsw.set_child(ntv)
        ncard.append(nsw)
        btn_save_note.connect("clicked", lambda *_, p=prof.path, b=nbuf: self._save_notes(p, b))
        self.detail_box.append(ncard)

        # Project Tasks Card
        tcard = make_card(spacing=8)
        tcard.append(make_section_label(f"Project Tasks ({prof.open_tasks} open · {prof.done_tasks} done)"))
        add_t = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        t_ent = Gtk.Entry(placeholder_text=f"Add task for {prof.name}…")
        t_ent.set_hexpand(True)
        t_btn = Gtk.Button(label="Add")
        t_btn.add_css_class("jcc-btn-primary")
        t_ent.connect("activate", lambda *_, p=prof.path, e=t_ent: self._add_task(p, e))
        t_btn.connect("clicked", lambda *_, p=prof.path, e=t_ent: self._add_task(p, e))
        add_t.append(t_ent)
        add_t.append(t_btn)
        tcard.append(add_t)

        ptasks = self.store.list_tasks_for_project(prof.path)
        if not ptasks:
            m = Gtk.Label(label="No tasks linked to this project yet.", xalign=0.0)
            m.add_css_class("jcc-muted")
            tcard.append(m)
        else:
            for t in ptasks[:10]:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                cb = Gtk.CheckButton()
                cb.set_active(bool(t["done"]))
                cb.connect("toggled", lambda btn, tid=t["id"], p=prof.path: self._toggle_task(tid, btn.get_active(), p))
                tl = Gtk.Label(label=t["title"], xalign=0.0)
                tl.set_hexpand(True)
                tl.set_ellipsize(3)
                if t["done"]:
                    tl.add_css_class("jcc-task-done")
                row.append(cb)
                row.append(tl)
                tcard.append(row)
        self.detail_box.append(tcard)

        # Activity Timeline Card
        acard = make_card(spacing=6)
        acard.append(make_section_label("Project Activity"))
        acts = self.store.list_project_activity(prof.path, limit=10)
        if not acts:
            m = Gtk.Label(label="No activity logged yet.", xalign=0.0)
            m.add_css_class("jcc-muted")
            acard.append(m)
        else:
            for a in acts:
                ts = str(a.get("created_at", ""))[5:16].replace("T", " ")
                lbl = Gtk.Label(label=f"{ts}  ·  [{a['kind'].upper()}]  {a['detail']}", xalign=0.0)
                lbl.add_css_class("jcc-mono")
                lbl.set_ellipsize(3)
                acard.append(lbl)
        self.detail_box.append(acard)

    # ---------- Actions ----------
    def _on_add_folder(self, *_args) -> None:
        raw_path = self.entry_path.get_text().strip()
        if not raw_path:
            return
        try:
            self.store.add_dev_folder(self.entry_label.get_text().strip(), raw_path)
            p = str(Path(raw_path).expanduser().resolve())
            self.store.add_project_activity(p, "track", "Added to Project Intelligence")
            self._selected_path = p
            self.entry_label.set_text("")
            self.entry_path.set_text("")
            self.win.notify("Project tracked")
            self.refresh_async()
            self.win.overview_page.refresh_static()
        except ValueError as exc:
            self.win.notify(f"⚠ {exc}")

    def _remove_project(self, path_str: str) -> None:
        self.store.delete_project(path_str)
        self._selected_path = ""
        self.win.notify("Removed from tracking (files untouched)")
        self.refresh_async()
        self.win.overview_page.refresh_static()

    def _save_notes(self, path_str: str, buf: Gtk.TextBuffer) -> None:
        s, e = buf.get_bounds()
        txt = buf.get_text(s, e, True)
        self.store.set_project_notes(path_str, txt)
        self.store.add_project_activity(path_str, "note", "Updated project notes")
        for p in self._profiles:
            if p.path == path_str:
                p.notes = txt
        self.win.notify("Project notes saved")
        self._render_detail()

    def _add_task(self, path_str: str, entry: Gtk.Entry) -> None:
        title = entry.get_text().strip()
        if not title:
            return
        self.store.add_project_task(path_str, title)
        self.store.add_project_activity(path_str, "task", f"Added task: {title}")
        entry.set_text("")
        self.win.notify("Project task added")
        self.win.refresh_tasks_everywhere()
        self.refresh_async()

    def _toggle_task(self, task_id: int, done: bool, path_str: str) -> None:
        self.store.update_task(task_id, done=done)
        self.store.add_project_activity(path_str, "task", "Completed task" if done else "Reopened task")
        self.win.refresh_tasks_everywhere()
        self.refresh_async()

    def _toggle_shared(self, path_str: str, shared: bool) -> None:
        flags = dict(self.store.get_setting("shared_project_flags", {}) or {})
        flags[path_str] = bool(shared)
        self.store.set_setting("shared_project_flags", flags)
        label = "Marked Shared J&A (local files never uploaded automatically)" if shared else "Marked Private (local only)"
        self.store.add_project_activity(path_str, "visibility", label)
        self.win.notify(label, duration_ms=3200)
        self._render_list()
        self._render_detail()

    def _launch_agy(self, path_str: str) -> None:
        self.store.add_project_activity(path_str, "agy", "Opened in AI Workspace")
        self.win.open_in_antigravity(path_str)

    def _launch_gh(self, path_str: str) -> None:
        self.store.add_project_activity(path_str, "github", "Opened in GitHub Review")
        self.win.open_github_review(path_str)

    def _open_term(self, path_str: str) -> None:
        ok, msg = open_terminal_in(path_str, str(self.store.get_setting("terminal_cmd", "gnome-terminal")))
        if ok:
            self.store.add_project_activity(path_str, "term", "Launched terminal")
        self.win.notify(msg if ok else f"⚠ {msg}")

    def _open_editor(self, path_str: str) -> None:
        ed = detect_editor(str(self.store.get_setting("editor_cmd", "")))
        if not ed:
            self.win.notify("⚠ No editor found — configure in Settings")
            return
        ok, msg = launch_command(f"{ed} {path_str}")
        if ok:
            self.store.add_project_activity(path_str, "editor", f"Opened in {ed}")
        self.win.notify(msg if ok else f"⚠ {msg}")

    def _open_dir(self, path_str: str) -> None:
        ok, msg = open_directory(path_str)
        self.win.notify(msg if ok else f"⚠ {msg}")
