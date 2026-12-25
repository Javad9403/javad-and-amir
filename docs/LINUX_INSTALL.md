# Linux Installation Guide (Javad & Amir for Linux)

## Target Environment
- Debian 12 (bookworm) with GNOME 43+ (Wayland or X11)
- Python 3.11+, GTK 4.8+, Libadwaita 1.2+, `python3-gi`, `python3-psutil`, `python3-cairo`, `gir1.2-secret-1`

## Install (No Root Required)
```bash
cd ~/javad-command-center
./scripts/install.sh
```
This installs:
- CLI launcher: `~/.local/bin/jcc`
- Application icon: `~/.local/share/icons/hicolor/scalable/apps/javad-and-amir.svg`
- Desktop entry: `~/.local/share/applications/javad-command-center.desktop` (`Name=Javad & Amir`)
- Global shortcut: `Super+Shift+Space` (pass `--no-shortcut` to skip)

## Uninstall & Rollback
```bash
./scripts/uninstall.sh          # keeps SQLite databases
./scripts/uninstall.sh --purge  # removes ~/.local/share/javad-command-center too
```
To restore the pre-V2 snapshot:
```bash
cp -a ~/.local/share/javad-command-center/backups/pre-v2-20261225-205202/data/* ~/.local/share/javad-command-center/
```
