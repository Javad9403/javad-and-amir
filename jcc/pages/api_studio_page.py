"""API Studio GTK4 page: requests, collections, history, env vars & syntax-highlighted JSON."""

from __future__ import annotations

import threading
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gdk, GLib, Gtk

from jcc.api_studio import (
    ALLOWED_METHODS,
    ApiResponse,
    ApiStudioStore,
    execute_request,
    format_json_pretty,
    parse_headers_text,
    substitute_vars,
)
from jcc.syntax import apply_syntax_tags
from jcc.widgets import clear_box, make_card, make_section_label


class ApiStudioPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.api = ApiStudioStore(self.store.conn)
        self._left_tab = "collections"
        self._env_names: list[str] = ["default"]
        self._selected_env = "default"
        self._last_resp_text = ""

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.root.add_css_class("jcc-content")
        self.root.set_vexpand(True)
        self.root.set_hexpand(True)

        # ---- Header ----
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tbox.set_hexpand(True)
        title = Gtk.Label(label="API Studio", xalign=0.0)
        title.add_css_class("jcc-page-title")
        sub = Gtk.Label(
            label="Test HTTP/JSON endpoints · {{env}} variables · secrets stored in OS keyring & redacted from history",
            xalign=0.0,
        )
        sub.add_css_class("jcc-muted")
        tbox.append(title)
        tbox.append(sub)

        self.env_combo = Gtk.DropDown.new_from_strings(["default"])
        self.env_combo.connect("notify::selected", self._on_env_changed)
        btn_env = Gtk.Button(label="Environments")
        btn_env.add_css_class("jcc-btn")
        btn_env.connect("clicked", lambda *_: self._open_env_dialog())
        btn_exp = Gtk.Button(label="Export")
        btn_exp.add_css_class("jcc-btn")
        btn_exp.connect("clicked", self._on_export)
        hdr.append(tbox)
        hdr.append(self.env_combo)
        hdr.append(btn_env)
        hdr.append(btn_exp)
        self.root.append(hdr)

        # ---- Request Bar ----
        req_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        req_bar.add_css_class("jcc-agy-toolbar")
        self.method_combo = Gtk.DropDown.new_from_strings(list(ALLOWED_METHODS))
        self.url_entry = Gtk.Entry(placeholder_text="https://api.github.com/zen  or  {{base_url}}/health")
        self.url_entry.set_text("https://api.github.com/zen")
        self.url_entry.set_hexpand(True)
        self.url_entry.add_css_class("jcc-mono")
        self.url_entry.connect("activate", lambda *_: self._on_send())

        btn_save = Gtk.Button(label="Save")
        btn_save.add_css_class("jcc-btn")
        btn_save.connect("clicked", lambda *_: self._open_save_dialog())
        self.btn_send = Gtk.Button(label="Send")
        self.btn_send.add_css_class("jcc-btn-primary")
        self.btn_send.connect("clicked", lambda *_: self._on_send())

        req_bar.append(self.method_combo)
        req_bar.append(self.url_entry)
        req_bar.append(btn_save)
        req_bar.append(self.btn_send)
        self.root.append(req_bar)

        # ---- Two-Pane Workspace ----
        split = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        split.set_vexpand(True)

        # Left Panel: Collections / History
        left_card = make_card(spacing=8)
        left_card.set_size_request(300, -1)
        ltabs = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.btn_tab_col = Gtk.Button(label="Collections")
        self.btn_tab_col.add_css_class("jcc-btn-primary")
        self.btn_tab_col.connect("clicked", lambda *_: self._set_left_tab("collections"))
        self.btn_tab_hist = Gtk.Button(label="History")
        self.btn_tab_hist.add_css_class("jcc-btn")
        self.btn_tab_hist.connect("clicked", lambda *_: self._set_left_tab("history"))
        ltabs.append(self.btn_tab_col)
        ltabs.append(self.btn_tab_hist)
        left_card.append(ltabs)

        lsw = Gtk.ScrolledWindow()
        lsw.set_vexpand(True)
        self.left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        lsw.set_child(self.left_box)
        left_card.append(lsw)

        # Right Panel: Request Editors + Response Viewer
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        right_col.set_hexpand(True)
        right_col.set_vexpand(True)

        req_card = make_card(spacing=8)
        rhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rl = make_section_label("Headers & JSON Body")
        rl.set_hexpand(True)
        btn_fmt = Gtk.Button(label="Format JSON")
        btn_fmt.add_css_class("jcc-btn")
        btn_fmt.connect("clicked", self._on_format_body)
        rhdr.append(rl)
        rhdr.append(btn_fmt)
        req_card.append(rhdr)

        editors = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        editors.set_homogeneous(True)

        self.headers_buf = Gtk.TextBuffer()
        self.headers_buf.set_text("Accept: application/json")
        htv = Gtk.TextView(buffer=self.headers_buf)
        htv.add_css_class("jcc-diff-view")
        htv.set_left_margin(8)
        htv.set_top_margin(6)
        hsw = Gtk.ScrolledWindow()
        hsw.set_min_content_height(110)
        hsw.set_child(htv)

        self.body_buf = Gtk.TextBuffer()
        btv = Gtk.TextView(buffer=self.body_buf)
        btv.add_css_class("jcc-diff-view")
        btv.set_left_margin(8)
        btv.set_top_margin(6)
        bsw = Gtk.ScrolledWindow()
        bsw.set_min_content_height(110)
        bsw.set_child(btv)

        editors.append(hsw)
        editors.append(bsw)
        req_card.append(editors)
        right_col.append(req_card)

        # Response Viewer Card
        resp_card = make_card(accent=True, spacing=8)
        resp_card.set_vexpand(True)
        rsh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        rs_lbl = make_section_label("Response")
        rs_lbl.set_hexpand(True)
        self.lbl_status = Gtk.Label(label="Ready")
        self.lbl_status.add_css_class("jcc-pill")
        self.lbl_time = Gtk.Label(label="—")
        self.lbl_time.add_css_class("jcc-pill-purple")
        btn_cp = Gtk.Button(label="Copy")
        btn_cp.add_css_class("jcc-btn")
        btn_cp.connect("clicked", self._on_copy_response)
        rsh.append(rs_lbl)
        rsh.append(self.lbl_status)
        rsh.append(self.lbl_time)
        rsh.append(btn_cp)
        resp_card.append(rsh)

        self.resp_buf = Gtk.TextBuffer()
        rtv = Gtk.TextView(buffer=self.resp_buf)
        rtv.set_editable(False)
        rtv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        rtv.add_css_class("jcc-diff-view")
        rtv.set_left_margin(10)
        rtv.set_right_margin(10)
        rtv.set_top_margin(8)
        rtv.set_bottom_margin(8)
        rsw = Gtk.ScrolledWindow()
        rsw.set_vexpand(True)
        rsw.set_child(rtv)
        resp_card.append(rsw)
        right_col.append(resp_card)

        split.append(left_card)
        split.append(right_col)
        self.root.append(split)

        self.widget = self.root
        self._refresh_envs()
        self._render_left()

    def _refresh_envs(self) -> None:
        self._env_names = self.api.list_env_names()
        self.env_combo.set_model(Gtk.StringList.new(self._env_names))
        if self._selected_env in self._env_names:
            self.env_combo.set_selected(self._env_names.index(self._selected_env))

    def _on_env_changed(self, dd: Gtk.DropDown, _pspec) -> None:
        idx = dd.get_selected()
        if 0 <= idx < len(self._env_names):
            self._selected_env = self._env_names[idx]

    def _set_left_tab(self, tab: str) -> None:
        self._left_tab = tab
        if tab == "collections":
            self.btn_tab_col.remove_css_class("jcc-btn")
            self.btn_tab_col.add_css_class("jcc-btn-primary")
            self.btn_tab_hist.remove_css_class("jcc-btn-primary")
            self.btn_tab_hist.add_css_class("jcc-btn")
        else:
            self.btn_tab_hist.remove_css_class("jcc-btn")
            self.btn_tab_hist.add_css_class("jcc-btn-primary")
            self.btn_tab_col.remove_css_class("jcc-btn-primary")
            self.btn_tab_col.add_css_class("jcc-btn")
        self._render_left()

    def _render_left(self) -> None:
        clear_box(self.left_box)
        if self._left_tab == "collections":
            cols = self.api.list_collections()
            for col in cols:
                self.left_box.append(make_section_label(col["name"]))
                reqs = self.api.list_requests(col["id"])
                for r in reqs:
                    row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                    mb = Gtk.Label(label=r["method"])
                    mb.add_css_class("jcc-pill" if r["method"] == "GET" else "jcc-pill-purple")
                    btn = Gtk.Button(label=r["name"])
                    btn.add_css_class("jcc-btn")
                    btn.set_hexpand(True)
                    btn.connect("clicked", lambda *_, req=r: self._load_request(req))
                    rm = Gtk.Button(icon_name="user-trash-symbolic")
                    rm.add_css_class("jcc-danger")
                    rm.connect("clicked", lambda *_, rid=r["id"]: self._delete_saved(rid))
                    row.append(mb)
                    row.append(btn)
                    row.append(rm)
                    self.left_box.append(row)
        else:
            bhdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            lbl = make_section_label("Recent Calls")
            lbl.set_hexpand(True)
            bclr = Gtk.Button(label="Clear")
            bclr.add_css_class("jcc-danger")
            bclr.connect("clicked", lambda *_: (self.api.clear_history(), self._render_left()))
            bhdr.append(lbl)
            bhdr.append(bclr)
            self.left_box.append(bhdr)
            for h in self.api.list_history(35):
                btn = Gtk.Button()
                btn.add_css_class("jcc-btn")
                txt = Gtk.Label(label=f"{h['method']} {h['status_code']} · {h['elapsed_ms']:.0f}ms · {h['url']}", xalign=0.0)
                txt.set_ellipsize(3)
                txt.add_css_class("jcc-mono")
                btn.set_child(txt)
                btn.connect("clicked", lambda *_, item=h: self._load_history_item(item))
                self.left_box.append(btn)

    def _load_request(self, r: dict) -> None:
        if r["method"] in ALLOWED_METHODS:
            self.method_combo.set_selected(ALLOWED_METHODS.index(r["method"]))
        self.url_entry.set_text(r["url"])
        self.headers_buf.set_text("\n".join(f"{k}: {v}" for k, v in (r.get("headers") or {}).items()))
        self.body_buf.set_text(r.get("body") or "")

    def _load_history_item(self, h: dict) -> None:
        if h["method"] in ALLOWED_METHODS:
            self.method_combo.set_selected(ALLOWED_METHODS.index(h["method"]))
        self.url_entry.set_text(h["url"])

    def _delete_saved(self, req_id: int) -> None:
        self.api.delete_request(req_id)
        self._render_left()

    def _on_format_body(self, *_args) -> None:
        s, e = self.body_buf.get_bounds()
        try:
            pretty = format_json_pretty(self.body_buf.get_text(s, e, True))
            self.body_buf.set_text(pretty)
            self.win.notify("JSON formatted")
        except Exception as exc:
            self.win.notify(f"⚠ Invalid JSON: {exc}")

    def _on_send(self, *_args) -> None:
        method = ALLOWED_METHODS[self.method_combo.get_selected()]
        env_map = self.api.get_env_map(self._selected_env)
        url = substitute_vars(self.url_entry.get_text().strip(), env_map)

        hs, he = self.headers_buf.get_bounds()
        headers_raw = substitute_vars(self.headers_buf.get_text(hs, he, True), env_map)
        headers = parse_headers_text(headers_raw)

        bs, be = self.body_buf.get_bounds()
        body = substitute_vars(self.body_buf.get_text(bs, be, True), env_map)

        self.btn_send.set_sensitive(False)
        self.lbl_status.set_text("Sending…")

        def worker() -> None:
            resp = execute_request(method, url, headers=headers, body=body)
            GLib.idle_add(self._on_response, method, url, headers, resp)

        threading.Thread(target=worker, daemon=True).start()

    def _on_response(self, method: str, url: str, headers: dict[str, str], resp: ApiResponse) -> bool:
        self.btn_send.set_sensitive(True)
        self.api.record_history(method, url, headers, resp)
        if self._left_tab == "history":
            self._render_left()

        if resp.error:
            self.lbl_status.set_text("ERROR")
            self.lbl_time.set_text(f"{resp.elapsed_ms:.0f} ms")
            self._last_resp_text = resp.error
            self.resp_buf.set_text(resp.error)
            return False

        self.lbl_status.set_text(f"{resp.status_code} {resp.reason}")
        self.lbl_time.set_text(f"{resp.elapsed_ms:.0f} ms · {resp.size_bytes} B")
        self._last_resp_text = resp.body
        if resp.is_json:
            apply_syntax_tags(self.resp_buf, resp.body, "javascript")
        else:
            self.resp_buf.set_text(resp.body)
        return False

    def _on_copy_response(self, *_args) -> None:
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(self._last_resp_text)
            self.win.notify("Response copied")

    def _open_save_dialog(self) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Save API Request")
        dlg.set_default_size(380, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        en = Gtk.Entry(placeholder_text="Request name")
        ec = Gtk.Entry(text="Default", placeholder_text="Collection name")
        box.append(make_section_label("Name & Collection"))
        box.append(en)
        box.append(ec)
        bs = Gtk.Button(label="Save Request")
        bs.add_css_class("jcc-btn-primary")
        def go(*_a):
            cid = self.api.create_collection(ec.get_text())
            hs, he = self.headers_buf.get_bounds()
            b_s, b_e = self.body_buf.get_bounds()
            self.api.save_request(
                cid,
                en.get_text(),
                ALLOWED_METHODS[self.method_combo.get_selected()],
                self.url_entry.get_text(),
                parse_headers_text(self.headers_buf.get_text(hs, he, True)),
                self.body_buf.get_text(b_s, b_e, True),
            )
            dlg.destroy()
            self._set_left_tab("collections")
            self.win.notify("Saved to collection")
        bs.connect("clicked", go)
        box.append(bs)
        dlg.set_child(box)
        dlg.present()

    def _open_env_dialog(self) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title=f"Environment: {self._selected_env}")
        dlg.set_default_size(460, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        ek = Gtk.Entry(placeholder_text="VARIABLE_KEY")
        ev = Gtk.Entry(placeholder_text="Value")
        sw = Gtk.Switch()
        srow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sl = Gtk.Label(label="Store as secret in OS keyring", xalign=0.0)
        sl.set_hexpand(True)
        srow.append(sl)
        srow.append(sw)
        vlist = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        def render_vars():
            clear_box(vlist)
            for item in self.api.list_env_vars(self._selected_env, include_secrets=False):
                r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                l = Gtk.Label(label=f"{{{{{item['var_key']}}}}} = {item['var_value']}", xalign=0.0)
                l.set_hexpand(True)
                l.add_css_class("jcc-mono")
                rm = Gtk.Button(icon_name="user-trash-symbolic")
                rm.add_css_class("jcc-danger")
                rm.connect("clicked", lambda *_, k=item["var_key"]: (self.api.delete_env_var(self._selected_env, k), render_vars()))
                r.append(l)
                r.append(rm)
                vlist.append(r)

        ba = Gtk.Button(label="Add / Update Variable")
        ba.add_css_class("jcc-btn-primary")
        def add_var(*_a):
            try:
                self.api.set_env_var(self._selected_env, ek.get_text(), ev.get_text(), is_secret=sw.get_active())
                ek.set_text("")
                ev.set_text("")
                render_vars()
                self._refresh_envs()
            except ValueError as exc:
                self.win.notify(f"⚠ {exc}")
        ba.connect("clicked", add_var)
        box.append(make_section_label("Add Variable"))
        box.append(ek)
        box.append(ev)
        box.append(srow)
        box.append(ba)
        box.append(make_section_label("Current Variables"))
        box.append(vlist)
        render_vars()
        dlg.set_child(box)
        dlg.present()

    def _on_export(self, *_args) -> None:
        out = self.api.export_collections_json(Path.home() / "Documents" / "jcc-api-collections.json")
        self.win.notify(f"Exported (secrets redacted): {out.name}")
