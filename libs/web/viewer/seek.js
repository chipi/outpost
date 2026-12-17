// The viewer's run source (step 5a's third source; contract: CONTRACT.md): a run read through the Observatory's seek API, one message at a time, played into
// the same callbacks the live source and the file source call. Nothing here reads a file, a byte range or a chunk: a seek asks each drawn stream for its message at or
// before the playhead, and playing asks for the one after the last, so the page holds one message of each stream and never a whole recording (and never zstd).
//
// The API (agreed with the robotics lab 2026-12-17, amended the same day; built by the Observatory in step 5b), relative to the api base the page passes:
//   GET runs/{robot}/{scene}/{run}/streams -> { run, live, start_ns, end_ns, streams: [{ topic, schema_name, schema_encoding, schema_data_b64, message_encoding, metadata, count, rate_hz }],
//     parts: [the run record's parts, or none] }
//   GET runs/{robot}/{scene}/{run}/stream?topic=T&t=NS[&after=1][&after_index=N] -> the message at or before NS (of the messages tied at that log time, the first); the first
//     after NS with after=1; with after_index=N, the message of index N+1. Its bytes as recorded, headers X-Log-Time-Ns, X-Publish-Time-Ns and X-Index (its position in its
//     topic, 0-based, ordered by log time then file order). 204 when there is none, 404 for an unknown run, 400 for a bad topic or t.
// A live run (still being written) has `live: true` in /streams and an end_ns that is the latest record on disk: the end is read again, never assumed.

const SEEK_SLACK_MS = 50;       // a seek shows a message up to this after the position when none is at or before it (as the file source's seek does)
const OPEN_SLACK_MS = 250;      // opening shows the first message of every stream, whatever their rates
const POLL_MS = 1000;           // a live run's /streams is read again this often
const PART = /^[a-z0-9_-]+$/;

const ns = (ms) => BigInt(Math.round(ms * 1e6));
const ms = (a, b) => Number(a - b) / 1e6;

// nanoseconds since the epoch do not fit a JSON number read as a double (2^53 is about 9e15, an epoch ns is 1.7e18): the fields are read as strings, whatever the server wrote
function listing(text) {
  const j = JSON.parse(text.replace(/"(start_ns|end_ns)"\s*:\s*(-?\d+)/g, '"$1":"$2"'));
  return { ...j, start: BigInt(j.start_ns), end: BigInt(j.end_ns), live: j.live === true };
}

// a run's key as its three parts; a key that is not three of [a-z0-9_-]+ is refused where the source is made, before a page is built around it
export function runKey(key) {
  const parts = String(key).split('/');
  if (parts.length !== 3 || !parts.every((p) => PART.test(p))) throw new Error(`a run key is robot/scene/run, each of letters, digits, _ and -: got ${JSON.stringify(key)}`);
  return parts;
}

