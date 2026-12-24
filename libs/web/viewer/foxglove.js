// The Foxglove WebSocket protocol through Foxglove's own client (@foxglove/ws-protocol, vendored under /npm/; ADR-0042 decision 4). This file adds
// only what the viewer needs around it: the subprotocol the reader's server accepts, a doubling reconnect (the client has none), and subscribing to
// what the caller wants. It decodes nothing: a message reaches `onMessage` as its channel, the payload bytes (a view into the frame, not a copy) and
// the log time in ns (a BigInt).
//
// The Foxglove SDK's server (foxglove-sdk 0.33.0, the reader's) accepts only the subprotocol `foxglove.sdk.v1`; a server that speaks the standard
// name takes the second. The client checks no subprotocol, so the socket is opened here with both.
// loaded at the first connect, as mcap.js and proto.js load theirs: a page that only imports this module need not map "/npm/" (the Observatory
// imports every libs/web module and serves no /npm/); a failed load is dropped, so the next attempt fetches it again
let lib = null;
const loadLib = () => (lib ??= import('/npm/@foxglove/ws-protocol@0.8.0/+esm').catch((e) => { lib = null; throw e; }));

export const SUBPROTOCOLS = ['foxglove.sdk.v1', 'foxglove.websocket.v1'];

const BACKOFF_MS = [250, 500, 1000, 2000, 4000];

// the remote entrance's token (ADR-0042's amendment of 2026-12-23) goes as the query parameter `token`: a browser cannot set a WebSocket's headers, and Lichtblick can be given a URL and nothing else
export const withToken = (url, token) => (token ? url + (url.includes('?') ? '&' : '?') + 'token=' + encodeURIComponent(token) : url);

// connect(url, { onChannels(channels), onMessage(channel, payload, logNs), onState(state, detail), subscribe(channel) => bool, token, WebSocketImpl })
//   state: 'connecting' | 'open' | 'closed' (and a reconnect follows) | 'refused' (the reader refused the token: no reconnect, until the caller connects again with another). subscribe decides per advertised channel; default all.
// -> { close(), get channels(), get attempts }
export function connect(url, opts = {}) {
  const { onChannels = () => {}, onMessage = () => {}, onState = () => {}, subscribe = () => true, token, WebSocketImpl = WebSocket, fetchImpl = (...a) => fetch(...a) } = opts;
  const target = withToken(url, token);
  let client = null, ws = null, timer = null, closed = false, attempts = 0, opened = false;
  let channels = new Map();   // channel id -> channel
  let subs = new Map();       // subscription id -> channel

  function retry() {
    onState('closed', { retryMs: BACKOFF_MS[Math.min(attempts, BACKOFF_MS.length - 1)] });
    timer = setTimeout(open, BACKOFF_MS[Math.min(attempts++, BACKOFF_MS.length - 1)]);
  }

  // a browser shows a WebSocket refused with 401 as a failed connection, the same as a dropped network, so a connection that never opened is asked about at the reader's gate (wsgate.py,
  // `probe=token`): "refused" means no retry can succeed until the token changes. Any other answer, or none, is a network matter and the reconnect goes on.
  async function tokenRefused() {
    try {
      const r = await fetchImpl(target.replace(/^ws/, 'http') + (target.includes('?') ? '&' : '?') + 'probe=token', { cache: 'no-store' });
      return r.ok && (await r.json()).token === 'refused';
    } catch (e) { return false; }
  }

  async function open() {
    if (closed) return;
    opened = false;
    onState('connecting', { attempt: attempts });
    let FoxgloveClient;
    try { ({ FoxgloveClient } = await loadLib()); } catch (e) { if (!closed) retry(); return; }
    if (closed) return;
    ws = new WebSocketImpl(target, SUBPROTOCOLS);
    client = new FoxgloveClient({ ws });
    client.on('open', () => { opened = true; attempts = 0; onState('open', { protocol: ws.protocol }); });
    client.on('advertise', (list) => {
      for (const c of list) {
        channels.set(c.id, c);
        if (subscribe(c)) subs.set(client.subscribe(c.id), c);
      }
      onChannels([...channels.values()]);
    });
    client.on('unadvertise', (ids) => {
      for (const id of ids) channels.delete(id);
      for (const [sid, c] of subs) if (!channels.has(c.id)) subs.delete(sid);
      onChannels([...channels.values()]);
    });
    client.on('message', ({ subscriptionId, timestamp, data }) => {
      const channel = subs.get(subscriptionId);
      if (channel) onMessage(channel, new Uint8Array(data.buffer, data.byteOffset, data.byteLength), timestamp);
    });
    client.on('error', () => {});  // close follows and does the work
    client.on('close', () => {
      channels = new Map();
      subs = new Map();
      client = ws = null;
      if (closed) return;
      if (token && !opened) {
        tokenRefused().then((refused) => {
          if (closed) return;
          if (refused) { closed = true; onState('refused', {}); } else retry();
        });
        return;
      }
      retry();
    });
  }

  open();
  return {
    close() { closed = true; clearTimeout(timer); if (client) client.close(); },
    get channels() { return [...channels.values()]; },
    get attempts() { return attempts; },
  };
}
