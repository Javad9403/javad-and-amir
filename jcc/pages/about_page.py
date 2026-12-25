"""About Javad & Amir view (official V2 product identity & architecture summary)."""

from __future__ import annotations

import platform

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc import APP_LINUX_NAME, APP_NAME, APP_WINDOWS_NAME, VERSION, WORKSPACE_NAME
from jcc.platform.paths import get_data_dir
from jcc.widgets import make_card, make_page_scroll, make_section_label


class AboutPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        hero = make_card(accent=True, spacing=8)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        ico = Gtk.Image.new_from_icon_name("javad-and-amir")
        ico.set_pixel_size(64)
        top.append(ico)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        title = Gtk.Label(label=APP_NAME, xalign=0.0)
        title.add_css_class("jcc-greeting")
        sub = Gtk.Label(
            label=f"{APP_LINUX_NAME}  ·  v{VERSION}  ·  Tokyo Night × Minimal Developer Workspace",
            xalign=0.0,
        )
        sub.add_css_class("jcc-muted")
        pills = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        for text, cls in (
            (WORKSPACE_NAME, "jcc-pill"),
            (f"Python {platform.python_version()}", "jcc-pill-purple"),
            ("Cross-Platform Core", "jcc-pill-green"),
        ):
            p = Gtk.Label(label=text)
            p.add_css_class(cls)
            pills.append(p)
        info.append(title)
        info.append(sub)
        info.append(pills)
        top.append(info)
        hero.append(top)
        root.append(hero)

        ed_card = make_card(spacing=8)
        ed_card.append(make_section_label("Official Editions"))
        ed_lbl = Gtk.Label(
            label=(
                f"• Product Name: {APP_NAME}\n"
                f"• Shared Workspace: {WORKSPACE_NAME}\n"
                f"• Linux Edition: {APP_LINUX_NAME} (GTK4 / Libadwaita, Debian GNOME)\n"
                f"• Windows Edition: {APP_WINDOWS_NAME} (PySide6 / Qt6, Windows 10/11)"
            ),
            xalign=0.0,
        )
        ed_lbl.set_wrap(True)
        ed_card.append(ed_lbl)
        root.append(ed_card)

        sec_card = make_card(spacing=8)
        sec_card.append(make_section_label("Architecture & Privacy Boundaries"))
        sec_lbl = Gtk.Label(
            label=(
                "• Personal data, local project files, Antigravity sessions, and OS keyring credentials "
                "stay strictly private on this computer.\n"
                "• Shared collaboration data (projects metadata, tasks, notes, discussions, activity) "
                "syncs exclusively when you opt in to a configured Supabase backend.\n"
                "• Source code collaboration uses GitHub with independent user authentication.\n"
                f"• Local data directory: {get_data_dir()}"
            ),
            xalign=0.0,
        )
        sec_lbl.add_css_class("jcc-muted")
        sec_lbl.set_wrap(True)
        sec_card.append(sec_lbl)
        root.append(sec_card)

        self.widget = make_page_scroll(root)
