// Before there is a world (RFC-0063): one box to say what you want, and the examples as pictures. The Worlds page shows it while there are no worlds, /worlds/new always.
import { api, badge, click, h, post, put } from './common.js';
import { item } from '../lib/parts/parts.js';
import { picture } from '../lib/worldview.js';

const DETAIL = [['plain', 'Plain', 'only what you name'], ['furnished', 'Furnished', 'what belongs in such a place'], ['rich', 'Rich', 'furnished, with small things and colour']];
const words = (e) => e.message.replace(/^[a-z_]+: /, '');

// main: where it is drawn; about: the answer of worlds/asks; begin(ask) and open(id): what a page does with a started ask and with a made world
export function start(main, about, examples, { begin, open }) {
  main.className = 'page wide shelf';
  const say = h('textarea', { id: 'text', rows: '1', 'aria-label': 'Describe the world', placeholder: 'A two-bedroom flat with toys on the floor of one room', maxlength: '4000' });
  const style = h('input', { class: 'ui-input', id: 'style', type: 'text', maxlength: '500', placeholder: 'Style, if it matters: warm, old, bright colours', 'aria-label': 'Style' });
  const why = h('p', { class: 'error', id: 'start-error', role: 'alert', hidden: true });
  const build = h('button', { class: 'ui-btn ui-btn--primary', type: 'submit', id: 'build', disabled: !about.model }, 'Make it');
  let detail = 'furnished';
  const line = h('span', { class: 'muted', id: 'detail-line' });
  const pick = h('span', { class: 'rl-switch', role: 'group', 'aria-label': 'How much is in it' }, DETAIL.map(([v, word]) => click(h('button', { type: 'button', 'data-detail': v }, word), () => paint(v))));
  function paint(v) {
    detail = v;
    for (const b of pick.children) b.setAttribute('aria-pressed', String(b.dataset.detail === v));
    line.textContent = DETAIL.find((d) => d[0] === v)[2];
  }
  paint(detail);
  const more = h('div', { class: 'wd-more', id: 'more', hidden: true }, style, h('div', { class: 'wd-line' }, pick, line));      // shown once something is written: until then there is one box
  const f = h('form', { class: 'wd-box wd-say', id: 'make' }, h('div', { class: 'wd-first' }, say, build), more);
  const grow = () => { more.hidden = !say.value.trim(); say.style.height = 'auto'; say.style.height = say.scrollHeight + 'px'; };
  say.addEventListener('input', grow);
  say.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); f.requestSubmit(); } });
  const bad = (e) => { why.hidden = false; put(why, badge('error', 'not started'), ' ', words(e)); build.disabled = !about.model; };
  f.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!say.value.trim()) return say.focus();
    if (build.disabled) return;
    build.disabled = true;
    try { begin(await post('worlds/asks', { text: say.value.trim(), detail, ...(style.value.trim() ? { style: style.value.trim() } : {}) })); } catch (err) { bad(err); }
  });
  const ideas = h('div', { class: 'rl-grid', id: 'examples', role: 'list' });
  put(main, h('div', { class: 'wd-start' }, h('h1', null, 'What world do you want?'), about.model ? null : h('p', { id: 'no-model' }, badge('warn', 'No model'), ' ', about.why_none), f, why), h('h2', { class: 'wd-or' }, 'Or start from one of these'), ideas);
  if (about.model) say.focus();
  (async () => {
    for (const x of examples) {
      const img = h('img', { alt: '', class: 'world-pic' });
      const a = item({ href: '#', id: x.id, name: x.name, line: x.line, picture: { art: img } });
      a.addEventListener('click', async (e) => {
        e.preventDefault();
        try { open((await post('worlds', { example: x.id })).id); } catch (err) { bad(err); }
      });
      ideas.append(h('div', { role: 'listitem' }, a));
      try { img.src = picture((await api('worlds/examples/' + x.id)).scene, 640, 400, x.turn); } catch (e) { img.remove(); }
    }
  })();
}
