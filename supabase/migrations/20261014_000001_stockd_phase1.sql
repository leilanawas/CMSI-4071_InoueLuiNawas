-- Stockd Phase 1 schema + RLS
-- Apply via Supabase SQL editor or `supabase db push`

create extension if not exists "pgcrypto";

-- Profiles (1:1 with auth.users)
create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.refrigerators (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  name text not null default 'Kitchen Fridge',
  created_at timestamptz not null default now()
);

create table if not exists public.inventory_items (
  id uuid primary key default gen_random_uuid(),
  refrigerator_id uuid not null references public.refrigerators (id) on delete cascade,
  name text not null,
  quantity numeric not null default 1 check (quantity > 0),
  unit text not null default 'each',
  category text not null default 'other',
  expires_on date,
  location text not null default 'fridge',
  notes text,
  created_by uuid references auth.users (id) on delete set null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.scan_sessions (
  id uuid primary key default gen_random_uuid(),
  refrigerator_id uuid not null references public.refrigerators (id) on delete cascade,
  started_by uuid references auth.users (id) on delete set null,
  source text not null default 'phone', -- phone | raspberry_pi
  status text not null default 'pending', -- pending | processing | complete | failed
  notes text,
  created_at timestamptz not null default now(),
  completed_at timestamptz
);

create table if not exists public.recognition_results (
  id uuid primary key default gen_random_uuid(),
  scan_session_id uuid not null references public.scan_sessions (id) on delete cascade,
  label text not null,
  confidence numeric,
  quantity_hint numeric,
  raw_payload jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.inventory_events (
  id uuid primary key default gen_random_uuid(),
  refrigerator_id uuid not null references public.refrigerators (id) on delete cascade,
  item_id uuid references public.inventory_items (id) on delete set null,
  actor_id uuid references auth.users (id) on delete set null,
  event_type text not null,
  summary text not null,
  created_at timestamptz not null default now()
);

create table if not exists public.recipes (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid references auth.users (id) on delete cascade,
  title text not null,
  description text,
  ingredients jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now()
);

create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users (id) on delete cascade,
  title text not null,
  body text,
  kind text not null default 'info',
  read_at timestamptz,
  created_at timestamptz not null default now()
);

create index if not exists inventory_items_fridge_idx on public.inventory_items (refrigerator_id);
create index if not exists inventory_items_expires_idx on public.inventory_items (expires_on);
create index if not exists inventory_events_fridge_idx on public.inventory_events (refrigerator_id, created_at desc);

-- Auto-create profile + default fridge on signup
create or replace function public.handle_new_user()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  insert into public.profiles (id, display_name)
  values (new.id, coalesce(new.raw_user_meta_data->>'display_name', split_part(new.email, '@', 1)))
  on conflict (id) do nothing;

  insert into public.refrigerators (owner_id, name)
  values (new.id, 'Kitchen Fridge');

  return new;
end;
$$;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
  after insert on auth.users
  for each row execute function public.handle_new_user();

-- RLS
alter table public.profiles enable row level security;
alter table public.refrigerators enable row level security;
alter table public.inventory_items enable row level security;
alter table public.scan_sessions enable row level security;
alter table public.recognition_results enable row level security;
alter table public.inventory_events enable row level security;
alter table public.recipes enable row level security;
alter table public.notifications enable row level security;

create or replace function public.owns_refrigerator(fridge uuid)
returns boolean
language sql
stable
as $$
  select exists (
    select 1 from public.refrigerators r
    where r.id = fridge and r.owner_id = auth.uid()
  );
$$;

-- Profiles
create policy "profiles_select_own" on public.profiles for select using (id = auth.uid());
create policy "profiles_update_own" on public.profiles for update using (id = auth.uid());

-- Refrigerators
create policy "refrigerators_select_own" on public.refrigerators for select using (owner_id = auth.uid());
create policy "refrigerators_insert_own" on public.refrigerators for insert with check (owner_id = auth.uid());
create policy "refrigerators_update_own" on public.refrigerators for update using (owner_id = auth.uid());
create policy "refrigerators_delete_own" on public.refrigerators for delete using (owner_id = auth.uid());

-- Inventory
create policy "inventory_select" on public.inventory_items for select using (public.owns_refrigerator(refrigerator_id));
create policy "inventory_insert" on public.inventory_items for insert with check (public.owns_refrigerator(refrigerator_id));
create policy "inventory_update" on public.inventory_items for update using (public.owns_refrigerator(refrigerator_id));
create policy "inventory_delete" on public.inventory_items for delete using (public.owns_refrigerator(refrigerator_id));

-- Scan sessions / recognition (schema ready; Phase 2+)
create policy "scan_select" on public.scan_sessions for select using (public.owns_refrigerator(refrigerator_id));
create policy "scan_insert" on public.scan_sessions for insert with check (public.owns_refrigerator(refrigerator_id));

create policy "recognition_select" on public.recognition_results for select using (
  exists (
    select 1 from public.scan_sessions s
    where s.id = scan_session_id and public.owns_refrigerator(s.refrigerator_id)
  )
);
create policy "recognition_insert" on public.recognition_results for insert with check (
  exists (
    select 1 from public.scan_sessions s
    where s.id = scan_session_id and public.owns_refrigerator(s.refrigerator_id)
  )
);

-- Events
create policy "events_select" on public.inventory_events for select using (public.owns_refrigerator(refrigerator_id));
create policy "events_insert" on public.inventory_events for insert with check (public.owns_refrigerator(refrigerator_id));

-- Recipes
create policy "recipes_select" on public.recipes for select using (owner_id = auth.uid());
create policy "recipes_insert" on public.recipes for insert with check (owner_id = auth.uid());
create policy "recipes_update" on public.recipes for update using (owner_id = auth.uid());
create policy "recipes_delete" on public.recipes for delete using (owner_id = auth.uid());

-- Notifications
create policy "notifications_select" on public.notifications for select using (user_id = auth.uid());
create policy "notifications_update" on public.notifications for update using (user_id = auth.uid());
