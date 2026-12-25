# J&A Workspace Backend Setup (Supabase)

`Javad & Amir` works offline/local-first out of the box using SQLite (`collab.db`).
To enable real-time multi-device collaboration between **Javad** and **Amir**, configure a Supabase project.

## 1. Create a Supabase Project
1. Create a project at [supabase.com](https://supabase.com) (free tier works for two collaborators).
2. Open **SQL Editor** and run the full migration file:
   [`supabase/migrations/001_ja_workspace.sql`](../supabase/migrations/001_ja_workspace.sql).
   This creates:
   - 12 normalized tables (`profiles`, `workspaces`, `workspace_members`, `workspace_invitations`, `shared_projects`, `shared_tasks`, `task_comments`, `shared_notes`, `shared_note_versions`, `project_discussions`, `shared_resources`, `workspace_activity`)
   - Strict **Row Level Security (RLS)** on every table enforcing `owner`/`member` RBAC on the database server
   - Optimistic concurrency (`version`) + automatic version history trigger on `shared_notes`
   - `supabase_realtime` publication for live synchronization

## 2. Create Separate User Accounts
- In **Authentication → Providers**, enable Email/Password sign-in.
- Each collaborator creates their own account (never share passwords or tokens).
- Copy the **Project URL** (`https://<ref>.supabase.co`) and **public `anon` key** (Settings → API).
- **Never** paste the `service_role` key into the desktop app.

## 3. Connect in Javad & Amir
1. Open **Settings → General → J&A Workspace Cloud Backend (Supabase)**.
2. Enter your Project URL and public `anon` key, then click **Save Backend Settings**.
3. Open **J&A Workspace → Cloud Sign In** and authenticate with your account.
   - Auth tokens are stored only in your OS keyring (`libsecret` on Linux, Credential Manager on Windows).
   - Remote HTTP URLs are rejected — HTTPS is strictly enforced (except `http://localhost` for local self-hosted dev).

## 4. Data Isolation Guarantee
- Shared metadata, tasks, notes, discussions, and activity sync via Supabase.
- Source code syncs via GitHub.
- Local project files, personal settings, Antigravity sessions, and credentials **never** leave your machine.

## Current Deployment Status
No live Supabase credentials have been provisioned in this repository. Both Javad and Amir must supply their own project URL and `anon` key after running the migration SQL.
