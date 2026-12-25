# V1 → V2 Migration Report

- **Date:** 2026-12-25
- **Pre-V2 Full Backup:** `~/.local/share/javad-command-center/backups/pre-v2-20261225-205202/` (source tree + live `jcc.db` & `collab.db`)
- **Official Product Rebrand:** `JAVAD Command Center` → **`Javad & Amir`** (`Javad & Amir for Linux`, `Javad & Amir for Windows`, `J&A Workspace`, `v2.0.0`)
- **Data Preserved:** All existing SQLite tables and records in `jcc.db` and `collab.db` remain intact. Internal identifiers (`jcc`, `APP_ID="dev.javad.CommandCenter"`, `~/.local/share/javad-command-center/`) were kept unchanged for zero-breakage upgrades.

## Schema Migrations (Additive & Safe)
- `collab.db`: normalized legacy `'open'` task status → `'todo'` across 5-stage workflow (`backlog`, `todo`, `in_progress`, `review`, `done`); added `collab_note_versions`, `collab_discussions`, `collab_invitations`.
- `jcc.db`: added `kb_notes.scope` (default `'personal'` — nothing auto-shared!), `kb_notes.version` (default `1`), `kb_note_versions`.
- `settings`: added `supabase_url`, `supabase_anon_key`, `shared_project_flags` (empty default — all existing projects remain private).

## Rollback Procedure
```bash
cp -a ~/.local/share/javad-command-center/backups/pre-v2-20261225-205202/data/* ~/.local/share/javad-command-center/
```
