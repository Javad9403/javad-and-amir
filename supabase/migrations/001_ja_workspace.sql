-- Javad & Amir — J&A Workspace (Supabase Postgres Migration 001)
-- Enforces strict Row Level Security (RLS), role-based access control (owner/member),
-- explicit FK indexes, optimistic concurrency versioning for shared notes, and Realtime.

create extension if not exists pgcrypto;

-- 1. User Profiles
create table if not exists public.profiles (
  id           uuid primary key references auth.users (id) on delete cascade,
  display_name text not null,
  avatar_url   text not null default '',
  github_login text not null default '',
  updated_at   timestamptz not null default now()
);

-- 2. Workspaces
create table if not exists public.workspaces (
  id         uuid primary key default gen_random_uuid(),
  name       text not null,
  slug       text not null unique,
  owner_id   uuid not null references auth.users (id) on delete restrict,
  created_at timestamptz not null default now()
);
create index if not exists idx_workspaces_owner on public.workspaces (owner_id);

-- 3. Workspace Members (RBAC: owner | member)
create table if not exists public.workspace_members (
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  user_id      uuid not null references auth.users (id) on delete cascade,
  role         text not null check (role in ('owner', 'member')) default 'member',
  joined_at    timestamptz not null default now(),
  primary key (workspace_id, user_id)
);
create index if not exists idx_wm_user on public.workspace_members (user_id);

-- 4. Invitations
create table if not exists public.workspace_invitations (
  id            uuid primary key default gen_random_uuid(),
  workspace_id  uuid not null references public.workspaces (id) on delete cascade,
  invited_email text not null,
  invited_by    uuid not null references auth.users (id) on delete cascade,
  role          text not null check (role in ('member')) default 'member',
  status        text not null check (status in ('pending', 'accepted', 'declined', 'revoked')) default 'pending',
  created_at    timestamptz not null default now(),
  expires_at    timestamptz not null default (now() + interval '14 days')
);
create index if not exists idx_inv_ws on public.workspace_invitations (workspace_id);
create index if not exists idx_inv_email on public.workspace_invitations (lower(invited_email));

-- 5. Shared Projects (metadata & GitHub refs only — never local files or secrets)
create table if not exists public.shared_projects (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  name         text not null,
  description  text not null default '',
  status       text not null check (status in ('active', 'paused', 'archived')) default 'active',
  github_repo  text not null default '',
  created_by   uuid not null references auth.users (id) on delete restrict,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (workspace_id, name)
);
create index if not exists idx_sp_ws on public.shared_projects (workspace_id);

