# Backup & Recovery Guide

## What Is Backed Up
- `jcc.db` (settings, projects, project activity, Knowledge Base + versions, snippets, API Studio collections/history, tasks, calendar notes, focus sessions, extensions)
- `collab.db` (local J&A Workspace tasks, notes + versions, discussions, invitations)

## Using Backup Center
Open **Settings → Backups**:
- Click **Create Backup** to generate a timestamped ZIP archive with SHA-256 integrity metadata.
- Click **Verify** to validate archive checksums before restoring.
- Restoring **always** creates a pre-restore safety snapshot first and never silently deletes existing data.
- Restart **Javad & Amir** after any restore.

## Manual CLI Backup
```bash
cp -a ~/.local/share/javad-command-center/jcc.db ~/jcc-backup.db
cp -a ~/.local/share/javad-command-center/collab.db ~/collab-backup.db
```
