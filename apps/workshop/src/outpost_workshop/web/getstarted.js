// First run ("Get started", UXS-003): three numbered steps while the installation is new and the units file holds no unit, at the top of My devices. Each mark is the API's:
// a reader is named when /drivers says it is configured, a device is seen when the readers that answered list one (`summary.devices` of the same /drivers answer, which
// asks each reader once; /discover would ask them again and fetch each device's calibration, a probe on every load of that page), and a unit is added when /units has one (so,
// here, never: the panel is the empty list's). The first step not done is the current one. The answer is asked once a page load; a reader is not probed at the poll's pace.
import { api, fail, h, link, put, readerStart } from './common.js';

let asked = null;

export function getStarted(slot) {
  (asked ??= api('drivers')).then((d) => {
    const steps = [
      [d.configured, 'Name a reader in the installation', d.configured ? h('p', { class: 'why' }, 'Drivers lists it and what it offers.') : readerStart(), ['Drivers', 'drivers']],
      [d.summary.devices > 0, 'See a device in Find devices', h('p', { class: 'why' }, d.configured ? (d.summary.devices ? 'A reader lists a device.' : 'No reader lists a device yet: plug the sensor in, and Find devices looks again when asked.')
        : 'Find devices lists what a reader sees; with no reader there is nothing to see.'), ['Find devices', 'discover']],
      [false, 'Add it', h('p', { class: 'why' }, 'Give a device a label and a place, and it is one of your devices.'), ['Find devices', 'discover']],
    ];
    const now = steps.findIndex(([done]) => !done);
    put(slot, h('h2', null, 'Get started'),
      h('ol', { class: 'gs-steps' }, steps.map(([done, title, body, [text, href]], i) => h('li', { class: 'gs-step' + (i === now ? ' now' : ''), 'data-step': String(i + 1), 'data-done': String(done), 'aria-current': i === now ? 'step' : null },
        h('span', { class: 'gs-n', 'aria-hidden': 'true' }, done ? '✓' : String(i + 1)),
        h('div', { class: 'gs-body' }, h('b', null, title, done ? h('span', { class: 'why' }, ' · done') : null), body),
        h('span', { class: 'gs-act' }, link(text + ' →', href))))));
  }).catch((e) => { asked = null; fail(slot, e); });
}
