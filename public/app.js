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
  ['All events', 'all'],
  ['Free', 'free'],
  ['Arts & culture', 'arts'],
  ['Music & nightlife', 'music'],
  ['Food & markets', 'food'],
  ['Kids & family', 'family'],
  ['Outdoors & nature', 'outdoors'],
  ['Community', 'community'],
  ['Comedy', 'comedy'],
  ['Sports', 'sports'],
];
const categoryColors = Object.fromEntries(filterOptions.slice(2));
let week = monday;
let view = 'grid';
let filter = 'all';
let events = [];
let feedStatus = 'loading';

function element(tag, className, content) {
  const node = document.createElement(tag);
  node.className = className;
  if (content !== undefined) node.textContent = content;
  return node;
}

function eventCard(event, highlight = false) {
  const category = event.categories[0] || 'Event';
  const card = element('a', 'event ' + (categoryColors[category] || 'general'));
  card.href = event.url;
  card.target = '_blank';
  card.rel = 'noopener noreferrer';
  const date = dateLabel(dateOf(event.date), {weekday: 'short', month: 'short', day: 'numeric'});
  const meta = highlight ? [date, event.time] : [event.time];
  if (event.free) meta.push('Free');
  card.append(element('span', 'event-meta', meta.filter(Boolean).join(' · ')));
  card.append(element('strong', '', event.title));
  if (event.venue) card.append(element('span', 'venue', event.venue));
  if (highlight) {
    card.append(element('span', 'category', category));
    card.append(element('span', 'external', '↗'));
  }
  return card;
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
  return (featured.includes(event.title) ? 8 : 0) + (event.free ? 3 : 0)
    + (['Community', 'Food & markets', 'Outdoors & nature'].includes(event.categories[0]) ? 2 : 0);
}

function matches(event, query) {
  const text = [event.title, event.venue, ...event.categories].join(' ').toLowerCase();
  const option = filterOptions.find(([, value]) => value === filter);
  const inCategory = filter === 'all' || (filter === 'free' ? event.free : event.categories.includes(option[0]));
  return inCategory && text.includes(query);
}

function render() {
  const end = move(week, 6);
  const month = dateLabel(week, {month: 'long', day: 'numeric'});
  const endLabel = dateLabel(end, week.getUTCMonth() === end.getUTCMonth() ? {day: 'numeric'} : {month: 'short', day: 'numeric'});
  const startLabel = week.getUTCFullYear() === end.getUTCFullYear() ? month : month + ', ' + week.getUTCFullYear();
  byId('range').textContent = startLabel + '–' + endLabel + ', ' + end.getUTCFullYear();
  const weekly = events.filter((event) => event.date >= dayKey(week) && event.date <= dayKey(end));
  const visible = weekly.filter((event) => matches(event, byId('search').value.trim().toLowerCase()));
  byId('grid').setAttribute('aria-pressed', String(view === 'grid'));
  byId('list').setAttribute('aria-pressed', String(view === 'list'));
  const calendar = byId('calendar-days');
  calendar.classList.toggle('list-view', view === 'list');
  const columns = Array.from({length: 7}, (_, i) => {
    const date = move(week, i);
    const key = dayKey(date);
    const column = element('section', 'day' + (key === today ? ' current' : ''));
    const heading = element('h4', 'day-heading', dateLabel(date, {weekday: 'short'}));
    heading.append(element('span', 'day-number', String(date.getUTCDate())));
    if (key === today) heading.setAttribute('aria-current', 'date');
    column.append(heading);
    const listings = visible.filter((event) => event.date === key);
    const cards = listings.length ? listings.map((event) => eventCard(event)) : [element('p', 'no-events', '—')];
    column.append(element('div', 'day-events'));
    column.lastChild.append(...cards);
    return column;
  });
  calendar.replaceChildren(...columns);
  renderHighlights(weekly);
  const messages = {
    loading: 'Loading neighborhood events…',
    error: 'Could not load listings. Try reloading or visit The Park Sloper.',
  };
  const count = visible.length === 1 ? '1 event' : visible.length + ' events';
  byId('status').textContent = messages[feedStatus] || (visible.length ? count + ' this week' : 'No matching listings this week')
    + (feedStatus === 'cached' ? ' · Showing saved listings' : '');
  for (const button of byId('filters').children) {
    button.setAttribute('aria-pressed', String(filter === button.value));
  }
}

function changeWeek(date) {
  week = date;
  render();
}
byId('previous').onclick = () => changeWeek(move(week, -7));
byId('next').onclick = () => changeWeek(move(week, 7));
byId('today').onclick = () => changeWeek(monday);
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
    filter = value;
    render();
  };
  byId('filters').append(button);
}

render();
try {
  const response = await fetch('/api/events');
  if (!response.ok) throw new Error('Listings unavailable');
  const payload = await response.json();
  events = payload.events;
  feedStatus = payload.status;
} catch {
  feedStatus = 'error';
}
render();
