// The standalone page (`outpost-sensor view`): what the server says it reads, mounted. It records nothing.
import { mount, live } from './viewer.js';

const cfg = await (await fetch('/config.json')).json();
window.viewer = mount(document.getElementById('app'), { source: live(cfg.ws), controls: cfg.control ? { url: '/rpc' } : undefined });

const button = document.getElementById('theme');
button.addEventListener('click', () => {
  const light = document.documentElement.dataset.theme !== 'light';
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
  button.setAttribute('aria-pressed', String(light));
  button.textContent = light ? 'Dark theme' : 'Light theme';
});
