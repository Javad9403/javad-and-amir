"""Clean tabbed Hub container for consolidating related V2 views."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk


class HubPage:
    """Groups multiple child pages behind a single crisp top pill switcher."""

    def __init__(self, title: str, subtitle: str, tabs: list[tuple[str, str, Gtk.Widget]]) -> None:
        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.root.set_vexpand(True)
        self.root.set_hexpand(True)

        bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        bar.set_margin_top(14)
        bar.set_margin_start(22)
        bar.set_margin_end(22)
        bar.set_margin_bottom(6)

        tbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        tbox.set_hexpand(True)
        tl = Gtk.Label(label=title, xalign=0.0)
        tl.add_css_class("jcc-page-title")
        sl = Gtk.Label(label=subtitle, xalign=0.0)
        sl.add_css_class("jcc-muted")
        tbox.append(tl)
        tbox.append(sl)
        bar.append(tbox)

        self._btns: dict[str, Gtk.Button] = {}
        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(130)
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)

        sw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sw_box.set_valign(Gtk.Align.CENTER)
        for key, label, widget in tabs:
            b = Gtk.Button(label=label)
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, k=key: self.select(k))
            self._btns[key] = b
            sw_box.append(b)
            self.stack.add_named(widget, key)
        bar.append(sw_box)

        self.root.append(bar)
        self.root.append(self.stack)
        self.widget = self.root

        if tabs:
            self.select(tabs[0][0])

    def select(self, key: str) -> None:
        self.stack.set_visible_child_name(key)
        for k, b in self._btns.items():
            if k == key:
                b.remove_css_class("jcc-btn")
                b.add_css_class("jcc-btn-primary")
            else:
                b.remove_css_class("jcc-btn-primary")
                b.add_css_class("jcc-btn")
