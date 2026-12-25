"""Adw.Application entry point for Javad & Amir for Linux."""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw

from jcc import APP_ID
from jcc.window import CommandCenterWindow


class CommandCenterApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID)
        self._win: CommandCenterWindow | None = None

    def do_activate(self) -> None:
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        if self._win is None:
            self._win = CommandCenterWindow(self)
        self._win.present()


def main() -> int:
    app = CommandCenterApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
