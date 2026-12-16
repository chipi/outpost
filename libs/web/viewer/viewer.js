// The sensor viewer (ADR-0042 decision 10; contract: CONTRACT.md). A page gives `mount` an element and a source; the panels are drawn from what the
// source advertises (a channel's schema and an image's encoding), never from a maker's name (RFC-0046 section 3.4a).
//
// Draw rules (the contract's, and the reason this file is shaped as it is):
//   - an image is ONE ImageData upload per frame (one putImageData), never a draw per pixel or cell;
//   - the point cloud is ONE BufferGeometry made once and updated in place, decimated;
//   - latest wins: a message only replaces the one waiting for the next animation frame; a frame the page is too slow for is dropped, never queued,
//     and is not even decoded.
import { connect } from './foxglove.js';
import { makeDecoder } from './proto.js';
import { readStageTokens, parseColor } from '../stage/stage.js';
import { createRedraw } from '../stage/redraw.js';

export const live = (url, token) => ({ kind: 'live', url, token });

const CLOUD_POINTS = 20000;
const DEPTH_MAX_MM = 10000;

const el = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) (k === 'text' ? (e.textContent = v) : e.setAttribute(k, v));
  e.append(...kids);
  return e;
};
const num = (v, d = 1) => (v === null || v === undefined || Number.isNaN(v) ? '-' : Number(v).toFixed(d));
const streamOf = (topic) => topic.split('/').pop();

// the colour map: the sequential ramp tokens, near to far, as packed little-endian RGBA (alpha 255), 256 steps
function buildLut(root) {
  const css = getComputedStyle(root);
  const stops = [];
  for (let i = 1; i <= 9; i++) {
    const m = /^#([0-9a-f]{6})/i.exec(css.getPropertyValue('--ramp-seq-' + i).trim());
    const v = m ? parseInt(m[1], 16) : 0;   // a token that is not a #rrggbb draws black
    stops.push([v >> 16, (v >> 8) & 255, v & 255]);
  }
  const lut = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    const p = (i / 255) * (stops.length - 1), a = Math.min(Math.floor(p), stops.length - 2), f = p - a;
    const c = stops[a].map((x, k) => Math.round(x + (stops[a + 1][k] - x) * f));
    lut[i] = (255 << 24) | (c[2] << 16) | (c[1] << 8) | c[0];
  }
  return lut;
}

// the depth image's samples as Uint16Array with a stride in samples; a payload at an odd offset is copied once, to align it
function depthSamples(m) {
  let b = m.data;
  if (b.byteOffset % 2) b = b.slice();
  return { u16: new Uint16Array(b.buffer, b.byteOffset, b.byteLength >> 1), stride: (m.step || m.width * 2) >> 1 };
}

