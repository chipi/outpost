// The run's sensor channels, drawn by the one sensor viewer (libs/web/viewer, ADR-0042 decision 10; VIEWER-PLATFORM-PLAN step 5b) in a pane over
// the stage. The viewer reads the run through the Observatory's seek API (`/streams`, `/stream`) and is loaded the first time a run has sensor
// channels, so a run without them fetches none of it. The page's time is the clock: the viewer is sought to it, never played on its own.

const VIEWER = '../../lib/viewer/viewer.js';
const SEEK_MS = 120;                          // the viewer drops a seek's answers still in flight: at most one seek this often while the page plays

export function sensorPane(host, { api }) {
  let mod = null, viewer = null, key = null, offsetMs = 0, channels = [], gen = 0, lastSeek = 0, pending = null, timer = 0;

  async function open(run) {
    close();
    const g = ++gen;
    key = run.key;
    let info;
    try {
      const r = await fetch(`${api}runs/${run.key}/streams`);
      info = r.ok ? await r.json() : null;
    } catch { info = null; }
    if (g !== gen || !info) return [];
    channels = info.streams || [];
    // the page's time t is the run's: its log time is started_at_ns + t; the viewer's playhead is ms from the file's start_ns
    offsetMs = (Number(run.started_at_ns) - Number(info.start_ns)) / 1e6;
    return channels;
  }

  async function show(t) {
    if (!key || !channels.length) return false;
    host.hidden = false;
    if (viewer) { seek(t, true); return true; }
    const g = gen;
    mod ||= await import(VIEWER);
    if (g !== gen) return false;
    viewer = mod.mount(host, { source: mod.run(api.replace(/\/+$/, ''), key, Math.max(0, t * 1000 + offsetMs)), transport: false });
    return true;
  }

  function hide() { host.hidden = true; }

  function seek(t, now = false) {
    if (!viewer?.player || host.hidden) return;
    pending = Math.max(0, t * 1000 + offsetMs);
    const due = lastSeek + SEEK_MS - performance.now();
    if (now || due <= 0) { flush(); return; }
    if (!timer) timer = setTimeout(flush, due);
  }
  function flush() {
    timer = 0;
    if (pending == null || !viewer?.player) return;
    lastSeek = performance.now();
    viewer.player.seek(pending);
    pending = null;
  }

  function close() {
    gen++;
    if (timer) { clearTimeout(timer); timer = 0; }
    if (viewer) { viewer.destroy(); viewer = null; }
    host.replaceChildren();
    host.hidden = true;
    key = null; channels = []; pending = null;
  }

  return { open, show, hide, seek, close, get channels() { return channels; }, get viewer() { return viewer; } };
}
