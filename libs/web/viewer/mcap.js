// The viewer's file source (V5a; contract: CONTRACT.md): a recording the sensor reader wrote, an MCAP file, read by HTTP byte ranges and played
// into the same callbacks the live source calls. It reads the file's footer, summary and metadata, and one chunk at a time (a seek or the
// playhead asks for it), so a recording of a gigabyte is never held whole. It writes nothing and sends only GETs.
//
// It reads what the reader's recorder writes: chunks stored uncompressed, which the file says in each chunk's `compression` field; a chunk
// compressed with zstd or lz4 is refused with its name, as a browser has neither. Lichtblick reads any MCAP; this reads the recorder's.
const FOOTER_LEN = 1 + 8 + 20 + 8;   // the Footer record (opcode, length, 20 bytes) and the closing magic
const MAGIC = [0x89, 0x4d, 0x43, 0x41, 0x50, 0x30, 0x0d, 0x0a];
const OP = { schema: 0x03, channel: 0x04, message: 0x05, chunk: 0x06, chunkIndex: 0x08, metadata: 0x0c, statistics: 0x0b, metadataIndex: 0x0d };
const SEEK_SLACK_MS = 50;       // a seek shows the frames within this of the position (a frame is a few tens of ms)
const OPEN_SLACK_MS = 250;      // opening shows the first frame of every channel, whatever their rates
const SEEK_LOOKBACK = 8;        // chunks a seek walks back to find a channel's latest message before it gives up on that channel
const KEEP_CHUNKS = 4;

const text = new TextDecoder();

class Reader {
  constructor(u8) { this.u8 = u8; this.dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength); this.i = 0; }
  u16() { const v = this.dv.getUint16(this.i, true); this.i += 2; return v; }
  u32() { const v = this.dv.getUint32(this.i, true); this.i += 4; return v; }
  u64() { const v = this.dv.getBigUint64(this.i, true); this.i += 8; return v; }
  num() { return Number(this.u64()); }   // an offset or a length: below 2^53
  str() { const n = this.u32(); const s = text.decode(this.u8.subarray(this.i, this.i + n)); this.i += n; return s; }
  bytes() { const n = this.u32(); const b = this.u8.subarray(this.i, this.i + n); this.i += n; return b; }
  map() {
    const end = this.u32() + this.i, out = {};
    while (this.i < end) { const k = this.str(); out[k] = this.str(); }
    return out;
  }
}

function* records(u8, from = 0, to = u8.length) {
  const dv = new DataView(u8.buffer, u8.byteOffset, u8.byteLength);
  for (let i = from; i < to;) {
    if (to - i < 9) throw new Error('a record is cut short');
    const op = u8[i], n = Number(dv.getBigUint64(i + 1, true));
    if (i + 9 + n > to) throw new Error('a record is cut short');
    yield [op, u8.subarray(i + 9, i + 9 + n)];
    i += 9 + n;
  }
}

function base64(u8) {
  let s = '';
  for (let i = 0; i < u8.length; i += 0x8000) s += String.fromCharCode(...u8.subarray(i, i + 0x8000));
  return btoa(s);
}

async function ranged(url, header, signal) {
  const r = await fetch(url, { headers: { Range: header }, signal });
  if (r.status !== 206) throw new Error(`${url}: the server answered ${r.status} to a byte range; a recording needs 206 (a server that does byte ranges)`);
  const total = Number(/\/(\d+)$/.exec(r.headers.get('Content-Range') || '')?.[1]);
  return { bytes: new Uint8Array(await r.arrayBuffer()), total };
}

