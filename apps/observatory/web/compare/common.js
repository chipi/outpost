// What the comparison page and the evaluations page share (RFC-0051): the small DOM helpers, the lab's one theme switch (shell.js D1: dark by default,
// the system's when it says light, a choice remembered) and the bar.
import { svgI } from '../shell/icons.js';
import { mountTopBar } from '../../lib/brand.js';

export const API = '../../api/v1/';
export const $ = (id) => document.getElementById(id);
export const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
export const json = (u) => fetch(u).then(async (r) => ({ status: r.status, body: await r.json().catch(() => null) }));

const mq = matchMedia('(prefers-color-scheme: light)');
const stored = () => { try { return localStorage.getItem('rl.theme'); } catch (_) { return null; } };
function applyTheme(name, remember) {
  const t = name === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = t;
  if (remember) { try { localStorage.setItem('rl.theme', t); localStorage.setItem('miniview.theme', t); } catch (_) { /* private mode */ } }
  const b = $('themeBtn');
  b.innerHTML = svgI(t === 'dark' ? 'sun' : 'moon', 14);
  b.title = t === 'dark' ? 'Switch to the light theme' : 'Switch to the dark theme';
  b.setAttribute('aria-label', b.title);
}
export const switchTheme = () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark', true);
export function mountPage(crumbs, nav = [], commands = null) {
  applyTheme(stored() || (mq.matches ? 'light' : 'dark'));
  mq.addEventListener?.('change', () => { if (!stored()) applyTheme(mq.matches ? 'light' : 'dark'); });
  $('themeBtn').onclick = switchTheme;
  return mountTopBar($('topbar'), { app: 'observatory', themeControl: $('themeBtn'), crumbs, nav, commands });
}

// a number as the page shows it: whole numbers whole, others to at most three decimals
export const num = (v) => (v == null ? '—' : Number.isInteger(v) ? String(v) : String(+(+v).toFixed(3)));
export const short = (s, n = 12) => (s == null ? '—' : String(s).slice(0, n));
export const when = (s) => (s ? String(s).replace('T', ' ').slice(0, 16) : '—');
