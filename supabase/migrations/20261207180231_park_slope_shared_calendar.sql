create table public.park_slope_shared_events (
  id text primary key check (char_length(id) between 1 and 512),
  title text not null check (char_length(btrim(title)) between 1 and 300),
  event_date date not null check (event_date between date '1900-01-01' and date '2200-12-31'),
  event_time text not null default '' check (char_length(event_time) <= 120),
  venue text not null default '' check (char_length(venue) <= 300),
  url text not null default '' check (char_length(url) <= 2048 and (url = '' or url ~* '^https?://[^[:space:]]+$'))
);

alter table public.park_slope_shared_events enable row level security;
revoke all on public.park_slope_shared_events from public, anon, authenticated;
grant select, insert on public.park_slope_shared_events to anon, authenticated;

create policy "Anyone can read the shared calendar"
  on public.park_slope_shared_events for select to anon, authenticated using (true);
create policy "Anyone can add events to the shared calendar"
  on public.park_slope_shared_events for insert to anon, authenticated with check (true);
