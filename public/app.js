import {exportCalendar, getLocalPlans, getPlans, hasPlan, manualPlan, publishLocalPlans, refreshPlans, sharedReady, togglePlan, updatePlan} from './planner.js';

const byId = (id) => document.getElementById(id);
const dayLength = 86_400_000;
const newYorkDate = new Intl.DateTimeFormat('en-CA', {timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit'});
const today = newYorkDate.format(new Date());
const dateOf = (day) => new Date(day + 'T00:00:00Z');
const dayKey = (date) => date.toISOString().slice(0, 10);
const move = (date, days) => new Date(date.valueOf() + days * dayLength);
const monday = move(dateOf(today), -((dateOf(today).getUTCDay() + 6) % 7));
const dateLabel = (date, options) => date.toLocaleDateString('en-US', {...options, timeZone: 'UTC'});

const filterOptions = [
  ['Arts', 'Arts & culture', 'arts'],
  ['Theater', 'Theater', 'theater'],
  ['Writers', 'Writers', 'writers'],
  ['Music & nightlife', 'Music & nightlife', 'music'],
  ['Food & markets', 'Food & markets', 'food'],
  ['Kids & family', 'Kids & family', 'family'],
  ['Outdoors & nature', 'Outdoors & nature', 'outdoors'],
  ['Community', 'Community', 'community'],
  ['Comedy', 'Comedy', 'comedy'],
  ['Sports', 'Sports', 'sports'],
];
const categoryColors = Object.fromEntries(filterOptions.map(([, category, color]) => [category, color]));
let week = monday;
let view = 'grid';
const selectedTypes = new Set();
let weekendOnly = false;
let events = [];
let feedStatus = 'loading';
let scope = '';
let sources = [];
const payloads = new Map();
const portal = {
  local: {
    kicker: 'PARK SLOPE & GOWANUS',
    imageLabel: 'Illustration of brownstones in Park Slope',
    title: 'This week in|Park Slope.',
    description: 'From Prospect Park to the other side of Fourth Avenue, see what’s happening close to home.',
  },
  nyc: {
    kicker: 'ACROSS THE FIVE BOROUGHS',
    imageLabel: 'Illustration of the Brooklyn Bridge and Lower Manhattan skyline at dusk',
    title: 'This week in|NYC.',
    description: 'Discover cultural events around the city and save the ones you want to make time for.',
  },
};

function element(tag, className, content) {
  const node = document.createElement(tag);
  node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function safeLink(value) {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) ? url.href : '';
  } catch {
    return '';
  }
}

function eventCard(event, highlight = false, dates = []) {
  const category = event.categories[0] || 'Event';
  const card = element('article', 'event ' + (categoryColors[category] || 'general'));
  const href = safeLink(event.url);
  const title = element(href ? 'a' : 'span', 'event-link', event.title);
  if (href) {
    title.href = href;
    title.target = '_blank';
    title.rel = 'noopener noreferrer';
  }
  const date = dateLabel(dateOf(event.date), {weekday: 'short', month: 'short', day: 'numeric'});
  const meta = highlight ? [date, event.time] : [event.time];
  if (event.kind === 'exhibition' && event.end_date) {
    meta.splice(0, meta.length, 'Through ' + dateLabel(dateOf(event.end_date), {month: 'short', day: 'numeric'}));
  }
  card.append(element('span', 'event-meta', meta.filter(Boolean).join(' · ')));
  const heading = element('strong', '');
  heading.append(title);
  card.append(heading);
  if (event.venue) card.append(element('span', 'venue', event.venue));
  if (event.neighborhood) card.append(element('span', 'neighborhood', event.neighborhood));
  const price = event.price_state;
  if (price === 'free') card.append(element('span', 'free-badge', 'FREE'));
  if (price === 'conditional' || price === 'paid' || price === 'unknown') {
    const label = {conditional: 'Conditional admission', paid: 'Paid', unknown: 'Price unknown'}[price];
    card.append(element('span', 'venue', event.price_terms ? label + ' · ' + event.price_terms : label));
  }
  if (event.rsvp) card.append(element('span', 'venue', 'RSVP required'));
  if (event.availability) card.append(element('span', 'venue', event.availability));
  const ticket = safeLink(event.ticket_url);
  if (ticket && (ticket !== href || event.rsvp)) {
    const link = element('a', 'ticket-link', event.rsvp ? 'RSVP ↗' : 'Tickets ↗');
    link.href = ticket;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    card.append(link);
  }
  if (dates.length > 1) {
    const label = element('label', 'occurrence-control', 'More dates');
    const picker = element('select', '');
    picker.setAttribute('aria-label', 'Dates for ' + event.title);
    for (const date of dates) {
      const display = dateLabel(dateOf(date.date), {weekday: 'short', month: 'short', day: 'numeric'});
      picker.append(sourceOption(date.id, [display, date.time, date.availability].filter(Boolean).join(' · ')));
    }
    picker.value = event.id;
    picker.onchange = () => {
      const occurrence = dates.find(date => date.id === picker.value);
      const replacement = eventCard(occurrence, highlight, dates);
      card.replaceWith(replacement);
      replacement.querySelector('select').focus();
    };
    label.append(picker);
    card.append(label);
  }
  if (highlight) {
    card.append(element('span', 'category', category));

  }
  const save = element('button', 'save-event');
  save.type = 'button';
  save.dataset.eventId = event.id;
  save.dataset.title = event.title;
  save.onclick = async () => {
    save.disabled = true;
    try {
      await togglePlan(event);
      if (scope === 'personal') {
        renderSaved();
        byId('archived-plans').focus();
      } else {
        refreshSaveButtons();
      }
      const message = (hasPlan(event.id) ? 'Saved to the shared calendar: ' : 'Archived for everyone: ') + event.title;
      if (scope === 'personal') byId('personal-status').textContent = message;
      byId('save-status').textContent = message;
    } catch {
      const message = 'Could not update the shared calendar. Try again.';
      if (scope === 'personal') byId('personal-status').textContent = message;
      byId('save-status').textContent = message;
    } finally {
      updateSaveButton(save);
    }
  };
  updateSaveButton(save);
  card.append(save);
  return card;
}

function updateSaveButton(button) {
  const saved = hasPlan(button.dataset.eventId);
  button.textContent = saved ? '★' : '☆';
  button.setAttribute('aria-pressed', String(saved));
  button.disabled = !sharedReady();
  const restoring = scope === 'personal' && byId('archived-plans').checked;
  const action = restoring ? 'Restore to the shared calendar' : saved ? 'Archive from the shared calendar' : 'Save to the shared calendar';
  const label = action + ': ' + button.dataset.title;
  button.setAttribute('aria-label', label);
  button.title = label;
}

function refreshSaveButtons() {
  document.querySelectorAll('.save-event').forEach(updateSaveButton);
}

async function loadSharedCalendar() {
  const status = byId('personal-status');
  const refresh = byId('refresh-shared');
  refresh.disabled = true;
  status.textContent = 'Loading shared plans…';
  try {
    await refreshPlans();
    refreshSaveButtons();
    if (scope === 'personal') renderSaved();
    status.textContent = '';
  } catch {
    status.textContent = 'Could not load the shared calendar. Use Refresh to try again.';
  } finally {
    refresh.disabled = false;
  }
}

function renderHighlights(weekly) {
  const upcoming = weekly.filter((event) => event.date >= today);
  const pool = upcoming.length ? upcoming : weekly;
  const ranked = [...pool].sort((a, b) => score(b) - score(a));
  const picks = [];
  for (const event of ranked) {
    if (picks.length === 3) break;
    if (!picks.some((pick) => pick.categories[0] === event.categories[0])) picks.push(event);
  }
  for (const event of ranked) {
    if (picks.length === 3) break;
    if (!picks.includes(event)) picks.push(event);
  }
  byId('picks').replaceChildren(...picks.map((event) => eventCard(event, true)));
  byId('highlights').hidden = picks.length === 0;
}

function score(event) {
  const featured = ['Grand Army Plaza Menorah Lighting', 'Grand Army Plaza Greenmarket', 'First Saturday', 'Holiday Caroling 2026!'];
  return (featured.includes(event.title) || event.source === 'nyc-picks' ? 8 : 0) + (event.free ? 3 : 0)
    + (['Community', 'Food & markets', 'Outdoors & nature'].includes(event.categories[0]) ? 2 : 0);
}

function matches(event, query) {
  const text = [event.title, event.venue, event.neighborhood, event.organizer, ...event.categories,
    ...sources.filter((source) => event.sourceIds?.includes(source.id)).map((source) => source.name),
  ].join(' ').toLowerCase();
  const inCategory = !selectedTypes.size || event.categories.some(type => selectedTypes.has(type));
  const source = byId('source-filter').value;
  return inCategory && (!byId('free-only').checked || event.price_state === 'free')
    && (!source || event.sourceIds?.includes(source)) && text.includes(query);
}

function groupListings(visible) {
  const first = new Map();
  for (const event of visible) {
    if (!event.series) continue;
    const held = first.get(event.series);
    if (!held || (held.date < today && event.date >= today)) first.set(event.series, event);
  }
  return visible.filter(event => !event.series || first.get(event.series) === event);
}

function render() {
  const end = move(week, 6);
  const first = weekendOnly ? move(week, 5) : week;
  const month = dateLabel(first, {month: 'long', day: 'numeric'});
  const endLabel = dateLabel(end, week.getUTCMonth() === end.getUTCMonth() ? {day: 'numeric'} : {month: 'short', day: 'numeric'});
  const startLabel = week.getUTCFullYear() === end.getUTCFullYear() ? month : month + ', ' + week.getUTCFullYear();
  byId('range').textContent = startLabel + '–' + endLabel + ', ' + end.getUTCFullYear();
  const query = byId('search').value.trim().toLowerCase();
  const matching = events.filter(event => matches(event, query));
  const inRange = matching.filter(event => event.date <= dayKey(end) &&
    (event.kind === 'exhibition' ? (event.end_date || event.date) >= dayKey(first) : event.date >= dayKey(first)));
  const exhibits = inRange.filter(event => event.kind === 'exhibition');
  const visible = groupListings(inRange.filter(event => event.kind !== 'exhibition'));
  const dates = new Map();
  for (const event of matching) {
    if (!event.series || event.date < dayKey(first)) continue;
    if (!dates.has(event.series)) dates.set(event.series, []);
    dates.get(event.series).push(event);
  }
  byId('on-view').hidden = !exhibits.length;
  byId('exhibitions').replaceChildren(...exhibits.map(event => eventCard(event)));
  byId('weekend').setAttribute('aria-pressed', String(weekendOnly));
  byId('grid').setAttribute('aria-pressed', String(view === 'grid'));
  byId('list').setAttribute('aria-pressed', String(view === 'list'));
  const calendar = byId('calendar-days');
  calendar.classList.toggle('list-view', view === 'list');
  calendar.classList.toggle('weekend-view', weekendOnly);
  const columns = Array.from({length: weekendOnly ? 2 : 7}, (_, i) => {
    const date = move(first, i);
    const key = dayKey(date);
    const column = element('section', 'day' + (key === today ? ' current' : ''));
    const heading = element('h4', 'day-heading', dateLabel(date, {weekday: 'short'}));
    heading.append(element('span', 'day-number', String(date.getUTCDate())));
    if (key === today) heading.setAttribute('aria-current', 'date');
    column.append(heading);
    const listings = visible.filter((event) => event.date === key);
    const cards = listings.length ? listings.map((event) => eventCard(event, Boolean(event.series), dates.get(event.series))) : [element('p', 'no-events', '—')];
    column.append(element('div', 'day-events'));
    column.lastChild.append(...cards);
    return column;
  });
  calendar.replaceChildren(...columns);
  renderHighlights(visible);
  const messages = {
    loading: 'Loading neighborhood events…',
    error: 'Could not load listings. Try reloading or open an event source above.',
  };
  const total = visible.length + exhibits.length;
  const count = total === 1 ? '1 listing' : total + ' listings';
  const range = weekendOnly ? 'this weekend' : 'this week';
  byId('status').textContent = messages[feedStatus] || (total ? count + ' ' + range : 'No matching listings ' + range)
    + (feedStatus === 'cached' ? ' · Showing saved listings' : '');
  for (const button of byId('filters').children) {
    button.setAttribute('aria-pressed', String(selectedTypes.has(button.value)));
  }
}

function changeWeek(date) {
  week = date;
  render();
}
byId('previous').onclick = () => changeWeek(move(week, -7));
byId('next').onclick = () => changeWeek(move(week, 7));
byId('today').onclick = () => { weekendOnly = false; changeWeek(monday); };
byId('weekend').onclick = () => { weekendOnly = !weekendOnly; render(); };
byId('free-only').onchange = render;
byId('search').oninput = render;
for (const mode of ['grid', 'list']) {
  byId(mode).onclick = () => {
    view = mode;
    render();
  };
}
for (const [label, value] of filterOptions) {
  const button = element('button', 'chip', label);
  button.value = value;
  button.onclick = () => {
    if (selectedTypes.has(value)) selectedTypes.delete(value);
    else selectedTypes.add(value);
    render();
  };
  byId('filters').append(button);
}

function sourceOption(value, label) {
  const option = element('option', '', label);
  option.value = value;
  return option;
}

function renderSources() {
  const filter = byId('source-filter');
  filter.replaceChildren(sourceOption('', 'All sources'));
  const cultural = byId('site-target');
  cultural.replaceChildren();
  const links = [];
  for (const source of sources) {
    const label = source.name + (source.status === 'link' ? ' ↗' : '');
    const link = element('a', 'source-link', label);
    link.href = source.url;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    if (source.status === 'link' && source.id.startsWith('venue-')) {
      link.append(element('small', '', 'Website only'));
    }
    if (source.status === 'empty') link.append(element('small', '', 'No upcoming listings'));
    if (source.status === 'cached' || source.status === 'offline') {
      link.append(element('small', '', source.status === 'cached' ? 'Saved listings' : 'Feed unavailable'));
    }
    links.push(link);
    if (source.status === 'live' || source.status === 'cached') filter.append(sourceOption(source.id, source.name));
    if (source.status === 'link' || source.searchable) cultural.append(sourceOption(source.url, source.name));
  }
  byId('source-links').replaceChildren(...links);
  const feed = document.documentElement.dataset.staticFeed;
  byId('source-inventory').href = feed ? feed + 'source-index.json' : '/api/source-index';
  byId('site-search').hidden = scope !== 'nyc' || !cultural.options.length;
}

byId('source-filter').onchange = render;
byId('site-search').onsubmit = (event) => {
  event.preventDefault();
  const query = byId('site-query').value.trim();
  if (!query) return;
  const host = new URL(byId('site-target').value).hostname.replace(/^www\./, '');
  const search = new URL('https://www.google.com/search');
  search.searchParams.set('q', 'site:' + host + ' ' + query);
  window.open(search.href, '_blank', 'noopener,noreferrer');
};

function renderSaved() {
  const archived = byId('archived-plans').checked;
  const plans = getPlans(archived);
  const filter = byId('group-filter');
  const group = filter.value;
  const groups = [...new Set(plans.map((plan) => plan.group).filter(Boolean))].sort();
  filter.replaceChildren(sourceOption('', 'All groups'), ...groups.map((name) => sourceOption(name, name)));
  filter.value = groups.includes(group) ? group : '';
  const cards = plans.filter((plan) => !filter.value || filter.value === plan.group).map((plan) => {
    const panel = element('section', 'plan');
    panel.append(eventCard(plan.event, true));
    const fields = element('div', 'plan-fields');
    for (const [field, name, placeholder] of [['group', 'Group', 'e.g. Theater friends'], ['note', 'Note', 'e.g. Ask Maya']]) {
      const label = element('label', '', name);
      const input = element('input', '');
      input.setAttribute('aria-label', name + ' for ' + plan.event.title);
      input.placeholder = placeholder;
      input.maxLength = field === 'group' ? 60 : 500;
      input.value = plan[field];
      input.onchange = async () => {
        input.disabled = true;
        try {
          await updatePlan(plan.event.id, field, input.value.trim());
          byId('personal-status').textContent = 'Changes saved for everyone.';
        } catch {
          input.value = plan[field];
          byId('personal-status').textContent = 'Could not save changes. Try again.';
          return;
        } finally {
          input.disabled = false;
        }
        if (field === 'group') {
          const current = filter.value;
          const options = [...new Set(getPlans(archived).map((entry) => entry.group).filter(Boolean))].sort();
          filter.replaceChildren(sourceOption('', 'All groups'), ...options.map((value) => sourceOption(value, value)));
          filter.value = options.includes(current) ? current : '';
        }
      };
      label.append(input);
      fields.append(label);
    }
    panel.append(fields);
    return panel;
  });
  byId('saved-events').replaceChildren(...cards);
  byId('export').disabled = getPlans().length === 0;
  byId('publish-local').hidden = !getLocalPlans().length;
  if (!plans.length && sharedReady()) {
    byId('saved-events').append(element('p', 'no-plans', archived ? 'No archived plans.' : 'Save an event from either view or add one here.'));
  }
}

byId('group-filter').onchange = renderSaved;
byId('archived-plans').onchange = () => {
  byId('group-filter').value = '';
  renderSaved();
};
byId('export').onclick = exportCalendar;
byId('refresh-shared').onclick = loadSharedCalendar;
byId('publish-local').onclick = async () => {
  if (!window.confirm('Publish your browser-saved events, groups, and notes for everyone to see?')) return;
  const button = byId('publish-local');
  button.disabled = true;
  try {
    await publishLocalPlans();
    renderSaved();
    byId('personal-status').textContent = 'Browser-saved plans published. Existing shared plans were kept.';
  } catch {
    byId('personal-status').textContent = 'Could not publish your local plans. Try again.';
  } finally {
    button.disabled = false;
  }
};
byId('manual-event').onsubmit = async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const plan = manualPlan(form);
  const status = byId('personal-status');
  if (!plan) {
    status.textContent = 'Enter a title, a valid New York time, and an HTTP or HTTPS link if you include one.';
    return;
  }
  const submit = form.querySelector('button');
  submit.disabled = true;
  try {
    await togglePlan(plan);
    form.reset();
    byId('add-event').open = false;
    byId('group-filter').value = '';
    byId('archived-plans').checked = false;
    renderSaved();
    status.textContent = 'Added to the shared calendar.';
  } catch {
    status.textContent = 'Could not add the event. Try again.';
  } finally {
    submit.disabled = false;
  }
};

