"""J&A Workspace — Real collaborative workspace with Kanban, List, Notes, Discussions, Members & Supabase Auth."""

from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

from jcc.collab import TASK_WORKFLOW, CollabStore
from jcc.supabase_client import SupabaseClient
from jcc.widgets import clear_box, make_card, make_page_scroll, make_section_label

STATUS_LABELS = {
    "backlog": "Backlog",
    "todo": "To Do",
    "in_progress": "In Progress",
    "review": "Review",
    "done": "Done",
}


class CollabPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.collab = CollabStore()
        self._actor = "javad"
        self._selected_pid: int | None = None
        self._subview = "kanban"  # kanban | list | notes | discuss | members
        self._file_dialog = None

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # ---- Header ----
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tbox.set_hexpand(True)
        trow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label="J&A Workspace", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.lbl_sync = Gtk.Label(label="● Local Mode")
        self.lbl_sync.add_css_class("jcc-pill-purple")
        trow.append(title)
        trow.append(self.lbl_sync)
        sub = Gtk.Label(
            label="Shared projects, Kanban tasks, versioned notes, discussions & RBAC — Supabase ready, offline-safe",
            xalign=0.0,
        )
        sub.add_css_class("jcc-muted")
        tbox.append(trow)
        tbox.append(sub)

        self.actor_combo = Gtk.DropDown.new_from_strings(["javad", "amir"])
        self.actor_combo.connect("notify::selected", self._on_actor_changed)
        btn_auth = Gtk.Button(label="Cloud Sign In")
        btn_auth.add_css_class("jcc-btn")
        btn_auth.connect("clicked", lambda *_: self._open_supabase_auth_dialog())
        btn_imp = Gtk.Button(label="Import")
        btn_imp.add_css_class("jcc-btn")
        btn_imp.connect("clicked", self._on_import)
        btn_exp = Gtk.Button(label="Export")
        btn_exp.add_css_class("jcc-btn-primary")
        btn_exp.connect("clicked", self._on_export)
        hdr.append(tbox)
        hdr.append(self.actor_combo)
        hdr.append(btn_auth)
        hdr.append(btn_imp)
        hdr.append(btn_exp)
        self.root.append(hdr)

        # ---- Project + View Bar ----
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("jcc-agy-toolbar")
        pl = Gtk.Label(label="PROJECT")
        pl.add_css_class("jcc-section-title")
        self.proj_combo = Gtk.DropDown.new_from_strings(["—"])
        self.proj_combo.set_hexpand(True)
        self.proj_combo.connect("notify::selected", self._on_proj_changed)
        self._proj_ids: list[int] = []
        self._suppress_proj = False

        btn_new_p = Gtk.Button(label="+ Project")
        btn_new_p.add_css_class("jcc-btn")
        btn_new_p.connect("clicked", lambda *_: self._open_new_project_dialog())

        self._tab_btns: dict[str, Gtk.Button] = {}
        for k, lbl in (
            ("kanban", "Kanban"),
            ("list", "List"),
            ("notes", "Notes"),
            ("discuss", "Discussions"),
            ("members", "Members"),
        ):
            b = Gtk.Button(label=lbl)
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, key=k: self._set_subview(key))
            self._tab_btns[k] = b
            bar.append(b)
        bar.insert_child_after(pl, None)
        bar.insert_child_after(self.proj_combo, pl)
        bar.insert_child_after(btn_new_p, self.proj_combo)
        self.root.append(bar)

        # ---- Dynamic Content Area ----
        self.content_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.append(self.content_box)

        self.widget = make_page_scroll(self.root)
        self._set_subview("kanban")
        self._check_cloud_status()

    def _sb_client(self) -> SupabaseClient:
        return SupabaseClient(
            str(self.store.get_setting("supabase_url", "") or ""),
            str(self.store.get_setting("supabase_anon_key", "") or ""),
        )

    def _check_cloud_status(self) -> None:
        client = self._sb_client()
        if not client.is_configured():
            self.lbl_sync.set_text("● Local Mode (set Supabase in Settings)")
            return

        def worker() -> None:
            sess = client.get_session()
            GLib.idle_add(self._apply_cloud_status, sess.connected, sess.email or sess.message)

        threading.Thread(target=worker, daemon=True).start()

    def _apply_cloud_status(self, online: bool, detail: str) -> bool:
        if getattr(self.win, "_closing", False):
            return False
        self.lbl_sync.set_text(f"● Supabase: {detail}" if online else f"● Offline ({detail})")
        return False

    def _on_actor_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        self._actor = "javad" if dd.get_selected() == 0 else "amir"

    def _on_proj_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        if self._suppress_proj:
            return
        idx = dd.get_selected()
        if 0 <= idx < len(self._proj_ids):
            self._selected_pid = self._proj_ids[idx]
            self.refresh()

    def _set_subview(self, key: str) -> None:
        self._subview = key
        for k, b in self._tab_btns.items():
            if k == key:
                b.remove_css_class("jcc-btn")
                b.add_css_class("jcc-btn-primary")
            else:
                b.remove_css_class("jcc-btn-primary")
                b.add_css_class("jcc-btn")
        self.refresh()

    def refresh(self) -> None:
        projects = self.collab.list_projects()
        self._suppress_proj = True
        self._proj_ids = [p["id"] for p in projects]
        self.proj_combo.set_model(Gtk.StringList.new([p["name"] for p in projects] or ["No projects"]))
        if projects and (self._selected_pid not in self._proj_ids):
            self._selected_pid = projects[0]["id"]
        if self._selected_pid in self._proj_ids:
            self.proj_combo.set_selected(self._proj_ids.index(self._selected_pid))
        self._suppress_proj = False

        clear_box(self.content_box)
        if self._subview == "members":
            self._render_members()
            return
        if self._selected_pid is None:
            self.content_box.append(Gtk.Label(label="Create a shared project to begin.", xalign=0.0))
            return

        if self._subview == "kanban":
            self._render_kanban(self._selected_pid)
        elif self._subview == "list":
            self._render_list(self._selected_pid)
        elif self._subview == "notes":
            self._render_notes(self._selected_pid)
        elif self._subview == "discuss":
            self._render_discussions(self._selected_pid)

    def _task_add_bar(self, pid: int) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        te = Gtk.Entry(placeholder_text="New shared task…")
        te.set_hexpand(True)
        dd_a = Gtk.DropDown.new_from_strings(["javad", "amir"])
        dd_p = Gtk.DropDown.new_from_strings(["normal", "high", "urgent", "low"])
        b = Gtk.Button(label="+ Add Task")
        b.add_css_class("jcc-btn-primary")

        def add(*_a) -> None:
            try:
                assignee = "javad" if dd_a.get_selected() == 0 else "amir"
                prio = ("normal", "high", "urgent", "low")[dd_p.get_selected()]
                self.collab.add_task(pid, te.get_text(), assignee=assignee, actor=self._actor, priority=prio)
                te.set_text("")
                self.refresh()
            except ValueError as exc:
                self.win.notify(f"⚠ {exc}")

        te.connect("activate", add)
        b.connect("clicked", add)
        row.append(te)
        row.append(dd_a)
        row.append(dd_p)
        row.append(b)
        return row

    def _render_kanban(self, pid: int) -> None:
        self.content_box.append(self._task_add_bar(pid))
        board = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        board.set_homogeneous(True)
        tasks = self.collab.list_tasks(pid)

        for idx, st in enumerate(TASK_WORKFLOW):
            col = make_card(spacing=8)
            col_tasks = [t for t in tasks if t["status"] == st]
            col.append(make_section_label(f"{STATUS_LABELS[st]} ({len(col_tasks)})"))
            for t in col_tasks:
                tc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
                tc.add_css_class("jcc-task-row")
                tl = Gtk.Label(label=t["title"], xalign=0.0)
                tl.set_wrap(True)
                tl.add_css_class("jcc-card-title")
                tc.append(tl)
                meta = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                ab = Gtk.Label(label=f"@{t['assignee']}")
                ab.add_css_class("jcc-pill")
                meta.append(ab)
                if idx < len(TASK_WORKFLOW) - 1:
                    nxt = TASK_WORKFLOW[idx + 1]
                    bm = Gtk.Button(label="→")
                    bm.add_css_class("jcc-btn")
                    bm.set_tooltip_text(f"Move to {STATUS_LABELS[nxt]}")
                    bm.connect("clicked", lambda *_, tid=t["id"], ns=nxt: (self.collab.set_task_status(tid, ns, self._actor), self.refresh()))
                    meta.append(bm)
                tc.append(meta)
                col.append(tc)
            board.append(col)
        self.content_box.append(board)

    def _render_list(self, pid: int) -> None:
        self.content_box.append(self._task_add_bar(pid))
        card = make_card(spacing=6)
        for t in self.collab.list_tasks(pid):
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            r.add_css_class("jcc-task-row")
            tl = Gtk.Label(label=t["title"], xalign=0.0)
            tl.set_hexpand(True)
            ab = Gtk.Label(label=f"@{t['assignee']}")
            ab.add_css_class("jcc-pill")
            dd = Gtk.DropDown.new_from_strings([STATUS_LABELS[s] for s in TASK_WORKFLOW])
            if t["status"] in TASK_WORKFLOW:
                dd.set_selected(TASK_WORKFLOW.index(t["status"]))
            dd.connect("notify::selected", lambda d, _p, tid=t["id"]: (self.collab.set_task_status(tid, TASK_WORKFLOW[d.get_selected()], self._actor), self.refresh()))
            r.append(tl)
            r.append(ab)
            r.append(dd)
            card.append(r)
        self.content_box.append(card)

    def _render_notes(self, pid: int) -> None:
        nc = make_card(spacing=8)
        nr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ne = Gtk.Entry(placeholder_text="Post a shared Markdown note…")
        ne.set_hexpand(True)
        nb = Gtk.Button(label="+ Add Note")
        nb.add_css_class("jcc-btn-primary")
        nb.connect("clicked", lambda *_: self._add_note(pid, ne))
        nr.append(ne)
        nr.append(nb)
        nc.append(nr)
        for n in self.collab.list_notes(pid):
            vc = make_card(spacing=4)
            ver = n.get("version", 1)
            hist_n = len(self.collab.list_note_versions(n["id"]))
            hdr = Gtk.Label(label=f"@{n['author']}  ·  v{ver} ({hist_n} older)  ·  {str(n['created_at'])[:16]}", xalign=0.0)
            hdr.add_css_class("jcc-muted")
            body = Gtk.Label(label=n["content"], xalign=0.0)
            body.set_wrap(True)
            vc.append(hdr)
            vc.append(body)
            nc.append(vc)
        self.content_box.append(nc)

    def _render_discussions(self, pid: int) -> None:
        dc = make_card(spacing=8)
        dr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        de = Gtk.Entry(placeholder_text="Write a project discussion message…")
        de.set_hexpand(True)
        dl = Gtk.Entry(placeholder_text="Optional URL/PR link")
        dl.set_width_chars(22)
        db = Gtk.Button(label="Post")
        db.add_css_class("jcc-btn-primary")
        def post(*_a):
            try:
                self.collab.add_discussion(pid, self._actor, de.get_text(), dl.get_text())
                de.set_text("")
                dl.set_text("")
                self.refresh()
            except ValueError as exc:
                self.win.notify(f"⚠ {exc}")
        db.connect("clicked", post)
        dr.append(de)
        dr.append(dl)
        dr.append(db)
        dc.append(dr)

        msgs = self.collab.list_discussions(pid)
        if not msgs:
            dc.append(Gtk.Label(label="No discussions yet.", xalign=0.0))
        for m in msgs:
            mc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            mc.add_css_class("jcc-task-row")
            h = Gtk.Label(label=f"@{m['author']} · {str(m['created_at'])[5:16].replace('T', ' ')}", xalign=0.0)
            h.add_css_class("jcc-muted")
            b = Gtk.Label(label=m["body"] + (f"\n🔗 {m['link_url']}" if m.get("link_url") else ""), xalign=0.0)
            b.set_wrap(True)
            mc.append(h)
            mc.append(b)
            dc.append(mc)
        self.content_box.append(dc)

    def _render_members(self) -> None:
        profs = self.collab.list_profiles()
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.set_homogeneous(True)
        for p in profs:
            c = make_card(accent=(p["handle"] == self._actor), spacing=4)
            c.append(Gtk.Label(label=f"{p['display_name']} (@{p['handle']})", xalign=0.0))
            sub = Gtk.Label(label=f"{p['role']}" + (f" · GitHub: {p['github_login']}" if p["github_login"] else ""), xalign=0.0)
            sub.add_css_class("jcc-muted")
            c.append(sub)
            row.append(c)
        self.content_box.append(row)

        ic = make_card(spacing=8)
        ic.append(make_section_label("Workspace Invitations"))
        ir = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        ie = Gtk.Entry(placeholder_text="collaborator@email.com")
        ie.set_hexpand(True)
        ib = Gtk.Button(label="Create Invite")
        ib.add_css_class("jcc-btn-primary")
        def inv(*_a):
            try:
                self.collab.create_invitation(ie.get_text(), role="member", invited_by=self._actor)
                ie.set_text("")
                self.refresh()
                self.win.notify("Invitation recorded (send via Supabase when online)")
            except ValueError as exc:
                self.win.notify(f"⚠ {exc}")
        ib.connect("clicked", inv)
        ir.append(ie)
        ir.append(ib)
        ic.append(ir)
        for iv in self.collab.list_invitations():
            ic.append(Gtk.Label(label=f"{iv['invited_email']}  ·  {iv['role']}  ·  {iv['status'].upper()}", xalign=0.0))
        self.content_box.append(ic)

    def _add_note(self, pid: int, entry: Gtk.Entry) -> None:
        try:
            self.collab.add_note(pid, self._actor, entry.get_text())
            entry.set_text("")
            self.refresh()
        except ValueError as exc:
            self.win.notify(f"⚠ {exc}")

    def _open_new_project_dialog(self) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="New Shared J&A Project")
        dlg.set_default_size(400, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        en = Gtk.Entry(placeholder_text="Project name")
        er = Gtk.Entry(placeholder_text="GitHub repo (owner/repo)")
        ed = Gtk.Entry(placeholder_text="Short description")
        box.append(en)
        box.append(er)
        box.append(ed)
        b = Gtk.Button(label="Create Shared Project")
        b.add_css_class("jcc-btn-primary")
        def go(*_a):
            try:
                pid = self.collab.add_project(en.get_text(), er.get_text(), ed.get_text(), actor=self._actor)
                self._selected_pid = pid
                dlg.destroy()
                self.refresh()
            except ValueError as exc:
                self.win.notify(f"⚠ {exc}")
        b.connect("clicked", go)
        box.append(b)
        dlg.set_child(box)
        dlg.present()

    def _open_supabase_auth_dialog(self) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="J&A Workspace Cloud Auth (Supabase)")
        dlg.set_default_size(440, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        eu = Gtk.Entry(text=str(self.store.get_setting("supabase_url", "") or ""), placeholder_text="https://YOUR-PROJECT.supabase.co")
        ek = Gtk.Entry(text=str(self.store.get_setting("supabase_anon_key", "") or ""), placeholder_text="Supabase anon key (public)")
        ee = Gtk.Entry(placeholder_text="Email")
        ep = Gtk.Entry(placeholder_text="Password")
        ep.set_visibility(False)
        for lbl, w in (("Supabase URL", eu), ("Anon Key", ek), ("Email", ee), ("Password", ep)):
            box.append(make_section_label(lbl))
            box.append(w)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bsign = Gtk.Button(label="Sign In")
        bsign.add_css_class("jcc-btn-primary")
        bsup = Gtk.Button(label="Sign Up")
        bsup.add_css_class("jcc-btn")
        bout = Gtk.Button(label="Sign Out")
        bout.add_css_class("jcc-danger")

        def save_cfg() -> SupabaseClient:
            self.store.set_setting("supabase_url", eu.get_text().strip())
            self.store.set_setting("supabase_anon_key", ek.get_text().strip())
            return self._sb_client()

        def do_in(*_a):
            cl = save_cfg()
            ok, sess, msg = cl.sign_in(ee.get_text(), ep.get_text())
            dlg.destroy()
            self.win.notify(msg if ok else f"⚠ {msg}")
            self._apply_cloud_status(ok, sess.email or msg)

        def do_up(*_a):
            cl = save_cfg()
            ok, msg = cl.sign_up(ee.get_text(), ep.get_text(), self._actor.capitalize())
            self.win.notify(msg if ok else f"⚠ {msg}")

        def do_out(*_a):
            cl = self._sb_client()
            cl.sign_out()
            dlg.destroy()
            self._apply_cloud_status(False, "signed out")

        bsign.connect("clicked", do_in)
        bsup.connect("clicked", do_up)
        bout.connect("clicked", do_out)
        row.append(bout)
        row.append(bsup)
        row.append(bsign)
        box.append(row)
        dlg.set_child(box)
        dlg.present()

    def _on_export(self, *_args) -> None:
        out = self.collab.export_bundle(Path.home() / "Documents" / "ja-workspace-bundle.json")
        self.win.notify(f"Exported metadata bundle: ~/Documents/{out.name}")

    def _on_import(self, *_args) -> None:
        dlg = Gtk.FileChooserNative.new("Import J&A Bundle JSON", self.win, Gtk.FileChooserAction.OPEN, "Import", "Cancel")
        self._file_dialog = dlg
        def on_resp(_d, resp) -> None:
            if resp == Gtk.ResponseType.ACCEPT:
                gf = dlg.get_file()
                if gf and gf.get_path():
                    try:
                        n = self.collab.import_bundle(gf.get_path(), actor=self._actor)
                        self.refresh()
                        self.win.notify(f"Imported {n} shared project(s)")
                    except Exception as exc:
                        self.win.notify(f"⚠ {exc}")
            self._file_dialog = None
        dlg.connect("response", on_resp)
        dlg.show()

    def shutdown(self) -> None:
        self.collab.close()
