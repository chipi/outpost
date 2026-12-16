// The standalone page (`outpost-sensor view`): what the server says it reads, mounted. It records nothing.
// It runs only on its own page: every libs/web module is also imported on the Observatory's page by its import check, where there
// is no /config.json and no #app (test_look_ui_pages.py).
import { mount, live, recorded } from './viewer.js';

if (document.documentElement.dataset.page === 'sensor-view') {
  const cfg = await (await fetch('/config.json')).json();
  // ?recording=NAME replays one of the reader's recordings (read only, through the server's /recordings/); without it, the live face
  const recording = new URLSearchParams(location.search).get('recording');
  window.viewer = mount(document.getElementById('app'), recording
    ? { source: recorded('/recordings/' + encodeURIComponent(recording)) }
    : { source: live(cfg.ws), controls: cfg.control ? { url: '/rpc' } : undefined });

  const button = document.getElementById('theme');
  button.addEventListener('click', () => {
    const light = document.documentElement.dataset.theme !== 'light';
    document.documentElement.dataset.theme = light ? 'light' : 'dark';
    button.setAttribute('aria-pressed', String(light));
    button.textContent = light ? 'Dark theme' : 'Light theme';
  });
}
