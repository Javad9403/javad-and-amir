# Developer Guide

## Architecture Overview
- **`jcc/` core & `jcc/platform/`** — Pure-Python cross-platform business logic (**ZERO `gi` imports**). Shared by both Linux and Windows shells.
- **`jcc/pages/` & `jcc/window.py`** — GTK 4.8 / Libadwaita 1.2 UI for **Javad & Amir for Linux** organized into 10 top-level sections with `HubPage` tabbed containers.
- **`windows/app.py`** — PySide6 / Qt6 UI for **Javad & Amir for Windows**.
- **`supabase/migrations/001_ja_workspace.sql`** — Postgres schema, RLS policies, version history trigger, and Realtime publication.

## Running Verification
```bash
python3 -m py_compile jcc/*.py jcc/pages/*.py jcc/platform/*.py windows/app.py
python3 -m unittest discover -s tests -v
desktop-file-validate ~/.local/share/applications/javad-command-center.desktop
```

## Coding Rules
- Never pass `shell=True` to `subprocess`.
- Keep SQLite connections on the UI main thread (worker threads perform FS/Git/HTTP only).
- Redact secrets/tokens from all logs and UI messages.
- Stay compatible with Debian 12 GTK 4.8 / Libadwaita 1.2 APIs.
