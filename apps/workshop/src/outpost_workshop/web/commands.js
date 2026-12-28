// The Workshop's Commands palette verbs (UXS-003 point 2, with libs/web/palette): loaded by common.js the first time the palette is asked for. Every verb does what the page
// already does: it goes to a page, opens a unit, a sensor page or a lesson the API lists, or presses the page's own control (a stream's switch, Record, Stop, Snapshot, Fit, a tab,
// Re-record, Look again), so a verb is listed only while its control can be pressed and takes the page's own path and words. The page's controls are read when the palette lists
// its verbs, so a stream that came up or a recording that began is there without any bookkeeping. Nothing here computes a status or a count.
import { createRegistry } from '../lib/palette/registry.js';
import { createPalette } from '../lib/palette/palette.js';
import { needSheet } from '../lib/sheet.js';
import { SECTIONS, api, sensorHref, unitHref } from './common.js';

// the units, sensor pages and lessons the API listed when the palette last opened; a list that could not be read is empty (the page's own verbs do not depend on it)
let known = { units: [], sensors: [], lessons: [] };
export async function refresh() {
  const [units, sensors, lessons] = await Promise.all([api('units').catch(() => null), api('sensors').catch(() => null), api('lessons').catch(() => null)]);
  known = { units: units ? units.units : [], sensors: sensors ? sensors.sensors : [], lessons: lessons ? lessons.lessons : [] };
}

const usable = (id) => { const e = document.getElementById(id); return !!e && !e.disabled && !e.hidden; };
const press = (id) => document.getElementById(id).click();
const SECTION_IDS = { 'My devices': 'inventory', Sensors: 'sensors', 'Find devices': 'discover', Drivers: 'drivers', Learn: 'learn', Projects: 'projects' };

// app: {theme() presses the bar's theme icon, themeNow() 'light' or 'dark'}
export function verbSpecs(app) {
  const out = [];
  const add = (spec, run) => out.push({ keywords: [], danger: 'none', ...spec, run });

  for (const [name, href] of SECTIONS) add({ id: `go.${SECTION_IDS[name]}`, title: `Go to ${name}`, section: 'Go to' }, () => location.assign(href));
  for (const u of known.units) add({ id: `open.unit.${u.label}`, title: `Open unit ${u.label}`, section: 'Units', keywords: [u.sensor_name, u.maker, u.sensor].filter(Boolean) }, () => location.assign(unitHref(u.label)));
  for (const l of known.lessons) add({ id: `open.lesson.${l.id}`, title: `Open lesson ${l.title}`, section: 'Lessons', keywords: [l.id, ...l.sensors.flatMap((s) => [s.id, s.name]).filter(Boolean)] }, () => location.assign(`learn#${l.id}`));
  for (const s of known.sensors) add({ id: `open.sensor.${s.id}`, title: `Open sensor ${s.name}`, section: 'Sensors', keywords: [s.id, s.maker].filter(Boolean) }, () => location.assign(sensorHref(s.id)));

  // a unit's page: each stream's switch, Record and Stop, Snapshot, Fit, the tabs and Re-record, only while the page has the control and it is on
  for (const row of document.querySelectorAll('#streams .stream[data-stream]')) {
    const box = row.querySelector('input[role="switch"]'), name = row.querySelector('.nm');
    if (!box || box.disabled || !name) continue;
    add({ id: `stream.${row.dataset.stream}`, title: `Turn ${box.checked ? 'off' : 'on'} ${name.textContent}`, section: 'Streams', keywords: ['stream', 'switch', row.dataset.stream] }, () => box.click());
  }
  if (usable('rec-start')) add({ id: 'rec.start', title: 'Start recording', section: 'Record', keywords: ['record'] }, () => { press('rec-start'); });
  if (usable('rec-stop')) add({ id: 'rec.stop', title: 'Stop recording', section: 'Record', keywords: ['record', 'end'] }, () => press('rec-stop'));
  if (usable('snapshot')) add({ id: 'unit.snapshot', title: 'Take a snapshot', section: 'View', keywords: ['snapshot', 'picture', 'frame'] }, () => press('snapshot'));
  if (usable('fit')) add({ id: 'unit.fit', title: 'Fit to screen', section: 'View', keywords: ['full screen', 'fullscreen', 'enlarge'] }, () => press('fit'));
  for (const t of document.querySelectorAll('[role="tab"][data-tab]')) {
    if (t.getAttribute('aria-selected') === 'true') continue;
    add({ id: `tab.${t.dataset.tab}`, title: `Open ${t.textContent} tab`, section: 'Tabs', keywords: ['panel'] }, () => t.click());
  }
  for (const s of document.querySelectorAll('.rl-fold > summary[data-tab]')) {
    if (s.parentElement.open) continue;
    add({ id: `tab.${s.dataset.tab}`, title: `Open ${s.querySelector('b').textContent}`, section: 'On this page', keywords: ['section', 'panel'] }, () => { s.click(); s.scrollIntoView({ block: 'start' }); s.focus(); });
  }
  // it writes the units file (the old values stay in the unit's history), so the palette asks for a second Enter
  if (usable('rerecord')) add({ id: 'unit.rerecord', title: 'Re-record from the device', section: 'Unit', danger: 'confirm', keywords: ['stale', 'firmware', 'calibration', 'record'] }, () => press('rerecord'));

  if (usable('rescan')) add({ id: 'discover.rescan', title: 'Look again', section: 'Find devices', keywords: ['rescan', 'refresh', 'readers'] }, () => press('rescan'));

  add({ id: 'theme.toggle', title: `Switch to ${app.themeNow() === 'light' ? 'dark' : 'light'} theme`, section: 'View', keywords: ['theme', 'dark', 'light', 'appearance'] }, () => app.theme());
  return out;
}

// the registry is rebuilt from the page at each listing; the palette only needs list() and onChange()
export function mount(app) {
  needSheet(import.meta.url, '../lib/confirm.css');
  const registry = {
    list(ctx) { const r = createRegistry(); for (const s of verbSpecs(app)) r.register(s); return r.list(ctx); },
    onChange: () => () => {},
  };
  return createPalette({ registry });
}