export function mount(root, { source, controls } = {}) {
  if (!source || source.kind !== 'live') throw new Error('mount: a source is required (live(url, token))');
  const controlUrl = controls && controls.url ? controls.url : null;
  if (!document.querySelector('link[data-viewer-css]')) {
    const l = el('link', { rel: 'stylesheet', href: new URL('./viewer.css', import.meta.url).href });
    l.dataset.viewerCss = '';
    document.head.append(l);
  }

  const counters = { received: 0, replaced: 0, drawn: 0, depthUploads: 0, colorUploads: 0, cloudUpdates: 0, images: 0, cloudGeometries: 0, decodeErrors: 0, reconnects: 0 };
  const debug = { cloudGeometryId: null, panels: [] };
  const latest = new Map();        // topic -> { channel, payload } waiting for the next frame
  const decoders = new Map();      // channel id -> Promise<decoder>
  const panels = new Map();        // topic -> panel
  const notes = new Map();         // topic -> why it is not drawn
  let calibration = null, cloud = null, cloudLoading = false, depthPanel = null;
  let lut = buildLut(document.documentElement);
  let range = { near: 0, far: 3000 };
  let regionId = null, rafId = null, destroyed = false, statsMsg = null, busy = false;

  // ---- the DOM
  const linkEl = el('span', { class: 'vw-link', 'data-state': 'connecting', role: 'status', text: 'connecting' });
  const headerEl = el('div', { class: 'vw-device', 'aria-label': 'Device' });
  const panelsEl = el('div', { class: 'vw-panels' });
  const notesEl = el('ul', { class: 'vw-notes', 'aria-label': 'Channels not drawn' });
  const statsEl = el('section', { class: 'vw-panel vw-stats', 'aria-label': 'Stats' }, el('h3', { text: 'Stats' }));
  const view = el('div', { class: 'vw', 'data-viewer': '' }, el('header', { class: 'vw-header' }, headerEl, linkEl), panelsEl, statsEl, notesEl);
  root.append(view);

  // ---- the control seam, through the page's own origin (a browser cannot open raw TCP)
  async function rpc(method, params) {
    const r = await fetch(controlUrl, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) });
    const j = await r.json();
    if (j.error) throw new Error(j.error.message);
    return j.result;
  }

  async function loadHeader() {
    if (!controlUrl) { headerEl.textContent = 'view only'; return; }
    try {
      const [id, link, cal] = await Promise.all([rpc('device.identity'), rpc('device.link'), rpc('calibration.read')]);
      headerEl.replaceChildren(
        el('strong', { class: 'vw-ident', text: `${id.maker} ${id.model}` }),
        el('span', { class: 'vw-kv', 'data-k': 'serial', text: `serial ${id.serial}` }),
        el('span', { class: 'vw-kv', 'data-k': 'firmware', text: `firmware ${id.firmware}` }),
        el('span', { class: 'vw-kv', 'data-k': 'link', text: `link USB ${link.usb_speed ?? '-'}, port ${link.port_path ?? '-'}${link.through_hub ? ', through a hub' : ''}` }),
        el('span', { class: 'vw-kv', 'data-k': 'calibration', title: cal.sha256, text: `calibration ${cal.sha256.slice(0, 12)}` }),
      );
    } catch (e) {
      headerEl.replaceChildren(el('span', { class: 'vw-kv', 'data-k': 'error', text: `control seam: ${e.message}` }));
    }
  }

  // ---- panels
  function panelShell(topic, title) {
    const sec = el('section', { class: 'vw-panel', 'aria-label': title, 'data-topic': topic }, el('h3', { text: title }));
    panelsEl.append(sec);
    return sec;
  }

  function depthPanelFor(topic) {
    const sec = panelShell(topic, `Depth ${topic}`);
    const canvas = el('canvas', { class: 'vw-canvas', role: 'img', 'aria-label': `Depth image from ${topic}` });
    const readout = el('output', { class: 'vw-readout', text: ' ' });
    const near = el('input', { type: 'range', min: 0, max: DEPTH_MAX_MM, step: 50, value: range.near, id: 'vw-near-' + panels.size });
    const far = el('input', { type: 'range', min: 0, max: DEPTH_MAX_MM, step: 50, value: range.far, id: 'vw-far-' + panels.size });
    const nearOut = el('output', { text: `${range.near} mm` }), farOut = el('output', { text: `${range.far} mm` });
    const wrap = el('div', { class: 'vw-stage' }, canvas);
    sec.append(wrap, readout,
      el('div', { class: 'vw-range' },
        el('label', { for: near.id, text: 'Near' }), near, nearOut,
        el('label', { for: far.id, text: 'Far' }), far, farOut));
    const p = { kind: 'depth', topic, canvas, ctx: canvas.getContext('2d'), img: null, u32: null, last: null, readout, sec, wrap };
    const redraw = () => {
      range = { near: +near.value, far: Math.max(+far.value, +near.value + 50) };
      nearOut.textContent = `${range.near} mm`; farOut.textContent = `${range.far} mm`;
      if (p.last) paintDepth(p, p.last);
    };
    near.addEventListener('input', redraw);
    far.addEventListener('input', redraw);
    canvas.addEventListener('pointermove', (e) => {
      if (!p.last) return;
      const { x, y } = pixelAt(p, e);
      const { u16, stride } = p.last.samples;
      readout.textContent = `x ${x}, y ${y}: ${u16[y * stride + x]} mm`;
    });
    if (controlUrl) regionUi(p, sec);
    return p;
  }

  const pixelAt = (p, e) => {
    const r = p.canvas.getBoundingClientRect();
    return {
      x: Math.min(p.canvas.width - 1, Math.max(0, Math.floor(((e.clientX - r.left) / r.width) * p.canvas.width))),
      y: Math.min(p.canvas.height - 1, Math.max(0, Math.floor(((e.clientY - r.top) / r.height) * p.canvas.height))),
    };
  };

  // a region on depth: dragged on the image or typed, sent to the reader as this connection's stats.region (ADR-0042 decision 6)
  function regionUi(p, sec) {
    const box = el('div', { class: 'vw-region', hidden: '' });
    p.wrap.append(box);
    const field = (n) => el('input', { type: 'number', min: 0, step: 1, value: 0, id: `vw-region-${n}`, 'aria-label': `Region ${n}`, class: 'vw-num' });
    const f = { x0: field('x0'), y0: field('y0'), x1: field('x1'), y1: field('y1') };
    const status = el('output', { class: 'vw-region-status', text: 'no region' });
    const set = el('button', { type: 'button', class: 'vw-btn', text: 'Set region' });
    const clear = el('button', { type: 'button', class: 'vw-btn', text: 'Clear region' });
    sec.append(el('div', { class: 'vw-region-form', role: 'group', 'aria-label': 'Stats region' }, ...Object.values(f), set, clear, status));
    const show = (r) => {
      const w = p.canvas.width, h = p.canvas.height;
      Object.assign(box.style, { left: `${(r.x0 / w) * 100}%`, top: `${(r.y0 / h) * 100}%`, width: `${((r.x1 - r.x0) / w) * 100}%`, height: `${((r.y1 - r.y0) / h) * 100}%` });
      box.hidden = false;
    };
    const send = async (r) => {
      for (const [k, v] of Object.entries(r)) f[k].value = v;
      show(r);
      try {
        regionId = (await rpc('stats.region', { stream: streamOf(p.topic), ...r })).id;
        status.textContent = `region ${r.x0},${r.y0} to ${r.x1},${r.y1}`;
      } catch (e) { status.textContent = e.message; }
    };
    set.addEventListener('click', () => {
      const r = Object.fromEntries(Object.entries(f).map(([k, i]) => [k, Math.max(0, Math.round(+i.value))]));
      if (r.x1 > r.x0 && r.y1 > r.y0) send(r); else status.textContent = 'x1 and y1 must be larger than x0 and y0';
    });
    clear.addEventListener('click', async () => {
      box.hidden = true; regionId = null;
      try { await rpc('stats.region', { clear: true }); status.textContent = 'no region'; } catch (e) { status.textContent = e.message; }
    });
    let from = null;
    p.canvas.addEventListener('pointerdown', (e) => { from = pixelAt(p, e); p.canvas.setPointerCapture(e.pointerId); });
    p.canvas.addEventListener('pointermove', (e) => {
      if (!from) return;
      const t = pixelAt(p, e);
      show({ x0: Math.min(from.x, t.x), y0: Math.min(from.y, t.y), x1: Math.max(from.x, t.x) + 1, y1: Math.max(from.y, t.y) + 1 });
    });
    p.canvas.addEventListener('pointerup', (e) => {
      if (!from) return;
      const t = pixelAt(p, e);
      const r = { x0: Math.min(from.x, t.x), y0: Math.min(from.y, t.y), x1: Math.max(from.x, t.x) + 1, y1: Math.max(from.y, t.y) + 1 };
      from = null;
      send(r);
    });
  }

  function colourPanelFor(topic) {
    const sec = panelShell(topic, `Colour ${topic}`);
    const canvas = el('canvas', { class: 'vw-canvas', role: 'img', 'aria-label': `Colour image from ${topic}` });
    sec.append(el('div', { class: 'vw-stage' }, canvas));
    return { kind: 'colour', topic, canvas, ctx: canvas.getContext('2d'), img: null, sec };
  }

  function prepare(p, w, h) {
    if (p.canvas.width !== w || p.canvas.height !== h || !p.img) {
      p.canvas.width = w; p.canvas.height = h;
      p.img = p.ctx.createImageData(w, h);
      p.u32 = new Uint32Array(p.img.data.buffer);
    }
  }

  // the whole image goes through one loop over typed arrays and then one putImageData: a texture upload, not a draw per pixel
  function paintDepth(p, last) {
    const { m, samples } = last, { u16, stride } = samples, w = m.width, h = m.height;
    prepare(p, w, h);
    const { near, far } = range, k = 255 / (far - near), out = p.u32;
    for (let y = 0, o = 0; y < h; y++) {
      for (let x = 0, s = y * stride; x < w; x++, o++, s++) {
        const d = u16[s];
        out[o] = d === 0 ? 0 : lut[Math.max(0, Math.min(255, ((d - near) * k) | 0))];
      }
    }
    p.ctx.putImageData(p.img, 0, 0);
    counters.depthUploads++;
  }

  function paintColour(p, m) {
    const w = m.width, h = m.height, d = m.data, step = m.step || w * 3;
    prepare(p, w, h);
    const out = p.u32;
    const enc = m.encoding;
    const bpp = enc === 'rgba8' ? 4 : enc === 'mono8' ? 1 : 3;
    for (let y = 0, o = 0; y < h; y++) {
      for (let x = 0, s = y * step; x < w; x++, o++, s += bpp) {
        if (bpp === 1) { const v = d[s]; out[o] = (255 << 24) | (v << 16) | (v << 8) | v; }
        else if (enc === 'bgr8') out[o] = (255 << 24) | (d[s] << 16) | (d[s + 1] << 8) | d[s + 2];
        else out[o] = (255 << 24) | (d[s + 2] << 16) | (d[s + 1] << 8) | d[s];
      }
    }
    p.ctx.putImageData(p.img, 0, 0);
    counters.colorUploads++;
  }

  // ---- the point cloud: one geometry for the life of the panel, updated in place; three.js is loaded when there is something to draw
  async function makeCloud() {
    cloudLoading = true;
    const THREE = await import('three');
    const { OrbitControls } = await import('three/addons/controls/OrbitControls.js');
    if (destroyed) return;
    const sec = panelShell('points', 'Point cloud (from depth and the calibration)');
    const wrap = el('div', { class: 'vw-stage vw-cloud' });
    sec.append(wrap);
    const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: false, preserveDrawingBuffer: false });
    wrap.append(renderer.domElement);
    renderer.domElement.setAttribute('role', 'img');
    renderer.domElement.setAttribute('aria-label', 'Point cloud from the depth image');
    renderer.domElement.tabIndex = 0;
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(60, 4 / 3, 0.02, 50);
    camera.position.set(0, 0.2, 0.6);
    const controlsOrbit = new OrbitControls(camera, renderer.domElement);
    controlsOrbit.target.set(0, 0, -1);
    controlsOrbit.update();
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(CLOUD_POINTS * 3), 3).setUsage(THREE.DynamicDrawUsage));
    geometry.setAttribute('color', new THREE.BufferAttribute(new Uint8Array(CLOUD_POINTS * 3), 3, true).setUsage(THREE.DynamicDrawUsage));
    geometry.setDrawRange(0, 0);
    geometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0, 0), 1e4);   // points move every frame: never recompute
    const points = new THREE.Points(geometry, new THREE.PointsMaterial({ size: 2, sizeAttenuation: false, vertexColors: true }));
    points.frustumCulled = false;
    scene.add(points);
    counters.cloudGeometries++;
    debug.cloudGeometryId = geometry.uuid;
    const redraw = createRedraw(() => { controlsOrbit.update(); renderer.render(scene, camera); });
    const theme = () => { renderer.setClearColor(parseColor(THREE, readStageTokens().bg).color, 1); redraw.invalidate(); };
    const resize = () => {
      const w = Math.max(160, wrap.clientWidth);
      renderer.setSize(w, Math.round((w * 3) / 4), false);
      renderer.domElement.style.width = '100%';
      redraw.invalidate();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    controlsOrbit.addEventListener('change', () => redraw.invalidate());
    theme(); resize();
    cloud = { sec, theme, redraw, geometry, points, renderer, scene, camera, controls: controlsOrbit, ro, count: 0 };
    debug.cloud = cloud;
  }

  function updateCloud(p) {
    if (!cloud || !calibration || !p.last) return;
    const { m, samples } = p.last, { u16, stride } = samples;
    const K = calibration.K, sx = m.width / (calibration.width || m.width), sy = m.height / (calibration.height || m.height);
    const fx = K[0] * sx, fy = K[4] * sy, cx = K[2] * sx, cy = K[5] * sy;
    if (!(fx > 0 && fy > 0)) return;
    const step = Math.max(1, Math.ceil(Math.sqrt((m.width * m.height) / CLOUD_POINTS)));
    const pos = cloud.geometry.attributes.position, col = cloud.geometry.attributes.color;
    const { near, far } = range, k = 255 / (far - near);
    let n = 0;
    for (let v = 0; v < m.height && n < CLOUD_POINTS; v += step) {
      for (let u = 0; u < m.width && n < CLOUD_POINTS; u += step) {
        const d = u16[v * stride + u];
        if (d === 0) continue;
        const z = d / 1000, i = n * 3;
        // the camera's optical frame (x right, y down, z forward) in three's (x right, y up, looking down -z)
        pos.array[i] = ((u - cx) * z) / fx; pos.array[i + 1] = -((v - cy) * z) / fy; pos.array[i + 2] = -z;
        const c = lut[Math.max(0, Math.min(255, ((d - near) * k) | 0))];
        col.array[i] = c & 255; col.array[i + 1] = (c >> 8) & 255; col.array[i + 2] = (c >> 16) & 255;
        n++;
      }
    }
    cloud.geometry.setDrawRange(0, n);
    pos.needsUpdate = true; col.needsUpdate = true;
    cloud.count = n;
    counters.cloudUpdates++;
    cloud.redraw.invalidate();
  }

  // ---- stats
  const statRows = new Map();
  function paintStats(s) {
    for (const [name, v] of Object.entries(s.streams)) {
      let row = statRows.get(name);
      if (!row) {
        row = { tr: el('div', { class: 'vw-stat', 'data-stream': name }) };
        row.cells = {};
        row.tr.append(el('span', { class: 'vw-stat-name', text: name }));
        for (const k of ['rate', 'frames', 'drops', 'fill']) {
          row.cells[k] = el('span', { class: 'vw-stat-cell', 'data-k': k });
          row.tr.append(row.cells[k]);
        }
        statsEl.append(row.tr);
        statRows.set(name, row);
      }
      row.cells.rate.textContent = `${num(v.rate_hz)} Hz`;
      row.cells.frames.textContent = `${v.frames} frames`;
      row.cells.drops.textContent = `${v.drops} drops`;
      row.cells.fill.textContent = v.fill === undefined ? '' : `fill ${num(v.fill * 100, 0)} %`;
    }
    let r = statsEl.querySelector('.vw-region-stat');
    const mine = regionId === null ? null : s.regions.find((x) => x.id === regionId);
    if (mine) {
      if (!r) { r = el('div', { class: 'vw-stat vw-region-stat' }); statsEl.append(r); }
      r.textContent = `region ${mine.x0},${mine.y0} to ${mine.x1},${mine.y1}: valid ${num(mine.fill === null ? null : mine.fill * 100, 0)} %, depth ${num(mine.mean_mm)} mm, spread ${num(mine.std_mm, 2)} mm`;
    } else if (r) r.remove();
  }
  const pageRow = el('div', { class: 'vw-stat vw-page-stat', 'aria-label': 'This page' });
  statsEl.append(pageRow);

  // ---- messages: the newest per channel waits for the next animation frame
  function onMessage(channel, payload) {
    counters.received++;
    if (latest.has(channel.topic)) counters.replaced++;
    latest.set(channel.topic, { channel, payload });
    if (rafId === null && !busy) rafId = requestAnimationFrame(frame);
  }

  const decoderFor = (channel) => {
    let d = decoders.get(channel.id);
    if (!d) {
      d = makeDecoder(channel);
      d.catch((e) => { notes.set(channel.topic, e.message); paintNotes(); });
      decoders.set(channel.id, d);
    }
    return d;
  };

  function paintNotes() {
    notesEl.replaceChildren(...[...notes.entries()].map(([t, why]) => el('li', { text: `${t}: ${why}` })));
  }

  async function frame() {
    rafId = null;
    busy = true;
    const batch = [...latest.values()];
    latest.clear();
    try { await drawBatch(batch); } finally { busy = false; }
    pageRow.textContent = `this page: ${counters.drawn} drawn, ${counters.replaced} dropped (too slow, latest wins)`;
    if (latest.size && rafId === null && !destroyed) rafId = requestAnimationFrame(frame);
  }

  async function drawBatch(batch) {
    for (const { channel, payload } of batch) {
      let decode;
      try { decode = await decoderFor(channel); } catch { continue; }
      if (destroyed) return;
      let m;
      try { m = decode(payload); } catch (e) { counters.decodeErrors++; notes.set(channel.topic, `decode failed: ${e.message}`); paintNotes(); continue; }
      counters.drawn++;
      handle(channel, m);
    }
  }

  function handle(channel, m) {
    const topic = channel.topic;
    switch (channel.schemaName) {
      case 'foxglove.RawImage': {
        if (m.encoding === '16UC1') {
          let p = panels.get(topic);
          if (!p) { p = depthPanelFor(topic); panels.set(topic, p); depthPanel ??= p; debug.panels.push(topic); }
          counters.images++;
          p.last = { m, samples: depthSamples(m) };
          paintDepth(p, p.last);
          if (p === depthPanel) {
            if (!cloud && !cloudLoading && calibration) makeCloud().catch((e) => { notes.set('points', e.message); paintNotes(); });
            updateCloud(p);
          }
        } else if (['rgb8', 'bgr8', 'rgba8', 'mono8'].includes(m.encoding)) {
          let p = panels.get(topic);
          if (!p) { p = colourPanelFor(topic); panels.set(topic, p); debug.panels.push(topic); }
          counters.images++;
          paintColour(p, m);
        } else if (!notes.has(topic)) { notes.set(topic, `image encoding ${m.encoding} is not drawn`); paintNotes(); }
        break;
      }
      case 'foxglove.CameraCalibration':
        calibration = { K: Array.from(m.K), width: m.width, height: m.height };
        if (depthPanel && !cloud && !cloudLoading) makeCloud().catch((e) => { notes.set('points', e.message); paintNotes(); });
        break;
      case 'outpost.SensorStats':
        statsMsg = m;
        paintStats(m);
        break;
      default:
        if (!notes.has(topic)) { notes.set(topic, `${channel.schemaName} is not drawn yet`); paintNotes(); }
    }
  }

  // ---- the link, and the theme
  const client = connect(source.url, {
    token: source.token,
    onMessage,
    onChannels: (list) => { linkEl.dataset.n = String(list.length); },
    onState: (state, d) => {
      linkEl.dataset.state = state === 'open' ? 'live' : state;
      linkEl.textContent = state === 'open' ? 'live' : state === 'closed' ? `lost, retrying in ${d.retryMs} ms` : 'connecting';
      if (state === 'closed') counters.reconnects++;
      if (state === 'open') loadHeader();
    },
  });

  const rebuildTheme = () => {
    lut = buildLut(document.documentElement);
    if (depthPanel && depthPanel.last) paintDepth(depthPanel, depthPanel.last);
    if (cloud) cloud.theme();
  };
  const mo = new MutationObserver(rebuildTheme);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  const mq = matchMedia('(prefers-color-scheme: light)');
  mq.addEventListener('change', rebuildTheme);
  if (!controlUrl) headerEl.textContent = 'view only';

  return {
    counters,
    debug,
    get stats() { return statsMsg; },
    destroy() {
      destroyed = true;
      client.close(); mo.disconnect(); mq.removeEventListener('change', rebuildTheme);
      if (rafId !== null) cancelAnimationFrame(rafId);
      if (cloud) { cloud.ro.disconnect(); cloud.renderer.dispose(); cloud.geometry.dispose(); }
      view.remove();
    },
  };
}
