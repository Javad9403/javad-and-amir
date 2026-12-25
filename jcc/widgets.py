"""Reusable Cairo visualization widgets & styled container builders for GTK4."""

from __future__ import annotations

import math
from typing import Sequence

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc.theme import hex_to_rgb_tuple


class RingGauge(Gtk.DrawingArea):
    """Crisp circular neon gauge rendered with Cairo."""

    def __init__(
        self,
        label: str,
        color_hex: str = "#7dcfff",
        track_hex: str = "#24283b",
        size: int = 92,
    ) -> None:
        super().__init__()
        self.label = label
        self.color = hex_to_rgb_tuple(color_hex)
        self.track = hex_to_rgb_tuple(track_hex)
        self.value = 0.0  # 0..100
        self.display_text = "0%"
        self.set_content_width(size)
        self.set_content_height(size)
        self.set_draw_func(self._draw)

    def set_color(self, color_hex: str) -> None:
        self.color = hex_to_rgb_tuple(color_hex)
        self.queue_draw()

    def set_value(self, percent: float, text: str | None = None) -> None:
        self.value = max(0.0, min(100.0, float(percent)))
        self.display_text = text if text is not None else f"{self.value:.0f}%"
        self.queue_draw()

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        cx, cy = width / 2.0, height / 2.0
        radius = min(width, height) / 2.0 - 8.0
        line_w = 7.0
        start = -math.pi / 2.0

        # Background track
        ctx.set_line_width(line_w)
        ctx.set_line_cap(1)  # ROUND
        ctx.set_source_rgba(*self.track, 1.0)
        ctx.arc(cx, cy, radius, 0, math.tau)
        ctx.stroke()

        # Subtle glow arc
        if self.value > 0.5:
            end = start + (self.value / 100.0) * math.tau
            ctx.set_line_width(line_w + 5.0)
            ctx.set_source_rgba(*self.color, 0.16)
            ctx.arc(cx, cy, radius, start, end)
            ctx.stroke()

            ctx.set_line_width(line_w)
            ctx.set_source_rgba(*self.color, 1.0)
            ctx.arc(cx, cy, radius, start, end)
            ctx.stroke()

        # Value text
        ctx.select_font_face("JetBrainsMono Nerd Font Mono", 0, 1)
        ctx.set_font_size(15.5)
        ctx.set_source_rgba(0.92, 0.95, 1.0, 1.0)
        ext = ctx.text_extents(self.display_text)
        ctx.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy - ext.height / 2.0 - ext.y_bearing - 5.0)
        ctx.show_text(self.display_text)

        # Label text
        ctx.select_font_face("Inter", 0, 1)
        ctx.set_font_size(9.5)
        ctx.set_source_rgba(0.47, 0.51, 0.66, 1.0)
        lext = ctx.text_extents(self.label)
        ctx.move_to(cx - lext.width / 2.0 - lext.x_bearing, cy + 12.0)
        ctx.show_text(self.label)


class SparklineGraph(Gtk.DrawingArea):
    """Smooth live neon sparkline graph rendered with Cairo."""

    def __init__(
        self,
        color_hex: str = "#7dcfff",
        max_value: float | None = 100.0,
        height: int = 86,
    ) -> None:
        super().__init__()
        self.color = hex_to_rgb_tuple(color_hex)
        self.max_value = max_value
        self.values: list[float] = [0.0] * 40
        self.set_hexpand(True)
        self.set_content_height(height)
        self.set_draw_func(self._draw)

    def set_color(self, color_hex: str) -> None:
        self.color = hex_to_rgb_tuple(color_hex)
        self.queue_draw()

    def set_values(self, vals: Sequence[float]) -> None:
        self.values = list(vals) if vals else [0.0]
        self.queue_draw()

    def _draw(self, _area, ctx, width: int, height: int) -> None:
        pad_y = 6.0
        usable_h = max(10.0, height - 2 * pad_y)

        # Subtle horizontal grid lines
        ctx.set_line_width(1.0)
        ctx.set_source_rgba(0.48, 0.64, 0.97, 0.09)
        for frac in (0.25, 0.5, 0.75):
            y = pad_y + usable_h * frac
            ctx.move_to(0, y)
            ctx.line_to(width, y)
            ctx.stroke()

        vals = self.values
        if len(vals) < 2:
            return

        vmax = self.max_value if self.max_value is not None else max(max(vals), 1024.0)
        if vmax <= 0:
            vmax = 1.0

        step_x = width / float(len(vals) - 1)
        pts = [
            (i * step_x, pad_y + usable_h * (1.0 - max(0.0, min(1.0, v / vmax))))
            for i, v in enumerate(vals)
        ]

        # Fill area under curve
        ctx.move_to(pts[0][0], height)
        for x, y in pts:
            ctx.line_to(x, y)
        ctx.line_to(pts[-1][0], height)
        ctx.close_path()
        ctx.set_source_rgba(*self.color, 0.16)
        ctx.fill()

        # Crisp line
        ctx.set_line_width(2.0)
        ctx.set_line_join(1)  # ROUND
        ctx.set_source_rgba(*self.color, 0.95)
        ctx.move_to(*pts[0])
        for x, y in pts[1:]:
            ctx.line_to(x, y)
        ctx.stroke()

        # Glowing current dot
        lx, ly = pts[-1]
        ctx.arc(lx, ly, 4.5, 0, math.tau)
        ctx.set_source_rgba(*self.color, 0.30)
        ctx.fill()
        ctx.arc(lx, ly, 2.5, 0, math.tau)
        ctx.set_source_rgba(0.95, 0.97, 1.0, 1.0)
        ctx.fill()


def make_card(accent: bool = False, spacing: int = 10) -> Gtk.Box:
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
    box.add_css_class("jcc-card-accent" if accent else "jcc-card")
    return box


def make_section_label(text: str) -> Gtk.Label:
    lbl = Gtk.Label(label=text.upper(), xalign=0.0)
    lbl.add_css_class("jcc-section-title")
    return lbl


def make_page_scroll(child: Gtk.Widget) -> Gtk.ScrolledWindow:
    sw = Gtk.ScrolledWindow()
    sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
    sw.set_vexpand(True)
    sw.set_hexpand(True)
    child.add_css_class("jcc-content")
    sw.set_child(child)
    return sw


def clear_box(box: Gtk.Box) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


def clear_listbox(lb: Gtk.ListBox) -> None:
    row = lb.get_first_child()
    while row is not None:
        nxt = row.get_next_sibling()
        lb.remove(row)
        row = nxt