-- 6. Shared Tasks (Backlog -> To Do -> In Progress -> Review -> Done)
create table if not exists public.shared_tasks (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  project_id   uuid references public.shared_projects (id) on delete cascade,
  title        text not null,
  description  text not null default '',
  priority     text not null check (priority in ('low', 'normal', 'high', 'urgent')) default 'normal',
  status       text not null check (status in ('backlog', 'todo', 'in_progress', 'review', 'done')) default 'todo',
  assignee_id  uuid references auth.users (id) on delete set null,
  due_date     date,
  created_by   uuid not null references auth.users (id) on delete restrict,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
create index if not exists idx_st_ws_status on public.shared_tasks (workspace_id, status);
create index if not exists idx_st_proj on public.shared_tasks (project_id);
create index if not exists idx_st_assignee on public.shared_tasks (assignee_id);

-- 7. Task Comments
create table if not exists public.task_comments (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  task_id      uuid not null references public.shared_tasks (id) on delete cascade,
  author_id    uuid not null references auth.users (id) on delete cascade,
  body         text not null,
  created_at   timestamptz not null default now()
);
create index if not exists idx_tc_task on public.task_comments (task_id);

-- 8. Shared Notes (optimistic concurrency via `version`)
create table if not exists public.shared_notes (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  project_id   uuid references public.shared_projects (id) on delete cascade,
  title        text not null,
  content      text not null default '',
  category     text not null default 'General',
  version      integer not null default 1,
  updated_by   uuid not null references auth.users (id) on delete restrict,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);
create index if not exists idx_sn_ws on public.shared_notes (workspace_id);
create index if not exists idx_sn_proj on public.shared_notes (project_id);

-- 9. Shared Note Version History
create table if not exists public.shared_note_versions (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  note_id      uuid not null references public.shared_notes (id) on delete cascade,
  version      integer not null,
  content      text not null,
  edited_by    uuid not null references auth.users (id) on delete restrict,
  created_at   timestamptz not null default now(),
  unique (note_id, version)
);
create index if not exists idx_snv_note on public.shared_note_versions (note_id);

-- 10. Project Discussions
create table if not exists public.project_discussions (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  project_id   uuid not null references public.shared_projects (id) on delete cascade,
  parent_id    uuid references public.project_discussions (id) on delete cascade,
  author_id    uuid not null references auth.users (id) on delete cascade,
  body         text not null,
  link_url     text not null default '',
  created_at   timestamptz not null default now()
);
create index if not exists idx_pd_proj on public.project_discussions (project_id);

-- 11. Shared Resources
create table if not exists public.shared_resources (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  project_id   uuid references public.shared_projects (id) on delete cascade,
  title        text not null,
  url          text not null,
  kind         text not null default 'link',
  created_by   uuid not null references auth.users (id) on delete restrict,
  created_at   timestamptz not null default now()
);
create index if not exists idx_sr_ws on public.shared_resources (workspace_id);

-- 12. Workspace Activity Feed
create table if not exists public.workspace_activity (
  id           uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.workspaces (id) on delete cascade,
  project_id   uuid references public.shared_projects (id) on delete set null,
  actor_id     uuid not null references auth.users (id) on delete cascade,
  event_type   text not null,
  summary      text not null,
  created_at   timestamptz not null default now()
);
create index if not exists idx_wa_ws_time on public.workspace_activity (workspace_id, created_at desc);

-- =====================================================================
-- SECURITY DEFINER HELPERS (strict search_path + cached auth.uid())
-- =====================================================================
create or replace function public.is_workspace_member(ws_id uuid)
returns boolean
language sql stable security definer set search_path = public
as $$
  select exists (
    select 1 from public.workspace_members wm
    where wm.workspace_id = ws_id
      and wm.user_id = (select auth.uid())
  );
$$;

create or replace function public.is_workspace_owner(ws_id uuid)
returns boolean
language sql stable security definer set search_path = public
as $$
  select exists (
    select 1 from public.workspace_members wm
    where wm.workspace_id = ws_id
      and wm.user_id = (select auth.uid())
      and wm.role = 'owner'
  );
$$;

-- Trigger: auto-bump updated_at & archive note versions
create or replace function public.handle_note_version()
returns trigger language plpgsql security definer set search_path = public as $$
begin
  if (tg_op = 'UPDATE') and (new.content is distinct from old.content) then
    new.version := old.version + 1;
    new.updated_at := now();
    insert into public.shared_note_versions (workspace_id, note_id, version, content, edited_by)
    values (old.workspace_id, old.id, old.version, old.content, old.updated_by);
  end if;
  return new;
end;
$$;

drop trigger if exists trg_note_version on public.shared_notes;
create trigger trg_note_version
before update on public.shared_notes
for each row execute function public.handle_note_version();

-- =====================================================================
-- ROW LEVEL SECURITY (ALL TABLES LOCKED DOWN BY DEFAULT)
-- =====================================================================
alter table public.profiles enable row level security;
alter table public.workspaces enable row level security;
alter table public.workspace_members enable row level security;
alter table public.workspace_invitations enable row level security;
alter table public.shared_projects enable row level security;
alter table public.shared_tasks enable row level security;
alter table public.task_comments enable row level security;
alter table public.shared_notes enable row level security;
alter table public.shared_note_versions enable row level security;
alter table public.project_discussions enable row level security;
alter table public.shared_resources enable row level security;
alter table public.workspace_activity enable row level security;

-- Profiles: authenticated users can read collaborator profiles; edit only own
create policy "profiles_read" on public.profiles for select to authenticated using (true);
create policy "profiles_insert_own" on public.profiles for insert to authenticated with check (id = (select auth.uid()));
create policy "profiles_update_own" on public.profiles for update to authenticated using (id = (select auth.uid()));

-- Workspaces: members read; authenticated create own; only owner updates/deletes
create policy "ws_select" on public.workspaces for select to authenticated using (public.is_workspace_member(id) or owner_id = (select auth.uid()));
create policy "ws_insert" on public.workspaces for insert to authenticated with check (owner_id = (select auth.uid()));
create policy "ws_update_owner" on public.workspaces for update to authenticated using (public.is_workspace_owner(id));
create policy "ws_delete_owner" on public.workspaces for delete to authenticated using (public.is_workspace_owner(id));

-- Members: members see roster; owner manages; invited user accepts self via RPC
create policy "wm_select" on public.workspace_members for select to authenticated using (public.is_workspace_member(workspace_id));
create policy "wm_insert_owner" on public.workspace_members for insert to authenticated with check (public.is_workspace_owner(workspace_id) or user_id = (select auth.uid()));
create policy "wm_delete_owner" on public.workspace_members for delete to authenticated using (public.is_workspace_owner(workspace_id) or user_id = (select auth.uid()));

-- Invitations: owner manages; invitee can read own email
create policy "inv_select" on public.workspace_invitations for select to authenticated
  using (public.is_workspace_owner(workspace_id) or lower(invited_email) = lower(coalesce((select auth.jwt() ->> 'email'), '')));
create policy "inv_insert_owner" on public.workspace_invitations for insert to authenticated with check (public.is_workspace_owner(workspace_id));
create policy "inv_update" on public.workspace_invitations for update to authenticated
  using (public.is_workspace_owner(workspace_id) or lower(invited_email) = lower(coalesce((select auth.jwt() ->> 'email'), '')));

-- Workspace-scoped collaborative tables
do $$
declare tbl text;
begin
  foreach tbl in array array[
    'shared_projects', 'shared_tasks', 'task_comments',
    'shared_notes', 'shared_note_versions', 'project_discussions',
    'shared_resources', 'workspace_activity'
  ] loop
    execute format('create policy "%s_sel" on public.%I for select to authenticated using (public.is_workspace_member(workspace_id));', tbl, tbl);
    execute format('create policy "%s_ins" on public.%I for insert to authenticated with check (public.is_workspace_member(workspace_id));', tbl, tbl);
    execute format('create policy "%s_upd" on public.%I for update to authenticated using (public.is_workspace_member(workspace_id));', tbl, tbl);
    execute format('create policy "%s_del" on public.%I for delete to authenticated using (public.is_workspace_owner(workspace_id));', tbl, tbl);
  end loop;
end $$;

-- Realtime publication (ignore errors if already added)
do $$
begin
  alter publication supabase_realtime add table public.shared_tasks;
  alter publication supabase_realtime add table public.shared_notes;
  alter publication supabase_realtime add table public.project_discussions;
  alter publication supabase_realtime add table public.workspace_activity;
exception when duplicate_object then null;
end $$;
