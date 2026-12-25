"""Real Linux MPRIS2 D-Bus client via Gio (zero extra dependencies)."""

from __future__ import annotations

import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import gi

gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import GdkPixbuf, Gio, GLib

MPRIS_PREFIX = "org.mpris.MediaPlayer2."
MPRIS_PATH = "/org/mpris/MediaPlayer2"
PLAYER_IFACE = "org.mpris.MediaPlayer2.Player"
ROOT_IFACE = "org.mpris.MediaPlayer2"
PROPS_IFACE = "org.freedesktop.DBus.Properties"


@dataclass
class MprisState:
    available: bool = False
    bus_name: str = ""
    player_name: str = ""
    all_players: list[tuple[str, str]] | None = None
    playback_status: str = "Stopped"  # Playing | Paused | Stopped
    title: str = ""
    artist: str = ""
    album: str = ""
    art_url: str = ""
    track_id: str = ""
    length_us: int = 0
    position_us: int = 0
    volume: float = 1.0
    can_go_next: bool = False
    can_go_previous: bool = False
    can_play: bool = False
    can_pause: bool = False
    can_seek: bool = False


def format_duration_us(micros: int) -> str:
    secs = max(0, int(micros // 1_000_000))
    m, s = divmod(secs, 60)
    h, m = divmod(m, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


class MprisClient:
    """Lightweight synchronous-friendly MPRIS2 controller over the session bus."""

    def __init__(self) -> None:
        self._bus: Gio.DBusConnection | None = None
        self._selected_bus: str = ""
        self._art_cache: dict[str, GdkPixbuf.Pixbuf | None] = {}
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        except GLib.Error:
            self._bus = None

    def set_selected_player(self, bus_name: str) -> None:
        self._selected_bus = bus_name

    def list_players(self) -> list[tuple[str, str]]:
        """Return [(bus_name, friendly_name), ...]."""
        if self._bus is None:
            return []
        try:
            res = self._bus.call_sync(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "ListNames",
                None,
                GLib.VariantType.new("(as)"),
                Gio.DBusCallFlags.NONE,
                800,
                None,
            )
            names = res.unpack()[0]
        except GLib.Error:
            return []

        players: list[tuple[str, str]] = []
        for name in sorted(names):
            if not name.startswith(MPRIS_PREFIX):
                continue
            identity = self._get_prop(name, ROOT_IFACE, "Identity")
            if not isinstance(identity, str) or not identity:
                identity = name[len(MPRIS_PREFIX):].split(".")[0].capitalize()
            players.append((name, identity))
        return players

    def _get_prop(self, bus_name: str, iface: str, prop: str):
        if self._bus is None:
            return None
        try:
            res = self._bus.call_sync(
                bus_name,
                MPRIS_PATH,
                PROPS_IFACE,
                "Get",
                GLib.Variant("(ss)", (iface, prop)),
                GLib.VariantType.new("(v)"),
                Gio.DBusCallFlags.NONE,
                400,
                None,
            )
            return res.unpack()[0]
        except GLib.Error:
            return None

    def _get_all_props(self, bus_name: str, iface: str) -> dict:
        if self._bus is None:
            return {}
        try:
            res = self._bus.call_sync(
                bus_name,
                MPRIS_PATH,
                PROPS_IFACE,
                "GetAll",
                GLib.Variant("(s)", (iface,)),
                GLib.VariantType.new("(a{sv})"),
                Gio.DBusCallFlags.NONE,
                450,
                None,
            )
            return res.unpack()[0] or {}
        except GLib.Error:
            return {}

    def _call_player(self, bus_name: str, method: str, params: GLib.Variant | None = None, iface: str = PLAYER_IFACE) -> bool:
        if self._bus is None or not bus_name:
            return False
        try:
            self._bus.call_sync(
                bus_name,
                MPRIS_PATH,
                iface,
                method,
                params,
                None,
                Gio.DBusCallFlags.NONE,
                800,
                None,
            )
            return True
        except GLib.Error:
            return False

    def poll(self) -> MprisState:
        players = self.list_players()
        if not players:
            return MprisState(available=False, all_players=[])

        chosen_bus = ""
        chosen_name = ""
        bus_map = dict(players)
        if self._selected_bus in bus_map:
            chosen_bus = self._selected_bus
            chosen_name = bus_map[chosen_bus]
        else:
            # Prefer a currently Playing player, else first available
            for bname, fname in players:
                st = self._get_prop(bname, PLAYER_IFACE, "PlaybackStatus")
                if st == "Playing":
                    chosen_bus, chosen_name = bname, fname
                    break
            if not chosen_bus:
                chosen_bus, chosen_name = players[0]

        props = self._get_all_props(chosen_bus, PLAYER_IFACE)
        meta = props.get("Metadata") or {}
        if not isinstance(meta, dict):
            meta = {}

        raw_artist = meta.get("xesam:artist") or ""
        if isinstance(raw_artist, (list, tuple)):
            artist = ", ".join(str(x) for x in raw_artist if x)
        else:
            artist = str(raw_artist)

        return MprisState(
            available=True,
            bus_name=chosen_bus,
            player_name=chosen_name,
            all_players=players,
            playback_status=str(props.get("PlaybackStatus") or "Stopped"),
            title=str(meta.get("xesam:title") or ""),
            artist=artist,
            album=str(meta.get("xesam:album") or ""),
            art_url=str(meta.get("mpris:artUrl") or ""),
            track_id=str(meta.get("mpris:trackid") or ""),
            length_us=int(meta.get("mpris:length") or 0),
            position_us=int(props.get("Position") or 0),
            volume=max(0.0, min(1.5, float(props.get("Volume") if props.get("Volume") is not None else 1.0))),
            can_go_next=bool(props.get("CanGoNext", False)),
            can_go_previous=bool(props.get("CanGoPrevious", False)),
            can_play=bool(props.get("CanPlay", True)),
            can_pause=bool(props.get("CanPause", True)),
            can_seek=bool(props.get("CanSeek", False)),
        )

    def play_pause(self, bus_name: str) -> bool:
        return self._call_player(bus_name, "PlayPause")

    def next_track(self, bus_name: str) -> bool:
        return self._call_player(bus_name, "Next")

    def prev_track(self, bus_name: str) -> bool:
        return self._call_player(bus_name, "Previous")

    def set_volume(self, bus_name: str, volume: float) -> bool:
        if self._bus is None or not bus_name:
            return False
        vol = max(0.0, min(1.0, float(volume)))
        try:
            self._bus.call_sync(
                bus_name,
                MPRIS_PATH,
                PROPS_IFACE,
                "Set",
                GLib.Variant("(ssv)", (PLAYER_IFACE, "Volume", GLib.Variant("d", vol))),
                None,
                Gio.DBusCallFlags.NONE,
                600,
                None,
            )
            return True
        except GLib.Error:
            return False

    def set_position(self, bus_name: str, track_id: str, position_us: int) -> bool:
        if not bus_name or not track_id:
            return False
        pos = max(0, int(position_us))
        return self._call_player(
            bus_name,
            "SetPosition",
            GLib.Variant("(ox)", (track_id, pos)),
        )

    def raise_player(self, bus_name: str) -> bool:
        return self._call_player(bus_name, "Raise", iface=ROOT_IFACE)

    def load_artwork_async(self, art_url: str, size: int, callback: Callable[[str, GdkPixbuf.Pixbuf | None], None]) -> None:
        """Load local or remote album artwork asynchronously without blocking UI."""
        if not art_url:
            GLib.idle_add(callback, art_url, None)
            return
        cache_key = f"{art_url}@{size}"
        if cache_key in self._art_cache:
            GLib.idle_add(callback, art_url, self._art_cache[cache_key])
            return

        def worker() -> None:
            pixbuf: GdkPixbuf.Pixbuf | None = None
            try:
                parsed = urllib.parse.urlparse(art_url)
                if parsed.scheme == "file":
                    local_path = urllib.parse.unquote(parsed.path)
                    if Path(local_path).is_file():
                        pixbuf = GdkPixbuf.Pixbuf.new_from_file_at_scale(local_path, size, size, True)
                elif parsed.scheme in ("http", "https"):
                    req = urllib.request.Request(art_url, headers={"User-Agent": "JavadCommandCenter/1.0"})
                    with urllib.request.urlopen(req, timeout=5.0) as resp:
                        raw = resp.read(2 * 1024 * 1024)
                    loader = GdkPixbuf.PixbufLoader()
                    loader.write(raw)
                    loader.close()
                    pb = loader.get_pixbuf()
                    if pb is not None:
                        pixbuf = pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
            except Exception:
                pixbuf = None
            self._art_cache[cache_key] = pixbuf
            if len(self._art_cache) > 32:
                self._art_cache.pop(next(iter(self._art_cache)))
            GLib.idle_add(callback, art_url, pixbuf)

        threading.Thread(target=worker, daemon=True).start()
