// A minimal client of the Foxglove WebSocket protocol (ADR-0042 decision 4): the server's advertise, subscribe, and the binary message frames.
// It decodes nothing: a message reaches `onMessage` as the channel it came from, the payload bytes (a view into the frame, not a copy) and the log
// time in ns (a BigInt). Reconnects with a doubling backoff and subscribes again to what it is asked for.
//
// The Foxglove SDK's server (foxglove-sdk 0.33.0, the reader's) accepts only the subprotocol `foxglove.sdk.v1`; a server that speaks the standard
// name takes the second. The frames are the same.
export const SUBPROTOCOLS = ['foxglove.sdk.v1', 'foxglove.websocket.v1'];

const OP_MESSAGE = 1;
const BACKOFF_MS = [250, 500, 1000, 2000, 4000];

// connect(url, { onChannels(channels), onMessage(channel, payload, logNs), onState(state, detail), subscribe(channel) => bool, token, WebSocketImpl })
//   state: 'connecting' | 'open' | 'closed' (and a reconnect follows). subscribe decides per advertised channel; default all.
// -> { close(), get channels(), get attempts }
export function connect(url, opts = {}) {
  const { onChannels = () => {}, onMessage = () => {}, onState = () => {}, subscribe = () => true, token, WebSocketImpl = WebSocket } = opts;
  const target = token ? url + (url.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(token) : url;
  let ws = null, timer = null, closed = false, attempts = 0;
  let channels = new Map();   // channel id -> channel
  let subs = new Map();       // subscription id -> channel
  let nextSub = 1;

  function open() {
    if (closed) return;
    onState('connecting', { attempt: attempts });
    ws = new WebSocketImpl(target, SUBPROTOCOLS);
    ws.binaryType = 'arraybuffer';
    ws.onopen = () => { attempts = 0; onState('open', { protocol: ws.protocol }); };
    ws.onmessage = (ev) => (typeof ev.data === 'string' ? text(ev.data) : binary(ev.data));
    ws.onclose = () => {
      channels = new Map();
      subs = new Map();
      ws = null;
      if (closed) return;
      onState('closed', { retryMs: BACKOFF_MS[Math.min(attempts, BACKOFF_MS.length - 1)] });
      timer = setTimeout(open, BACKOFF_MS[Math.min(attempts++, BACKOFF_MS.length - 1)]);
    };
    ws.onerror = () => {};  // onclose follows and does the work
  }

  function text(data) {
    let msg;
    try { msg = JSON.parse(data); } catch { return; }
    if (msg.op === 'advertise') {
      const want = [];
      for (const c of msg.channels) {
        channels.set(c.id, c);
        if (subscribe(c)) want.push(c);
      }
      if (want.length) {
        const list = want.map((c) => { const id = nextSub++; subs.set(id, c); return { id, channelId: c.id }; });
        ws.send(JSON.stringify({ op: 'subscribe', subscriptions: list }));
      }
      onChannels([...channels.values()]);
    } else if (msg.op === 'unadvertise') {
      for (const id of msg.channelIds) channels.delete(id);
      for (const [sid, c] of subs) if (!channels.has(c.id)) subs.delete(sid);
      onChannels([...channels.values()]);
    }
  }

  function binary(buf) {
    const view = new DataView(buf);
    if (view.getUint8(0) !== OP_MESSAGE) return;
    const channel = subs.get(view.getUint32(1, true));
    if (!channel) return;
    onMessage(channel, new Uint8Array(buf, 13), view.getBigUint64(5, true));
  }

  open();
  return {
    close() { closed = true; clearTimeout(timer); if (ws) ws.close(); },
    get channels() { return [...channels.values()]; },
    get attempts() { return attempts; },
  };
}