// openRun(api, key, { playhead, drawn, onChannels, onMessage, onState, onMeta, onPosition, onRange })
//   -> { play(), pause(), seek(ms), close(), position, duration, playing, live, opened }
//   key: "robot/scene/run", three parts of [a-z0-9_-]+. playhead: ms from start_ns, the run's start (which can be before the first sensor message). drawn(channel) says which streams the page draws: only those are asked for.
//   onState(state, detail): 'opening', 'paused', 'playing', 'ended', 'error'; onRange() when a live run's end moved.
export function openRun(api, key, opts = {}) {
  const parts = runKey(key);
  const { playhead = 0, drawn = () => true, onChannels = () => {}, onMessage = () => {}, onState = () => {}, onMeta = () => {}, onPosition = () => {}, onRange = () => {} } = opts;
  const root = `${String(api).replace(/\/+$/, '')}/runs/${parts.join('/')}`;
  const ctl = new AbortController();
  let start = 0n, end = 0n, live = false, opened = false;
  let channels = [], cursors = [];
  let pos = 0, playing = false, raf = null, last = 0, gen = 0, closed = false, chain = Promise.resolve(), refreshing = false, polled = -Infinity, timer = null;

  const fail = (e) => { if (!closed) { playing = false; onState('error', { message: e.message }); } };
  const serial = (fn) => (chain = chain.then(fn).catch(fail));
  const duration = () => ms(end, start);
  const clamp = (t) => (t < start ? start : t > end ? end : t);

  async function fetchMessage(channel, t, after, index) {   // index: ask for the message after it (t is still the last one's time)
    const r = await fetch(`${root}/stream?topic=${encodeURIComponent(channel.topic)}&t=${t}${after ? '&after=1' : ''}${index === undefined ? '' : `&after_index=${index}`}`, { signal: ctl.signal });
    if (r.status === 204) return null;
    if (!r.ok) throw new Error(`${channel.topic}: the run's API answered ${r.status}`);
    const log = r.headers.get('X-Log-Time-Ns'), at = r.headers.get('X-Index');
    if (log === null || at === null) throw new Error(`${channel.topic}: the answer has no ${log === null ? 'X-Log-Time-Ns' : 'X-Index'} (a page on another origin needs Access-Control-Expose-Headers for it)`);
    const data = new Uint8Array(await r.arrayBuffer());
    const t0 = BigInt(log);
    return { t: t0, ms: ms(t0, start), index: Number(at), data };
  }

  async function read() {
    const r = await fetch(`${root}/streams`, { signal: ctl.signal });
    if (!r.ok) throw new Error(`the run's API answered ${r.status} to ${root}/streams`);
    return listing(await r.text());
  }

  const channelOf = (s, id) => ({ id, topic: s.topic, encoding: s.message_encoding, schemaName: s.schema_name, schemaEncoding: s.schema_encoding, schema: s.schema_data_b64 || '',
    metadata: s.metadata || {}, count: s.count, rateHz: s.rate_hz });
  // index: the last message handed over, which playing steps from by after_index (null until one was: then by time)
  const cursorOf = (ch, from) => ({ ch, from, index: null, next: null, fetching: false, end: false });

  // a seek's messages of one stream: those at the latest log time at or before t (or, when none, at the first after t if it is within the slack). Messages tied at one log time
  // (the calibrations of every image stream, written at one tick) are all read: the API answers the first of them, then each is asked for by after_index while the log
  // time stays the same. The answer that ends the walk is the stream's next message, and is kept for playing.
  async function latestAt(c, t, slack) {
    let m = t < start ? null : await fetchMessage(c.ch, t, false);   // nothing is logged before the run's first message, and the API refuses a t outside the run
    if (!m) {
      m = await fetchMessage(c.ch, t, true);
      if (!m || m.t - t > slack) return { shown: [], next: null, first: m };   // first: the stream's first message after t, which opening may move the playhead to
    }
    const shown = [m];
    for (;;) {
      const n = await fetchMessage(c.ch, m.t, false, m.index);
      if (!n || n.t !== m.t) return { shown: shown.map((x) => ({ c, m: x })), next: n };
      shown.push(n);
      m = n;
    }
  }

  // opening: true on the run's first seek only. start_ns is the run's start, and the sensors start later (the real Observatory's first sensor message is about a second after
  // it), so a playhead before every stream's first message would open blank: when no drawn stream has a message within the slack, the playhead moves to the earliest first
  // message of the drawn streams and each stream shows its message at or before it. A later seek keeps blank where there is nothing.
  async function seekTo(at, mine, slackMs = SEEK_SLACK_MS, opening = false) {
    let target = Math.max(0, Math.min(duration(), at)), t = clamp(start + ns(target));
    let walks = await Promise.all(cursors.map((c) => latestAt(c, t, ns(slackMs))));
    if (closed || mine !== gen) return;
    if (opening && walks.length && walks.every((w) => w.shown.length === 0)) {
      const firsts = walks.map((w) => w.first).filter(Boolean);
      if (firsts.length) {
        const earliest = firsts.reduce((a, b) => (b.t < a.t ? b : a));
        t = earliest.t; target = Math.max(0, Math.min(duration(), earliest.ms));
        walks = await Promise.all(cursors.map((c) => latestAt(c, t, ns(slackMs))));   // the same opening rule at the moved playhead: a stream starting just after the first (depth 10 ms after colour) is shown too
        if (closed || mine !== gen) return;
      }
    }
    const found = walks.flatMap((w) => w.shown);
    found.sort((a, b) => (a.m.t < b.m.t ? -1 : a.m.t > b.m.t ? 1 : 0));   // stable: the messages of one log time stay in index order
    for (const { c, m } of found) onMessage(c.ch, m.data, m.t);
    cursors.forEach((c, i) => {
      const w = walks[i].shown, last = w.length ? w[w.length - 1].m : null;
      c.from = last ? last.t : t;   // playing goes on from the newest message shown, or from the position when none was
      c.index = last ? last.index : null;
      c.next = walks[i].next; c.fetching = false; c.end = false;
    });
    pos = target; last = performance.now();
    onPosition(pos);
  }

  // playing: the next message of a stream is asked for once the last one was handed over, and handed over when the playhead reaches it, never more than one
  // of a stream for each animation frame: the source never runs ahead of what the page draws
  function step(c) {
    const mine = gen;
    c.fetching = true;
    fetchMessage(c.ch, c.from, c.index === null, c.index === null ? undefined : c.index).then((m) => {
      if (mine !== gen || closed) return;   // a seek or a pause began a new epoch: it reset this cursor
      c.fetching = false;
      if (m) c.next = m; else c.end = true;
    }).catch((e) => { if (mine === gen) fail(e); });
  }

  function tick(now) {
    raf = null;
    if (!playing || closed) return;
    pos = Math.min(duration(), pos + Math.max(0, now - last));
    last = now;
    for (const c of cursors) {
      if (c.next && c.next.ms <= pos) { const m = c.next; c.next = null; c.from = m.t; c.index = m.index; onMessage(c.ch, m.data, m.t); }
      if (!c.next && !c.end && !c.fetching) step(c);
    }
    onPosition(pos);
    if (pos >= duration()) {
      if (live) refresh();   // the end of a live run is where the file is now: read it again rather than stop
      else if (cursors.every((c) => c.end && !c.next)) { playing = false; onState('ended', {}); return; }
    }
    raf = requestAnimationFrame(tick);
  }

  async function refresh() {
    if (refreshing || closed || performance.now() - polled < 250) return;
    refreshing = true; polled = performance.now();
    try {
      const j = await read();
      if (closed) return;
      const grew = j.end > end;
      end = j.end; live = j.live;
      const known = new Set(channels.map((c) => c.topic));
      const added = j.streams.filter((s) => !known.has(s.topic)).map((s, i) => channelOf(s, channels.length + i));
      if (added.length) {
        channels = [...channels, ...added];
        cursors.push(...added.filter(drawn).map((ch) => cursorOf(ch, clamp(start + ns(pos)))));
        onChannels(channels);
      }
      if (grew) for (const c of cursors) c.end = false;   // a 204 at the old end is no longer the end
      if (!live && timer !== null) { clearInterval(timer); timer = null; }
      onRange();
    } catch (e) { fail(e); } finally { refreshing = false; }
  }

  const player = {
    play() {
      if (!opened || playing || closed) return;
      if (pos >= duration() && !live) serial(async () => seekTo(0, gen));
      serial(async () => { playing = true; last = performance.now(); for (const c of cursors) c.fetching = false; onState('playing', {}); raf = requestAnimationFrame(tick); });
    },
    pause() {
      if (!playing) return;
      playing = false; gen++;
      for (const c of cursors) c.fetching = false;
      if (raf !== null) { cancelAnimationFrame(raf); raf = null; }
      onState('paused', {});
    },
    seek(at) {
      if (!opened || closed) return;
      const was = playing;
      playing = false; gen++;
      if (raf !== null) { cancelAnimationFrame(raf); raf = null; }
      const mine = gen;
      serial(async () => {
        await seekTo(at, mine);
        if (!was && mine === gen && !closed) onState('paused', {});   // a seek after the end leaves it paused, not ended
        if (was && mine === gen && !closed) { playing = true; last = performance.now(); raf = requestAnimationFrame(tick); }
      });
    },
    close() { closed = true; gen++; playing = false; ctl.abort(); if (timer !== null) clearInterval(timer); if (raf !== null) cancelAnimationFrame(raf); },
    get position() { return pos; },
    get duration() { return opened ? duration() : 0; },
    get playing() { return playing; },
    get live() { return live; },
  };

  player.opened = read().then(async (j) => {
    if (closed) return;
    start = j.start; end = j.end; live = j.live;
    channels = j.streams.map(channelOf);
    cursors = channels.filter(drawn).map((ch) => cursorOf(ch, start));
    opened = true;
    onMeta({ run: key, live, streams: channels.length, parts: Array.isArray(j.parts) ? j.parts : [] }, j);
    onChannels(channels);
    if (live) timer = setInterval(refresh, POLL_MS);
    await serial(async () => { await seekTo(playhead, gen, OPEN_SLACK_MS, true); onState('paused', {}); });
  }).catch(fail);
  onState('opening', {});
  return player;
}
