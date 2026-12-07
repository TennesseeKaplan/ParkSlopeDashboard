alter table public.park_slope_shared_events
  add column event_start timestamptz,
  add column event_end timestamptz,
  add column categories text[] not null default '{}' check (cardinality(categories) <= 16 and char_length(categories::text) <= 1000),
  add column free boolean not null default false,
  add column plan_group text not null default '' check (char_length(plan_group) <= 60),
  add column note text not null default '' check (char_length(note) <= 500),
  add column archived boolean not null default false;

grant update (plan_group, note, archived) on public.park_slope_shared_events to anon, authenticated;

create policy "Anyone can update or archive shared calendar plans"
  on public.park_slope_shared_events for update to anon, authenticated using (true) with check (true);
