"""Backup Center GTK4 page: manual/scheduled backups, verify, export/import, safe restore."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc.backups import BackupInfo, BackupManager
from jcc.widgets import clear_box, make_card, make_page_scroll, make_section_label


class BackupsPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.mgr = BackupManager(self.store.db_path)
        self._file_dialog = None

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tbox.set_hexpand(True)
        title = Gtk.Label(label="Backup Center", xalign=0.0)
        title.add_css_class("jcc-page-title")
        sub = Gtk.Label(
            label="Atomic SQLite backups with SHA-256 verification · keyring secrets excluded · pre-restore safety snapshot always created",
            xalign=0.0,
        )
        sub.add_css_class("jcc-muted")
        tbox.append(title)
        tbox.append(sub)

        btn_imp = Gtk.Button(label="Import ZIP")
        btn_imp.add_css_class("jcc-btn")
        btn_imp.connect("clicked", self._on_import)
        btn_now = Gtk.Button(label="Create Backup Now")
        btn_now.add_css_class("jcc-btn-primary")
        btn_now.connect("clicked", self._on_create_backup)
        hdr.append(tbox)
        hdr.append(btn_imp)
        hdr.append(btn_now)
        self.root.append(hdr)

        # Schedule & Storage Card
        sched_card = make_card(accent=True, spacing=10)
        sched_card.append(make_section_label("Automatic Backup Schedule"))
        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        self._hours_opts = [0, 6, 12, 24, 168]
        self.dd_sched = Gtk.DropDown.new_from_strings(["Disabled", "Every 6 hours", "Every 12 hours", "Daily (24h)", "Weekly"])
        cur_h = int(self.store.get_setting("backup_interval_hours", 24))
        self.dd_sched.set_selected(self._hours_opts.index(cur_h) if cur_h in self._hours_opts else 3)
        self.dd_sched.connect("notify::selected", self._on_sched_changed)

        self.lbl_last = Gtk.Label(label="", xalign=0.0)
        self.lbl_last.add_css_class("jcc-muted")
        self.lbl_last.set_hexpand(True)
        srow.append(self.dd_sched)
        srow.append(self.lbl_last)
        sched_card.append(srow)
        sched_card.append(Gtk.Label(label=f"Archive directory: {self.mgr.backup_dir}", xalign=0.0))
        self.root.append(sched_card)

        # History Card
        hist_card = make_card(spacing=10)
        hist_card.append(make_section_label("Backup History"))
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        hist_card.append(self.list_box)
        self.root.append(hist_card)

        self.widget = make_page_scroll(self.root)
        self.refresh()

    def maybe_run_scheduled(self) -> None:
        hours = int(self.store.get_setting("backup_interval_hours", 24))
        last_iso = str(self.store.get_setting("backup_last_auto", ""))
        if self.mgr.should_run_scheduled(last_iso, hours):
            try:
                self.mgr.create_backup(label="auto")
                self.store.set_setting("backup_last_auto", datetime.now().isoformat(timespec="seconds"))
                self.refresh()
            except Exception:
                pass

    def _on_sched_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(self._hours_opts):
            self.store.set_setting("backup_interval_hours", self._hours_opts[idx])
            self.win.notify("Backup schedule updated")

    def refresh(self) -> None:
        last = str(self.store.get_setting("backup_last_auto", ""))
        self.lbl_last.set_text(f"Last auto backup: {last}" if last else "Last auto backup: none yet")
        clear_box(self.list_box)
        items = self.mgr.list_backups()
        if not items:
            m = Gtk.Label(label="No backups yet — click Create Backup Now.", xalign=0.0)
            m.add_css_class("jcc-muted")
            self.list_box.append(m)
            return
        for info in items:
            self._append_backup_row(info)

    def _append_backup_row(self, info: BackupInfo) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        row.add_css_class("jcc-task-row")
        meta = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        meta.set_hexpand(True)
        nl = Gtk.Label(label=info.filename, xalign=0.0)
        nl.add_css_class("jcc-mono")
        nl.set_ellipsize(3)
        sub = Gtk.Label(
            label=f"{info.created_at}  ·  {info.size_bytes / 1024:.1f} KB  ·  label: {info.label}  ·  {len(info.db_tables or [])} tables",
            xalign=0.0,
        )
        sub.add_css_class("jcc-muted")
        meta.append(nl)
        meta.append(sub)

        b_ver = Gtk.Button(label="Verify")
        b_ver.add_css_class("jcc-btn")
        b_ver.connect("clicked", lambda *_, p=info.path: self._on_verify(p))

        b_exp = Gtk.Button(label="Export")
        b_exp.add_css_class("jcc-btn")
        b_exp.connect("clicked", lambda *_, p=info.path: self._on_export(p))

        b_res = Gtk.Button(label="Restore")
        b_res.add_css_class("jcc-btn-primary")
        b_res.connect("clicked", lambda *_, i=info: self._confirm_restore(i))

        b_del = Gtk.Button(icon_name="user-trash-symbolic")
        b_del.add_css_class("jcc-danger")
        b_del.connect("clicked", lambda *_, p=info.path: self._on_delete(p))

        row.append(meta)
        row.append(b_ver)
        row.append(b_exp)
        row.append(b_res)
        row.append(b_del)
        self.list_box.append(row)

    def _on_create_backup(self, *_args) -> None:
        try:
            info = self.mgr.create_backup(label="manual")
            self.refresh()
            self.win.notify(f"Backup created: {info.filename}")
        except Exception as exc:
            self.win.notify(f"⚠ Backup failed: {exc}")

    def _on_verify(self, path: Path) -> None:
        ok, msg = self.mgr.verify_backup(path)
        self.win.notify(msg if ok else f"⚠ {msg}")

    def _on_export(self, path: Path) -> None:
        dest = Path.home() / "Documents" / path.name
        out = self.mgr.export_backup(path, dest)
        self.win.notify(f"Exported to ~/Documents/{out.name}")

    def _on_import(self, *_args) -> None:
        dlg = Gtk.FileChooserNative.new("Import Backup ZIP", self.win, Gtk.FileChooserAction.OPEN, "Import", "Cancel")
        self._file_dialog = dlg

        def on_resp(_d, resp) -> None:
            if resp == Gtk.ResponseType.ACCEPT:
                gf = dlg.get_file()
                if gf and gf.get_path():
                    ok, msg = self.mgr.import_backup(gf.get_path())
                    self.refresh()
                    self.win.notify(msg if ok else f"⚠ {msg}")
            self._file_dialog = None

        dlg.connect("response", on_resp)
        dlg.show()

    def _confirm_restore(self, info: BackupInfo) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Confirm Restore")
        dlg.set_default_size(440, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        lbl = Gtk.Label(
            label=(
                f"Restore '{info.filename}'?\n\n"
                "A pre-restore safety snapshot of your current database will be created automatically first. "
                "Please restart Javad & Amir after restoration completes."
            ),
            xalign=0.0,
        )
        lbl.set_wrap(True)
        box.append(lbl)
        btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btns.set_halign(Gtk.Align.END)
        bc = Gtk.Button(label="Cancel")
        bc.add_css_class("jcc-btn")
        bc.connect("clicked", lambda *_: dlg.destroy())
        bo = Gtk.Button(label="Create Safety Backup & Restore")
        bo.add_css_class("jcc-btn-primary")

        def go(*_a) -> None:
            dlg.destroy()
            ok, msg, _safety = self.mgr.restore_backup(info.path)
            self.refresh()
            self.win.notify(msg if ok else f"⚠ {msg}", duration_ms=4500)

        bo.connect("clicked", go)
        btns.append(bc)
        btns.append(bo)
        box.append(btns)
        dlg.set_child(box)
        dlg.present()

    def _on_delete(self, path: Path) -> None:
        self.mgr.delete_backup(path)
        self.refresh()
        self.win.notify("Backup deleted")
