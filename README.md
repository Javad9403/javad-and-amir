# Javad & Amir — V2 Cross-Platform Collaborative Developer Ecosystem

Official Editions:
- **Product Name:** Javad & Amir (`v2.0.0`)
- **Shared Workspace:** J&A Workspace
- **Linux Edition:** Javad & Amir for Linux (Debian 12 / GNOME 43+, GTK4 / Libadwaita)
- **Windows Edition:** Javad & Amir for Windows (Windows 10/11 x64, PySide6 / Qt6)

> Internal package/data identifiers (`jcc`, `jcc.db`, `collab.db`) are intentionally preserved so existing V1 user data upgrades seamlessly with zero loss.

## 10-Section Navigation (V2 Redesign)

1. **Home** — Greeting, live clock, weather (opt-in), CPU/RAM/Disk/Temp/Net gauges, mini MPRIS music player, quick tasks, quick launch, and direct workspace jump bar.
2. **J&A Workspace** — Collaborative 5-stage Kanban & List tasks (`Backlog → To Do → In Progress → Review → Done`), shared Markdown notes with version history, project discussions, member invitations, Export/Import metadata bundles, and optional live **Supabase** cloud sync.
3. **My Projects** — Project Intelligence with language/framework auto-detection, Git status, GitHub linking, notes, tasks, activity log, and explicit **Private / Shared J&A** visibility toggle (never auto-shares private projects).
4. **AI Workspace** — Native Google Antigravity (`agy --hub`) session manager with local project selection, status probe, Git review hand-off, and strict permission preservation.
5. **GitHub** — `gh` CLI OAuth repository manager, branch/diff/commit/pull/push controls, issues, PRs, and GitHub Actions workflow viewer.
6. **Developer Tools** — Tabbed hub: **API Studio** (`GET/POST/PUT/PATCH/DELETE`, headers, JSON body, history, env vars), **Code Snippets**, and permissioned **Extensions**.
7. **Knowledge Base** — SQLite FTS5 Markdown notes, syntax-highlighted code blocks, explicit **Personal / Shared** scope, and automatic **Version History** snapshots.
8. **Productivity** — Tabbed hub: **Tasks & Focus** timer, **Calendar & Notes**, and **Music** (MPRIS).
9. **System Monitor** — Real-time CPU/RAM/Disk/Network/Temperatures/Battery charts and process inspector.
10. **Settings** — Tabbed hub: **General** (theme, Supabase backend, sidebar pins), **Backups** (snapshots, integrity checks, safe restore), and **About Javad & Amir**.

## Quick Start (Linux)

```bash
./scripts/install.sh
jcc          # or press Super+Shift+Space
```

## Quick Start (Windows)

See [docs/WINDOWS_INSTALL.md](docs/WINDOWS_INSTALL.md) and [docs/RELEASE_BUILD.md](docs/RELEASE_BUILD.md). Automated Windows builds run on `windows-latest` via `.github/workflows/build-windows.yml`.

## Documentation Index

- [Backend Setup (Supabase)](docs/BACKEND_SUPABASE.md)
- [GitHub Integration](docs/GITHUB_INTEGRATION.md)
- [Antigravity Setup](docs/ANTIGRAVITY_SETUP.md)
- [Linux Installation](docs/LINUX_INSTALL.md)
- [Windows Installation](docs/WINDOWS_INSTALL.md)
- [Backup & Recovery](docs/BACKUP_RECOVERY.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Developer Guide](docs/DEVELOPER_GUIDE.md)
- [Build & Release](docs/RELEASE_BUILD.md)
- [V1 → V2 Migration Report](docs/MIGRATION_REPORT_V2.md)
