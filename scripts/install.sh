#!/usr/bin/env bash
# User-level installer for Javad & Amir for Linux (Debian 12 GNOME, no root required).
# Usage:
#   ./scripts/install.sh
#   ./scripts/install.sh --no-shortcut
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
DATA_DIR="$HOME/.local/share/javad-command-center"
SET_SHORTCUT=1

for arg in "$@"; do
  case "$arg" in
    --no-shortcut) SET_SHORTCUT=0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done

chmod +x "$APP_DIR/jcc-launcher.py"
mkdir -p "$BIN_DIR" "$APPS_DIR" "$ICON_DIR" "$DATA_DIR"

# 1. Symlink launcher into ~/.local/bin/jcc
ln -sf "$APP_DIR/jcc-launcher.py" "$BIN_DIR/jcc"
echo "Installed CLI wrapper: $BIN_DIR/jcc"

# 2. Install scalable neon Tokyo Night SVG icon (J&A)
cp -f "$APP_DIR/assets/javad-and-amir.svg" "$ICON_DIR/javad-and-amir.svg"
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi
echo "Installed icon: $ICON_DIR/javad-and-amir.svg"

# 3. Install desktop launcher
sed "s|__EXEC__|$BIN_DIR/jcc|g" "$APP_DIR/data/javad-command-center.desktop" > "$APPS_DIR/javad-command-center.desktop"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
echo "Installed desktop entry: $APPS_DIR/javad-command-center.desktop"

# 4. Optional non-conflicting GNOME global shortcut: Super+Shift+Space
if [ "$SET_SHORTCUT" -eq 1 ] && command -v gsettings >/dev/null 2>&1; then
  export DBUS_SESSION_BUS_ADDRESS="${DBUS_SESSION_BUS_ADDRESS:-unix:path=/run/user/$(id -u)/bus}"
  python3 - "$DATA_DIR" "$BIN_DIR/jcc" <<'PY'
import ast, json, subprocess, sys
from pathlib import Path

data_dir = Path(sys.argv[1])
exec_cmd = sys.argv[2]
slot = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/javad-command-center/"

raw = subprocess.run(
    ["gsettings", "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings"],
    capture_output=True, text=True, check=True,
).stdout.strip()

backup_file = data_dir / "custom-keybindings-backup.json"
if not backup_file.exists():
    backup_file.write_text(json.dumps({"previous": raw}, indent=2), encoding="utf-8")

paths = [] if raw.startswith("@as") else list(ast.literal_eval(raw))
if slot not in paths:
    paths.append(slot)
    subprocess.run(
        ["gsettings", "set", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings", repr(paths)],
        check=True,
    )

base = f"org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:{slot}"
subprocess.run(["gsettings", "set", base, "name", "Javad & Amir"], check=True)
subprocess.run(["gsettings", "set", base, "command", exec_cmd], check=True)
subprocess.run(["gsettings", "set", base, "binding", "<Super><Shift>space"], check=True)
print("Registered global shortcut: Super+Shift+Space ->", exec_cmd)
PY
else
  echo "Skipped global shortcut registration."
fi

echo ""
echo "Javad & Amir for Linux installed successfully!"
echo "Launch with: jcc  |  Super+Shift+Space  |  App Grid -> 'Javad & Amir'"
