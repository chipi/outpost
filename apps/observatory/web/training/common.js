// What the training list and the run page share (RFC-0057 step 3): the compare page's bar and helpers, the state's status and the page's own nav.
import { glyph } from '../../lib/status.js';
import { mountPage as mount } from '../compare/common.js';

export { API, $, el, json, num, short, when } from '../compare/common.js';

// a state as the status ladder has it (ADR-0021): a timed run that stopped with a checkpoint is not a failure, so neutral; a lost machine is a warning
export const STATE_STATUS = { done: 'ok', stopped_with_checkpoint: 'neutral', interrupted: 'warn', failed: 'error' };

export function badge(status, word) {
  const s = document.createElement('span');
  s.className = 'ui-badge'; s.dataset.status = status;
  const g = document.createElement('span'); g.className = 'ui-glyph'; g.textContent = glyph(status);
  const w = document.createElement('span'); w.className = 'ui-word'; w.textContent = word;
  s.append(g, w);
  return s;
}

// the page switch: the pages that read the lab's records of what was run (the evaluations page has no switch of its own)
export const pages = (current) => [{ label: 'Evaluations', href: '../../evaluations' }, { label: 'Training', href: '../../training', current: current === 'training' }];
export const mountPage = (path, current) => mount({ path }, pages(current));
