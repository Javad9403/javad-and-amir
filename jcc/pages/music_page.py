"""Full MPRIS2 Music Player control page."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gtk

from jcc.launcher import command_exists, launch_command
from jcc.mpris import MprisState, format_duration_us
from jcc.widgets import make_card, make_page_scroll, make_section_label


class MusicPage:
    def __init__(self, app_win) -> None:
        self.win = app_win
        self.mpris = app_win.mpris
        self._last_art_url = ""
        self._current_bus = ""
        self._current_track_id = ""
        self._current_len_us = 0
        self._suppress_seek = False
        self._suppress_vol = False
        self._player_buses: list[str] = []

        self.root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title = Gtk.Label(label="Music Controller", xalign=0.0)
        title.add_css_class("jcc-page-title")
        title.set_hexpand(True)

        self.player_combo = Gtk.DropDown.new_from_strings(["No players"])
        self.player_combo.connect("notify::selected", self._on_player_selected)
        self.btn_raise = Gtk.Button(label="Show Player")
        self.btn_raise.add_css_class("jcc-btn")
        self.btn_raise.connect("clicked", lambda *_: self.mpris.raise_player(self._current_bus))

        hdr.append(title)
        hdr.append(self.player_combo)
        hdr.append(self.btn_raise)
        self.root.append(hdr)

        # Main Player Card
        player_card = make_card(accent=True, spacing=16)
        layout = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=22)

        self.art_frame = Gtk.Box()
        self.art_frame.add_css_class("jcc-art-frame")
        self.art_frame.set_size_request(196, 196)
        self.art_frame.set_halign(Gtk.Align.CENTER)
        self.art_frame.set_valign(Gtk.Align.CENTER)
        self.art_image = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        self.art_image.set_pixel_size(84)
        self.art_image.set_hexpand(True)
        self.art_image.set_vexpand(True)
        self.art_frame.append(self.art_image)

        info_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        info_col.set_hexpand(True)
        info_col.set_valign(Gtk.Align.CENTER)

        self.lbl_status = Gtk.Label(label="IDLE", xalign=0.0)
        self.lbl_status.add_css_class("jcc-pill-purple")
        self.lbl_status.set_halign(Gtk.Align.START)

        self.lbl_title = Gtk.Label(label="No Active Media Player", xalign=0.0)
        self.lbl_title.add_css_class("jcc-greeting")
        self.lbl_title.set_ellipsize(3)
        self.lbl_artist = Gtk.Label(label="Open a player below or start playback in your browser", xalign=0.0)
        self.lbl_artist.add_css_class("jcc-card-title")
        self.lbl_artist.set_ellipsize(3)
        self.lbl_album = Gtk.Label(label="", xalign=0.0)
        self.lbl_album.add_css_class("jcc-muted")
        self.lbl_album.set_ellipsize(3)

        # Progress / Seek Slider
        self.seek_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 1.0)
        self.seek_scale.set_draw_value(False)
        self.seek_scale.set_hexpand(True)
        self.seek_scale.connect("value-changed", self._on_seek_changed)

        time_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self.lbl_pos = Gtk.Label(label="0:00", xalign=0.0)
        self.lbl_pos.set_hexpand(True)
        self.lbl_pos.add_css_class("jcc-muted")
        self.lbl_dur = Gtk.Label(label="0:00", xalign=1.0)
        self.lbl_dur.add_css_class("jcc-muted")
        time_row.append(self.lbl_pos)
        time_row.append(self.lbl_dur)

        # Transport controls + Volume
        ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.btn_prev = Gtk.Button(icon_name="media-skip-backward-symbolic")
        self.btn_prev.add_css_class("jcc-icon-btn")
        self.btn_prev.set_size_request(40, 40)
        self.btn_play = Gtk.Button(icon_name="media-playback-start-symbolic")
        self.btn_play.add_css_class("jcc-play-btn")
        self.btn_next = Gtk.Button(icon_name="media-skip-forward-symbolic")
        self.btn_next.add_css_class("jcc-icon-btn")
        self.btn_next.set_size_request(40, 40)

        self.btn_prev.connect("clicked", lambda *_: self.win.mpris_action("prev"))
        self.btn_play.connect("clicked", lambda *_: self.win.mpris_action("play_pause"))
        self.btn_next.connect("clicked", lambda *_: self.win.mpris_action("next"))

        vol_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        vol_box.set_hexpand(True)
        vol_box.set_halign(Gtk.Align.END)
        vol_icon = Gtk.Image.new_from_icon_name("audio-volume-high-symbolic")
        self.vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 100.0, 1.0)
        self.vol_scale.set_draw_value(False)
        self.vol_scale.set_size_request(130, -1)
        self.vol_scale.set_value(100.0)
        self.vol_scale.connect("value-changed", self._on_volume_changed)
        self.lbl_vol = Gtk.Label(label="100%")
        self.lbl_vol.add_css_class("jcc-mono")
        self.lbl_vol.set_size_request(42, -1)
        vol_box.append(vol_icon)
        vol_box.append(self.vol_scale)
        vol_box.append(self.lbl_vol)

        ctrl_row.append(self.btn_prev)
        ctrl_row.append(self.btn_play)
        ctrl_row.append(self.btn_next)
        ctrl_row.append(vol_box)

        info_col.append(self.lbl_status)
        info_col.append(self.lbl_title)
        info_col.append(self.lbl_artist)
        info_col.append(self.lbl_album)
        info_col.append(self.seek_scale)
        info_col.append(time_row)
        info_col.append(ctrl_row)

        layout.append(self.art_frame)
        layout.append(info_col)
        player_card.append(layout)
        self.root.append(player_card)

        # Quick Launch Installed Players
        launch_card = make_card(spacing=10)
        launch_card.append(make_section_label("Launch Music & Media Players"))
        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        for name, cmd in (
            ("Strawberry", "strawberry"),
            ("Rhythmbox", "rhythmbox"),
            ("Celluloid", "celluloid"),
            ("mpv", "mpv"),
        ):
            if command_exists(cmd):
                b = Gtk.Button(label=f"Open {name}")
                b.add_css_class("jcc-btn")
                b.connect("clicked", lambda *_, c=cmd: self._launch_player(c))
                btn_row.append(b)
        launch_card.append(btn_row)
        self.root.append(launch_card)

        self.widget = make_page_scroll(self.root)

    def update(self, state: MprisState) -> None:
        players = state.all_players or []
        new_buses = [p[0] for p in players]
        if new_buses != self._player_buses:
            self._player_buses = new_buses
            labels = [p[1] for p in players] if players else ["No players"]
            self.player_combo.set_model(Gtk.StringList.new(labels))
            if state.bus_name in new_buses:
                self.player_combo.set_selected(new_buses.index(state.bus_name))

        self._current_bus = state.bus_name
        self._current_track_id = state.track_id
        self._current_len_us = state.length_us

        if not state.available:
            self.lbl_status.set_text("NO PLAYER")
            self.lbl_title.set_text("No Active Media Player")
            self.lbl_artist.set_text("Open a player below or start playback in your browser")
            self.lbl_album.set_text("")
            self.btn_play.set_icon_name("media-playback-start-symbolic")
            self.btn_raise.set_sensitive(False)
            self.seek_scale.set_sensitive(False)
            self.vol_scale.set_sensitive(False)
            self._set_default_art()
            return

        self.lbl_status.set_text(f"{state.playback_status.upper()} · {state.player_name.upper()}")
        self.lbl_title.set_text(state.title or "Unknown Title")
        self.lbl_artist.set_text(state.artist or "Unknown Artist")
        self.lbl_album.set_text(state.album or "")
        self.btn_play.set_icon_name(
            "media-playback-pause-symbolic" if state.playback_status == "Playing" else "media-playback-start-symbolic"
        )
        self.btn_raise.set_sensitive(True)
        self.seek_scale.set_sensitive(state.can_seek and state.length_us > 0)
        self.vol_scale.set_sensitive(True)

        self._suppress_seek = True
        if state.length_us > 0:
            pct = max(0.0, min(100.0, state.position_us / state.length_us * 100.0))
            self.seek_scale.set_value(pct)
            self.lbl_pos.set_text(format_duration_us(state.position_us))
            self.lbl_dur.set_text(format_duration_us(state.length_us))
        else:
            self.seek_scale.set_value(0.0)
            self.lbl_pos.set_text("0:00")
            self.lbl_dur.set_text("Live")
        self._suppress_seek = False

        self._suppress_vol = True
        vol_pct = max(0.0, min(100.0, state.volume * 100.0))
        self.vol_scale.set_value(vol_pct)
        self.lbl_vol.set_text(f"{vol_pct:.0f}%")
        self._suppress_vol = False

        if state.art_url != self._last_art_url:
            self._last_art_url = state.art_url
            if not state.art_url:
                self._set_default_art()
            else:
                self.mpris.load_artwork_async(state.art_url, 188, self._on_art_loaded)

    def _set_default_art(self) -> None:
        self.art_image.set_from_icon_name("audio-x-generic-symbolic")
        self.art_image.set_pixel_size(84)

    def _on_art_loaded(self, url: str, pixbuf: GdkPixbuf.Pixbuf | None) -> bool:
        if url == self._last_art_url:
            if pixbuf is not None:
                self.art_image.set_from_pixbuf(pixbuf)
                self.art_image.set_pixel_size(188)
            else:
                self._set_default_art()
        return False

    def _on_player_selected(self, dropdown: Gtk.DropDown, _pspec) -> None:
        idx = dropdown.get_selected()
        if 0 <= idx < len(self._player_buses):
            self.mpris.set_selected_player(self._player_buses[idx])
            self.win.poll_mpris_now()

    def _on_seek_changed(self, scale: Gtk.Scale) -> None:
        if self._suppress_seek or not self._current_bus or self._current_len_us <= 0:
            return
        target_us = int((scale.get_value() / 100.0) * self._current_len_us)
        self.mpris.set_position(self._current_bus, self._current_track_id, target_us)

    def _on_volume_changed(self, scale: Gtk.Scale) -> None:
        if self._suppress_vol or not self._current_bus:
            return
        val = scale.get_value()
        self.lbl_vol.set_text(f"{val:.0f}%")
        self.mpris.set_volume(self._current_bus, val / 100.0)

    def _launch_player(self, cmd: str) -> None:
        ok, msg = launch_command(cmd)
        self.win.notify(msg if ok else f"⚠ {msg}")
