// The standalone page (`outpost-sensor view`): what the server says it reads, mounted. It records nothing.
// It runs only on its own page: every libs/web module is also imported on the Observatory's page by its import check, where there
// is no config.json and no #app (test_look_ui_pages.py).
// Every address here is relative to the page's <base> (the page's own address), so the server can sit behind a path prefix.
import { mount, live, recorded } from './viewer.js';

if (document.documentElement.dataset.page === 'sensor-view') {
  // the Workshop pages' theme switch (their common.js, shell()), restated: the same button, the same rl.theme key the pages read before they paint
  const button = document.getElementById('theme');
  const effective = () => document.documentElement.dataset.theme || (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
  const paint = () => { button.textContent = effective() === 'light' ? 'Dark' : 'Light'; };
  button.addEventListener('click', () => {
    const next = effective() === 'light' ? 'dark' : 'light';
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem('rl.theme', next); } catch (e) { /* storage may be off */ }
    paint();
  });
  paint();

  const cfg = await (await fetch('config.json')).json();
  // ?recording=NAME replays one of the reader's recordings, read from the reader's own recordings address (cfg.recordings: the page asks the reader, not this
  // server); without it, the live face
  const recording = new URLSearchParams(location.search).get('recording');
  window.viewer = mount(document.getElementById('app'), recording && cfg.recordings
    ? { source: recorded(cfg.recordings + encodeURIComponent(recording)) }
    : { source: live(cfg.ws), controls: cfg.control ? { url: 'rpc' } : undefined });
}