// openMcap(url, { signal }) -> { channels, chunks, metadata, startNs, endNs, durationMs, chunk(i) }
//   channels: the advertisement the live source gives (id, topic, encoding, schemaName, schemaEncoding, schema as base64), so makeDecoder reads both
//   chunks: [{ startMs, endMs, offset, length }] in time order; chunk(i) -> Promise<[{ channelId, ms, t, data }]> in time order
export async function openMcap(url, { signal } = {}) {
  const tail = await ranged(url, `bytes=-${FOOTER_LEN}`, signal);
  const { bytes: t, total } = tail;
  if (t.length < FOOTER_LEN || MAGIC.some((b, i) => t[t.length - 8 + i] !== b) || t[0] !== 0x02) throw new Error('not a finished MCAP file: it has no footer');
  const summaryStart = Number(new DataView(t.buffer, t.byteOffset).getBigUint64(9, true));
  if (!summaryStart) throw new Error('not a finished MCAP file: it has no summary');
  const summary = (await ranged(url, `bytes=${summaryStart}-${total - FOOTER_LEN - 1}`, signal)).bytes;

  const schemas = new Map(), channels = [], chunks = [], metaIndex = [];
  let startNs = 0n, endNs = 0n;
  for (const [op, body] of records(summary)) {
    const r = new Reader(body);
    if (op === OP.schema) { const id = r.u16(); const name = r.str(); const encoding = r.str(); schemas.set(id, { name, encoding, data: r.bytes() }); }
    else if (op === OP.channel) {
      const id = r.u16(), schemaId = r.u16(), topic = r.str(), encoding = r.str();
      const s = schemas.get(schemaId);
      channels.push({ id, topic, encoding, schemaName: s ? s.name : '', schemaEncoding: s ? s.encoding : '', schema: s ? base64(s.data) : '' });
    } else if (op === OP.statistics) { r.u64(); r.u16(); r.u32(); r.u32(); r.u32(); r.u32(); startNs = r.u64(); endNs = r.u64(); }
    else if (op === OP.chunkIndex) { const start = r.u64(), end = r.u64(); chunks.push({ start, end, offset: r.num(), length: r.num() }); }
    else if (op === OP.metadataIndex) { const offset = r.num(), length = r.num(); metaIndex.push({ offset, length, name: r.str() }); }
  }
  const ms = (ns) => Number(ns - startNs) / 1e6;
  chunks.sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : 0));
  for (const c of chunks) { c.startMs = ms(c.start); c.endMs = ms(c.end); }

  const metadata = {};
  for (const m of metaIndex) {
    const rec = (await ranged(url, `bytes=${m.offset}-${m.offset + m.length - 1}`, signal)).bytes;
    for (const [op, body] of records(rec)) if (op === OP.metadata) { const r = new Reader(body); const name = r.str(); metadata[name] = r.map(); }
  }

  const cache = new Map();
  async function load(i) {
    const c = chunks[i];
    const [op, body] = records((await ranged(url, `bytes=${c.offset}-${c.offset + c.length - 1}`, signal)).bytes).next().value;
    if (op !== OP.chunk) throw new Error(`the chunk index points at a record of type ${op}`);
    const r = new Reader(body);
    r.u64(); r.u64(); r.u64(); r.u32();
    const compression = r.str();
    if (compression) throw new Error(`this recording is compressed with ${compression}, which the browser viewer does not read: open it in Lichtblick, or record again`);
    const n = r.num(), out = [];
    for (const [mop, mb] of records(body, r.i, r.i + n)) {
      if (mop !== OP.message) continue;
      const m = new Reader(mb);
      const channelId = m.u16(); m.u32();
      const logNs = m.u64(); m.u64();
      out.push({ channelId, t: logNs, ms: ms(logNs), data: mb.subarray(m.i) });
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
    const want = new Set(rec.channels.map((c) => c.id)), found = [];
    let next = 0;
    for (let i = k, tries = 0; i >= 0 && want.size && tries < SEEK_LOOKBACK; i--, tries++) {
      const msgs = await rec.chunk(i);
      if (closed || mine !== gen) return;
      let j = msgs.length;
      while (j > 0 && msgs[j - 1].ms > target + slack) j--;
      if (i === k) next = j;
      for (let q = j - 1; q >= 0 && want.size; q--) if (want.delete(msgs[q].channelId)) found.push(msgs[q]);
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
