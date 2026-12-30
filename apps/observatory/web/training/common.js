// What the training list and one training's page share (RFC-0057 step 3): the bar with its section menu and Commands, the state's words, and plain names for the numbers a
// trainer reports. A number whose name is not known here keeps the trainer's own, tidied; the trainer's exact name is always in its title.
import { mountPage as mount, switchTheme } from '../compare/common.js';
import { lazyOpen } from '../../lib/lazy.js';
import { el } from '../compare/common.js';

export { API, $, el, json, num, short, when } from '../compare/common.js';

// a state as the status ladder has it (ADR-0021): a timed run that stopped with a checkpoint is not a failure, so neutral; a lost machine is a warning
export const STATE = { done: ['ok', 'Finished'], stopped_with_checkpoint: ['neutral', 'Stopped on time'], interrupted: ['warn', 'Interrupted'], failed: ['error', 'Failed'] };
export const stateOf = (s) => { const [status, word] = STATE[s] ?? ['unknown', String(s).replaceAll('_', ' ')]; return { status, word }; };

const LAYER = { local_controller: 'driving past obstacles', walking: 'walking', policy: 'driving' };
const ROBOT = { duck: 'Microduck', 'nxt-shooterbot': 'NXT', 'ev3-base': 'EV3', 'ev3-track3r': 'EV3 Track3r', 'ev3-base-oak': 'Camera robot' };
export const nameOf = (robot, layer) => {
  const what = LAYER[layer] ?? (layer ? String(layer).replaceAll('_', ' ') : 'a model');
  return robot ? `${ROBOT[robot] ?? robot}: ${what}` : what[0].toUpperCase() + what.slice(1);
};
export const pictureOf = (robot) => (robot ? `../../api/v1/robots/${encodeURIComponent(robot)}/picture` : null);
export const day = (t) => { const d = new Date(t); return Number.isNaN(+d) ? String(t ?? '') : d.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'UTC' }) + ' UTC'; };

// the picture of a robot over an item; a robot with no picture here leaves the ground empty, never a broken image
export function face(robot, cls) {
  const box = el('span', cls), src = pictureOf(robot);
  if (!src) return box;
  const img = el('img'); img.alt = ''; img.decoding = 'async'; img.src = src;
  img.addEventListener('error', () => img.remove());
  box.append(img);
  return box;
}

const PLAIN = {
  'Train/mean_reward': 'Reward per try', 'Train/mean_episode_length': 'Steps before a try ends', 'Episode_Termination/time_out': 'Ran out of time', 'Episode_Termination/fell_over': 'Fell over',
  'Episode_Termination/fell': 'Fell over', 'Episode_Termination/obstacle_collision': 'Hit an obstacle', 'Episode_Termination/field_boundary': 'Left the area', 'Episode_Termination/nan_state': 'The simulation broke',
  'Episode_Reward/progress': 'Getting closer', 'Episode_Reward/goal_arrival': 'Reaching the goal', 'Episode_Reward/barrier_bypass': 'Getting past the wall', 'Episode_Reward/yaw_tracking': 'Turning as asked',
  'Episode_Reward/command_tracking': 'Moving as asked', 'Episode_Reward/approach': 'Approaching the goal', 'Episode_Reward/command_rate': 'Changing its mind', 'Episode_Reward/failure': 'Failing',
  'Loss/learning_rate': 'Learning rate', 'Perf/total_fps': 'Steps a second', 'Perf/collection_time': 'Seconds driving, a round', 'Perf/learning_time': 'Seconds learning, a round', 'Policy/mean_std': 'How much it explores',
};
const GROUP = { Train: 'Overall', Episode_Reward: 'What it is rewarded for', Episode_Termination: 'How its tries end' };
export function plain(name) {
  const timed = name.endsWith('/time'), key = timed ? name.slice(0, -5) : name, cut = key.indexOf('/');
  const words = PLAIN[key] ?? (cut < 0 ? key : key.slice(cut + 1)).replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase());
  return { words: timed ? `${words}, by seconds` : words, group: timed ? 'Inside the trainer' : GROUP[key.slice(0, Math.max(cut, 0))] ?? (cut < 0 ? 'Other' : 'Inside the trainer') };
}

// a curve is [[x, y], ...] of finite numbers; anything else is passed through by the API and not drawn here
export const points = (c) => (Array.isArray(c) && c.length > 0 && c.every((p) => Array.isArray(p) && p.length === 2 && p.every((v) => typeof v === 'number' && Number.isFinite(v))) ? c : null);

// the bar: the sections as a menu, as the Workshop has them, and Commands (verbs.js, loaded on the first ask)
const SECTIONS = [{ label: 'Runs', href: '../three/#scenes' }, { label: 'Training', href: '../../training' }, { label: 'Evaluations', href: '../../evaluations' }];
// `specs()` gives the page's own verbs; the sections and the theme are added here
export function mountPage(path, specs = () => [], here = 'Training') {
  document.documentElement.dataset.density = matchMedia('(max-width: 720px)').matches ? 'regular' : 'compact';
  const bar = mount({ section: { label: here, items: SECTIONS.map((s) => ({ ...s, current: s.label === here })) }, path }, [], true);
  bar.commands.id = 'paletteBtn';
  const say = (m) => { const p = el('p', 'tr-say', m); p.setAttribute('role', 'alert'); document.body.append(p); setTimeout(() => p.remove(), 7000); };
  const all = () => [...specs(), ...SECTIONS.map((s) => ({ id: `go.${s.label}`, title: `Go to ${s.label}`, section: 'Go to', run: () => { location.href = new URL(s.href, document.baseURI).href; } })),
    { id: 'theme', title: 'Switch the theme', section: 'Page', keywords: ['dark', 'light', 'night'], run: switchTheme }];
  lazyOpen({ button: bar.commands, onError: say, load: () => import('./verbs.js').then((m) => m.mount(all, say)) });
  return bar;
}
