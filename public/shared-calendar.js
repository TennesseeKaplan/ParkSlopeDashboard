const endpoint = 'https://nkbdklmzclhfuqkjohbh.supabase.co/rest/v1/park_slope_shared_events';
const headers = {apikey: 'sb_publishable_kYwIVK_AuNHbG1EmrlRbKg_-lJBbNBC'};

function request(query, options = {}) {
  return fetch(endpoint + '?' + query, {
    cache: 'no-store',
    ...options,
    headers: {...headers, ...options.headers},
  });
}

export async function readSharedPlans() {
  const rows = [];
  const size = 200;
  const query = new URLSearchParams({order: 'id.asc', limit: String(size)});
  while (true) {
    const response = await request(query);
    if (!response.ok) throw new Error('Shared calendar unavailable');
    const batch = await response.json();
    rows.push(...batch);
    if (batch.length < size) break;
    query.set('id', 'gt.' + batch.at(-1).id);
  }
  return rows.map(row => ({
    event: {
      id: row.id, title: row.title, date: row.event_date, time: row.event_time,
      start: row.event_start, end: row.event_end, free: row.free,
      categories: row.categories, venue: row.venue, url: row.url,
    },
    group: row.plan_group, note: row.note, archived: row.archived,
  }));
}

export async function addSharedPlans(plans) {
  const response = await request('', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', Prefer: 'resolution=ignore-duplicates,return=minimal'},
    body: JSON.stringify(plans.map(({event, group = '', note = ''}) => ({
      id: event.id,
      title: event.title.slice(0, 300),
      event_date: event.date,
      event_time: event.time.slice(0, 120),
      event_start: event.start || null,
      event_end: event.end || null,
      categories: event.categories,
      free: event.free,
      venue: event.venue.slice(0, 300),
      url: event.url,
      plan_group: group,
      note,
    }))),
  });
  if (!response.ok) throw new Error('Could not add the plans');
}

export async function editSharedPlan(id, fields) {
  const query = new URLSearchParams({id: 'eq.' + id});
  const response = await request(query, {
    method: 'PATCH',
    headers: {'Content-Type': 'application/json', Prefer: 'return=representation'},
    body: JSON.stringify(fields),
  });
  if (!response.ok || !(await response.json()).length) throw new Error('Could not update the plan');
}
