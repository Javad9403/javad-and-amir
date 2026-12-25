#!/usr/bin/env bash
# Clean uninstaller for Javad & Amir for Linux (user-level, no root required).
# Usage:
#   ./scripts/uninstall.sh          # keeps SQLite tasks/notes/settings DB
#   ./scripts/uninstall.sh --purge  # also removes ~/.local/share/javad-command-center
set -euo pipefail

PURGE=0
for arg in "$@"; do
  case "$arg" in
    --purge) PURGE=1 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

rm -f "$HOME/.local/bin/jcc"
rm -f "$HOME/.local/share/applications/javad-command-center.desktop"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/javad-and-amir.svg"
rm -f "$HOME/.local/share/icons/hicolor/scalable/apps/javad-command-center.svg"
rm -f "$HOME/.config/autostart/javad-command-center.desktop"

if command -v gsettings >/dev/null 2>&1; then
  export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"
  python3 - <<'PY' || true
import ast, subprocess
slot = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/javad-command-center/"
res = subprocess.run(
    ["gsettings", "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings"],
    capture_output=True, text=True,
)
if res.returncode == 0:
    raw = res.stdout.strip()
    paths = [] if raw.startswith("@as") else list(ast.literal_eval(raw))
    if slot in paths:
        paths.remove(slot)
        val = repr(paths) if paths else "@as []"
        subprocess.run(
            ["gsettings", "set", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings", val],
            check=False,
        )
        print("Removed Super+Shift+Space custom shortcut.")
PY
fi

if [ "$PURGE" -eq 1 ]; then
  rm -rf "$HOME/.local/share/javad-command-center"
  echo "Purged user data directory."
else
  echo "Preserved user data at ~/.local/share/javad-command-center/ (use --purge to remove)."
fi

echo "Javad & Amir for Linux uninstalled."
