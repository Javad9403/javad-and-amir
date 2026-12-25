"""Code Snippet Manager GTK4 page (Tokyo Night highlighting, search, copy, project link)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, Gtk

from jcc.snippets import SnippetStore, detect_language
from jcc.syntax import apply_syntax_tags
from jcc.widgets import clear_box, make_card, make_section_label


class SnippetsPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.snippets = SnippetStore(self.store.conn)
        self._selected_id: int | None = None
        self._suppress = False
        self._langs: list[str] = ["All"]
        self._cats: list[str] = ["All"]
        self._project_paths: list[str] = [""]

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.add_css_class("jcc-content")
        self.root.set_vexpand(True)
        self.root.set_hexpand(True)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tbox.set_hexpand(True)
        title = Gtk.Label(label="Code Snippets", xalign=0.0)
        title.add_css_class("jcc-page-title")
        sub = Gtk.Label(label="Searchable personal code library with auto-detection & Tokyo Night syntax highlighting", xalign=0.0)
        sub.add_css_class("jcc-muted")
        tbox.append(title)
        tbox.append(sub)
        btn_new = Gtk.Button(label="+ New Snippet")
        btn_new.add_css_class("jcc-btn-primary")
        btn_new.connect("clicked", self._on_new)
        hdr.append(tbox)
        hdr.append(btn_new)
        self.root.append(hdr)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        bar.add_css_class("jcc-agy-toolbar")
        self.search_entry = Gtk.Entry(placeholder_text="Search snippets, code, tags…")
        self.search_entry.set_hexpand(True)
        self.search_entry.connect("changed", lambda *_: self.refresh_list())
        self.lang_filter = Gtk.DropDown.new_from_strings(["All"])
        self.lang_filter.connect("notify::selected", lambda *_: self._on_filter_changed())
        self.cat_filter = Gtk.DropDown.new_from_strings(["All"])
        self.cat_filter.connect("notify::selected", lambda *_: self._on_filter_changed())
        bar.append(self.search_entry)
        bar.append(self.lang_filter)
        bar.append(self.cat_filter)
        self.root.append(bar)

        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        split.set_vexpand(True)

        lsw = Gtk.ScrolledWindow()
        lsw.set_size_request(310, -1)
        lsw.set_vexpand(True)
        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        lsw.set_child(self.list_box)

        card = make_card(accent=True, spacing=10)
        card.set_hexpand(True)
        card.set_vexpand(True)

        m1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.e_title = Gtk.Entry(placeholder_text="Snippet title")
        self.e_title.set_hexpand(True)
        self.e_lang = Gtk.Entry(placeholder_text="language")
        self.e_lang.set_width_chars(11)
        btn_detect = Gtk.Button(label="Detect")
        btn_detect.add_css_class("jcc-btn")
        btn_detect.connect("clicked", self._on_detect_lang)
        btn_copy = Gtk.Button(label="Copy")
        btn_copy.add_css_class("jcc-btn")
        btn_copy.connect("clicked", self._on_copy)
        m1.append(self.e_title)
        m1.append(self.e_lang)
        m1.append(btn_detect)
        m1.append(btn_copy)
        card.append(m1)

        m2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.e_cat = Gtk.Entry(placeholder_text="Category")
        self.e_cat.set_width_chars(13)
        self.e_tags = Gtk.Entry(placeholder_text="tags, comma, separated")
        self.e_tags.set_hexpand(True)
        self.proj_combo = Gtk.DropDown.new_from_strings(["No project"])
        btn_save = Gtk.Button(label="Save")
        btn_save.add_css_class("jcc-btn-primary")
        btn_save.connect("clicked", self._on_save)
        btn_del = Gtk.Button(icon_name="user-trash-symbolic")
        btn_del.add_css_class("jcc-danger")
        btn_del.connect("clicked", self._on_delete)
        m2.append(self.e_cat)
        m2.append(self.e_tags)
        m2.append(self.proj_combo)
        m2.append(btn_save)
        m2.append(btn_del)
        card.append(m2)

        self.code_buf = Gtk.TextBuffer()
        tv = Gtk.TextView(buffer=self.code_buf)
        tv.add_css_class("jcc-diff-view")
        tv.set_left_margin(12)
        tv.set_right_margin(12)
        tv.set_top_margin(10)
        tv.set_bottom_margin(10)
        csw = Gtk.ScrolledWindow()
        csw.set_vexpand(True)
        csw.set_child(tv)
        card.append(csw)

        split.append(lsw)
        split.append(card)
        self.root.append(split)

        self.widget = self.root
        self.refresh_all()

    def refresh_all(self) -> None:
        self._refresh_models()
        self.refresh_list()
        if self._selected_id is None:
            items = self.snippets.list_snippets()
            if items:
                self._load(items[0])

    def _refresh_models(self) -> None:
        self._suppress = True
        self._langs = ["All", *self.snippets.list_languages()]
        self.lang_filter.set_model(Gtk.StringList.new(self._langs))
        self._cats = ["All", *self.snippets.list_categories()]
        self.cat_filter.set_model(Gtk.StringList.new(self._cats))
        self._project_paths = [""]
        labels = ["No project"]
        for pr in self.store.list_projects():
            self._project_paths.append(pr["path"])
            labels.append(pr["name"])
        self.proj_combo.set_model(Gtk.StringList.new(labels))
        self._suppress = False

    def _on_filter_changed(self) -> None:
        if not self._suppress:
            self.refresh_list()

    def refresh_list(self) -> None:
        clear_box(self.list_box)
        li = self.lang_filter.get_selected()
        ci = self.cat_filter.get_selected()
        lang = self._langs[li] if 0 <= li < len(self._langs) else "All"
        cat = self._cats[ci] if 0 <= ci < len(self._cats) else "All"
        items = self.snippets.list_snippets(self.search_entry.get_text().strip(), lang, cat)
        if not items:
            self.list_box.append(Gtk.Label(label="No matching snippets.", xalign=0.0))
            return
        for sn in items:
            c = make_card(accent=(sn["id"] == self._selected_id), spacing=5)
            tl = Gtk.Label(label=sn["title"], xalign=0.0)
            tl.add_css_class("jcc-card-title")
            tl.set_ellipsize(3)
            pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lb = Gtk.Label(label=sn["language"])
            lb.add_css_class("jcc-pill")
            cb = Gtk.Label(label=sn["category"])
            cb.add_css_class("jcc-pill-purple")
            pills.append(lb)
            pills.append(cb)
            b = Gtk.Button(label="Open" if sn["id"] != self._selected_id else "Selected")
            b.add_css_class("jcc-btn-primary" if sn["id"] == self._selected_id else "jcc-btn")
            b.connect("clicked", lambda *_, s=sn: self._load(s))
            c.append(tl)
            c.append(pills)
            c.append(b)
            self.list_box.append(c)

    def _load(self, sn: dict) -> None:
        self._selected_id = int(sn["id"])
        self.e_title.set_text(sn["title"])
        self.e_lang.set_text(sn["language"])
        self.e_cat.set_text(sn["category"])
        self.e_tags.set_text(", ".join(sn["tags"]))
        apply_syntax_tags(self.code_buf, sn["code"], sn["language"])
        if sn.get("project_path") in self._project_paths:
            self.proj_combo.set_selected(self._project_paths.index(sn["project_path"]))
        else:
            self.proj_combo.set_selected(0)
        self.refresh_list()

    def _on_new(self, *_args) -> None:
        sid = self.snippets.create("New Snippet", "# Paste code here\n", "python", "General", [])
        sn = self.snippets.get(sid)
        if sn:
            self._refresh_models()
            self._load(sn)
            self.e_title.grab_focus()

    def _on_detect_lang(self, *_args) -> None:
        s, e = self.code_buf.get_bounds()
        code = self.code_buf.get_text(s, e, True)
        lang = detect_language(code)
        self.e_lang.set_text(lang)
        apply_syntax_tags(self.code_buf, code, lang)
        self.win.notify(f"Detected: {lang}")

    def _on_save(self, *_args) -> None:
        s, e = self.code_buf.get_bounds()
        code = self.code_buf.get_text(s, e, True)
        lang = self.e_lang.get_text().strip().lower() or detect_language(code)
        tags = [t.strip() for t in self.e_tags.get_text().split(",") if t.strip()]
        pidx = self.proj_combo.get_selected()
        proj = self._project_paths[pidx] if 0 <= pidx < len(self._project_paths) else ""
        if self._selected_id is None:
            self._selected_id = self.snippets.create(self.e_title.get_text(), code, lang, self.e_cat.get_text(), tags, proj)
        else:
            self.snippets.update(
                self._selected_id,
                title=self.e_title.get_text(),
                code=code,
                language=lang,
                category=self.e_cat.get_text(),
                tags=tags,
                project_path=proj,
            )
        self.e_lang.set_text(lang)
        apply_syntax_tags(self.code_buf, code, lang)
        self._refresh_models()
        self.refresh_list()
        self.win.notify("Snippet saved")

    def _on_delete(self, *_args) -> None:
        if self._selected_id is None:
            return
        self.snippets.delete(self._selected_id)
        self._selected_id = None
        self.e_title.set_text("")
        self.code_buf.set_text("")
        self._refresh_models()
        self.refresh_list()
        self.win.notify("Snippet deleted")

    def _on_copy(self, *_args) -> None:
        s, e = self.code_buf.get_bounds()
        code = self.code_buf.get_text(s, e, True)
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(code)
            self.win.notify("Snippet copied to clipboard")
