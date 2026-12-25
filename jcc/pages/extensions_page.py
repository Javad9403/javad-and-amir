"""Extensions & Integrations GTK4 page (explicit permissions + read-only probes)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc.extensions import ALLOWED_PERMISSIONS, ExtensionRegistry
from jcc.launcher import open_directory
from jcc.widgets import clear_box, make_card, make_page_scroll, make_section_label


class ExtensionsPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.registry = ExtensionRegistry()

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        tbox.set_hexpand(True)
        title = Gtk.Label(label="Extensions & Integrations", xalign=0.0)
        title.add_css_class("jcc-page-title")
        sub = Gtk.Label(
            label="Permission-scoped modular integrations · external manifests validated only (never auto-executed)",
            xalign=0.0,
        )
        sub.add_css_class("jcc-muted")
        tbox.append(title)
        tbox.append(sub)

        btn_dir = Gtk.Button(label="Open Folder")
        btn_dir.add_css_class("jcc-btn")
        btn_dir.connect("clicked", lambda *_: open_directory(self.registry.ext_dir))
        btn_ref = Gtk.Button(label="Run Probes")
        btn_ref.add_css_class("jcc-btn-primary")
        btn_ref.connect("clicked", lambda *_: self.refresh())
        hdr.append(tbox)
        hdr.append(btn_dir)
        hdr.append(btn_ref)
        self.root.append(hdr)

        perm_card = make_card(spacing=6)
        perm_card.append(make_section_label("Allowed Permission Scopes"))
        prow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for perm in sorted(ALLOWED_PERMISSIONS):
            lbl = Gtk.Label(label=perm)
            lbl.add_css_class("jcc-pill-purple")
            prow.append(lbl)
        perm_card.append(prow)
        self.root.append(perm_card)

        self.list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.root.append(self.list_box)

        self.widget = make_page_scroll(self.root)
        self.refresh()

    def refresh(self) -> None:
        clear_box(self.list_box)
        states = dict(self.store.get_setting("jcc_extensions_state", {}) or {})
        for ext in self.registry.load_all(run_probes=True):
            card = make_card(accent=ext.available, spacing=8)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            nl = Gtk.Label(label=f"{ext.name}  v{ext.version}", xalign=0.0)
            nl.add_css_class("jcc-card-title")
            nl.set_hexpand(True)
            st_pill = Gtk.Label(label="READY" if ext.available else "MISSING")
            st_pill.add_css_class("jcc-pill-green" if ext.available else "jcc-pill-warn")

            sw = Gtk.Switch()
            sw.set_active(bool(states.get(ext.ext_id, True)))
            sw.set_valign(Gtk.Align.CENTER)
            sw.connect("state-set", lambda _s, st, eid=ext.ext_id: self._toggle(eid, st))

            top.append(nl)
            top.append(st_pill)
            top.append(sw)
            card.append(top)

            dl = Gtk.Label(label=ext.description, xalign=0.0)
            dl.add_css_class("jcc-muted")
            card.append(dl)

            sl = Gtk.Label(label=ext.status_text, xalign=0.0)
            sl.add_css_class("jcc-mono")
            sl.set_wrap(True)
            card.append(sl)

            if ext.permissions:
                pr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
                for p in ext.permissions:
                    b = Gtk.Label(label=p)
                    b.add_css_class("jcc-pill")
                    pr.append(b)
                card.append(pr)

            self.list_box.append(card)

    def _toggle(self, ext_id: str, enabled: bool) -> bool:
        states = dict(self.store.get_setting("jcc_extensions_state", {}) or {})
        states[ext_id] = bool(enabled)
        self.store.set_setting("jcc_extensions_state", states)
        self.win.notify(f"{'Enabled' if enabled else 'Disabled'} {ext_id}")
        return False
