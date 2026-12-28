-- Patient monitoring schema with owner-scoped reads and backend-only writes.
create table public.monitoring_replays (
    id uuid primary key,
    owner_id uuid not null references auth.users(id),
    created_at timestamptz not null default now()
);
create table public.patient_status (
    replay_id uuid not null references public.monitoring_replays(id),
    case_id integer not null,
    patient_id integer not null,
    last_second integer not null check (last_second >= 0),
    last_values jsonb not null default '{}'::jsonb,
    provisional boolean not null default true,
    training_replay boolean not null default false,
    updated_at timestamptz not null default now(),
    primary key (replay_id, case_id)
);
create table public.patient_incidents (
    id uuid primary key default gen_random_uuid(),
    replay_id uuid not null,
    case_id integer not null,
    detector text not null,
    start_second integer not null,
    latest_second integer not null,
    changed_vitals jsonb not null default '[]'::jsonb,
    created_at timestamptz not null default now(),
    addressed_at timestamptz,
    addressed_by uuid references auth.users(id),
    foreign key (replay_id, case_id) references public.patient_status(replay_id, case_id),
    unique (replay_id, case_id, detector, start_second),
    check (latest_second >= start_second),
    check ((addressed_at is null) = (addressed_by is null))
);
create index incident_review_queue on public.patient_incidents(replay_id, created_at desc)
    where addressed_at is null;
alter table public.monitoring_replays enable row level security;
alter table public.patient_status enable row level security;
alter table public.patient_incidents enable row level security;
create policy replay_owner_read on public.monitoring_replays for select to authenticated
    using (owner_id = (select auth.uid()));
create policy patient_owner_read on public.patient_status for select to authenticated
    using (exists (select 1 from public.monitoring_replays r
                   where r.id = replay_id and r.owner_id = (select auth.uid())));
create policy incident_owner_read on public.patient_incidents for select to authenticated
    using (exists (select 1 from public.monitoring_replays r
                   where r.id = replay_id and r.owner_id = (select auth.uid())));
-- Writes and acknowledgments go through an authorized backend.
-- Add Realtime publication membership during environment setup after validating policies.

-- Index ownership and foreign-key lookups used by policies and history queries.
create index monitoring_replays_owner on public.monitoring_replays(owner_id);
create index patient_incidents_reviewer on public.patient_incidents(addressed_by)
    where addressed_by is not null;
create index patient_incidents_history on public.patient_incidents(replay_id, created_at desc, id);
-- Explicit Data API privileges. Anonymous callers have no table access.
revoke all on public.monitoring_replays, public.patient_status, public.patient_incidents from anon;
revoke insert, update, delete on public.monitoring_replays, public.patient_status, public.patient_incidents from authenticated;
grant select on public.monitoring_replays, public.patient_status, public.patient_incidents to authenticated;
grant all on public.monitoring_replays, public.patient_status, public.patient_incidents to service_role;
