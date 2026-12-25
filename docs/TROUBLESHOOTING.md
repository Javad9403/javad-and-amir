# Troubleshooting Guide

- **`Adwaita-WARNING` about `gtk-application-prefer-dark-theme`:** Harmless on Debian 12 GNOME when global dark theme is enabled in `~/.config/gtk-4.0/settings.ini`.
- **Supabase connection rejected:** Ensure the URL uses `https://` (only `http://localhost` / `127.0.0.1` is allowed over HTTP) and use the public `anon` key, not `service_role`.
- **Loopback API tests fail with proxy errors:** Set `NO_PROXY=127.0.0.1,localhost`. Both `api_studio.py` and `supabase_client.py` automatically bypass proxies for loopback hosts.
- **GitHub tab shows unauthenticated:** Run `gh auth login --scopes repo,read:org,workflow` in your terminal and click Refresh.
- **No music player detected:** Start any MPRIS-compatible player (Strawberry, Rhythmbox, VLC, Spotify, Firefox).
- **Windows `PySide6` missing:** Run `pip install -r requirements-windows.txt` inside your Windows virtual environment.
