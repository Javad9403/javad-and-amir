"""Knowledge Base page: FTS5 search, Markdown editor & preview, syntax-highlighted code."""

from __future__ import annotations

from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk

from jcc.knowledge import KnowledgeBase, parse_markdown_blocks
from jcc.syntax import apply_syntax_tags
from jcc.widgets import clear_box, make_card, make_section_label


class KnowledgePage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.kb = KnowledgeBase(self.store.conn)

        self._selected_id: int | None = None
        self._mode = "edit"  # "edit" | "preview"
        self._fav_only = False
        self._suppress_filters = False
        self._categories: list[str] = []
        self._project_paths: list[str] = []
        self._file_dialog = None

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.add_css_class("jcc-content")
        self.root.set_vexpand(True)
        self.root.set_hexpand(True)

        # ---- Header ----
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tbox.set_hexpand(True)
        trow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        title = Gtk.Label(label="Knowledge Base", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.lbl_count = Gtk.Label(label="0 notes")
        self.lbl_count.add_css_class("jcc-pill")
        self.lbl_fts = Gtk.Label(label="FTS5 ON" if self.kb.fts_enabled else "LIKE SEARCH")
        self.lbl_fts.add_css_class("jcc-pill-purple")
        trow.append(title)
        trow.append(self.lbl_count)
        trow.append(self.lbl_fts)
        sub = Gtk.Label(
            label="Local Markdown notes, documentation, tags, full-text search & syntax-highlighted code",
            xalign=0.0,
        )
        sub.add_css_class("jcc-muted")
        tbox.append(trow)
        tbox.append(sub)

        btn_new = Gtk.Button(label="+ New Note")
        btn_new.add_css_class("jcc-btn-primary")
        btn_new.connect("clicked", self._on_new_note)
        btn_imp = Gtk.Button(label="Import")
        btn_imp.add_css_class("jcc-btn")
        btn_imp.connect("clicked", self._on_import_json)
        btn_exp = Gtk.Button(label="Export JSON")
        btn_exp.add_css_class("jcc-btn")
        btn_exp.connect("clicked", self._on_export_json)
        btn_md = Gtk.Button(label="Export MD")
        btn_md.add_css_class("jcc-btn")
        btn_md.connect("clicked", self._on_export_md)

        hdr.append(tbox)
        hdr.append(btn_imp)
        hdr.append(btn_exp)
        hdr.append(btn_md)
        hdr.append(btn_new)
        self.root.append(hdr)

        # ---- Search & Filter Bar ----
        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("jcc-agy-toolbar")
        self.search_entry = Gtk.Entry(placeholder_text="Search notes, code, tags…")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("changed", lambda *_: self.refresh_list())

        self.cat_combo = Gtk.DropDown.new_from_strings(["All"])
        self.cat_combo.connect("notify::selected", lambda *_: self._on_filter_changed())

        self.btn_fav = Gtk.Button(label="★ Favorites")
        self.btn_fav.add_css_class("jcc-btn")
        self.btn_fav.connect("clicked", self._on_toggle_fav_filter)

        bar.append(self.search_entry)
        bar.append(self.cat_combo)
        bar.append(self.btn_fav)
        self.root.append(bar)

        # ---- Two-Pane Editor/Preview Workspace ----
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        split.set_vexpand(True)

        lsw = Gtk.ScrolledWindow()
        lsw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        lsw.set_size_request(310, -1)
        lsw.set_vexpand(True)
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lsw.set_child(self.list_box)

        # Right Editor / Preview Card
        editor_card = make_card(accent=True, spacing=10)
        editor_card.set_hexpand(True)
        editor_card.set_vexpand(True)

        meta1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry_title = Gtk.Entry(placeholder_text="Note title")
        self.entry_title.set_hexpand(True)
        self.btn_mode_edit = Gtk.Button(label="Edit")
        self.btn_mode_edit.add_css_class("jcc-btn-primary")
        self.btn_mode_edit.connect("clicked", lambda *_: self._set_mode("edit"))
        self.btn_mode_prev = Gtk.Button(label="Preview")
        self.btn_mode_prev.add_css_class("jcc-btn")
        self.btn_mode_prev.connect("clicked", lambda *_: self._set_mode("preview"))
        meta1.append(self.entry_title)
        meta1.append(self.btn_mode_edit)
        meta1.append(self.btn_mode_prev)
        editor_card.append(meta1)

        meta2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry_cat = Gtk.Entry(placeholder_text="Category")
        self.entry_cat.set_width_chars(14)
        self.entry_tags = Gtk.Entry(placeholder_text="tags, comma, separated")
        self.entry_tags.set_hexpand(True)
        self.proj_combo = Gtk.DropDown.new_from_strings(["No project"])

        self.btn_pin = Gtk.ToggleButton(label="Pin")
        self.btn_pin.add_css_class("jcc-btn")
        self.btn_star = Gtk.ToggleButton(label="★")
        self.btn_star.add_css_class("jcc-btn")
        self.scope_combo = Gtk.DropDown.new_from_strings(["Personal", "Shared"])
        self.scope_combo.set_tooltip_text("Explicit note visibility: Personal (local only) or Shared (J&A Workspace)")
        self.btn_history = Gtk.Button(label="History")
        self.btn_history.add_css_class("jcc-btn")
        self.btn_history.set_tooltip_text("View previous versions of this note")
        self.btn_history.connect("clicked", self._on_show_history)
        self.btn_save = Gtk.Button(label="Save")
        self.btn_save.add_css_class("jcc-btn-primary")
        self.btn_save.connect("clicked", self._on_save)
        self.btn_del = Gtk.Button(icon_name="user-trash-symbolic")
        self.btn_del.add_css_class("jcc-danger")
        self.btn_del.connect("clicked", self._on_delete)

        meta2.append(self.entry_cat)
        meta2.append(self.entry_tags)
        meta2.append(self.proj_combo)
        meta2.append(self.scope_combo)
        meta2.append(self.btn_pin)
        meta2.append(self.btn_star)
        meta2.append(self.btn_history)
        meta2.append(self.btn_save)
        meta2.append(self.btn_del)
        editor_card.append(meta2)

        # Stack: Edit / Preview
        self.editor_stack = Gtk.Stack()
        self.editor_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.editor_stack.set_transition_duration(120)
        self.editor_stack.set_vexpand(True)

        self.content_buf = Gtk.TextBuffer()
        tv = Gtk.TextView(buffer=self.content_buf)
        tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv.set_left_margin(12)
        tv.set_right_margin(12)
        tv.set_top_margin(10)
        tv.set_bottom_margin(10)
        esw = Gtk.ScrolledWindow()
        esw.set_vexpand(True)
        esw.set_child(tv)

        self.preview_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.preview_box.set_margin_top(8)
        self.preview_box.set_margin_bottom(8)
        self.preview_box.set_margin_start(8)
        self.preview_box.set_margin_end(8)
        psw = Gtk.ScrolledWindow()
        psw.set_vexpand(True)
        psw.set_child(self.preview_box)

        self.editor_stack.add_named(esw, "edit")
        self.editor_stack.add_named(psw, "preview")
        editor_card.append(self.editor_stack)

        split.append(lsw)
        split.append(editor_card)
        self.root.append(split)

        self.widget = self.root
        self.refresh_all()

    def refresh_all(self) -> None:
        self._refresh_filter_models()
        self.refresh_list()
        if self._selected_id is None:
            notes = self.kb.list_notes(limit=1)
            if notes:
                self._load_note(notes[0])

    def _refresh_filter_models(self) -> None:
        self._suppress_filters = True
        prev_cat = self._selected_category()
        self._categories = ["All", *self.kb.list_categories()]
        self.cat_combo.set_model(Gtk.StringList.new(self._categories))
        if prev_cat in self._categories:
            self.cat_combo.set_selected(self._categories.index(prev_cat))

        self._project_paths = [""]
        proj_labels = ["No project"]
        for pr in self.store.list_projects():
            self._project_paths.append(pr["path"])
            proj_labels.append(pr["name"])
        self.proj_combo.set_model(Gtk.StringList.new(proj_labels))
        self._suppress_filters = False

    def _selected_category(self) -> str:
        idx = self.cat_combo.get_selected()
        if 0 <= idx < len(self._categories):
            return self._categories[idx]
        return "All"

    def _on_filter_changed(self) -> None:
        if not self._suppress_filters:
            self.refresh_list()

    def _on_toggle_fav_filter(self, *_args) -> None:
        self._fav_only = not self._fav_only
        if self._fav_only:
            self.btn_fav.remove_css_class("jcc-btn")
            self.btn_fav.add_css_class("jcc-btn-primary")
        else:
            self.btn_fav.remove_css_class("jcc-btn-primary")
            self.btn_fav.add_css_class("jcc-btn")
        self.refresh_list()

    def refresh_list(self) -> None:
        clear_box(self.list_box)
        self.lbl_count.set_text(f"{self.kb.count_notes()} notes")
        notes = self.kb.list_notes(
            query=self.search_entry.get_text().strip(),
            category=self._selected_category(),
            favorites_only=self._fav_only,
        )
        if not notes:
            lbl = Gtk.Label(label="No matching notes.", xalign=0.0)
            lbl.add_css_class("jcc-muted")
            self.list_box.append(lbl)
            return

        for n in notes:
            card = make_card(accent=(n["id"] == self._selected_id), spacing=5)
            tl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            prefix = ("📌 " if n["pinned"] else "") + ("★ " if n["favorite"] else "")
            tl = Gtk.Label(label=f"{prefix}{n['title']}", xalign=0.0)
            tl.add_css_class("jcc-card-title")
            tl.set_hexpand(True)
            tl.set_ellipsize(3)
            tl_row.append(tl)
            card.append(tl_row)

            pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            cl = Gtk.Label(label=n["category"])
            cl.add_css_class("jcc-pill-purple")
            pills.append(cl)
            sc = n.get("scope", "personal")
            scl = Gtk.Label(label="SHARED" if sc == "shared" else "LOCAL")
            scl.add_css_class("jcc-pill-green" if sc == "shared" else "jcc-pill")
            pills.append(scl)
            for tag in n["tags"][:2]:
                tg = Gtk.Label(label=f"#{tag}")
                tg.add_css_class("jcc-pill")
                pills.append(tg)
            card.append(pills)

            b = Gtk.Button(label="Open" if n["id"] != self._selected_id else "Editing")
            b.add_css_class("jcc-btn-primary" if n["id"] == self._selected_id else "jcc-btn")
            b.connect("clicked", lambda *_, note=n: self._load_note(note))
            card.append(b)
            self.list_box.append(card)

    def _load_note(self, note: dict) -> None:
        self._selected_id = int(note["id"])
        self.entry_title.set_text(note["title"])
        self.entry_cat.set_text(note["category"])
        self.entry_tags.set_text(", ".join(note["tags"]))
        self.btn_pin.set_active(bool(note["pinned"]))
        self.btn_star.set_active(bool(note["favorite"]))
        self.scope_combo.set_selected(1 if note.get("scope") == "shared" else 0)
        self.btn_history.set_label(f"v{int(note.get('version') or 1)} History")
        self.content_buf.set_text(note["content"])
        if note.get("project_path") in self._project_paths:
            self.proj_combo.set_selected(self._project_paths.index(note["project_path"]))
        else:
            self.proj_combo.set_selected(0)
        self.refresh_list()
        if self._mode == "preview":
            self._render_preview()

    def _set_mode(self, mode: str) -> None:
        self._mode = mode
        self.editor_stack.set_visible_child_name(mode)
        if mode == "edit":
            self.btn_mode_edit.remove_css_class("jcc-btn")
            self.btn_mode_edit.add_css_class("jcc-btn-primary")
            self.btn_mode_prev.remove_css_class("jcc-btn-primary")
            self.btn_mode_prev.add_css_class("jcc-btn")
        else:
            self.btn_mode_prev.remove_css_class("jcc-btn")
            self.btn_mode_prev.add_css_class("jcc-btn-primary")
            self.btn_mode_edit.remove_css_class("jcc-btn-primary")
            self.btn_mode_edit.add_css_class("jcc-btn")
            self._render_preview()

    def _render_preview(self) -> None:
        clear_box(self.preview_box)
        s, e = self.content_buf.get_bounds()
        text = self.content_buf.get_text(s, e, True)
        blocks = parse_markdown_blocks(text)
        if not blocks:
            lbl = Gtk.Label(label="(Empty note — switch to Edit to write Markdown)", xalign=0.0)
            lbl.add_css_class("jcc-muted")
            self.preview_box.append(lbl)
            return

        for blk in blocks:
            if blk.kind == "h1":
                lbl = Gtk.Label(label=blk.text, xalign=0.0)
                lbl.add_css_class("jcc-page-title")
                lbl.set_wrap(True)
                self.preview_box.append(lbl)
            elif blk.kind == "h2":
                lbl = Gtk.Label(label=blk.text, xalign=0.0)
                lbl.add_css_class("jcc-card-title")
                lbl.set_wrap(True)
                self.preview_box.append(lbl)
            elif blk.kind == "h3":
                self.preview_box.append(make_section_label(blk.text))
            elif blk.kind == "quote":
                c = make_card(spacing=2)
                lbl = Gtk.Label(label=blk.text, xalign=0.0)
                lbl.add_css_class("jcc-muted")
                lbl.set_wrap(True)
                c.append(lbl)
                self.preview_box.append(c)
            elif blk.kind == "bullet":
                lbl = Gtk.Label(label=f"•  {blk.text.replace('**', '')}", xalign=0.0)
                lbl.set_wrap(True)
                self.preview_box.append(lbl)
            elif blk.kind == "code":
                ccard = make_card(spacing=6)
                chdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                ll = make_section_label(blk.lang or "code")
                ll.set_hexpand(True)
                bc = Gtk.Button(label="Copy")
                bc.add_css_class("jcc-btn")
                bc.connect("clicked", lambda *_, code=blk.text: self._copy_text(code))
                chdr.append(ll)
                chdr.append(bc)
                ccard.append(chdr)

                cbuf = Gtk.TextBuffer()
                apply_syntax_tags(cbuf, blk.text, blk.lang)
                ctv = Gtk.TextView(buffer=cbuf)
                ctv.set_editable(False)
                ctv.set_cursor_visible(False)
                ctv.add_css_class("jcc-diff-view")
                ctv.set_left_margin(10)
                ctv.set_right_margin(10)
                ctv.set_top_margin(8)
                ctv.set_bottom_margin(8)
                ccard.append(ctv)
                self.preview_box.append(ccard)
            else:
                lbl = Gtk.Label(label=blk.text.replace("**", ""), xalign=0.0)
                lbl.set_wrap(True)
                self.preview_box.append(lbl)

    def _on_new_note(self, *_args) -> None:
        nid = self.kb.create_note(title="New Note", category="General", tags=[])
        note = self.kb.get_note(nid)
        if note:
            self._refresh_filter_models()
            self._load_note(note)
            self._set_mode("edit")
            self.entry_title.grab_focus()
        self.win.notify("Created new note")

    def _on_save(self, *_args) -> None:
        s, e = self.content_buf.get_bounds()
        content = self.content_buf.get_text(s, e, True)
        title = self.entry_title.get_text().strip() or "Untitled Note"
        cat = self.entry_cat.get_text().strip() or "General"
        tags = [t.strip() for t in self.entry_tags.get_text().split(",") if t.strip()]
        pidx = self.proj_combo.get_selected()
        proj_path = self._project_paths[pidx] if 0 <= pidx < len(self._project_paths) else ""
        scope = "shared" if self.scope_combo.get_selected() == 1 else "personal"
        if self._selected_id is None:
            self._selected_id = self.kb.create_note(
                title=title,
                content=content,
                category=cat,
                tags=tags,
                project_path=proj_path,
                pinned=self.btn_pin.get_active(),
                favorite=self.btn_star.get_active(),
                scope=scope,
            )
        else:
            self.kb.update_note(
                self._selected_id,
                title=title,
                content=content,
                category=cat,
                tags=tags,
                project_path=proj_path,
                pinned=self.btn_pin.get_active(),
                favorite=self.btn_star.get_active(),
                scope=scope,
            )
        saved = self.kb.get_note(self._selected_id)
        if saved:
            self.btn_history.set_label(f"v{int(saved.get('version') or 1)} History")
        self._refresh_filter_models()
        self.refresh_list()
        if self._mode == "preview":
            self._render_preview()
        self.win.notify(f"Note saved ({scope})")

    def _on_show_history(self, *_args) -> None:
        if self._selected_id is None:
            self.win.notify("Select a saved note first")
            return
        versions = self.kb.list_note_versions(self._selected_id)
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Note Version History")
        dlg.set_default_size(600, 420)
        dlg.add_css_class("jcc-window")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        outer.set_margin_top(16)
        outer.set_margin_bottom(16)
        outer.set_margin_start(16)
        outer.set_margin_end(16)
        outer.append(make_section_label(f"Previous Versions ({len(versions)})"))
        sw = Gtk.ScrolledWindow()
        sw.set_vexpand(True)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        if not versions:
            m = Gtk.Label(label="No previous versions archived yet. Edits to content create a snapshot automatically.", xalign=0.0)
            m.add_css_class("jcc-muted")
            m.set_wrap(True)
            vbox.append(m)
        else:
            for v in versions:
                c = make_card(spacing=4)
                hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                lbl = Gtk.Label(label=f"v{v['version']}  ·  {v['title']}  ·  {str(v['created_at'])[:16].replace('T', ' ')}", xalign=0.0)
                lbl.add_css_class("jcc-card-title")
                lbl.set_hexpand(True)
                lbl.set_ellipsize(3)
                br = Gtk.Button(label="Load into Editor")
                br.add_css_class("jcc-btn")
                br.connect("clicked", lambda *_, txt=v["content"], d=dlg: (self.content_buf.set_text(txt), d.destroy(), self.win.notify("Loaded snapshot — click Save to keep")))
                hdr.append(lbl)
                hdr.append(br)
                c.append(hdr)
                prev = Gtk.Label(label=(v["content"] or "")[:240], xalign=0.0)
                prev.add_css_class("jcc-mono")
                prev.set_wrap(True)
                c.append(prev)
                vbox.append(c)
        sw.set_child(vbox)
        outer.append(sw)
        bc = Gtk.Button(label="Close")
        bc.add_css_class("jcc-btn")
        bc.set_halign(Gtk.Align.END)
        bc.connect("clicked", lambda *_: dlg.destroy())
        outer.append(bc)
        dlg.set_content(outer)
        dlg.present()

    def _on_delete(self, *_args) -> None:
        if self._selected_id is None:
            return
        nid = self._selected_id
        self.kb.delete_note(nid)
        self._selected_id = None
        self.entry_title.set_text("")
        self.content_buf.set_text("")
        self._refresh_filter_models()
        self.refresh_list()
        self.win.notify("Note deleted")

    def _on_export_json(self, *_args) -> None:
        dest = Path.home() / "Documents" / "jcc-knowledge-base-export.json"
        out = self.kb.export_json(dest)
        self.win.notify(f"Exported JSON to {out.name}")

    def _on_export_md(self, *_args) -> None:
        dest = Path.home() / "Documents" / "jcc-knowledge-base-md"
        count = self.kb.export_markdown_dir(dest)
        self.win.notify(f"Exported {count} Markdown note(s) to ~/Documents/jcc-knowledge-base-md")

    def _on_import_json(self, *_args) -> None:
        dlg = Gtk.FileChooserNative.new(
            "Import Knowledge Base JSON",
            self.win,
            Gtk.FileChooserAction.OPEN,
            "Import",
            "Cancel",
        )
        self._file_dialog = dlg

        def on_resp(_d, resp) -> None:
            if resp == Gtk.ResponseType.ACCEPT:
                gf = dlg.get_file()
                if gf and gf.get_path():
                    try:
                        n = self.kb.import_json(gf.get_path())
                        self._refresh_filter_models()
                        self.refresh_list()
                        self.win.notify(f"Imported {n} note(s)")
                    except Exception as exc:
                        self.win.notify(f"⚠ Import failed: {exc}")
            self._file_dialog = None

        dlg.connect("response", on_resp)
        dlg.show()

    def _copy_text(self, text: str) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(text)
            self.win.notify("Code snippet copied")
