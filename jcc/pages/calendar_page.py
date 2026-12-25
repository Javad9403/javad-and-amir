"""Calendar, day-specific tasks, and persistent personal notes page."""

from __future__ import annotations

from datetime import date

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from jcc.widgets import clear_box, make_card, make_page_scroll, make_section_label


class CalendarPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self._selected_iso = date.today().isoformat()
        self._suppress_note = False

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title = Gtk.Label(label="Calendar & Notes", xalign=0.0)
        title.add_css_class("jcc-page-title")
        title.set_hexpand(True)
        btn_today = Gtk.Button(label="Today")
        btn_today.add_css_class("jcc-btn")
        btn_today.connect("clicked", self._jump_today)
        hdr.append(title)
        hdr.append(btn_today)
        self.root.append(hdr)

        cols = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)

        # Left column: Monthly Calendar + Day Tasks
        left_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        left_col.set_size_request(330, -1)

        cal_card = make_card(accent=True, spacing=10)
        cal_card.append(make_section_label("Monthly Calendar"))
        self.calendar = Gtk.Calendar()
        self.calendar.add_css_class("jcc-calendar")
        self.calendar.connect("day-selected", self._on_day_selected)
        self.calendar.connect("next-month", lambda *_: self._mark_calendar_days())
        self.calendar.connect("prev-month", lambda *_: self._mark_calendar_days())
        cal_card.append(self.calendar)
        left_col.append(cal_card)

        day_tasks_card = make_card(spacing=10)
        self.lbl_day_hdr = make_section_label(f"Tasks · {self._selected_iso}")
        day_tasks_card.append(self.lbl_day_hdr)

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.day_task_entry = Gtk.Entry(placeholder_text="Add task for selected date…")
        self.day_task_entry.set_hexpand(True)
        self.day_task_entry.connect("activate", self._on_add_day_task)
        add_btn = Gtk.Button(icon_name="list-add-symbolic")
        add_btn.add_css_class("jcc-btn-primary")
        add_btn.connect("clicked", self._on_add_day_task)
        add_row.append(self.day_task_entry)
        add_row.append(add_btn)
        day_tasks_card.append(add_row)

        self.day_tasks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        day_tasks_card.append(self.day_tasks_box)
        left_col.append(day_tasks_card)

        # Right column: Day Note + Persistent Scratchpad
        right_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        right_col.set_hexpand(True)

        day_note_card = make_card(spacing=10)
        dn_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.lbl_note_date = make_section_label(f"Daily Note · {self._selected_iso}")
        self.lbl_note_date.set_hexpand(True)
        btn_save_day = Gtk.Button(label="Save Note")
        btn_save_day.add_css_class("jcc-btn-primary")
        btn_save_day.connect("clicked", self._save_day_note)
        dn_hdr.append(self.lbl_note_date)
        dn_hdr.append(btn_save_day)
        day_note_card.append(dn_hdr)

        self.day_note_buf = Gtk.TextBuffer()
        tv_day = Gtk.TextView(buffer=self.day_note_buf)
        tv_day.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv_day.set_left_margin(10)
        tv_day.set_right_margin(10)
        tv_day.set_top_margin(8)
        tv_day.set_bottom_margin(8)
        sw_day = Gtk.ScrolledWindow()
        sw_day.set_min_content_height(170)
        sw_day.set_child(tv_day)
        day_note_card.append(sw_day)
        right_col.append(day_note_card)

        scratch_card = make_card(spacing=10)
        sc_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sc_lbl = make_section_label("Personal Scratchpad")
        sc_lbl.set_hexpand(True)
        btn_save_sc = Gtk.Button(label="Save")
        btn_save_sc.add_css_class("jcc-btn")
        btn_save_sc.connect("clicked", self._save_scratchpad)
        sc_hdr.append(sc_lbl)
        sc_hdr.append(btn_save_sc)
        scratch_card.append(sc_hdr)

        self.scratch_buf = Gtk.TextBuffer()
        self.scratch_buf.set_text(self.store.get_note("scratchpad"))
        tv_sc = Gtk.TextView(buffer=self.scratch_buf)
        tv_sc.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        tv_sc.set_left_margin(10)
        tv_sc.set_right_margin(10)
        tv_sc.set_top_margin(8)
        tv_sc.set_bottom_margin(8)
        sw_sc = Gtk.ScrolledWindow()
        sw_sc.set_min_content_height(170)
        sw_sc.set_vexpand(True)
        sw_sc.set_child(tv_sc)
        scratch_card.append(sw_sc)
        right_col.append(scratch_card)

        cols.append(left_col)
        cols.append(right_col)
        self.root.append(cols)

        self.widget = make_page_scroll(self.root)
        self.refresh()

    def _calendar_iso(self) -> str:
        dt = self.calendar.get_date()
        return f"{dt.get_year():04d}-{dt.get_month():02d}-{dt.get_day_of_month():02d}"

    def _jump_today(self, *_args) -> None:
        today = date.today()
        from gi.repository import GLib

        self.calendar.select_day(GLib.DateTime.new_local(today.year, today.month, today.day, 0, 0, 0))
        self.refresh()

    def _on_day_selected(self, *_args) -> None:
        self._selected_iso = self._calendar_iso()
        self.refresh()

    def _mark_calendar_days(self) -> None:
        self.calendar.clear_marks()
        dt = self.calendar.get_date()
        prefix = f"{dt.get_year():04d}-{dt.get_month():02d}-"
        marked = self.store.task_dates() | self.store.note_dates()
        for iso in marked:
            if iso.startswith(prefix):
                try:
                    self.calendar.mark_day(int(iso[8:10]))
                except ValueError:
                    pass

    def refresh(self) -> None:
        self._selected_iso = self._calendar_iso()
        self.lbl_day_hdr.set_text(f"TASKS · {self._selected_iso}")
        self.lbl_note_date.set_text(f"DAILY NOTE · {self._selected_iso}")
        self.day_note_buf.set_text(self.store.get_note(f"day:{self._selected_iso}"))

        clear_box(self.day_tasks_box)
        items = self.store.list_tasks_for_date(self._selected_iso)
        if not items:
            lbl = Gtk.Label(label="No tasks scheduled for this day.", xalign=0.0)
            lbl.add_css_class("jcc-muted")
            self.day_tasks_box.append(lbl)
        else:
            for t in items:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                cb = Gtk.CheckButton()
                cb.set_active(bool(t["done"]))
                cb.connect("toggled", lambda btn, i=t["id"]: self._toggle(i, btn.get_active()))
                lbl = Gtk.Label(label=t["title"], xalign=0.0)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(3)
                if t["done"]:
                    lbl.add_css_class("jcc-task-done")
                row.append(cb)
                row.append(lbl)
                self.day_tasks_box.append(row)
        self._mark_calendar_days()

    def _on_add_day_task(self, *_args) -> None:
        text = self.day_task_entry.get_text().strip()
        if not text:
            return
        self.store.add_task(text, due_date=self._selected_iso)
        self.day_task_entry.set_text("")
        self.win.notify(f"Added task for {self._selected_iso}")
        self.win.refresh_tasks_everywhere()

    def _toggle(self, task_id: int, done: bool) -> None:
        self.store.update_task(task_id, done=done)
        self.win.refresh_tasks_everywhere()

    def _save_day_note(self, *_args) -> None:
        start, end = self.day_note_buf.get_bounds()
        txt = self.day_note_buf.get_text(start, end, True)
        self.store.set_note(f"day:{self._selected_iso}", txt)
        self._mark_calendar_days()
        self.win.notify(f"Saved note for {self._selected_iso}")

    def _save_scratchpad(self, *_args) -> None:
        start, end = self.scratch_buf.get_bounds()
        txt = self.scratch_buf.get_text(start, end, True)
        self.store.set_note("scratchpad", txt)
        self.win.notify("Scratchpad saved locally")
