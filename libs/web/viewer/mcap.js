// The viewer's file source (V5a; contract: CONTRACT.md): a recording the sensor reader wrote, an MCAP file, read by HTTP byte ranges and played
// into the same callbacks the live source calls. The MCAP is read by the official @mcap/core (vendored, libs/web/vendor/npm): its indexed
// reader takes the file's footer, summary and metadata, and one chunk at a time (a seek or the playhead asks for it), so a recording of a
// gigabyte is never held whole. It writes nothing and sends only GETs.
//
// It reads what the reader's recorder writes: chunks stored uncompressed. No decompress handler is given, so a chunk compressed with zstd
// or lz4 is refused with its name, as a browser has neither. Lichtblick reads any MCAP; this reads the recorder's.
// loaded when a recording is opened, as proto.js loads protobufjs: a page that only imports this module need not map "/npm/"
let lib = null;
const loadLib = () => (lib ??= import('/npm/@mcap/core@2.4.0/+esm'));

const SEEK_SLACK_MS = 50;       // a seek shows the frames within this of the position (a frame is a few tens of ms)
const OPEN_SLACK_MS = 250;      // opening shows the first frame of every channel, whatever their rates
const SEEK_LOOKBACK = 8;        // chunks a seek walks back to find a channel's latest message before it gives up on that channel
const CALIBRATIONS_PER_SEEK = 4; // the one calibration channel carries a message for each image stream, so a seek takes its latest few, not one
const KEEP_CHUNKS = 4;

function base64(u8) {
  let s = '';
  for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode(...u8.subarray(i, i + 0x8000));
  return btoa(s);
}

// an IReadable over HTTP byte ranges: size from the Content-Range of the last byte, read(offset, length) a Range request
function httpReadable(url, signal) {
  let total = null;
  const ranged = async (header) => {
    const r = await fetch(url, { headers: { Range: header }, signal });
    if (r.status !== 206) throw new Error(`${url}: the server answered ${r.status} to a byte range; a recording needs 206 (a server that does byte ranges)`);
    total = Number(/\/(\d+)$/.exec(r.headers.get('Content-Range') || '')?.[1]);
    return new Uint8Array(await r.arrayBuffer());
  };
  return {
    async size() { if (total === null) await ranged('bytes=-1'); return BigInt(total); },
    async read(offset, length) {
      const a = Number(offset), n = Number(length);
      return n === 0 ? new Uint8Array(0) : ranged(`bytes=${a}-${a + n - 1}`);
    },
  };
}

// openMcap(url, { signal }) -> { channels, chunks, metadata, startNs, endNs, durationMs, chunk(i) }
//   channels: the advertisement the live source gives (id, topic, encoding, schemaName, schemaEncoding, schema as base64, metadata: the channel's own, the model's
//     sha256 on a detections channel), so makeDecoder reads both
//   chunks: [{ startMs, endMs }] in time order; chunk(i) -> Promise<[{ channelId, ms, t, data }]> in time order
export async function openMcap(url, { signal } = {}) {
  const { McapIndexedReader } = await loadLib();
  let reader;
  try {
    reader = await McapIndexedReader.Initialize({ readable: httpReadable(url, signal) });
  } catch (e) {
    if (/footer|summary|magic|not an? mcap/i.test(e.message)) throw new Error(`not a finished MCAP file: ${e.message}`);
    throw e;
  }
  const channels = [...reader.channelsById.values()].map((c) => {
    const s = reader.schemasById.get(c.schemaId);
    return { id: c.id, topic: c.topic, encoding: c.messageEncoding, schemaName: s ? s.name : '', schemaEncoding: s ? s.encoding : '', schema: s ? base64(s.data) : '', metadata: Object.fromEntries(c.metadata) };
  });
  const startNs = reader.statistics ? reader.statistics.messageStartTime : 0n, endNs = reader.statistics ? reader.statistics.messageEndTime : 0n;
  const ms = (ns) => Number(ns - startNs) / 1e6;
  const chunks = [...reader.chunkIndexes].sort((a, b) => (a.messageStartTime < b.messageStartTime ? -1 : a.messageStartTime > b.messageStartTime ? 1 : 0))
    .map((c, i, all) => ({ start: c.messageStartTime, until: i + 1 < all.length ? all[i + 1].messageStartTime : c.messageEndTime + 1n, startMs: ms(c.messageStartTime), endMs: ms(c.messageEndTime) }));

  const metadata = {};
  for await (const m of reader.readMetadata()) metadata[m.name] = Object.fromEntries(m.metadata);

  const cache = new Map();
  async function load(i) {
    const c = chunks[i], out = [];
    try {
      // the messages from this chunk's first to the next chunk's first: the reader fetches only the chunks that range touches
      for await (const m of reader.readMessages({ startTime: c.start, endTime: c.until - 1n })) out.push({ channelId: m.channelId, t: m.logTime, ms: ms(m.logTime), data: m.data });
    } catch (e) {
      const k = /Unsupported compression (\S*)/.exec(e.message);
      if (k) throw new Error(`this recording is compressed with ${k[1] || 'an unknown method'}, which the browser viewer does not read: open it in Lichtblick, or record again`);
      throw e;
    }
    return out.sort((a, b) => a.ms - b.ms);
  }
  const chunk = (i) => {
    if (!cache.has(i)) {
      cache.set(i, load(i));
      while (cache.size > KEEP_CHUNKS) cache.delete(cache.keys().next().value);
    } else { const v = cache.get(i); cache.delete(i); cache.set(i, v); }
    return cache.get(i);
  };
  return { channels, chunks, metadata, startNs, endNs, durationMs: ms(endNs), chunk };
}

