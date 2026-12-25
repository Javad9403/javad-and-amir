"""Productivity Center (Tasks CRUD + Focus/Pomodoro Timer + Progress Stats + Deadlines)."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib, Gtk

from jcc.productivity import ProductivityStore
from jcc.widgets import clear_box, make_card, make_page_scroll, make_section_label


def _send_desktop_notification(app, title: str, body: str) -> None:
    try:
        if app is not None:
            notif = Gio.Notification.new(title)
            notif.set_body(body)
            app.send_notification("jcc-focus", notif)
    except Exception:
        pass


class TasksPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.store = app_win.store
        self.prod = ProductivityStore(self.store.conn)
        self._filter = "all"

        # Focus Timer state
        self._timer_total = 25 * 60
        self._timer_rem = 25 * 60
        self._timer_mode = "focus"
        self._timer_running = False
        self._timer_id: int | None = None

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        title_box.set_hexpand(True)
        title = Gtk.Label(label="Productivity & Tasks", xalign=0.0)
        title.add_css_class("jcc-page-title")
        self.lbl_counts = Gtk.Label(label="0 active · 0 completed", xalign=0.0)
        self.lbl_counts.add_css_class("jcc-muted")
        title_box.append(title)
        title_box.append(self.lbl_counts)

        btn_clear = Gtk.Button(label="Clear Completed")
        btn_clear.add_css_class("jcc-danger")
        btn_clear.connect("clicked", self._on_clear_done)
        hdr.append(title_box)
        hdr.append(btn_clear)
        self.root.append(hdr)

        # ---- Progress KPI Strip ----
        stats = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        stats.set_homogeneous(True)
        self.st_done = self._stat_card("DONE TODAY", "0")
        self.st_rate = self._stat_card("COMPLETION", "0%")
        self.st_focus = self._stat_card("FOCUS TODAY", "0m")
        self.st_deadlines = self._stat_card("DUE IN 7 DAYS", "0")
        for c, _ in (self.st_done, self.st_rate, self.st_focus, self.st_deadlines):
            stats.append(c)
        self.root.append(stats)

        # ---- Focus / Pomodoro Timer Card + Upcoming Deadlines ----
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        top_row.set_homogeneous(True)

        focus_card = make_card(accent=True, spacing=10)
        focus_card.append(make_section_label("Focus / Pomodoro Timer"))
        self.lbl_timer = Gtk.Label(label="25:00", xalign=0.0)
        self.lbl_timer.add_css_class("jcc-hero-clock")
        self.timer_prog = Gtk.ProgressBar()
        self.timer_prog.set_fraction(0.0)

        self.focus_label_entry = Gtk.Entry(placeholder_text="Focus label (e.g., IE homework, API bugfix)")
        presets = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for lbl, mins, mode in (("25m Focus", 25, "focus"), ("5m Break", 5, "break"), ("15m Break", 15, "break")):
            b = Gtk.Button(label=lbl)
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, m=mins, md=mode: self._set_preset(m, md))
            presets.append(b)

        ctrls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.btn_t_start = Gtk.Button(label="Start")
        self.btn_t_start.add_css_class("jcc-btn-primary")
        self.btn_t_start.connect("clicked", self._toggle_timer)
        btn_t_reset = Gtk.Button(label="Reset")
        btn_t_reset.add_css_class("jcc-btn")
        btn_t_reset.connect("clicked", self._reset_timer)
        ctrls.append(self.btn_t_start)
        ctrls.append(btn_t_reset)

        focus_card.append(self.lbl_timer)
        focus_card.append(self.timer_prog)
        focus_card.append(self.focus_label_entry)
        focus_card.append(presets)
        focus_card.append(ctrls)

        dl_card = make_card(spacing=8)
        dl_card.append(make_section_label("Upcoming Deadlines (7 Days)"))
        self.deadlines_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        dl_card.append(self.deadlines_box)

        top_row.append(focus_card)
        top_row.append(dl_card)
        self.root.append(top_row)

        # ---- Add Task Card ----
        add_card = make_card(spacing=10)
        add_card.append(make_section_label("New Task"))
        form_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.entry_title = Gtk.Entry(placeholder_text="What needs to get done?")
        self.entry_title.set_hexpand(True)
        self.entry_title.connect("activate", self._on_add)
        self.combo_priority = Gtk.DropDown.new_from_strings(["Normal", "High", "Low"])
        self.entry_due = Gtk.Entry(placeholder_text="YYYY-MM-DD")
        self.entry_due.set_width_chars(11)
        btn_add = Gtk.Button(label="Add Task")
        btn_add.add_css_class("jcc-btn-primary")
        btn_add.connect("clicked", self._on_add)
        form_row.append(self.entry_title)
        form_row.append(self.combo_priority)
        form_row.append(self.entry_due)
        form_row.append(btn_add)
        add_card.append(form_row)
        self.root.append(add_card)

        # Filter Tabs
        filter_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._filter_btns: dict[str, Gtk.Button] = {}
        for key, label in (("all", "All"), ("active", "Active"), ("done", "Completed")):
            b = Gtk.Button(label=label)
            b.add_css_class("jcc-btn")
            b.connect("clicked", lambda *_, k=key: self._set_filter(k))
            self._filter_btns[key] = b
            filter_row.append(b)
        self.root.append(filter_row)

        self.list_card = make_card(spacing=8)
        self.tasks_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.list_card.append(self.tasks_box)
        self.root.append(self.list_card)

        self.widget = make_page_scroll(self.root)
        self._update_filter_styles()
        self.refresh()

    @staticmethod
    def _stat_card(label: str, val: str) -> tuple[Gtk.Box, Gtk.Label]:
        c = make_card(spacing=2)
        c.append(make_section_label(label))
        v = Gtk.Label(label=val, xalign=0.0)
        v.add_css_class("jcc-big-value")
        c.append(v)
        return c, v

    # ---------- Focus Timer ----------
    def _render_timer(self) -> None:
        m, s = divmod(max(0, self._timer_rem), 60)
        self.lbl_timer.set_text(f"{m:02d}:{s:02d}")
        frac = 1.0 - (self._timer_rem / self._timer_total) if self._timer_total > 0 else 0.0
        self.timer_prog.set_fraction(max(0.0, min(1.0, frac)))

    def _set_preset(self, mins: int, mode: str) -> None:
        self._stop_timer_source()
        self._timer_running = False
        self.btn_t_start.set_label("Start")
        self._timer_total = mins * 60
        self._timer_rem = self._timer_total
        self._timer_mode = mode
        self._render_timer()

    def _stop_timer_source(self) -> None:
        if self._timer_id is not None:
            GLib.source_remove(self._timer_id)
            self._timer_id = None

    def _toggle_timer(self, *_args) -> None:
        if self._timer_running:
            self._stop_timer_source()
            self._timer_running = False
            self.btn_t_start.set_label("Resume")
        else:
            self._timer_running = True
            self.btn_t_start.set_label("Pause")
            self._timer_id = GLib.timeout_add_seconds(1, self._on_timer_tick)

    def _reset_timer(self, *_args) -> None:
        self._stop_timer_source()
        self._timer_running = False
        self._timer_rem = self._timer_total
        self.btn_t_start.set_label("Start")
        self._render_timer()

    def _on_timer_tick(self) -> bool:
        if getattr(self.win, "_closing", False):
            self._timer_id = None
            return False
        self._timer_rem -= 1
        self._render_timer()
        if self._timer_rem <= 0:
            self._timer_running = False
            self._timer_id = None
            self.btn_t_start.set_label("Start")
            label = self.focus_label_entry.get_text().strip() or "Deep Work"
            self.prod.record_session(label, self._timer_mode, self._timer_total)
            msg = f"{'Focus' if self._timer_mode == 'focus' else 'Break'} session complete: {label}"
            self.win.notify(msg, duration_ms=4000)
            _send_desktop_notification(self.win.get_application(), "Javad & Amir", msg)
            self._timer_rem = self._timer_total
            self._render_timer()
            self.refresh()
            return False
        return True

    # ---------- Tasks ----------
    def _update_filter_styles(self) -> None:
        for k, b in self._filter_btns.items():
            if k == self._filter:
                b.remove_css_class("jcc-btn")
                b.add_css_class("jcc-btn-primary")
            else:
                b.remove_css_class("jcc-btn-primary")
                b.add_css_class("jcc-btn")

    def _set_filter(self, key: str) -> None:
        self._filter = key
        self._update_filter_styles()
        self.refresh()

    def refresh(self) -> None:
        summ = self.prod.summary()
        self.lbl_counts.set_text(f"{summ['active']} active · {summ['done']} completed")
        self.st_done[1].set_text(str(summ["done_today"]))
        self.st_rate[1].set_text(f"{summ['completion_pct']:.0f}%")
        self.st_focus[1].set_text(f"{summ['focus_min_today']}m ({summ['sessions_today']})")
        self.st_deadlines[1].set_text(str(len(summ["upcoming"])))

        clear_box(self.deadlines_box)
        if not summ["upcoming"]:
            m = Gtk.Label(label="No deadlines in the next 7 days.", xalign=0.0)
            m.add_css_class("jcc-muted")
            self.deadlines_box.append(m)
        else:
            for d in summ["upcoming"]:
                r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                dt = Gtk.Label(label=d["due_date"])
                dt.add_css_class("jcc-pill-purple")
                tl = Gtk.Label(label=d["title"], xalign=0.0)
                tl.set_hexpand(True)
                tl.set_ellipsize(3)
                r.append(dt)
                r.append(tl)
                self.deadlines_box.append(r)

        clear_box(self.tasks_box)
        items = self.store.list_tasks(self._filter)
        if not items:
            empty = Gtk.Label(label="No tasks in this view.", xalign=0.0)
            empty.add_css_class("jcc-muted")
            self.tasks_box.append(empty)
            return

        for task in items:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.add_css_class("jcc-task-row")
            cb = Gtk.CheckButton()
            cb.set_active(bool(task["done"]))
            cb.connect("toggled", lambda btn, tid=task["id"]: self._toggle(tid, btn.get_active()))

            text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            text_box.set_hexpand(True)
            lbl = Gtk.Label(label=task["title"], xalign=0.0)
            lbl.set_wrap(True)
            lbl.add_css_class("jcc-task-done" if task["done"] else "jcc-card-title")
            text_box.append(lbl)

            meta_parts: list[str] = []
            if task["due_date"]:
                meta_parts.append(f"Due {task['due_date']}")
            if task["notes"]:
                meta_parts.append(task["notes"])
            if meta_parts:
                sub = Gtk.Label(label=" · ".join(meta_parts), xalign=0.0)
                sub.add_css_class("jcc-muted")
                sub.set_ellipsize(3)
                text_box.append(sub)

            prio = task["priority"]
            badge = Gtk.Label(label=prio.upper())
            badge.add_css_class("jcc-pill-red" if prio == "high" else ("jcc-pill-green" if prio == "low" else "jcc-pill"))

            btn_edit = Gtk.Button(icon_name="document-edit-symbolic")
            btn_edit.add_css_class("jcc-icon-btn")
            btn_edit.connect("clicked", lambda *_, t=task: self._open_edit_dialog(t))
            btn_del = Gtk.Button(icon_name="user-trash-symbolic")
            btn_del.add_css_class("jcc-danger")
            btn_del.connect("clicked", lambda *_, tid=task["id"]: self._delete(tid))

            row.append(cb)
            row.append(text_box)
            row.append(badge)
            row.append(btn_edit)
            row.append(btn_del)
            self.tasks_box.append(row)

    def _on_add(self, *_args) -> None:
        title = self.entry_title.get_text().strip()
        if not title:
            return
        prio_map = {0: "normal", 1: "high", 2: "low"}
        self.store.add_task(title, priority=prio_map.get(self.combo_priority.get_selected(), "normal"), due_date=self.entry_due.get_text().strip())
        self.entry_title.set_text("")
        self.entry_due.set_text("")
        self.win.notify("Task added")
        self.win.refresh_tasks_everywhere()

    def _toggle(self, task_id: int, done: bool) -> None:
        self.store.update_task(task_id, done=done)
        self.win.refresh_tasks_everywhere()

    def _delete(self, task_id: int) -> None:
        self.store.delete_task(task_id)
        self.win.notify("Task deleted")
        self.win.refresh_tasks_everywhere()

    def _on_clear_done(self, *_args) -> None:
        count = self.store.clear_completed_tasks()
        self.win.notify(f"Cleared {count} completed task(s)")
        self.win.refresh_tasks_everywhere()

    def _open_edit_dialog(self, task: dict) -> None:
        dlg = Gtk.Window(transient_for=self.win, modal=True, title="Edit Task")
        dlg.set_default_size(420, -1)
        dlg.add_css_class("jcc-window")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(18)
        box.set_margin_bottom(18)
        box.set_margin_start(18)
        box.set_margin_end(18)
        e_title = Gtk.Entry(text=task["title"])
        e_due = Gtk.Entry(text=task["due_date"], placeholder_text="YYYY-MM-DD")
        e_notes = Gtk.Entry(text=task["notes"], placeholder_text="Optional notes")
        dd_prio = Gtk.DropDown.new_from_strings(["Normal", "High", "Low"])
        dd_prio.set_selected({"normal": 0, "high": 1, "low": 2}.get(task["priority"], 0))
        box.append(make_section_label("Title"))
        box.append(e_title)
        box.append(make_section_label("Priority & Due Date"))
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.append(dd_prio)
        e_due.set_hexpand(True)
        row.append(e_due)
        box.append(row)
        box.append(make_section_label("Notes"))
        box.append(e_notes)
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_row.set_halign(Gtk.Align.END)
        btn_cancel = Gtk.Button(label="Cancel")
        btn_cancel.add_css_class("jcc-btn")
        btn_cancel.connect("clicked", lambda *_: dlg.destroy())
        btn_save = Gtk.Button(label="Save Changes")
        btn_save.add_css_class("jcc-btn-primary")
        def save(*_a):
            new_title = e_title.get_text().strip()
            if not new_title:
                return
            self.store.update_task(
                task["id"],
                title=new_title,
                priority={0: "normal", 1: "high", 2: "low"}.get(dd_prio.get_selected(), "normal"),
                due_date=e_due.get_text().strip(),
                notes=e_notes.get_text().strip(),
            )
            dlg.destroy()
            self.win.notify("Task updated")
            self.win.refresh_tasks_everywhere()
        btn_save.connect("clicked", save)
        btn_row.append(btn_cancel)
        btn_row.append(btn_save)
        box.append(btn_row)
        dlg.set_child(box)
        dlg.present()
