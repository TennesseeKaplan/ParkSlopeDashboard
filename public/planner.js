const storageKey = 'park-slope-plans';
const plans = new Map();
let storageAvailable = true;

try {
  for (const plan of JSON.parse(localStorage.getItem(storageKey) || '[]')) {
    plans.set(plan.event.id, plan);
  }
} catch {
  storageAvailable = false;
}

export function hasPlan(id) {
  return plans.has(id);
}

export function getPlans() {
  return [...plans.values()].sort((a, b) => a.event.date.localeCompare(b.event.date)
    || (a.event.start || a.event.time).localeCompare(b.event.start || b.event.time));
}

function persist() {
  try {
    localStorage.setItem(storageKey, JSON.stringify([...plans.values()]));
    storageAvailable = true;
  } catch {
    storageAvailable = false;
  }
  return storageAvailable;
}

export function togglePlan(event) {
  if (hasPlan(event.id)) plans.delete(event.id);
  else plans.set(event.id, {event, group: '', note: ''});
  return persist();
}

export function updatePlan(id, field, value) {
  plans.get(id)[field] = value;
  return persist();
}

function escapeText(value) {
  return value.replaceAll('\\', '\\\\').replaceAll('\n', '\\n').replaceAll(';', '\\;').replaceAll(',', '\\,');
}

function calendarDate(value) {
  return new Date(value).toISOString().replace(/[-:]/g, '').replace(/\.\d{3}Z$/, 'Z');
}

const nyDateTime = new Intl.DateTimeFormat('en-US', {
  timeZone: 'America/New_York', hourCycle: 'h23', year: 'numeric',
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit',
});

function newYorkTime(day, clock) {
  const wallTime = Date.parse(day + 'T' + clock + ':00Z');
  let estimate = wallTime;
  for (let attempt = 0; attempt < 3; attempt++) {
    const parts = Object.fromEntries(nyDateTime.formatToParts(estimate).map(({type, value}) => [type, value]));
    const projected = Date.parse(parts.year + '-' + parts.month + '-' + parts.day + 'T' + parts.hour + ':' + parts.minute + ':' + parts.second + 'Z');
    if (projected === wallTime) return new Date(estimate).toISOString();
    estimate += wallTime - projected;
  }
  return '';
}

function parseClock(label) {
  const match = label.trim().match(/^(\d{1,2})(?::([0-5]\d))?\s*([ap])\.?m\.?$/i);
  if (!match || +match[1] < 1 || +match[1] > 12) return '';
  const hour = +match[1] % 12 + (match[3].toLowerCase() === 'p' ? 12 : 0);
  return String(hour).padStart(2, '0') + ':' + (match[2] || '00');
}

export function manualPlan(form) {
  const entries = new FormData(form);
  const date = entries.get('date');
  const clock = entries.get('time');
  const url = entries.get('url').trim();
  const title = entries.get('title').trim();
  if (!title || (url && !/^https?:\/\//i.test(url))) return null;
  const start = clock ? newYorkTime(date, clock) : '';
  if (clock && !start) return null;
  return {
    id: 'manual-' + crypto.randomUUID(), title, date, start, time: start ? new Intl.DateTimeFormat('en-US', {timeZone: 'America/New_York', hour: 'numeric', minute: '2-digit'}).format(new Date(start)) : '',
    venue: entries.get('venue').trim(), url, categories: [], free: false,
  };
}

function fold(line) {
  const encoder = new TextEncoder();
  const lines = [];
  let bytes = 0;
  let current = '';
  for (const character of line) {
    const length = encoder.encode(character).length;
    if (bytes + length > 75) {
      lines.push(current);
      current = ' ';
      bytes = 1;
    }
    current += character;
    bytes += length;
  }
  return [...lines, current].join('\r\n');
}

export function exportCalendar() {
  const lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Park Slope Local//My Calendar//EN', 'CALSCALE:GREGORIAN'];
  for (const {event, group, note} of getPlans()) {
    const [first, last] = event.time.split(/[-–—]/);
    const firstClock = parseClock(first);
    const endClock = last ? parseClock(last) : '';
    const start = event.start || (firstClock && newYorkTime(event.date, firstClock));
    const end = event.end || (endClock && newYorkTime(event.date, endClock));
    lines.push('BEGIN:VEVENT', 'UID:' + event.id + '@parkslope.local', 'DTSTAMP:' + calendarDate(Date.now()));
    lines.push(start ? 'DTSTART:' + calendarDate(start) : 'DTSTART;VALUE=DATE:' + event.date.replaceAll('-', ''));
    if (start && end && new Date(end) > new Date(start)) lines.push('DTEND:' + calendarDate(end));
    lines.push('SUMMARY:' + escapeText(event.title));
    if (event.venue) lines.push('LOCATION:' + escapeText(event.venue));
    if (event.url) lines.push('URL:' + event.url);
    const details = [group && 'Group: ' + group, note, event.time].filter(Boolean).join('\n');
    if (details) lines.push('DESCRIPTION:' + escapeText(details));
    lines.push('END:VEVENT');
  }
  lines.push('END:VCALENDAR', '');
  const url = URL.createObjectURL(new Blob([lines.map(fold).join('\r\n')], {type: 'text/calendar;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'my-nyc-calendar.ics';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