async function openScope(next) {
  if (next === scope) return;
  scope = next;
  const personal = scope === 'personal';
  for (const selector of ['.hero', '#calendar', '#sources-panel', '#highlights']) {
    document.querySelector(selector).hidden = personal;
  }
  byId('my-calendar').hidden = !personal;
  const routes = {'#park-slope': 'local', '#nyc': 'nyc', '#my-calendar': 'personal'};
  for (const tab of document.querySelectorAll('.masthead nav a')) {
    if (routes[tab.getAttribute('href')] === scope) tab.setAttribute('aria-current', 'page');
    else tab.removeAttribute('aria-current');
  }
  if (personal) {
    renderSaved();
    loadSharedCalendar();
    return;
  }
  const heroImage = document.querySelector('.hero-image');
  heroImage.classList.toggle('hero-image-nyc', scope === 'nyc');
  heroImage.setAttribute('aria-label', portal[scope].imageLabel);
  byId('hero-kicker').textContent = portal[scope].kicker;
  byId('page-title').replaceChildren(...portal[scope].title.split('|').flatMap((part, i) => i ? [document.createElement('br'), part] : [part]));
  byId('hero-description').textContent = portal[scope].description;
  byId('sources-panel').open = scope === 'nyc';

  const loaded = payloads.get(scope);
  events = loaded?.events || [];
  sources = loaded?.sources || [];
  feedStatus = loaded?.status || 'loading';
  renderSources();
  render();
  if (loaded) return;
  try {
    const publishedFeed = document.documentElement.dataset.staticFeed;
    const endpoint = publishedFeed
      ? publishedFeed + next + '.json'
      : '/api/events?scope=' + next;
    const response = await fetch(endpoint);
    if (!response.ok) throw new Error('Listings unavailable');
    const payload = await response.json();
    if (payload.status !== 'error') payloads.set(next, payload);
    if (scope !== next) return;
    events = payload.events;
    sources = payload.sources;
    feedStatus = payload.status;
    renderSources();
  } catch {
    if (scope !== next) return;
    feedStatus = 'error';
  }
  render();
}

function route() {
  const routes = {'#park-slope': 'local', '#nyc': 'nyc', '#my-calendar': 'personal'};
  const next = routes[location.hash];
  if (next) window.scrollTo({top: 0, behavior: 'instant'});
  openScope(next || scope || 'local');
}

window.addEventListener('hashchange', route);
route();
if (scope !== 'personal') loadSharedCalendar();