// openRecording(url, { onChannels, onMessage, onState, onMeta, onPosition }) -> { play(), pause(), seek(ms), close(), position, duration, playing, opened }
//   onMessage(channel, payload, logNs) is the live source's call; onState(state, detail): 'opening', 'paused', 'playing', 'ended', 'error'.
// Playback is at the pace the messages were logged; a message the page is too slow for is replaced by the next, as live (latest wins).
export function openRecording(url, opts = {}) {
  const { onChannels = () => {}, onMessage = () => {}, onState = () => {}, onMeta = () => {}, onPosition = () => {} } = opts;
  const ctl = new AbortController();
  let rec = null, byId = new Map(), pos = 0, playing = false, ci = 0, mi = 0, raf = null, last = 0, gen = 0, closed = false, chain = Promise.resolve();

  const fail = (e) => { if (!closed) { playing = false; onState('error', { message: e.message }); } };
  const emit = (m) => onMessage(byId.get(m.channelId), m.data, m.t);

  // everything that moves the playhead runs one at a time, so a seek and a playback step never both touch the cursor
  const serial = (fn) => (chain = chain.then(fn).catch(fail));

  async function playTo(target, mine) {
    while (!closed && mine === gen) {
      const c = rec.chunks[ci];
      if (!c || c.startMs > target) return;
      const msgs = await rec.chunk(ci);
      if (closed || mine !== gen) return;
      if (ci + 1 < rec.chunks.length) rec.chunk(ci + 1).catch(() => {});   // the next one is on its way while this one plays
      while (mi < msgs.length && msgs[mi].ms <= target) emit(msgs[mi++]);
      if (mi < msgs.length) return;
      if (ci + 1 >= rec.chunks.length) return;
      ci++; mi = 0;
    }
  }

  function tick(now) {
    raf = null;
    if (!playing || closed) return;
    const mine = gen;
    serial(async () => {
      if (!playing || mine !== gen) return;
      const target = Math.min(rec.durationMs, pos + Math.max(0, now - last));
      await playTo(target, mine);
      if (!playing || mine !== gen) return;
      pos = target; last = performance.now();   // time spent waiting for a chunk is not time played
      onPosition(pos);
      if (pos >= rec.durationMs && ci + 1 >= rec.chunks.length) { playing = false; onState('ended', {}); return; }
      raf = requestAnimationFrame(tick);
    });
  }

  async function seekTo(ms, mine, slack = SEEK_SLACK_MS) {
    const target = Math.max(0, Math.min(rec.durationMs, ms));
    let k = 0;
    for (let i = 0; i < rec.chunks.length; i++) if (rec.chunks[i].startMs <= target + slack) k = i;
    const want = new Map(rec.channels.map((c) => [c.id, c.schemaName === 'foxglove.CameraCalibration' ? CALIBRATIONS_PER_SEEK : 1])), found = [];
    let next = 0;
    for (let i = k, tries = 0; i >= 0 && want.size && tries < SEEK_LOOKBACK; i--, tries++) {
      const msgs = await rec.chunk(i);
      if (closed || mine !== gen) return;
      let j = msgs.length;
      while (j > 0 && msgs[j - 1].ms > target + slack) j--;
      if (i === k) next = j;
      for (let q = j - 1; q >= 0 && want.size; q--) {
        const left = want.get(msgs[q].channelId);
        if (!left) continue;
        found.push(msgs[q]);
        if (left === 1) want.delete(msgs[q].channelId); else want.set(msgs[q].channelId, left - 1);
      }
    }
    found.sort((a, b) => a.ms - b.ms).forEach(emit);
    ci = k; mi = next; pos = target; last = performance.now();
    onPosition(pos);
  }

  const api = {
    play() {
      if (!rec || playing || closed) return;
      if (pos >= rec.durationMs) serial(async () => seekTo(0, gen));
      serial(async () => { playing = true; last = performance.now(); onState('playing', {}); raf = requestAnimationFrame(tick); });
    },
    pause() {
      if (!playing) return;
      playing = false; gen++;
      if (raf !== null) { cancelAnimationFrame(raf); raf = null; }
      onState('paused', {});
    },
    seek(ms) {
      if (!rec || closed) return;
      const was = playing;
      playing = false; gen++;
      if (raf !== null) { cancelAnimationFrame(raf); raf = null; }
      const mine = gen;
      serial(async () => {
        await seekTo(ms, mine);
        if (!was && mine === gen && !closed) onState('paused', {});   // a seek after the end leaves it paused, not ended
        if (was && mine === gen && !closed) { playing = true; last = performance.now(); raf = requestAnimationFrame(tick); }
      });
    },
    close() { closed = true; gen++; playing = false; ctl.abort(); if (raf !== null) cancelAnimationFrame(raf); },
    get position() { return pos; },
    get duration() { return rec ? rec.durationMs : 0; },
    get playing() { return playing; },
    get metadata() { return rec ? rec.metadata : null; },
  };

  api.opened = openMcap(url, { signal: ctl.signal }).then(async (r) => {
    if (closed) return;
    rec = r;
    byId = new Map(r.channels.map((c) => [c.id, c]));
    onMeta(r.metadata, r);
    onChannels(r.channels);
    await serial(async () => { await seekTo(0, gen, OPEN_SLACK_MS); onState('paused', {}); });
  }).catch(fail);
  onState('opening', {});
  return api;
}
