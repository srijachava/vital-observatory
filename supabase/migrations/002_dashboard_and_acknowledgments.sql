-- Completes the initial schema for the implemented hosted dashboard.
-- Apply after 001 on a fresh project; this file does not change the live project automatically.
alter table public.patient_status add column if not exists display_state jsonb not null default '{}'::jsonb;
alter table public.monitoring_replays add column if not exists source text not null default 'replay'
    check (source in ('replay','evaluation'));

-- Only acknowledgment fields may be changed by an authenticated reviewer.
-- Clear inherited default table privileges, including TRUNCATE (which bypasses RLS).
revoke all on public.monitoring_replays, public.patient_status, public.patient_incidents from authenticated;
grant select on public.monitoring_replays, public.patient_status, public.patient_incidents to authenticated;
grant update (addressed_at, addressed_by) on public.patient_incidents to authenticated;
create policy incident_owner_address on public.patient_incidents
    for update to authenticated
    using (addressed_at is null and exists (
        select 1 from public.monitoring_replays r
        where r.id = patient_incidents.replay_id and r.owner_id = (select auth.uid())))
    with check (addressed_at is not null and addressed_by = (select auth.uid()) and exists (
        select 1 from public.monitoring_replays r
        where r.id = patient_incidents.replay_id and r.owner_id = (select auth.uid())));

create or replace function public.address_patient_incidents(p_replay_id uuid, p_incident_ids uuid[])
returns integer language plpgsql security invoker set search_path = '' as $$
declare changed integer;
begin
    if auth.uid() is null then
        raise exception 'Sign in required' using errcode='42501';
    end if;
    if coalesce(cardinality(p_incident_ids),0) < 1 or cardinality(p_incident_ids) > 200 then
        raise exception 'Choose between 1 and 200 incidents';
    end if;
    update public.patient_incidents set addressed_at=now(), addressed_by=auth.uid()
    where replay_id=p_replay_id and id=any(p_incident_ids) and addressed_at is null;
    get diagnostics changed=row_count;
    return changed;
end $$;
revoke all on function public.address_patient_incidents(uuid, uuid[]) from public, anon;
grant execute on function public.address_patient_incidents(uuid, uuid[]) to authenticated;

-- Add the three owner-restricted tables to Supabase Realtime when available.
do $$
declare table_name text;
begin
    if exists (select 1 from pg_publication where pubname='supabase_realtime') then
        foreach table_name in array array['monitoring_replays','patient_status','patient_incidents'] loop
            if not exists (select 1 from pg_publication_tables
                where pubname='supabase_realtime' and schemaname='public' and tablename=table_name) then
                execute format('alter publication supabase_realtime add table public.%I', table_name);
            end if;
        end loop;
    end if;
end $$;
