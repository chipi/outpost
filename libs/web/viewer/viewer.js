// The sensor viewer (ADR-0042 decision 10; contract: CONTRACT.md). A page gives `mount` an element and a source; the panels are drawn from what the
// source advertises (a channel's schema and an image's encoding), never from a maker's name (RFC-0046 section 3.4a).
//
// Draw rules (the contract's, and the reason this file is shaped as it is):
//   - a depth image is ONE ImageData upload per frame (one putImageData), never a draw per pixel or cell; a colour image is a CompressedImage the browser
//     decodes, drawn with ONE drawImage per frame;
//   - the point cloud is ONE BufferGeometry made once and updated in place, decimated;
//   - latest wins: a message only replaces the one waiting for the next animation frame (a calibration is not a frame: one message for each image stream
//     on the one channel, so each is kept, a few); a frame the page is too slow for is dropped, never queued,
//     and is not even decoded;
//   - detections are ONE overlay canvas over the colour image, drawn once per ImageAnnotations message (and once when the page's floor moves): no
//     DOM node per box, no draw per pixel;
//   - the IMU panel's plots and the pose panel's trail are canvases: each series of a plot is one path and one stroke, the trail one path and one stroke, never a DOM node or a
//     draw call per sample;
//   - the phone's status card is text rows and no canvas: the rows are made once and their text set by each message, never a DOM node for a message;
//   - a 2D scan is ONE canvas: the ring scale is one stroke and the points one path and one fill per LaserScan message, never a fillRect or a DOM node per point;
//     the opt-in scan view adds a stroke for each kind of error bar (one path each) and the blind range's circle and inset, never a rect or a node for a bar.
import { connect, withToken } from './foxglove.js';
import { openRecording } from './mcap.js';
import { openRun, runKey } from './seek.js';
import { makeDecoder } from './proto.js';
import { readStageTokens, parseColor } from '../stage/stage.js';
import { createRedraw } from '../stage/redraw.js';

// the remote entrance's token (ADR-0042's amendment of 2026-12-23) is opt-in: none by default; given as a string (the first form) or as {token}; it is sent as the query parameter `token`
const tokenOf = (opts) => (typeof opts === 'string' ? opts : opts && opts.token) || undefined;
export const live = (url, opts) => ({ kind: 'live', url, ...(tokenOf(opts) ? { token: tokenOf(opts) } : {}) });
// a recording the reader wrote, by the URL of a server that answers byte ranges (the Workshop's, or `outpost-sensor view`'s); read only
export const recorded = (url, opts) => ({ kind: 'recorded', url, ...(tokenOf(opts) ? { token: tokenOf(opts) } : {}) });
// a run read through the Observatory's seek API: `api` is the API's base, relative to the page (the page's own address: never from the origin's root), `key` is
// "robot/scene/run", `playhead` the ms from start_ns (the run's start, before the first sensor message) the viewer opens at
export const run = (api, key, playhead = 0) => (runKey(key), { kind: 'run', api, key, playhead });

// what the page does with a message of each schema; a stream outside this is listed under "Channels not drawn" and, in a run, never asked for
const DRAWN = new Set(['foxglove.RawImage', 'foxglove.CompressedImage', 'foxglove.CameraCalibration', 'foxglove.ImageAnnotations', 'foxglove.LaserScan', 'outpost.Imu', 'foxglove.PoseInFrame', 'outpost.Reading', 'outpost.SensorStats', 'outpost.PhoneStatus']);

const CLOUD_POINTS = 20000;
const SCAN_PX = 640;           // a scan panel's canvas is square, this many pixels a side (CSS scales it)
const SCAN_MARGIN_PX = 34;     // between the outermost ring and the canvas's edge: the ring labels
const SCAN_STEPS_M = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50];   // the ring spacings the scale picks from
const DEPTH_MAX_MM = 10000;
const IMU_H = 160;                // each of the IMU panel's two plots, in canvas pixels at 1 device pixel to a CSS pixel; the width is the panel's own (a canvas scaled
                                  // down to a narrow panel made its labels a few pixels high), so a plot is as high as this at any width
const IMU_HISTORY_MAX = 6000;     // the samples `imuHistory` keeps at most (the Workshop's imu-view takes this many)
const IMU_WINDOW_S = 5;           // the plots show this many seconds of the device's own clock, up to the newest sample
const AXIS_TOKENS = ['--ramp-cat-1', '--ramp-cat-2', '--ramp-cat-3'];   // x, y, z
const POSE_PX = 640;              // the pose panel's canvas is square, this many pixels a side
const POSE_MARGIN_PX = 40;
const POSE_TRAIL = 2000;          // positions kept; the oldest go first
const POSE_STALE_MS = 2000;       // no pose for this long (a live or playing source) and the panel says so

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

// the two greys of the shaded pixels of `depthScale` (a hatch, 4 pixels a stripe): the surface and the muted text token, as packed RGBA; a token that is not a #rrggbb draws black, as the ramp's does
function buildShade(root) {
  const css = getComputedStyle(root);
  const pack = (name) => {
    const m = /^#([0-9a-f]{6})/i.exec(css.getPropertyValue(name).trim());
    const v = m ? parseInt(m[1], 16) : 0;
    return (255 << 24) | ((v & 255) << 16) | (((v >> 8) & 255) << 8) | (v >> 16);
  };
  return [pack('--surface-3'), pack('--text-3')];
}

// `depthScale` (CONTRACT.md "The depth scale"): { mode: 'inverse', near_m, far_m } or null. The colour is spaced by 1 / distance between the two limits (far_m may be null: the colours then
// run from near_m to infinity, and nothing is shaded beyond); a pixel outside them is shaded. A value the page gave that is not a scale is no scale.
function normScale(o) {
  if (!o || o.mode !== 'inverse' || !(o.near_m > 0)) return null;
  const nearMm = o.near_m * 1000, farMm = o.far_m > o.near_m ? o.far_m * 1000 : null;
  const k0 = farMm ? 1 / farMm : 0;
  return { nearMm, farMm, k0, span: 1 / nearMm - k0, near_m: o.near_m, far_m: farMm ? o.far_m : null };
}

// `depthError` (CONTRACT.md "The depth error"): { dd_px, label, models: [{ label, error_at_1m_mm }], onDd } or null. The viewer multiplies what the API gave it: the error at Z m is
// error_at_1m_mm * Z * Z, the formula's own square; the coefficient (focal length, baseline, disparity error) is the API's.
function normError(o) {
  if (!o || !Array.isArray(o.models) || !o.models.length || !o.models.every((m) => m && typeof m.label === 'string' && m.error_at_1m_mm >= 0)) return null;
  return { dd_px: o.dd_px, label: o.label || 'assumed', models: o.models.map((m) => ({ label: m.label, c: m.error_at_1m_mm })), onDd: typeof o.onDd === 'function' ? o.onDd : null };
}

const fmtErr = (mm) => (mm < 100 ? mm.toFixed(1) : mm.toFixed(0));

// `scanView` (CONTRACT.md "The scan view"): { gap_at_1m_mm, along_mm, blind_m, label, rings, blind, along, spacing } or null. Each part is drawn only when the number it needs is a number above 0 and its flag
// is not off (`rings` and `blind` are on unless false, `along` and `spacing` off unless true). The viewer multiplies what the API gave it: the gap between neighbouring points at a range is
// gap_at_1m_mm times the range, a spacing bar across the beam is that gap long (half of it each side of the point: what a feature can hide, not an error); nothing here knows the step, the tangent or the accuracy.
function normScanView(o) {
  if (!o || typeof o !== 'object') return null;
  const pos = (v) => (typeof v === 'number' && Number.isFinite(v) && v > 0 ? v : null);
  const v = { gap: pos(o.gap_at_1m_mm), along: pos(o.along_mm), blindM: pos(o.blind_m), label: typeof o.label === 'string' ? o.label : '' };
  v.rings = o.rings !== false && v.gap !== null;
  v.blind = o.blind !== false && v.blindM !== null;
  v.alongBar = o.along === true && v.along !== null;
  v.spacingBar = o.spacing === true && v.gap !== null;
  return v.rings || v.blind || v.alongBar || v.spacingBar ? v : null;
}

const fmtGap = (mm) => `${mm < 10 ? mm.toFixed(1) : mm.toFixed(0)} mm`;
const SCAN_INSET_PX = 104, SCAN_INSET_VIEW_M = 0.25, SCAN_BLIND_MIN_PX = 3;   // the inset's size (its inner corner is outside the outermost ring, so it covers no point of the scan) and its view; the dead circle is never drawn smaller than this

// `pixelFootprint` (CONTRACT.md "The pixel footprint"): { mm_per_m, f_text, f_label, fallback_m, fallback_label } or null. The viewer multiplies what the API gave it: the patch of scene one pixel
// covers at Z m is mm_per_m * Z, the pinhole's own linear growth; the focal length and the width it was made for are the API's.
function normFootprint(o) {
  if (!o || typeof o !== 'object' || !(typeof o.mm_per_m === 'number' && o.mm_per_m > 0)) return null;
  return { mmPerM: o.mm_per_m, fText: typeof o.f_text === 'string' ? o.f_text : '', fLabel: typeof o.f_label === 'string' ? o.f_label : '', fallbackM: typeof o.fallback_m === 'number' && o.fallback_m > 0 ? o.fallback_m : null,
    fallbackLabel: typeof o.fallback_label === 'string' ? o.fallback_label : 'assumed' };
}

const fmtLen = (mm) => (mm < 10 ? `${mm.toFixed(2)} mm` : mm < 1000 ? `${mm.toFixed(1)} mm` : `${(mm / 1000).toFixed(2)} m`);

// what `detectionHistory` keeps of a box: its class, confidence and distance as the label says them, and its corners in the image's pixels
const DET_HISTORY_MAX = 3000;     // the detections messages kept at most (the Workshop's detections-view takes this many)
const MODEL_TOPIC = /\/model_input$/;   // the network's input picture (an opt-in stream): a panel of its own as any image is, unless a page asks for `modelPicture`; never the colour image the boxes, the wipe and `detections()` take

// the depth image's samples as Uint16Array with a stride in samples; a payload at an odd offset is copied once, to align it
function depthSamples(m) {
  let b = m.data;
  if (b.byteOffset % 2) b = b.slice();
  return { u16: new Uint16Array(b.buffer, b.byteOffset, b.byteLength >> 1), stride: (m.step || m.width * 2) >> 1 };
}

// the viewer's extras (CONTRACT.md "The viewer's extras"): opt-in, both off unless a page asks, so a page that passes neither sees the viewer as before
const VIEW_NAMES = [['colour', 'Colour'], ['depth', 'Depth'], ['cloud', 'Point cloud'], ['wipe', 'Wipe'], ['sbs', 'Side by side']];
const OVERLAY_NAMES = [['boxes', 'Boxes'], ['labels', 'Labels'], ['grid', 'Grid'], ['region', 'Region'], ['nearest', 'Nearest']];

export function mount(root, { source, controls, views = false, overlays = false, transport: ownTransport = true, chrome = true, depthScale = null, depthError = null, scanView: scanViewOpt = null, imuHistory = null, detectionHistory = null, modelPicture = false, pixelFootprint = null } = {}) {
  if (!source || !['live', 'recorded', 'run'].includes(source.kind)) throw new Error('mount: a source is required (live(url, {token}), recorded(url, {token}) or run(api, key))');
  const isRecorded = source.kind !== 'live';   // a recording and a run both have a playhead and no device
  const idPrefix = isRecorded ? 'vw-rec-' : 'vw-';   // a page may hold a live viewer and a replay: their controls' ids differ
  const viewsOn = !!views, overlaysOn = !!overlays, extras = viewsOn || overlaysOn;
  // `chrome: false` (opt-in; the default draws everything as before) is for a page that has its own title, identity line and numbers: no device header, no panel titles, the Stats panel hidden (its
  // readouts stay in it for the page to place), and the controls that stood under the frames (depth range, region form, confidence floor) go into the tool bar's popovers. It needs the tool bar
  // (`views` or `overlays`) to hold them, so without either it changes nothing.
  const bare = chrome === false && extras;
  const ov = { boxes: true, labels: true, grid: false, region: true, nearest: false, ...(overlays && typeof overlays === 'object' ? overlays : {}) };
  let wanted = views && typeof views === 'object' && views.initial ? views.initial : null, wipePct = 50, composed = null;
  const controlUrl = !isRecorded && controls && controls.url ? controls.url : null;   // a recording has no device to ask and no region to set
  if (!document.querySelector('link[data-viewer-css]')) {
    const l = el('link', { rel: 'stylesheet', href: new URL('./viewer.css', import.meta.url).href });
    l.dataset.viewerCss = '';
    document.head.append(l);
  }

  const counters = { received: 0, replaced: 0, drawn: 0, depthUploads: 0, colorUploads: 0, cloudUpdates: 0, images: 0, cloudGeometries: 0, decodeErrors: 0, reconnects: 0, heldUploads: 0,
    detections: 0, overlayDraws: 0, overlayBoxes: 0, scans: 0, scanDraws: 0, imus: 0, imuDraws: 0, poses: 0, poseDraws: 0, readings: 0, phoneStatuses: 0, modelPictures: 0 };
  const debug = { cloudGeometryId: null, panels: [], overlay: null, scan: null, imu: null, pose: null, phone: null };
  // detections: `advertised` once the source has a foxglove.ImageAnnotations channel; `prefix` is that channel's `/<name>/`; `model` its metadata (the model's sha256
  // and name); `last` its latest message; `min` the page's
  // own confidence floor, a view parameter (the device's threshold is the reader's setting and is not touched from here)
  const det = { advertised: false, prefix: null, model: {}, last: null, min: 0 };
  const latest = new Map();        // topic -> { channel, payload } waiting for the next frame
  const waitingCalibrations = [];  // a calibration is no frame: the one channel carries one message for each image stream, so none replaces another
  const decoders = new Map();      // channel id -> Promise<decoder>
  const panels = new Map();        // topic -> panel
  const notes = new Map();         // topic -> why it is not drawn
  const calibrations = new Map();   // by frame_id: one CameraCalibration for each image stream, on the one /calibration channel
  const frameOf = (m) => m.frame_id ?? m.frameId;
  let cloud = null, cloudLoading = false, depthPanel = null;
  let lut = buildLut(document.documentElement);
  let shade = buildShade(document.documentElement);
  let ruler = null;   // opt-in (setRuler): two clicks on the colour image give the page two points in the image's pixels
  const imuKeepS = imuHistory && Number(imuHistory.seconds) > 0 ? Number(imuHistory.seconds) : 0;   // opt-in, 0 by default: no history is kept
  const detKeepS = detectionHistory && Number(detectionHistory.seconds) > 0 ? Number(detectionHistory.seconds) : 0;   // opt-in, 0 by default: no history is kept
  const detHistory = [];   // [arrival time in seconds, [box, ...]] of each detections message in the window
  const modelPic = modelPicture ? { canvas: document.createElement('canvas'), shown: false } : null;   // opt-in: the network's input picture, drawn off the page for the page to copy from
  let footprint = normFootprint(pixelFootprint);   // opt-in, null by default: the colour image has no readout
  let scanView = normScanView(scanViewOpt);   // opt-in, null by default: the scan is drawn as it was
  let dscale = normScale(depthScale), derr = normError(depthError);   // opt-in, null by default: the depth image is drawn and read as before
  let range = { near: 0, far: 3000 };
  let regionId = null, rafId = null, destroyed = false, statsMsg = null, busy = false;
  const statsListeners = new Set();
  let closeOutside = null;
  let held = null;                 // { panel, frame, canvas, ... } while a depth frame is held beside the live one

  // ---- the DOM
  const linkEl = el('span', { class: 'vw-link', 'data-state': 'connecting', role: 'status', text: 'connecting' });
  const headerEl = el('div', { class: 'vw-device', 'aria-label': 'Device' });
  const panelsEl = el('div', { class: 'vw-panels' });
  const notesEl = el('ul', { class: 'vw-notes', 'aria-label': 'Channels not drawn' });
  const statsEl = el('section', { class: 'vw-panel vw-stats', 'aria-label': 'Stats' }, ...(bare ? [] : [el('h3', { text: 'Stats' })]));
  if (bare) statsEl.hidden = true;
  const depthFold = bare ? el('div', { class: 'vw-fold-body' }) : null;   // the depth panel's range and region controls, in the tool bar's "Depth controls" popover
  const foldBtn = bare ? el('button', { type: 'button', class: 'vw-btn vw-fold-btn', 'aria-haspopup': 'true', 'aria-expanded': 'false', hidden: '' }) : null;   // shown once a depth panel has controls to hold
  const overlayFold = bare && overlaysOn ? el('div', { class: 'vw-ov-extra' }) : null;   // the detections' confidence floor and count, in the Overlays popover
  const transport = isRecorded ? el('div', { class: 'vw-transport', role: 'group', 'aria-label': 'Playback' }) : null;
  // a page that keeps its own clock (the Observatory's run page seeks the viewer to its time) hides the viewer's Play and slider: two transports would disagree
  if (transport && ownTransport === false) transport.hidden = true;
  const toolbar = extras ? el('div', { class: 'vw-viewbar', role: 'toolbar', 'aria-label': 'View' }) : null;
  const view = el('div', { class: 'vw', 'data-viewer': '' }, ...(bare ? [] : [el('header', { class: 'vw-header' }, headerEl, linkEl)]), ...(transport ? [transport] : []), ...(toolbar ? [toolbar] : []), panelsEl, statsEl, notesEl);
  if (bare) view.dataset.chrome = 'off';
  root.append(view);

  // ---- the control seam, through the page's own origin (a browser cannot open raw TCP)
  async function rpc(method, params) {
    const r = await fetch(controlUrl, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: 1, method, params }) });
    const j = await r.json();
    if (j.error) throw new Error(j.error.message);
    return j.result;
  }

  // the link as the device says it, never a default: a driver names its kind (usb, usb-serial, network); a device that names none is shown as not saying, with what it did give
  function linkText({ kind, usb_speed: speed, port_path: port, through_hub: hub, address }) {
    const hubText = hub ? ', through a hub' : '';
    if (kind === 'usb') return `link USB ${speed || '-'}, port ${port || '-'}${hubText}`;
    if (kind === 'usb-serial') return `link USB serial, port ${port || '-'}`;
    if (kind === 'network') return `link network, ${address || '-'}`;
    return `link ${kind || 'not stated'}${[speed && `speed ${speed}`, port && `port ${port}`, address].filter(Boolean).map((x) => `, ${x}`).join('')}${hubText}`;
  }
  // an empty calibration has no hash worth showing (the reader gives none; a recording made before that holds the hash of `{}` beside the JSON `{}`)
  const calibrationText = (sha, json) => (!sha || json === '{}' ? 'no calibration' : `calibration ${sha.slice(0, 12)}`);

  async function loadHeader() {
    if (bare) return;   // no header is drawn: nothing to ask the reader for
    if (!controlUrl) { headerEl.textContent = 'view only'; return; }
    try {
      const [id, link, cal] = await Promise.all([rpc('device.identity'), rpc('device.link'), rpc('calibration.read')]);
      headerEl.replaceChildren(
        el('strong', { class: 'vw-ident', text: `${id.maker} ${id.model}` }),
        el('span', { class: 'vw-kv', 'data-k': 'serial', text: `serial ${id.serial}` }),
        el('span', { class: 'vw-kv', 'data-k': 'firmware', text: `firmware ${id.firmware}` }),
        el('span', { class: 'vw-kv', 'data-k': 'sdk', text: `sdk ${id.sdk ?? '-'}` }),
        el('span', { class: 'vw-kv', 'data-k': 'link', text: linkText(link) }),
        el('span', { class: 'vw-kv', 'data-k': 'calibration', ...(cal.sha256 ? { title: cal.sha256 } : {}), text: calibrationText(cal.sha256, JSON.stringify(cal.calibration)) }),
      );
    } catch (e) {
      headerEl.replaceChildren(el('span', { class: 'vw-kv', 'data-k': 'error', text: `control seam: ${e.message}` }));
    }
  }

  // a recording's header is what the reader wrote into the file: the unit, the link, the calibration's hash, the settings and the note
  function recordedHeader(meta) {
    const h = meta['outpost.recording'];
    if (!h) { headerEl.replaceChildren(el('span', { class: 'vw-kv', 'data-k': 'error', text: 'this file has no outpost.recording metadata' })); return; }
    const kv = (k, text, title) => el('span', { class: 'vw-kv', 'data-k': k, ...(title ? { title } : {}), text });
    let settings = '';
    try { settings = Object.entries(JSON.parse(h.settings || '{}')).map(([k, v]) => `${k} = ${v}`).join(', '); } catch { settings = h.settings; }
    headerEl.replaceChildren(...[
      el('strong', { class: 'vw-ident', text: `${h['unit.maker']} ${h['unit.model']}` }),
      kv('serial', `serial ${h['unit.serial']}`), kv('firmware', `firmware ${h['unit.firmware']}`), kv('sdk', `sdk ${h['unit.sdk'] || '-'}`),
      kv('link', linkText({ kind: h['link.kind'], usb_speed: h['link.usb_speed'], port_path: h['link.port_path'], through_hub: h['link.through_hub'] === 'True', address: h['link.address'] })),
      kv('calibration', calibrationText(h['calibration.sha256'], h.calibration), h['calibration.sha256'] || undefined),
      h['host.os'] && kv('os', `host ${h['host.os']}`),
      kv('recorded', `${h.kind} ${h.created_utc}${h.decimate_hz ? `, ${h.decimate_hz === 'full' ? 'every frame' : h.decimate_hz + ' Hz'}` : ''}`),
      settings && kv('settings', `settings ${settings}`),
      h.note && kv('note', `note: ${h.note}`)].filter(Boolean));
  }

  // a run's header is what the seek API says of it: its key, whether it is still being written, how many streams it holds, and, when the run record has parts, each one's
  // unit, link and calibration hash (the fields runfile's truthcopy writes: device {maker, model, serial}, link, calibration_sha256); a run with none shows the first three only
  function runHeader(info) {
    const kv = (k, text, title) => el('span', { class: 'vw-kv', 'data-k': k, ...(title ? { title } : {}), text });
    const parts = (info.parts || []).flatMap((p) => {
      const d = p.device || {};
      return [
        (d.maker || d.model) && el('strong', { class: 'vw-ident', text: [d.maker, d.model].filter(Boolean).join(' ') }),
        d.serial && kv('serial', `serial ${d.serial}`),
        p.link && kv('link', `link USB ${p.link}`),
        p.calibration_sha256 && kv('calibration', `calibration ${p.calibration_sha256.slice(0, 12)}`, p.calibration_sha256)].filter(Boolean);
    });
    headerEl.replaceChildren(el('strong', { class: 'vw-ident', text: `run ${info.run}` }), kv('streams', `${info.streams} streams`),
      ...(info.live ? [kv('live', 'still being written')] : []), ...parts);
  }

  // ---- the transport of a recording: play and pause, a position
  let player = null;
  function transportUi() {
    const play = el('button', { type: 'button', class: 'vw-btn', 'data-action': 'play', text: 'Play', disabled: '' });
    const slider = el('input', { type: 'range', class: 'vw-position', min: 0, max: 0, step: 1, value: 0, 'aria-label': 'Position', disabled: '' });
    const out = el('output', { class: 'vw-time', text: '0.0 / 0.0 s' });
    transport.append(play, slider, out);
    const paint = () => { out.textContent = `${(player.position / 1000).toFixed(1)} / ${(player.duration / 1000).toFixed(1)} s`; };
    play.addEventListener('click', () => (player.playing ? player.pause() : player.play()));
    slider.addEventListener('input', () => { player.seek(+slider.value); });
    return {
      opened() { slider.max = Math.ceil(player.duration); slider.disabled = player.duration <= 0; play.disabled = false; paint(); },
      position() { slider.value = player.position; paint(); },
      state(s) { play.textContent = s === 'playing' ? 'Pause' : 'Play'; play.dataset.state = s; },
    };
  }

  // ---- panels
  // panels are made when a channel's first message arrives, and which arrives first changes from one session to the next: the rank keeps the
  // layout the same every time (depth, colour, the cloud, the scan, the imu, the pose, the phone's status), panels of one rank in the order they came
  const RANK = { depth: 0, colour: 1, points: 2, scan: 3, imu: 4, pose: 5, reading: 6, phone: 7 };
  function panelShell(topic, title, kind) {
    const sec = el('section', { class: 'vw-panel', 'aria-label': title, 'data-topic': topic, 'data-rank': RANK[kind] }, ...(bare ? [] : [el('h3', { text: title })]));
    const after = [...panelsEl.children].find((s) => +s.dataset.rank > RANK[kind]);
    panelsEl.insertBefore(sec, after || null);
    return sec;
  }

  // the range controls are numbered among the depth panels only: counted over every panel, a colour frame that came first changed their ids
  let depthPanels = 0;
  function depthPanelFor(topic) {
    const sec = panelShell(topic, `Depth ${topic}`, 'depth');
    const canvas = el('canvas', { class: 'vw-canvas', role: 'img', 'aria-label': `Depth image from ${topic}` });
    const readout = el('output', { class: 'vw-readout', text: bare ? '' : ' ' });
    const n = depthPanels++;
    const near = el('input', { type: 'range', min: 0, max: DEPTH_MAX_MM, step: 50, value: range.near, id: idPrefix + 'near-' + n });
    const far = el('input', { type: 'range', min: 0, max: DEPTH_MAX_MM, step: 50, value: range.far, id: idPrefix + 'far-' + n });
    const nearOut = el('output', { text: `${range.near} mm` }), farOut = el('output', { text: `${range.far} mm` });
    const wrap = el('div', { class: 'vw-stage' }, canvas);
    const pair = el('div', { class: 'vw-pair' }, wrap);
    const rangeEl = el('div', { class: 'vw-range' },
      el('label', { for: near.id, text: 'Near' }), near, nearOut,
      el('label', { for: far.id, text: 'Far' }), far, farOut);
    sec.append(pair);
    if (bare) { wrap.append(readout); depthFold.append(rangeEl); foldBtn.hidden = false; } else sec.append(readout, rangeEl);   // bare: the pixel readout is a chip on the frame
    const p = { kind: 'depth', topic, canvas, ctx: canvas.getContext('2d'), img: null, u32: null, last: null, readout, sec, wrap, pair };
    const redraw = () => {
      range = { near: +near.value, far: Math.max(+far.value, +near.value + 50) };
      nearOut.textContent = `${range.near} mm`; farOut.textContent = `${range.far} mm`;
      if (p.last) paintDepth(p, p.last);
      paintHeld();
    };
    near.addEventListener('input', redraw);
    far.addEventListener('input', redraw);
    canvas.addEventListener('pointermove', (e) => {
      if (!p.last) return;
      if (bare) {   // the chip on the frame goes to the corner farthest from the pointer, so the crosshair never lies on the numbers it points at
        const r = canvas.getBoundingClientRect();
        readout.dataset.corner = `${e.clientY - r.top < r.height / 2 ? 'b' : 't'}${e.clientX - r.left < r.width / 2 ? 'r' : 'l'}`;
        readout.style.setProperty('--vw-below', p.scale && p.scale.isConnected ? `${p.scale.offsetHeight + 6}px` : '0px');   // the scale's legend is on the frame's top edge: a chip at the top goes under it
      }
      const { x, y } = pixelAt(p, e);
      const { u16, stride } = p.last.samples;
      if (dscale || derr) paintReadout(p, x, y, u16[y * stride + x]);
      else readout.textContent = `x ${x}, y ${y}: ${u16[y * stride + x]} mm`;
    });
    if (controlUrl) regionUi(p, bare ? depthFold : sec);
    if (overlaysOn) resizeWatch.observe(wrap);
    p.fold = bare ? depthFold : sec;
    p.idn = n;
    queueMicrotask(() => { if (dscale) paintScaleLegend(p); if (derr) errorControl(p); });
    return p;
  }

  // ---- `depthScale` and `depthError` (opt-in): the pixel readout with its error band, the dd control and the scale's legend. The numbers are the page's, from the API; the viewer draws.
  function paintReadout(p, x, y, mm) {
    const out = p.readout, coord = el('span', { class: 'vw-rd-xy', text: `x ${x}, y ${y}` });
    if (mm === 0) { out.replaceChildren(coord, el('span', { class: 'vw-rd-line', text: 'no reading' })); return; }
    if (dscale && (mm < dscale.nearMm || (dscale.farMm !== null && mm > dscale.farMm))) {
      const word = mm < dscale.nearMm ? `nearer than ${num(dscale.near_m, 2)} m` : `beyond ${num(dscale.far_m, 2)} m`;
      out.replaceChildren(coord, el('span', { class: 'vw-rd-line', 'data-k': 'shaded', text: `${word}: shaded, no reading` }));
      return;
    }
    const z = mm / 1000, lines = [coord];
    if (!derr) lines.push(el('span', { class: 'vw-rd-line', text: `${num(z, 2)} m` }));
    else {
      for (const m of derr.models) lines.push(el('span', { class: 'vw-rd-line', 'data-k': 'error', 'data-model': m.label, text: `${num(z, 2)} m \u00b1 ${fmtErr(m.c * z * z)} mm ${m.label}` }));
      lines.push(el('span', { class: 'vw-rd-line vw-rd-dd', text: `dd ${derr.dd_px} px ${derr.label}` }));
    }
    out.replaceChildren(...lines);
  }

  // the disparity error, in Depth controls (or under the frame): a number the page may change; the page asks the API again and gives the viewer the new coefficients
  function errorControl(p) {
    if (p.errCtl) { p.errCtl.hidden = !derr; if (derr) p.errCtl.querySelector('input').value = derr.dd_px; return; }
    if (!derr) return;
    const id = `${idPrefix}dd-${p.idn}`;
    const input = el('input', { type: 'number', min: 0.001, max: 64, step: 0.005, value: derr.dd_px, id, class: 'vw-num', 'data-k': 'dd' });
    const status = el('output', { class: 'vw-dd-status', text: derr.label });
    p.errCtl = el('div', { class: 'vw-range vw-err-ctl' }, el('label', { for: id, text: 'Disparity error' }), input, el('span', {}, 'px ', status));
    p.fold.append(p.errCtl);
    input.addEventListener('change', async () => {
      const v = +input.value;
      if (!(v > 0) || !derr || !derr.onDd) { input.value = derr ? derr.dd_px : ''; return; }
      try { await derr.onDd(v); } catch (e) { status.textContent = e.message; input.value = derr.dd_px; }
    });
  }

  // the legend of `depthScale`, on the frame: a bar spaced by 1 / distance in the colours the frame uses, hatched beyond each limit, ticks at round distances
  function paintScaleLegend(p) {
    if (p.scale) p.scale.remove();
    p.scale = null;
    if (!dscale) return;
    const { nearMm, farMm, k0, span } = dscale, k1 = 1 / nearMm;
    const at = (mm) => (k1 - 1 / mm) / span;   // 0 at the near limit, 1 at the far one
    const stops = [];
    for (let i = 0; i <= 8; i++) { const c = lut[Math.round((i / 8) * 255)]; stops.push(`rgb(${c & 255} ${(c >> 8) & 255} ${(c >> 16) & 255}) ${(i / 8) * 100}%`); }
    const bar = el('span', { class: 'vw-scale-bar' });
    bar.style.background = `linear-gradient(to right, ${stops.join(', ')})`;
    const ticks = [];
    let last = -1;
    for (const z of [0.1, 0.2, 0.5, 1, 2, 4, 8, 12, 16, 20, 30, 50]) {
      const t = farMm === null ? 1 - dscale.near_m / z : at(z * 1000);
      if (t < 0.15 || t > (farMm === null ? 0.7 : 0.8) || t - last < 0.1) continue;   // clear of the end labels
      const tick = el('span', { class: 'vw-scale-tick', 'data-z': String(z), text: String(z) });
      tick.style.left = `${t * 100}%`;
      ticks.push(tick);
      last = t;
    }
    const nearLbl = el('span', { class: 'vw-scale-end vw-scale-near', 'data-k': 'near', text: `${dscale.near_m} m` });
    const farLbl = el('span', { class: 'vw-scale-end vw-scale-far', 'data-k': 'far', text: farMm === null ? 'no far limit' : `${dscale.far_m} m` });
    const cap = (why) => el('span', { class: 'vw-scale-cap vw-scale-hatch', title: why });
    p.scale = el('div', { class: 'vw-scale', 'data-near': String(dscale.near_m), 'data-far': farMm === null ? 'none' : String(dscale.far_m), role: 'img',
      'aria-label': `Depth colours spaced by 1 over distance, from ${dscale.near_m} m${farMm === null ? ' outward' : ` to ${dscale.far_m} m`}; nearer${farMm === null ? '' : ' and farther'} is shaded` },
      cap(`nearer than ${dscale.near_m} m: shaded, no reading`), el('span', { class: 'vw-scale-track' }, bar, ...ticks, nearLbl, farLbl),
      ...(farMm === null ? [] : [cap(`beyond ${dscale.far_m} m: shaded, no reading`)]));
    p.wrap.append(p.scale);
  }

  function setDepthScale(o) {
    dscale = normScale(o);
    for (const p of panels.values()) if (p.kind === 'depth') { paintScaleLegend(p); if (p.last) paintDepth(p, p.last); if (cloud) updateCloud(p); }
    paintHeld();
  }

  // ---- `ruler` (opt-in): two clicks on a colour image give the page the two points in the image's own pixels and the image's size; a line with a cross at each end is drawn over the image.
  // The page does the rest (the API computes from the points); a third click starts again. The overlay is one SVG in the image's own coordinates, so a resize needs no redraw.
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const svgEl = (tag, attrs) => { const n = document.createElementNS(SVG_NS, tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };
  function paintRuler(p) {
    const w = p.canvas.width, h = p.canvas.height, a = Math.max(w, h) * 0.02, pts = ruler.points;
    p.ruler.svg.setAttribute('viewBox', `0 0 ${w} ${h}`);
    p.ruler.svg.replaceChildren(...(pts.length === 2 ? [svgEl('line', { x1: pts[0].x, y1: pts[0].y, x2: pts[1].x, y2: pts[1].y })] : []),
      ...pts.map(({ x, y }) => svgEl('path', { d: `M${x - a} ${y}H${x + a}M${x} ${y - a}V${y + a}` })));
  }
  function rulerFor(p) {
    if (!ruler) {
      if (p.ruler) { p.canvas.removeEventListener('click', p.ruler.click); p.ruler.svg.remove(); p.stage.removeAttribute('data-ruler'); p.ruler = null; }
      return;
    }
    if (!p.ruler) {
      const svg = svgEl('svg', { class: 'vw-rulerov', 'aria-hidden': 'true', preserveAspectRatio: 'none' });
      const click = (e) => {
        if (!ruler) return;
        const r = p.canvas.getBoundingClientRect(), w = p.canvas.width, h = p.canvas.height;
        if (ruler.points.length >= 2) ruler.points = [];
        ruler.points.push({ x: Math.min(w, Math.max(0, ((e.clientX - r.left) / r.width) * w)), y: Math.min(h, Math.max(0, ((e.clientY - r.top) / r.height) * h)) });
        paintRuler(p);
        if (ruler.points.length === 2) {
          const [a, b] = ruler.points;
          ruler.onPoints({ x1: a.x, y1: a.y, x2: b.x, y2: b.y, width: w, height: h });
        }
      };
      p.canvas.addEventListener('click', click);
      p.stage.append(svg);
      p.stage.dataset.ruler = 'on';
      p.ruler = { svg, click };
    }
    paintRuler(p);
  }
  function setRuler(o) {
    ruler = o && typeof o.onPoints === 'function' ? { onPoints: o.onPoints, points: [] } : null;
    for (const p of panels.values()) if (p.kind === 'colour') rulerFor(p);
  }

  function setScanView(o) {
    scanView = normScanView(o);
    for (const p of panels.values()) if (p.kind === 'scan' && p.last) paintScan(p, p.last);
  }

  function setDepthError(o) {
    derr = normError(o);
    for (const p of panels.values()) if (p.kind === 'depth') { errorControl(p); p.readout.replaceChildren(); }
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
    const sec = panelShell(topic, `Colour ${topic}`, 'colour');
    const canvas = el('canvas', { class: 'vw-canvas', role: 'img', 'aria-label': `Colour image from ${topic}` });
    const stage = el('div', { class: 'vw-stage' }, canvas);
    sec.append(stage);
    const p = { kind: 'colour', topic, canvas, ctx: canvas.getContext('2d'), shown: false, sec, stage, overlay: null };
    if (det.advertised && isColourImage(p) && topic.startsWith(det.prefix)) overlayFor(p);
    if (extras) { resizeWatch.observe(stage); if (ov.grid) gridFor(p); }
    if (ruler) rulerFor(p);
    if (footprint) footprintFor(p);
    return p;
  }

  // ---- `pixelFootprint` (opt-in): hovering a colour image reads the patch of scene one pixel covers there. The depth under the pointer (the depth image sampled at the same place in the picture, so
  // exact where the depth is aligned to the colour camera) gives the distance; where it has none, or there is no depth stream, the page's own fallback distance does, and the line says which.
  function footprintFor(p) {
    if (!footprint) {
      if (p.fp) { p.canvas.removeEventListener('pointermove', p.fp.move); p.canvas.removeEventListener('pointerleave', p.fp.leave); p.fp.readout.remove(); p.fp = null; }
      return;
    }
    if (p.fp) return;
    const readout = el('output', { class: 'vw-readout vw-fp', 'data-readout': 'footprint', text: bare ? '' : ' ' });
    (bare ? p.stage : p.sec).append(readout);
    const move = (e) => {
      if (!footprint || !p.canvas.width) return;
      const r = p.canvas.getBoundingClientRect(), { x, y } = pixelAt(p, e);
      if (bare) {   // the chip goes to the corner farthest from the pointer, as the depth readout's does
        readout.dataset.corner = `${e.clientY - r.top < r.height / 2 ? 'b' : 't'}${e.clientX - r.left < r.width / 2 ? 'r' : 'l'}`;
      }
      const d = depthPanel && depthPanel.last;
      let mm = 0;
      if (d) {
        const dx = Math.min(d.m.width - 1, Math.floor(((x + 0.5) / p.canvas.width) * d.m.width)), dy = Math.min(d.m.height - 1, Math.floor(((y + 0.5) / p.canvas.height) * d.m.height));
        mm = d.samples.u16[dy * d.samples.stride + dx];
      }
      const lines = [el('span', { class: 'vw-rd-xy', text: `x ${x}, y ${y}` })];
      if (mm > 0) lines.push(el('span', { class: 'vw-rd-line', 'data-k': 'footprint', 'data-source': 'depth', text: `this pixel covers ${fmtLen(footprint.mmPerM * (mm / 1000))} at ${(mm / 1000).toFixed(2)} m` }),
        el('span', { class: 'vw-rd-line vw-rd-dd', text: 'depth under the cursor, measured' }));
      else if (footprint.fallbackM) lines.push(el('span', { class: 'vw-rd-line', 'data-k': 'footprint', 'data-source': 'set', text: `this pixel covers ${fmtLen(footprint.mmPerM * footprint.fallbackM)} at ${footprint.fallbackM.toFixed(2)} m` }),
        el('span', { class: 'vw-rd-line vw-rd-dd', text: `${d ? 'no depth here: ' : 'no depth stream: '}the distance you set, ${footprint.fallbackLabel}` }));
      else lines.push(el('span', { class: 'vw-rd-line', 'data-k': 'footprint', 'data-source': 'none', text: 'no depth here and no distance set' }));
      if (footprint.fText) lines.push(el('span', { class: 'vw-rd-line vw-rd-dd', text: `${footprint.fText} ${footprint.fLabel}`.trim() }));
      readout.replaceChildren(...lines);
    };
    const leave = () => { if (bare) readout.replaceChildren(); };
    p.canvas.addEventListener('pointermove', move);
    p.canvas.addEventListener('pointerleave', leave);
    p.fp = { readout, move, leave };
  }
  function setPixelFootprint(o) {
    footprint = normFootprint(o);
    for (const p of panels.values()) if (p.kind === 'colour') footprintFor(p);
  }

  // ---- a 2D scan (foxglove.LaserScan): the points around the sensor, top down, x forward (up the page) and y left (REP-103), with rings to read the range from.
  // The channel's metadata gives the range limits (scan.range_min_m, scan.range_max_m: the message has no field for them), which bound the "View range" control;
  // the scan's special values are REP-117's (+inf beyond the maximum, -inf nearer than the minimum, NaN invalid) and are counted in the readout, not drawn.
  let scanPanels = 0;
  function scanPanelFor(topic, metadata) {
    const sec = panelShell(topic, `Scan ${topic}`, 'scan');
    const canvas = el('canvas', { class: 'vw-canvas vw-scan', width: SCAN_PX, height: SCAN_PX, role: 'img', 'aria-label': `2D scan from ${topic}` });
    const readout = el('output', { class: 'vw-readout', role: 'status', text: ' ' });
    const max = Number(metadata['scan.range_max_m']), min = Number(metadata['scan.range_min_m']);
    const top = Number.isFinite(max) && max > 0 ? Math.ceil(max) : 20;
    const id = idPrefix + 'scan-view-' + scanPanels++;
    const input = el('input', { type: 'range', min: 0.5, max: top, step: 0.5, value: Math.min(2, top), id });
    const out = el('output', { for: id, text: `${input.value} m` });
    sec.append(el('div', { class: 'vw-stage' }, canvas), readout, el('div', { class: 'vw-range' }, el('label', { for: id, text: 'View range' }), input, out));
    const p = { kind: 'scan', topic, canvas, ctx: canvas.getContext('2d'), readout, input, out, sec, last: null, fitted: false, min: Number.isFinite(min) ? min : null, max: Number.isFinite(max) ? max : null };
    input.addEventListener('input', () => { p.fitted = true; out.textContent = `${input.value} m`; if (p.last) paintScan(p, p.last); });
    return p;
  }

  // the spacing of the rings: the largest of the steps that leaves at least three rings in view
  const ringStep = (view) => [...SCAN_STEPS_M].reverse().find((s) => view / s >= 3) ?? SCAN_STEPS_M[0];

  // the blind range at a 0.25 m view, in a box at the canvas's lower left: the circle of the blind range's true size, rings at 0.1 and 0.2 m, the two labels. Returns the box.
  function paintScanInset(ctx, blindM, css) {
    const S = SCAN_INSET_PX, x0 = 8, y0 = SCAN_PX - 8 - S, cx = x0 + S / 2, cy = y0 + S / 2, k = S / 2 / SCAN_INSET_VIEW_M;
    const err = css.getPropertyValue('--status-error').trim() || 'GrayText', line = css.getPropertyValue('--line-strong').trim() || 'GrayText', text = css.getPropertyValue('--text-2').trim() || 'CanvasText';
    ctx.fillStyle = css.getPropertyValue('--surface-2').trim() || 'Canvas';
    const box = () => { ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x0 + S, y0); ctx.lineTo(x0 + S, y0 + S); ctx.lineTo(x0, y0 + S); ctx.closePath(); };   // a path, as everything on this canvas: never a fillRect
    box();
    ctx.fill();
    ctx.strokeStyle = line;
    ctx.beginPath();
    for (const r of [0.1, 0.2]) { ctx.moveTo(cx + r * k, cy); ctx.arc(cx, cy, r * k, 0, 2 * Math.PI); }
    ctx.stroke();
    ctx.strokeStyle = err;
    ctx.fillStyle = css.getPropertyValue('--status-error-soft').trim() || 'GrayText';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(cx, cy, Math.min(blindM * k, S / 2 - 2), 0, 2 * Math.PI);
    ctx.fill();
    ctx.stroke();
    box();
    ctx.strokeStyle = err;
    ctx.stroke();
    ctx.lineWidth = 1;
    ctx.fillStyle = text;
    ctx.font = '14px ui-monospace, monospace';
    ctx.textBaseline = 'top';
    ctx.fillText(`${SCAN_INSET_VIEW_M} m view`, x0 + 5, y0 + 4);
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'center';
    ctx.fillText(`${+(blindM * 100).toPrecision(2)} cm`, cx, cy + Math.min(blindM * k, S / 2 - 2) + 12);
    ctx.textAlign = 'start';
    return { x: x0, y: y0, w: S, h: S };
  }

  function paintScan(p, m) {
    const ranges = m.ranges || [], n = ranges.length;
    const start = m.start_angle ?? m.startAngle ?? 0, end = m.end_angle ?? m.endAngle ?? 0, step = n > 1 ? (end - start) / (n - 1) : 0;
    let far = 0;
    for (let i = 0; i < n; i++) if (Number.isFinite(ranges[i]) && ranges[i] > far) far = ranges[i];
    if (!p.fitted && far > 0) {   // the first scan with a reading sets the view to the next half metre out; the control is the page's after that
      p.input.value = Math.max(+p.input.min, Math.min(+p.input.max, Math.ceil(far * 2) / 2));
      p.out.textContent = `${p.input.value} m`;
      p.fitted = true;
    }
    const view = +p.input.value, ctx = p.ctx, c = SCAN_PX / 2, k = (c - SCAN_MARGIN_PX) / view;
    const css = getComputedStyle(document.documentElement), ink = css.getPropertyValue('--accent').trim() || 'Highlight', line = css.getPropertyValue('--line-strong').trim() || 'GrayText',
      text = css.getPropertyValue('--text-2').trim() || 'CanvasText';
    ctx.clearRect(0, 0, SCAN_PX, SCAN_PX);
    const rings = [], s = ringStep(view);
    for (let r = s; r <= view + 1e-9; r += s) rings.push(+r.toFixed(3));
    ctx.lineWidth = 1;
    ctx.strokeStyle = line;
    ctx.beginPath();
    for (const r of rings) { ctx.moveTo(c + r * k, c); ctx.arc(c, c, r * k, 0, 2 * Math.PI); }
    ctx.moveTo(c, c - view * k); ctx.lineTo(c, c + view * k); ctx.moveTo(c - view * k, c); ctx.lineTo(c + view * k, c);   // the sensor's x (up) and y axes
    ctx.stroke();
    ctx.fillStyle = text;
    ctx.font = '18px ui-monospace, monospace';
    ctx.textBaseline = 'bottom';
    const sv = scanView, ringLabels = rings.map((r) => (sv && sv.rings ? `${r} m \u00b7 ${fmtGap(sv.gap * r)}` : `${r} m`));
    rings.forEach((r, i) => ctx.fillText(ringLabels[i], c + 4, c - r * k - 2));
    let blind = null;
    if (sv && sv.blind) {   // the dead circle at its true radius, 3 px at least so it can be seen; the inset shows it at a 0.25 m view
      blind = { radius_px: Math.max(SCAN_BLIND_MIN_PX, sv.blindM * k), inset: true, inset_view_m: SCAN_INSET_VIEW_M };
      ctx.fillStyle = css.getPropertyValue('--status-error-soft').trim() || 'GrayText';
      ctx.strokeStyle = css.getPropertyValue('--status-error').trim() || 'GrayText';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(c, c, blind.radius_px, 0, 2 * Math.PI);
      ctx.fill();
      ctx.stroke();
      ctx.lineWidth = 1;
    }
    ctx.fillStyle = ink;
    ctx.beginPath();
    const barsOn = sv && (sv.alongBar || sv.spacingBar), alongPath = barsOn && sv.alongBar ? new Path2D() : null, spacingPath = barsOn && sv.spacingBar ? new Path2D() : null;
    let drawn = 0, outside = 0, beyond = 0, near = 0, invalid = 0, bars = 0;
    for (let i = 0; i < n; i++) {
      const r = ranges[i];
      if (Number.isNaN(r)) { invalid++; continue; }
      if (r === Infinity) { beyond++; continue; }
      if (r === -Infinity) { near++; continue; }
      if (r > view) { outside++; continue; }
      const a = start + i * step;
      const px = c - r * Math.sin(a) * k, py = c - r * Math.cos(a) * k;
      ctx.rect(px - 2, py - 2, 4, 4);   // x forward is up the page, y left is left: the point is (c - y k, c - x k)
      drawn++;
      if (barsOn) {   // along the beam is the ray's own direction (-sin a, -cos a), across it (cos a, -sin a); a bar is its half length each side of the point (the across bar is the spacing between samples, centred on the point)
        const ux = -Math.sin(a), uy = -Math.cos(a);
        if (alongPath) { const l = (sv.along / 1000) * k; alongPath.moveTo(px - ux * l, py - uy * l); alongPath.lineTo(px + ux * l, py + uy * l); }
        if (spacingPath) { const h = ((sv.gap * r) / 2 / 1000) * k; spacingPath.moveTo(px - uy * h, py + ux * h); spacingPath.lineTo(px + uy * h, py - ux * h); }
        bars++;
      }
    }
    if (barsOn) {
      ctx.lineWidth = 2;
      if (alongPath) { ctx.strokeStyle = css.getPropertyValue('--data-plan').trim() || 'GrayText'; ctx.stroke(alongPath); }
      if (spacingPath) { ctx.strokeStyle = css.getPropertyValue('--data-obstacle').trim() || 'GrayText'; ctx.stroke(spacingPath); }
      ctx.lineWidth = 1;
    }
    ctx.fill();
    ctx.beginPath();   // the sensor itself, pointing at x
    ctx.moveTo(c, c - 12); ctx.lineTo(c - 8, c + 8); ctx.lineTo(c + 8, c + 8); ctx.closePath();
    ctx.fill();
    if (blind) blind.box = paintScanInset(ctx, sv.blindM, css);
    p.readout.textContent = `${n} beams: ${drawn} drawn, ${outside} past the view, ${beyond} beyond the maximum, ${near} nearer than the minimum, ${invalid} invalid`
      + (p.max !== null ? `; limits ${p.min ?? '-'} to ${p.max} m` : '') + (sv && sv.rings ? `; ring gaps are between neighbouring points${sv.label ? `, from ${sv.label}` : ''}` : '');
    p.last = m;
    counters.scanDraws++;
    debug.scan = { topic: p.topic, beams: n, drawn, outside, beyond, near, invalid, view, rings, ringLabels, blind, bars, barKinds: [...(alongPath ? ['along'] : []), ...(spacingPath ? ['spacing'] : [])],
      min: p.min, max: p.max, start, end };
  }

  // ---- the IMU (outpost.Imu, ROS's Imu with the magnetic field beside it): two rolling plots of the device's own clock, the turn rate and the acceleration, three axes each,
  // the last IMU_WINDOW_S seconds up to the newest sample; below them the current values with their units, the magnetic field and the orientation when the device gives them.
  // The plots are scaled to the largest value in the window, rounded up to 1, 2 or 5 times a power of ten (never below the floor of the plot), so a still phone's noise is visible
  // and gravity's 9.8 does not crush a plot of the others. The x axis of the plots is time: the newest sample is at the right edge.
  const IMU_PLOTS = [
    { key: 'turn', title: 'Turn rate', unit: 'rad/s', floor: 0.1, cols: [1, 2, 3] },
    { key: 'accel', title: 'Acceleration', unit: 'm/s²', floor: 1, cols: [4, 5, 6] },
  ];
  const IMU_NOT_GIVEN = 'not given';

  function imuPanelFor(topic) {
    const sec = panelShell(topic, `IMU ${topic}`, 'imu');
    const plots = IMU_PLOTS.map((d) => {
      const canvas = el('canvas', { class: 'vw-canvas vw-plot', width: 320, height: IMU_H, role: 'img', 'data-plot': d.key, 'aria-label': `${d.title} from ${topic}, the last ${IMU_WINDOW_S} seconds` });
      canvas.style.height = `${IMU_H}px`;   // fixed, so drawing at another width (or device pixel ratio) never changes the layout
      return { ...d, canvas, ctx: canvas.getContext('2d') };
    });
    const rows = {};
    const rowsEl = el('div', { class: 'vw-imu-rows' });
    for (const k of ['turn', 'accel', 'mag', 'orientation', 'frame']) { rows[k] = el('div', { class: 'vw-stat', 'data-k': k, text: ' ' }); rowsEl.append(rows[k]); }
    sec.append(...plots.map((pl) => el('div', { class: 'vw-stage' }, pl.canvas)), rowsEl);
    const p = { kind: 'imu', topic, sec, plots, rows, samples: [], last: null };
    // a panel that changes width (the window, the grid's columns) is drawn again at its new size: a paused or recorded source sends no message to do it
    if (typeof ResizeObserver === 'function') new ResizeObserver(() => { if (p.last) paintImu(p); }).observe(sec);
    return p;
  }

  // 1, 2 or 5 times a power of ten that is not below v (and not below the floor)
  const niceCeil = (v, floor) => {
    const x = Math.max(v, floor), e = 10 ** Math.floor(Math.log10(x));
    return [1, 2, 5, 10].map((k) => k * e).find((s) => s >= x * (1 - 1e-9));
  };

  // the device's clock in seconds from a header or a timestamp; a message without one is stamped by the page's own clock
  const stampS = (s) => (s ? Number(s.sec ?? s.seconds ?? 0) + Number(s.nsec ?? s.nanos ?? 0) / 1e9 : NaN);

  // ROS's roll, pitch and yaw (REP-103: x forward, y left, z up, extrinsic about x, y, z in that order), in degrees, from a unit quaternion
  function rollPitchYaw({ x, y, z, w }) {
    const deg = 180 / Math.PI;
    return {
      roll: Math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y)) * deg,
      pitch: Math.asin(Math.max(-1, Math.min(1, 2 * (w * y - z * x)))) * deg,
      yaw: Math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z)) * deg,
    };
  }

  const triple = (v, d) => `x ${num(v.x, d)}, y ${num(v.y, d)}, z ${num(v.z, d)}`;

  function paintPlot(pl, samples, css) {
    const { ctx, canvas } = pl, dpr = window.devicePixelRatio || 1;
    const W = Math.max(240, Math.round((canvas.clientWidth || 320) * dpr)), H = Math.round(IMU_H * dpr);
    if (canvas.width !== W) canvas.width = W;   // setting it clears the canvas; the draw below is the whole plot
    if (canvas.height !== H) canvas.height = H;
    const t1 = samples[samples.length - 1][0], t0 = t1 - IMU_WINDOW_S, mid = H / 2;
    const fontPx = Math.round((parseFloat(getComputedStyle(canvas).fontSize) || 14) * dpr), top = Math.round(fontPx * 1.6);   // the legend's row is above the +scale line
    let peak = 0;
    for (const s of samples) for (const c of pl.cols) peak = Math.max(peak, Math.abs(s[c]));
    const scale = niceCeil(peak, pl.floor), k = (mid - top) / scale;
    const line = css.getPropertyValue('--line-strong').trim() || 'GrayText', text = css.getPropertyValue('--text-2').trim() || 'CanvasText';
    ctx.clearRect(0, 0, W, H);
    ctx.lineWidth = dpr;
    ctx.strokeStyle = line;
    ctx.beginPath();
    for (const v of [-scale, 0, scale]) { ctx.moveTo(0, mid - v * k); ctx.lineTo(W, mid - v * k); }
    ctx.stroke();
    ctx.fillStyle = text;
    ctx.font = `${fontPx}px ui-monospace, monospace`;
    ctx.textBaseline = 'top';
    ctx.fillText(`+${scale} ${pl.unit}`, 4 * dpr, mid - scale * k + 2 * dpr);
    ctx.textBaseline = 'bottom';
    ctx.fillText(`-${scale} ${pl.unit}`, 4 * dpr, mid + scale * k - 2 * dpr);
    ctx.lineWidth = 2 * dpr;
    ctx.textBaseline = 'top';
    const step = fontPx * 1.6;   // the legend, x y z each in its axis colour, in the top right corner
    pl.cols.forEach((c, i) => {
      const colour = css.getPropertyValue(AXIS_TOKENS[i]).trim() || 'CanvasText';
      ctx.strokeStyle = colour;
      ctx.beginPath();
      samples.forEach((s, j) => { const x = ((s[0] - t0) / IMU_WINDOW_S) * W, y = mid - s[c] * k; if (j === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y); });
      ctx.stroke();
      ctx.fillStyle = colour;
      ctx.fillText('xyz'[i], W - step * (pl.cols.length - i) - 2 * dpr, 2 * dpr);
    });
    pl.geometry = { w: W, h: H, top };
    return scale;
  }

  function paintImu(p) {
    const m = p.last, s = p.samples;
    if (!m || !s.length) return;
    const css = getComputedStyle(document.documentElement);
    const scales = p.plots.map((pl) => paintPlot(pl, s, css));
    const plot = p.plots[0].geometry;
    const w = m.angular_velocity, a = m.linear_acceleration, mag = m.magnetic_field_ut, q = m.orientation, cov = m.orientation_covariance || [];
    const orientation = q && cov[0] !== -1 ? rollPitchYaw(q) : null;   // ROS: orientation_covariance[0] = -1 says the orientation is to be ignored
    p.rows.turn.textContent = `turn rate ${triple(w, 3)} rad/s`;
    p.rows.accel.textContent = `acceleration ${triple(a, 3)} m/s²`;
    p.rows.mag.textContent = mag ? `magnetic field ${triple(mag, 1)} µT` : `magnetic field: ${IMU_NOT_GIVEN}`;
    p.rows.orientation.textContent = orientation
      ? `orientation roll ${num(orientation.roll, 1)}, pitch ${num(orientation.pitch, 1)}, yaw ${num(orientation.yaw, 1)} deg`
      : `orientation: ${IMU_NOT_GIVEN}`;
    p.rows.frame.textContent = `frame ${(m.header && m.header.frame_id) || '-'}, ${s.length} samples in ${IMU_WINDOW_S} s`;
    counters.imuDraws++;
    debug.imu = { topic: p.topic, plot, samples: s.length, turn: [w.x, w.y, w.z], accel: [a.x, a.y, a.z], mag: mag ? [mag.x, mag.y, mag.z] : null, orientation, scales,
      frame: m.header && m.header.frame_id, window_s: IMU_WINDOW_S };
  }

  // opt-in `imuHistory`: every sample the device sent for longer, with the orientation when the message has one the device says to use. Taken when the message arrives, not when it is drawn: a frame
  // draws the newest message of a channel (below), so a history kept by the drawing would hold one sample a frame, a fifth of them on a machine that draws 13 frames a second to the device's 78 samples
  function recordImu(topic, m) {
    const h = imuHistoryOf.get(topic) || imuHistoryOf.set(topic, []).get(topic);
    let t = stampS(m.header && m.header.stamp);
    if (!Number.isFinite(t)) t = performance.now() / 1000;
    const w = m.angular_velocity, a = m.linear_acceleration, q = m.orientation, cov = m.orientation_covariance || [];
    if (h.length && t < h[h.length - 1][0]) h.length = 0;   // the playhead went back
    h.push(q && cov[0] !== -1 ? [t, w.x, w.y, w.z, a.x, a.y, a.z, q.x, q.y, q.z, q.w] : [t, w.x, w.y, w.z, a.x, a.y, a.z]);
    let cut = 0;
    while (cut < h.length - 1 && (h[cut][0] < t - imuKeepS || h.length - cut > IMU_HISTORY_MAX)) cut++;
    if (cut) h.splice(0, cut);
  }
  const imuHistoryOf = new Map();   // topic: its samples, oldest first
  const imuHistory_ = () => (imuKeepS > 0 ? [...imuHistoryOf.values()][0] || null : null);   // the first imu topic's, as before

  function onImu(p, m) {
    const s = p.samples, last = s[s.length - 1];
    let t = stampS(m.header && m.header.stamp);
    if (!Number.isFinite(t)) t = performance.now() / 1000;
    if (last && t < last[0]) s.length = 0;   // the playhead went back (a seek, a loop): the plot starts again from this sample
    const w = m.angular_velocity, a = m.linear_acceleration;
    s.push([t, w.x, w.y, w.z, a.x, a.y, a.z]);
    let drop = 0;
    while (drop < s.length && s[drop][0] < t - IMU_WINDOW_S) drop++;
    if (drop) s.splice(0, drop);
    p.last = m;
    paintImu(p);
  }

  // ---- a reading (outpost.Reading): what a LEGO sensor gives through its robot's gate, a few named numbers with their units. The panel says the stream's kind, the sensor's own mode word and
  // whether it gave a reading, and each value as the gate gave it (the unit as sent, a text where the gate names one): nothing is converted or smoothed. The viewer keeps the last READING_KEEP
  // readings of each stream for a page that draws more (`readings(topic)`, `onReading(fn)`); the time of one is the driver's receipt of the gate's answer, in seconds, not the sensor's clock.
  const READING_KEEP = 1200;
  const readingListeners = new Set();
  function readingPanelFor(topic) {
    const sec = panelShell(topic, `Reading ${topic}`, 'reading');
    const rows = el('div', { class: 'vw-imu-rows vw-reading-rows', 'data-topic': topic });
    sec.append(rows);
    return { kind: 'reading', topic, sec, rows, history: [], last: null };
  }
  const readingOf = (m) => ({
    t: stampS(m.header && m.header.stamp), kind: m.kind, mode: m.mode || '', valid: Boolean(m.valid),
    values: Object.fromEntries((m.values || []).map((v) => [v.name, { value: v.value, unit: v.unit || null, text: v.text || null }])),
  });
  function paintReading(p) {
    const r = p.last;
    if (!r) return;
    const stat = (k, text) => el('div', { class: 'vw-stat', 'data-k': k, text });
    const named = Object.entries(r.values).map(([name, v]) => stat(name, `${name} ${Number.isInteger(v.value) ? v.value : +v.value.toFixed(3)}${v.unit ? ` ${v.unit}` : ''}${v.text ? ` (${v.text})` : ''}`));
    p.rows.replaceChildren(stat('mode', `${r.kind} · ${r.mode || 'no mode'} · ${r.valid ? 'a reading' : 'no reading'}`), ...named);
  }
  function onReading(p, m) {
    const r = readingOf(m);
    if (!Number.isFinite(r.t)) r.t = performance.now() / 1000;
    const h = p.history, last = h[h.length - 1];
    if (last && r.t < last.t) h.length = 0;   // the playhead went back
    h.push(r);
    if (h.length > READING_KEEP) h.splice(0, h.length - READING_KEEP);
    p.last = r;
    paintReading(p);
    for (const fn of readingListeners) fn(p.topic, r);
  }

  // ---- the pose (foxglove.PoseInFrame): a top-down trail of the device's position in its own world frame. ARKit's world frame is y up (apps/phone/WIRE.md), so the floor plan is
  // x and z: x to the right of the page and z down it, and a camera that looks along -z at the session's start looks up the page. The heading is the camera's viewing direction
  // (its -z axis) projected on that plane, in degrees from -z, clockwise seen from above. The message has no tracking state; the channel's metadata says which states exist and that
  // only `normal` poses are published (the operator's decision, ADR-0042's amendment of 2026-12-20), so a silent channel is "no pose", never a stale one drawn as current.
  const NO_POSE = 'no pose: tracking not normal or no data';
  const trackingText = (md) => {
    const states = (md['tracking.states'] || '').split(',').filter(Boolean), only = md['tracking.published'];
    if (!states.length && !only) return 'tracking: the channel names no states';
    return `tracking states: ${states.join(', ') || '-'}; ${only ? `only ${only} poses are published, a pose in any other state is counted and withheld` : 'the channel does not say which are published'}`;
  };

  function posePanelFor(topic, metadata) {
    const sec = panelShell(topic, `Pose ${topic}`, 'pose');
    const canvas = el('canvas', { class: 'vw-canvas vw-plot vw-pose', width: POSE_PX, height: POSE_PX, role: 'img', 'aria-label': `Top-down trail of the pose from ${topic}` });
    const status = el('output', { class: 'vw-readout', role: 'status', 'data-k': 'status', text: NO_POSE });
    const rows = { position: el('div', { class: 'vw-stat', 'data-k': 'position', text: ' ' }), frame: el('div', { class: 'vw-stat', 'data-k': 'frame', text: ' ' }),
      tracking: el('div', { class: 'vw-stat', 'data-k': 'tracking', text: trackingText(metadata) }) };
    sec.append(el('div', { class: 'vw-stage' }, canvas), status, rows.position, rows.frame, rows.tracking);
    return { kind: 'pose', topic, sec, canvas, ctx: canvas.getContext('2d'), status, rows, trail: [], last: null, at: 0, t: -Infinity, view: null };
  }

  // no pose yet, or none for POSE_STALE_MS while the source is running; a paused recording has nothing arriving, which is not a loss of tracking
  const poseStale = (p) => !p.last || ((!isRecorded || (player && player.playing)) && performance.now() - p.at > POSE_STALE_MS);
  function paintPoseStatus(p) {
    const stale = poseStale(p);
    p.status.textContent = stale ? NO_POSE : 'pose: tracking normal (only normal poses are published)';
    p.status.dataset.stale = String(stale);
    if (debug.pose && debug.pose.topic === p.topic) debug.pose.stale = stale;
  }

  function paintPose(p) {
    const m = p.last;
    if (!m) { paintPoseStatus(p); return; }
    const pos = m.pose.position, q = m.pose.orientation;
    const fx = -2 * (q.x * q.z + q.w * q.y), fz = -(1 - 2 * (q.x * q.x + q.y * q.y)), fn = Math.hypot(fx, fz);
    const heading = fn > 1e-6 ? Math.atan2(fx, -fz) * 180 / Math.PI : null;
    let x0 = 0, x1 = 0, z0 = 0, z1 = 0;   // the bounds of the trail and the session's origin
    for (const [x, z] of p.trail) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); z0 = Math.min(z0, z); z1 = Math.max(z1, z); }
    const half = Math.max(0.5, Math.max(x1 - x0, z1 - z0) / 2 * 1.15), cx = (x0 + x1) / 2, cz = (z0 + z1) / 2;
    const c = POSE_PX / 2, k = (c - POSE_MARGIN_PX) / half, sx = (x) => c + (x - cx) * k, sz = (z) => c + (z - cz) * k;
    const css = getComputedStyle(document.documentElement), ink = css.getPropertyValue('--accent').trim() || 'Highlight', here = css.getPropertyValue('--data-plan').trim() || 'Highlight',
      line = css.getPropertyValue('--line-strong').trim() || 'GrayText', text = css.getPropertyValue('--text-2').trim() || 'CanvasText';
    const ctx = p.ctx, step = ringStep(2 * half), edge = c - POSE_MARGIN_PX;
    ctx.clearRect(0, 0, POSE_PX, POSE_PX);
    ctx.lineWidth = 1;
    ctx.strokeStyle = line;
    ctx.beginPath();
    const gx = [], gz = [];
    for (let v = Math.ceil((cx - half) / step) * step; v <= cx + half + 1e-9; v += step) gx.push(+v.toFixed(3));
    for (let v = Math.ceil((cz - half) / step) * step; v <= cz + half + 1e-9; v += step) gz.push(+v.toFixed(3));
    for (const v of gx) { ctx.moveTo(sx(v), c - edge); ctx.lineTo(sx(v), c + edge); }
    for (const v of gz) { ctx.moveTo(c - edge, sz(v)); ctx.lineTo(c + edge, sz(v)); }
    ctx.stroke();
    ctx.fillStyle = text;
    ctx.font = '16px ui-monospace, monospace';
    ctx.textBaseline = 'top';
    for (const v of gx) ctx.fillText(`${v}`, sx(v) + 3, c + edge + 4);
    ctx.textBaseline = 'middle';
    for (const v of gz) ctx.fillText(`${v}`, 2, sz(v) - 8);
    ctx.lineWidth = 2;
    ctx.strokeStyle = ink;
    ctx.beginPath();
    p.trail.forEach(([x, z], i) => { if (i === 0) ctx.moveTo(sx(x), sz(z)); else ctx.lineTo(sx(x), sz(z)); });
    ctx.stroke();
    ctx.strokeStyle = text;
    ctx.beginPath();   // the session's origin
    ctx.moveTo(sx(0) - 6, sz(0)); ctx.lineTo(sx(0) + 6, sz(0)); ctx.moveTo(sx(0), sz(0) - 6); ctx.lineTo(sx(0), sz(0) + 6);
    ctx.stroke();
    const px = sx(pos.x), pz = sz(pos.z);
    ctx.fillStyle = here;
    ctx.strokeStyle = here;
    ctx.beginPath();
    ctx.arc(px, pz, 6, 0, 2 * Math.PI);
    ctx.fill();
    if (heading !== null) {   // the heading: an arrow from the position along the camera's viewing direction
      const ux = fx / fn, uz = fz / fn, L = 34;
      ctx.beginPath();
      ctx.moveTo(px, pz); ctx.lineTo(px + ux * L, pz + uz * L);
      const tx = px + ux * L, tz = pz + uz * L;
      for (const s of [1, -1]) { ctx.moveTo(tx, tz); ctx.lineTo(tx - 12 * (ux * 0.8 - s * uz * 0.5), tz - 12 * (uz * 0.8 + s * ux * 0.5)); }
      ctx.stroke();
    }
    p.rows.position.textContent = `position x ${num(pos.x, 2)}, y ${num(pos.y, 2)}, z ${num(pos.z, 2)} m, heading ${heading === null ? '-' : `${num(heading, 0)} deg`}`;
    p.rows.frame.textContent = `frame ${m.frame_id || '-'}: x to the right and z down the page, metres from the session's origin (+); ${p.trail.length} positions`;
    counters.poseDraws++;
    debug.pose = { topic: p.topic, points: p.trail.length, position: [pos.x, pos.y, pos.z], heading, frame: m.frame_id, half, center: [cx, cz], grid: { x: gx, z: gz }, stale: false,
      origin: [sx(0), sz(0)], at: [px, pz], from: p.trail.length ? [sx(p.trail[0][0]), sz(p.trail[0][1])] : null, tracking: p.rows.tracking.textContent };
    paintPoseStatus(p);
  }

  function onPose(p, m) {
    let t = stampS(m.timestamp);
    if (!Number.isFinite(t)) t = performance.now() / 1000;
    if (t < p.t) p.trail.length = 0;   // the playhead went back: the trail starts again
    p.t = t;
    p.trail.push([m.pose.position.x, m.pose.position.z]);
    if (p.trail.length > POSE_TRAIL) p.trail.splice(0, p.trail.length - POSE_TRAIL);
    p.last = m;
    p.at = performance.now();
    paintPose(p);
  }

  // ---- detections: one overlay canvas on the colour panel, and the page's own confidence floor. Made only once the source advertises a detections channel.
  function overlayFor(p) {
    if (p.overlay) return p.overlay;
    const canvas = el('canvas', { class: 'vw-overlay', role: 'img', 'aria-label': `Detections over ${p.topic}` });
    p.stage.append(canvas);
    const id = idPrefix + 'det-min';
    const input = el('input', { type: 'range', min: 0, max: 1, step: 0.05, value: det.min, id });
    const out = el('output', { for: id, text: det.min.toFixed(2) });
    const summary = el('output', { class: 'vw-det-summary', role: 'status', text: 'no detections yet' });
    (overlayFold || p.sec).append(el('div', { class: 'vw-range vw-det', 'data-detections': '' }, el('label', { for: id, text: 'Show confidence from' }), input, out), summary);
    input.addEventListener('input', () => { det.min = +input.value; out.textContent = det.min.toFixed(2); drawOverlay(); });
    p.overlay = { canvas, ctx: canvas.getContext('2d'), input, out, summary };
    return p.overlay;
  }

  // a detections annotation draws its confidence from its label's text, "person 0.87 · 1.42 m" (the reader writes that: ImageAnnotations has no field for
  // the number); a label that does not read that way is drawn whatever the floor is
  const LABEL = /^(.+) ([01](?:\.\d+)?)(?: · (\d+(?:\.\d+)?) m)?$/;
  const confidenceOf = (text) => { const m = LABEL.exec(text || ''); return m ? +m[2] : null; };

  // the colour panel the boxes are over: the annotation names no image (a Foxglove panel pairs them by its own setting), so it is the sensor's colour image
  // `detectionHistory` (opt-in): each message's boxes as {label, confidence, distance_m, x0, y0, x1, y1} (the image's pixels), with the arrival time in seconds, for the window asked for
  const boxesOf = (m) => m.points.flatMap((box, i) => {
    if (!box.points || box.points.length < 2) return [];
    const label = m.texts[i] ? m.texts[i].text : '', parsed = LABEL.exec(label);
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;       // a loop, not Math.min(...xs): a polygon of many points must not overflow the call's arguments
    for (const q of box.points) { if (q.x < x0) x0 = q.x; if (q.x > x1) x1 = q.x; if (q.y < y0) y0 = q.y; if (q.y > y1) y1 = q.y; }
    return [{ label: parsed ? parsed[1] : label, confidence: parsed ? +parsed[2] : null, distance_m: parsed && parsed[3] !== undefined ? +parsed[3] : null, x0, y0, x1, y1 }];
  });
  function keepDetections(m) {
    const t = performance.now() / 1000;
    detHistory.push([t, boxesOf(m)]);
    while (detHistory.length > DET_HISTORY_MAX || (detHistory.length && detHistory[0][0] < t - detKeepS)) detHistory.shift();
  }

  const isColourImage = (p) => p.kind === 'colour' && !MODEL_TOPIC.test(p.topic);       // the sensor's colour image: the picture the boxes, the wipe and the calibration belong to, not the network's input
  const overlayPanel = () => { for (const p of panels.values()) if (isColourImage(p) && p.topic.startsWith(det.prefix)) return p; return null; };

  function drawOverlay() {
    const m = det.last;
    const p = m && overlayPanel();
    if (!p || !p.shown) return;   // no image to put the boxes on yet: drawn when it arrives
    const o = overlayFor(p);
    m.drawn = true;
    const dpr = window.devicePixelRatio || 1, r = p.stage.getBoundingClientRect();
    if (extras && !r.width) return;   // the panel is hidden by the view switch: drawn again when it is shown (the stage's resize)
    const w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
    if (o.canvas.width !== w || o.canvas.height !== h) { o.canvas.width = w; o.canvas.height = h; }
    const sx = w / p.canvas.width, sy = h / p.canvas.height;   // the annotation is in the image's pixels
    const css = getComputedStyle(document.documentElement), ink = css.getPropertyValue('--accent').trim() || 'Highlight', on = css.getPropertyValue('--accent-on').trim() || 'HighlightText';
    const ctx = o.ctx;
    ctx.clearRect(0, 0, w, h);
    ctx.lineWidth = 2 * dpr;
    ctx.font = `${Math.round(12 * dpr)}px ui-monospace, monospace`;
    ctx.textBaseline = 'top';
    let shown = 0;
    const shownLabels = [];
    m.points.forEach((box, i) => {
      if (!box.points || box.points.length < 2) return;
      const label = m.texts[i] ? m.texts[i].text : '', c = confidenceOf(label);
      if (c !== null && c < det.min) return;
      shown++;
      shownLabels.push(label);
      const xs = box.points.map((q) => q.x * sx), ys = box.points.map((q) => q.y * sy);
      const x = Math.min(...xs), y = Math.min(...ys);
      ctx.strokeStyle = ink;
      if (ov.boxes) ctx.strokeRect(x, y, Math.max(...xs) - x, Math.max(...ys) - y);
      if (!label || !ov.labels) return;
      const tw = ctx.measureText(label).width + 6 * dpr, th = 16 * dpr, ty = y - th >= 0 ? y - th : y;   // above the box, or inside its top edge at the image's top
      ctx.fillStyle = ink;
      ctx.beginPath(); ctx.rect(x, ty, tw, th); ctx.fill();
      ctx.fillStyle = on;
      ctx.fillText(label, x + 3 * dpr, ty + 2 * dpr);
    });
    counters.overlayDraws++;
    counters.overlayBoxes += shown;
    const sha = det.model['model.sha256'] || null;
    debug.overlay = { total: m.points.length, shown, min: det.min, sha256: sha, labels: shownLabels };
    o.summary.textContent = `${shown} of ${m.points.length} boxes shown` + (sha ? `; model ${det.model['model.name'] || ''} ${sha.slice(0, 12)}` : '; this source does not name the model');
    o.summary.title = sha ? `model sha256 ${sha}` : '';
  }

  // ---- the phone's status (outpost.PhoneStatus, ADR-0042's amendment of 2026-12-20): a card of readouts, no plot. The phone sends it about once a second while any stream runs; a battery,
  // a charging state or a reason it does not give is absent from the message and reads "not given", never a zero. A thermal state of serious or critical is the phone slowing itself down,
  // which is what the card is for, so its row says so (data-level="warn").
  const PHONE_NOT_GIVEN = 'not given';
  const PHONE_WARM = new Set(['serious', 'critical']);
  function phonePanelFor(topic) {
    const sec = panelShell(topic, 'Phone', 'phone');
    const rows = {};
    const rowsEl = el('div', { class: 'vw-phone-rows' });
    for (const k of ['thermal', 'battery', 'charging', 'cpu', 'streams', 'tracking', 'frame']) { rows[k] = el('div', { class: 'vw-stat', 'data-k': k, text: ' ' }); rowsEl.append(rows[k]); }
    sec.append(rowsEl);
    return { kind: 'phone', topic, sec, rows, streamRows: new Map(), last: null };
  }

  function onPhoneStatus(p, m) {
    const s = (m.streams || []).map((x) => ({ name: x.name, rate: x.rateHz ?? x.rate_hz ?? 0, drops: x.drops ?? 0 }));
    const battery = m.battery ?? null, charging = m.charging ?? null, reason = m.reason ?? null;
    const stamp = stampS(m.header && m.header.stamp);
    p.last = m;
    p.rows.thermal.textContent = `thermal state: ${m.thermal}`;
    p.rows.thermal.dataset.level = PHONE_WARM.has(m.thermal) ? 'warn' : 'ok';
    p.rows.battery.textContent = `battery: ${battery === null ? PHONE_NOT_GIVEN : `${Math.round(battery * 100)} %`}`;
    p.rows.charging.textContent = `charging: ${charging === null ? PHONE_NOT_GIVEN : charging ? 'yes' : 'no'}`;
    p.rows.cpu.textContent = `app CPU: ${num(m.cpuPct ?? m.cpu_pct ?? 0)} % of one core`;
    // one row for each stream the phone sends, made when its first status names it and removed when a status no longer does: the rows are the streams, not the messages
    const names = new Set(s.map((x) => x.name));
    for (const [name, row] of p.streamRows) if (!names.has(name)) { row.remove(); p.streamRows.delete(name); }
    for (const x of s) {
      let row = p.streamRows.get(x.name);
      if (!row) { row = el('div', { class: 'vw-stat', 'data-k': `stream-${x.name}` }); p.rows.tracking.before(row); p.streamRows.set(x.name, row); }
      row.textContent = `${x.name}: ${num(x.rate)} Hz, ${x.drops} dropped`;
    }
    p.rows.streams.textContent = s.length ? 'streams the phone sends:' : 'streams the phone sends: none';
    p.rows.tracking.textContent = `tracking: ${m.tracking}${reason ? ` (${reason})` : ''}`;
    p.rows.frame.textContent = `frame ${m.header && m.header.frameId !== undefined ? m.header.frameId : (m.header && m.header.frame_id) || '-'}`;
    debug.phone = { topic: p.topic, thermal: m.thermal, battery, charging, cpu: m.cpuPct ?? m.cpu_pct ?? 0, streams: s.map((x) => x.name), tracking: m.tracking, reason,
      frame: (m.header && (m.header.frameId ?? m.header.frame_id)) || null, time: Number.isFinite(stamp) ? stamp : null };
  }

  // the first time a channel list holds a detections channel the colour panels of that sensor get their overlay and floor control; the channel's metadata names the model
  function noteChannels(list) {
    linkEl.dataset.n = String(list.length);
    // a pose channel's panel is made from its advertisement: it may never get a message (only `normal` poses are published) and must then say so
    for (const pc of list) if (pc.schemaName === 'foxglove.PoseInFrame' && !panels.has(pc.topic)) { panels.set(pc.topic, posePanelFor(pc.topic, pc.metadata || {})); debug.panels.push(pc.topic); }
    const c = list.find((x) => x.schemaName === 'foxglove.ImageAnnotations');
    if (!c || det.advertised) return;
    det.advertised = true;
    det.prefix = c.topic.slice(0, c.topic.lastIndexOf('/') + 1);
    det.model = c.metadata || {};
    for (const p of panels.values()) if (isColourImage(p) && p.topic.startsWith(det.prefix)) overlayFor(p);   // the network's input gets no overlay: one confidence slider, one id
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
    paintSamples(p, last.m.width, last.m.height, last.samples.u16, last.samples.stride);
    counters.depthUploads++;
  }

  // a pixel with no reading (0) is drawn opaque black (WORKSHOP-FROM-THE-VIEWERS R14: holes shown as black), in the same one upload; the ramp has no token for it
  function paintSamples(p, w, h, u16, stride) {
    prepare(p, w, h);
    if (dscale) return paintScaled(p, w, h, u16, stride);
    const { near, far } = range, k = 255 / (far - near), out = p.u32;
    for (let y = 0, o = 0; y < h; y++) {
      for (let x = 0, s = y * stride; x < w; x++, o++, s++) {
        const d = u16[s];
        out[o] = d === 0 ? 0xFF000000 : lut[Math.max(0, Math.min(255, ((d - near) * k) | 0))];
      }
    }
    p.ctx.putImageData(p.img, 0, 0);
  }

  // `depthScale`: the same one pass and one upload, with the colour index from 1 / distance and a hatch for a pixel outside the limits (the Near and Far sliders do not apply)
  function paintScaled(p, w, h, u16, stride) {
    const { nearMm, farMm, k0, span } = dscale, [sa, sb] = shade, out = p.u32;
    for (let y = 0, o = 0; y < h; y++) {
      for (let x = 0, s = y * stride; x < w; x++, o++, s++) {
        const d = u16[s];
        if (d === 0) out[o] = 0xFF000000;
        else if (d < nearMm || (farMm !== null && d > farMm)) out[o] = ((x + y) >> 2) & 1 ? sa : sb;
        else out[o] = lut[Math.max(0, Math.min(255, ((1 - (1 / d - k0) / span) * 255) | 0))];
      }
    }
    p.ctx.putImageData(p.img, 0, 0);
  }

  // a colour frame is a JPEG (foxglove.CompressedImage): the browser decodes it, and it is one drawImage. A frame that arrives while this one decodes
  // replaces the one waiting (the batch is awaited, `latest` holds one per channel), so decodes never queue.
  async function paintColour(p, m) {
    const bitmap = await createImageBitmap(new Blob([m.data], { type: `image/${m.format || 'jpeg'}` }));
    if (destroyed) { bitmap.close(); return; }
    if (p.canvas.width !== bitmap.width || p.canvas.height !== bitmap.height) { p.canvas.width = bitmap.width; p.canvas.height = bitmap.height; if (composed) setAspect(); }
    p.ctx.drawImage(bitmap, 0, 0);
    bitmap.close();
    p.shown = true;
    p.stampS = stampS(m.timestamp);   // the frame's own time on the device's clock (seconds), NaN when it has none
    counters.colorUploads++;
  }

  // ---- the point cloud: one geometry for the life of the panel, updated in place; three.js is loaded when there is something to draw
  async function makeCloud() {
    cloudLoading = true;
    const THREE = await import('three');
    const { OrbitControls } = await import('three/addons/controls/OrbitControls.js');
    if (destroyed) return;
    const sec = panelShell('points', 'Point cloud (from depth and the calibration)', 'points');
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
    applyView();
    if (depthPanel && depthPanel.last) updateCloud(depthPanel);   // a paused recording sends no next frame: the cloud takes the one it has
  }

  function updateCloud(p) {
    if (!cloud || !p.last) return;
    const { m, samples } = p.last, { u16, stride } = samples;
    const calibration = calibrations.get(frameOf(m));   // the depth stream's own, not the colour's
    if (!calibration) return;
    const K = calibration.K, sx = m.width / (calibration.width || m.width), sy = m.height / (calibration.height || m.height);
    const fx = K[0] * sx, fy = K[4] * sy, cx = K[2] * sx, cy = K[5] * sy;
    if (!(fx > 0 && fy > 0)) return;
    const step = Math.max(1, Math.ceil(Math.sqrt((m.width * m.height) / CLOUD_POINTS)));
    const pos = cloud.geometry.attributes.position, col = cloud.geometry.attributes.color;
    const { near, far } = range, k = 255 / (far - near);
    let n = 0, shaded = 0;
    for (let v = 0; v < m.height && n < CLOUD_POINTS; v += step) {
      for (let u = 0; u < m.width && n < CLOUD_POINTS; u += step) {
        const d = u16[v * stride + u];
        if (d === 0) continue;
        const z = d / 1000, i = n * 3;
        // the camera's optical frame (x right, y down, z forward) in three's (x right, y up, looking down -z)
        pos.array[i] = ((u - cx) * z) / fx; pos.array[i + 1] = -((v - cy) * z) / fy; pos.array[i + 2] = -z;
        // with `depthScale` a point outside its limits is the shade's muted grey, as a pixel of the image is hatched: the cloud does not colour a distance the scale says has no reading
        const out = dscale && (d < dscale.nearMm || (dscale.farMm !== null && d > dscale.farMm));
        if (out) shaded++;
        const c = out ? shade[1] : lut[Math.max(0, Math.min(255, (dscale ? (1 - (1 / d - dscale.k0) / dscale.span) * 255 : (d - near) * k) | 0))];
        col.array[i] = c & 255; col.array[i + 1] = (c >> 8) & 255; col.array[i + 2] = (c >> 16) & 255;
        n++;
      }
    }
    cloud.geometry.setDrawRange(0, n);
    pos.needsUpdate = true; col.needsUpdate = true;
    cloud.count = n;
    cloud.shaded = shaded;   // how many of the points are drawn in the shade's grey (`depthScale`)
    counters.cloudUpdates++;
    cloud.redraw.invalidate();
  }

  // ---- the readouts (the `overlays` option): the reader's nearest valid depth pixel and the first, best, box of its detections, drawn as received. A page computes nothing:
  // `min_mm`, `min_x` and `min_y` are the reader's, and the box order is the reader's (highest confidence first); the left, centre or right word is where the received pixel lies
  const readoutRows = new Map();
  function readoutRow(key) {
    let r = readoutRows.get(key);
    if (!r) { r = el('div', { class: 'vw-stat vw-readout-stat', 'data-readout': key }); readoutRows.set(key, r); statsEl.append(r); }
    return r;
  }
  const statsDepth = (s) => {
    const name = depthPanel ? streamOf(depthPanel.topic) : null;
    return (name && s.streams[name]) || Object.values(s.streams).find((v) => v.fill !== undefined) || null;
  };
  function paintNearest(s) {
    const v = statsDepth(s);
    if (!v) return;
    const w = depthPanel ? depthPanel.canvas.width : 0;
    const side = v.min_mm === undefined || !w ? '' : v.min_x < w / 3 ? 'left' : v.min_x < (2 * w) / 3 ? 'centre' : 'right';
    readoutRow('nearest').textContent = v.min_mm === undefined ? 'nearest: no reading' : `nearest ${num(v.min_mm / 1000, 2)} m${side ? `, ${side}` : ''}`;
    drawNearest();
  }
  function paintBest(m) {
    readoutRow('best').textContent = m.texts.length ? `best box ${m.texts[0].text}` : 'best box: none';
  }

  // the nearest pixel's mark: one canvas on the depth stage, a ring and a cross on the received pixel, drawn again on a new stats message, a switch or a resize
  function nearFor(p) {
    if (p.near) return p.near;
    const canvas = el('canvas', { class: 'vw-nearov', 'aria-hidden': 'true' });
    p.wrap.append(canvas);
    p.near = { canvas, ctx: canvas.getContext('2d') };
    return p.near;
  }
  function drawNearest() {
    const p = depthPanel;
    if (!p) return;
    if (!ov.nearest) { if (p.near) p.near.canvas.hidden = true; return; }
    const v = statsMsg && statsDepth(statsMsg), n = nearFor(p);
    const dpr = window.devicePixelRatio || 1, r = p.wrap.getBoundingClientRect();
    n.canvas.hidden = !v || v.min_mm === undefined || !r.width;
    if (n.canvas.hidden) return;
    const w = Math.round(r.width * dpr), h = Math.round(r.height * dpr);
    if (n.canvas.width !== w || n.canvas.height !== h) { n.canvas.width = w; n.canvas.height = h; } else n.ctx.clearRect(0, 0, w, h);
    const x = ((v.min_x + 0.5) / p.canvas.width) * w, y = ((v.min_y + 0.5) / p.canvas.height) * h, rad = 7 * dpr;
    n.ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || 'Highlight';
    n.ctx.lineWidth = 2 * dpr;
    n.ctx.beginPath();
    n.ctx.arc(x, y, rad, 0, 2 * Math.PI);
    n.ctx.moveTo(x - rad * 1.7, y); n.ctx.lineTo(x + rad * 1.7, y);
    n.ctx.moveTo(x, y - rad * 1.7); n.ctx.lineTo(x, y + rad * 1.7);
    n.ctx.stroke();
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
    if (overlaysOn) paintNearest(s);
  }
  const pageRow = el('div', { class: 'vw-stat vw-page-stat', 'aria-label': 'This page' });
  statsEl.append(pageRow);

  // ---- messages: the newest per channel waits for the next animation frame
  function onMessage(channel, payload) {
    counters.received++;
    if (channel.schemaName === 'foxglove.CameraCalibration') {
      waitingCalibrations.push({ channel, payload });
      if (waitingCalibrations.length > 16) waitingCalibrations.shift();
    } else {
      if (latest.has(channel.topic)) counters.replaced++;
      latest.set(channel.topic, { channel, payload });
      if (imuKeepS > 0 && channel.schemaName === 'outpost.Imu') decoderFor(channel).then((decode) => { if (!destroyed) recordImu(channel.topic, decode(payload)); }, () => { /* noted by decoderFor */ });
    }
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
    const batch = [...waitingCalibrations.splice(0), ...latest.values()];
    latest.clear();
    try { await drawBatch(batch); } finally { busy = false; }
    pageRow.textContent = `this page: ${counters.drawn} drawn, ${counters.replaced} dropped (too slow, latest wins)`;
    if ((latest.size || waitingCalibrations.length) && rafId === null && !destroyed) rafId = requestAnimationFrame(frame);
  }

  async function drawBatch(batch) {
    for (const { channel, payload } of batch) {
      let decode;
      try { decode = await decoderFor(channel); } catch { continue; }
      if (destroyed) return;
      let m;
      try { m = decode(payload); } catch (e) { counters.decodeErrors++; notes.set(channel.topic, `decode failed: ${e.message}`); paintNotes(); continue; }
      counters.drawn++;
      try { await handle(channel, m); } catch (e) { counters.decodeErrors++; notes.set(channel.topic, `draw failed: ${e.message}`); paintNotes(); }
    }
  }

  // the stats message on the wire has its streams as a repeated message; the page's readers (and the Workshop's) see them by name, as the reader's own dict has them
  function normalizeStats(m) {
    return { sensor: m.sensor, time_ns: m.time_ns ?? 0, streams: Object.fromEntries((m.streams || []).map(({ name, ...rest }) => [name, rest])), regions: m.regions || [],
      ...(m.fault ? { fault: m.fault } : {}) };
  }

  async function handle(channel, m) {
    const topic = channel.topic;
    switch (channel.schemaName) {
      case 'foxglove.RawImage': {
        if (m.encoding === '16UC1') {
          let p = panels.get(topic);
          if (!p) { p = depthPanelFor(topic); panels.set(topic, p); depthPanel ??= p; debug.panels.push(topic); applyView(); }
          counters.images++;
          p.last = { m, samples: depthSamples(m) };
          paintDepth(p, p.last);
          if (p === depthPanel) {
            if (!cloud && !cloudLoading && calibrations.has(frameOf(m))) makeCloud().catch((e) => { notes.set('points', e.message); paintNotes(); });
            updateCloud(p);
          }
        } else if (!notes.has(topic)) { notes.set(topic, `image encoding ${m.encoding} is not drawn (colour is a CompressedImage)`); paintNotes(); }
        break;
      }
      case 'foxglove.CompressedImage': {
        if (modelPic && MODEL_TOPIC.test(topic)) {   // a page asked (`modelPicture`): the network's input picture is a canvas of its own off the page, no panel; without it the stream is a panel like any image
          if (!notes.has(topic)) { notes.set(topic, 'the network\'s input picture is drawn on the page\'s own canvas (modelPicture), not as a panel'); paintNotes(); }
          const bitmap = await createImageBitmap(new Blob([m.data], { type: `image/${m.format || 'jpeg'}` }));
          if (destroyed) { bitmap.close(); break; }
          if (modelPic.canvas.width !== bitmap.width || modelPic.canvas.height !== bitmap.height) { modelPic.canvas.width = bitmap.width; modelPic.canvas.height = bitmap.height; }
          modelPic.canvas.getContext('2d').drawImage(bitmap, 0, 0);
          bitmap.close();
          modelPic.shown = true;
          counters.modelPictures++;
          break;
        }
        let p = panels.get(topic);
        if (!p) { p = colourPanelFor(topic); panels.set(topic, p); debug.panels.push(topic); applyView(); }
        await paintColour(p, m);
        counters.images++;   // after the decode: an image still decoding is not yet drawn
        if (det.last && !det.last.drawn && p === overlayPanel()) drawOverlay();   // boxes that came before their image
        break;
      }
      case 'foxglove.CameraCalibration':
        calibrations.set(frameOf(m), { K: Array.from(m.K), width: m.width, height: m.height });
        if (depthPanel && !cloud && !cloudLoading && depthPanel.last && calibrations.has(frameOf(depthPanel.last.m))) makeCloud().catch((e) => { notes.set('points', e.message); paintNotes(); });
        break;
      case 'foxglove.LaserScan': {
        let p = panels.get(topic);
        if (!p) { p = scanPanelFor(topic, channel.metadata || {}); panels.set(topic, p); debug.panels.push(topic); }
        counters.scans++;
        paintScan(p, m);
        break;
      }
      case 'outpost.Imu': {
        let p = panels.get(topic);
        if (!p) { p = imuPanelFor(topic); panels.set(topic, p); debug.panels.push(topic); }
        counters.imus++;
        onImu(p, m);
        break;
      }
      case 'outpost.Reading': {
        let p = panels.get(topic);
        if (!p) { p = readingPanelFor(topic); panels.set(topic, p); debug.panels.push(topic); }
        counters.readings++;
        onReading(p, m);
        break;
      }
      case 'foxglove.PoseInFrame': {
        let p = panels.get(topic);
        if (!p) { p = posePanelFor(topic, channel.metadata || {}); panels.set(topic, p); debug.panels.push(topic); }
        counters.poses++;
        onPose(p, m);
        break;
      }
      case 'outpost.PhoneStatus': {
        let p = panels.get(topic);
        if (!p) { p = phonePanelFor(topic); panels.set(topic, p); debug.panels.push(topic); }
        counters.phoneStatuses++;
        onPhoneStatus(p, m);
        break;
      }
      case 'foxglove.ImageAnnotations':
        counters.detections++;
        det.advertised = true;
        det.prefix ??= topic.slice(0, topic.lastIndexOf('/') + 1);
        if (!Object.keys(det.model).length) det.model = channel.metadata || {};
        det.last = m;
        if (detKeepS) keepDetections(m);
        if (overlaysOn) paintBest(m);
        drawOverlay();
        break;
      case 'outpost.SensorStats':
        m = normalizeStats(m);
        statsMsg = m;
        paintStats(m);
        for (const fn of statsListeners) fn(m);
        break;
      default:
        if (!notes.has(topic)) { notes.set(topic, `${channel.schemaName} is not drawn yet`); paintNotes(); }
    }
  }

  // ---- the link, and the theme
  let ui = null;
  const playerCallbacks = {
    onMessage,
    onPosition: () => ui.position(),
    onState: (state, d) => {
      linkEl.dataset.state = state === 'playing' ? 'live' : state === 'error' ? 'closed' : 'recorded';
      linkEl.textContent = state === 'error' ? `could not read the ${source.kind === 'run' ? 'run' : 'recording'}: ${d.message}` : state === 'opening' ? 'opening' : state === 'playing' ? 'playing' : state === 'ended' ? 'ended' : 'recorded';
      if (ui) ui.state(state);
    },
  };
  const client = source.kind === 'recorded'
    ? (player = openRecording(withToken(source.url, source.token), { ...playerCallbacks, onChannels: noteChannels, onMeta: (meta) => { recordedHeader(meta); ui.opened(); } }))
    : source.kind === 'run'
      // the advertisement already says what has no panel, so the list of channels not drawn does not wait for a message a run never fetches for it
      ? (player = openRun(source.api, source.key, { ...playerCallbacks, playhead: source.playhead, drawn: (c) => DRAWN.has(c.schemaName), onRange: () => ui && ui.opened(),
        onChannels: (list) => { noteChannels(list); for (const c of list) if (!DRAWN.has(c.schemaName)) notes.set(c.topic, `${c.schemaName} is not drawn yet`); paintNotes(); },
        onMeta: (info) => { runHeader(info); ui.opened(); } }))
      : connect(source.url, {
      token: source.token,
      onMessage,
      onChannels: noteChannels,
      onState: (state, d) => {
        linkEl.dataset.state = state === 'open' ? 'live' : state;
        linkEl.textContent = state === 'open' ? 'live' : state === 'refused' ? 'the token was refused' : state === 'closed' ? `lost, retrying in ${d.retryMs} ms` : 'connecting';
        if (state === 'closed') counters.reconnects++;
        if (state === 'open') loadHeader();
      },
    });

  if (isRecorded) ui = transportUi();

  // ---- a held depth frame (V6): a copy of the depth frame on show, drawn beside the live one with the live range and theme, one upload each time it is
  // drawn (it is drawn when held, and again when the range or the theme changes: never per live frame). Held in this page only; nothing is written.
  function paintHeld() {
    if (!held) return;
    paintSamples(held, held.width, held.height, held.u16, held.width);
    counters.heldUploads++;
  }

  function hold() {
    const p = depthPanel;
    if (!p || !p.last) return null;
    release();
    const { m, samples } = p.last, w = m.width, h = m.height;
    const u16 = new Uint16Array(w * h);   // contiguous: the message's own buffer is not kept
    for (let y = 0; y < h; y++) u16.set(samples.u16.subarray(y * samples.stride, y * samples.stride + w), y * w);
    const canvas = el('canvas', { class: 'vw-canvas', role: 'img', 'aria-label': `Held depth image from ${p.topic}` });
    const tag = el('span', { class: 'vw-held-tag', text: 'Held' });
    const stage = el('div', { class: 'vw-stage vw-held-stage', 'data-held': '' }, canvas, tag);
    const liveTag = el('span', { class: 'vw-held-tag', text: 'Live' });
    p.wrap.append(liveTag);
    p.pair.append(stage);
    p.pair.dataset.held = '';
    p.sec.dataset.held = '';
    held = { topic: p.topic, width: w, height: h, u16, canvas, ctx: canvas.getContext('2d'), img: null, u32: null, stage, liveTag };
    paintHeld();
    return { topic: p.topic, width: w, height: h };
  }

  function release() {
    if (!held) return;
    held.stage.remove();
    held.liveTag.remove();
    const p = panels.get(held.topic);
    if (p) { delete p.pair.dataset.held; delete p.sec.dataset.held; }
    held = null;
  }

  // ---- the extras. Views: which image panel shows (colour, depth, the cloud), and Wipe and Side by side, which move the two EXISTING stages (the canvases the frames are
  // already drawn on) into one panel, so no frame is uploaded or decoded for them: the switch is layout, never a draw. Overlays: what the colour panel's boxes show; a toggle changes
  // what is drawn on the page and sends nothing anywhere.
  const colourFor = (d) => { let first = null; for (const p of panels.values()) if (isColourImage(p)) { first ??= p; if (d && p.topic.startsWith(d.topic.slice(0, d.topic.lastIndexOf('/') + 1))) return p; } return first; };
  const firstColour = () => colourFor(null);
  const available = (v) => v === 'colour' ? !!firstColour() : v === 'depth' ? !!depthPanel : v === 'cloud' ? !!cloud : !!(depthPanel && colourFor(depthPanel));
  const effectiveView = () => (wanted && available(wanted) ? wanted : ['colour', 'depth', 'cloud'].find(available) || 'colour');

  function setAspect() {
    const c = composed && composed.colour.canvas;
    if (c && c.width && c.height) composed.stage.style.setProperty('--vw-aspect', `${c.width} / ${c.height}`);
  }
  function setWipe(pct) {
    wipePct = Math.max(0, Math.min(100, +pct));
    if (!composed) return;
    composed.stage.style.setProperty('--wx', `${wipePct}%`);
    if (composed.line) { composed.line.setAttribute('aria-valuenow', String(Math.round(wipePct * 10) / 10)); composed.line.style.left = `${wipePct}%`; }
  }
  function leaveCompose() {
    if (!composed) return;
    for (const { node, parent, next } of composed.moved) { node.classList.remove('vw-wipe-top'); parent.insertBefore(node, next && next.parentNode === parent ? next : null); }
    composed.box.remove();
    composed = null;
  }
  function enterCompose(mode) {
    const d = depthPanel, c = colourFor(d);
    if (composed && composed.depth === d && composed.colour === c) { composed.box.dataset.mode = mode; composed.stage.dataset.mode = mode; if (mode === 'wipe' && !composed.line) addWipeLine(); if (mode !== 'wipe' && composed.line) removeWipeLine(); return; }
    leaveCompose();
    const stage = el('div', { class: 'vw-compose-stage', 'data-mode': mode });
    const box = el('section', { class: 'vw-panel vw-compose', 'aria-label': 'Colour and depth', 'data-rank': '-1', 'data-mode': mode }, stage);
    const moved = [c.stage, d.wrap].map((node) => ({ node, parent: node.parentNode, next: node.nextSibling }));
    stage.append(c.stage, d.wrap);
    panelsEl.prepend(box);
    composed = { box, stage, colour: c, depth: d, moved, line: null };
    setAspect();
    if (mode === 'wipe') addWipeLine();
    setWipe(wipePct);
  }
  function addWipeLine() {
    const { stage, depth } = composed;
    depth.wrap.classList.add('vw-wipe-top');
    const chips = [el('span', { class: 'vw-chip', 'data-side': 'l', text: 'Colour' }), el('span', { class: 'vw-chip', 'data-side': 'r', text: 'Depth' })];
    const line = el('div', { class: 'vw-wipe-line', role: 'slider', tabindex: '0', 'aria-label': 'Wipe: colour on the left, depth on the right', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': String(wipePct) }, el('span', { class: 'vw-wipe-knob' }));
    stage.append(...chips, line);
    composed.line = line; composed.chips = chips;
    const at = (e) => { const r = stage.getBoundingClientRect(); return r.width ? ((e.clientX - r.left) / r.width) * 100 : wipePct; };
    let drag = false;
    line.addEventListener('pointerdown', (e) => { drag = true; line.setPointerCapture(e.pointerId); e.preventDefault(); });
    line.addEventListener('pointermove', (e) => { if (drag) setWipe(at(e)); });
    const end = () => { drag = false; };
    line.addEventListener('pointerup', end); line.addEventListener('pointercancel', end);
    line.addEventListener('keydown', (e) => {
      const step = e.key === 'ArrowRight' ? 5 : e.key === 'ArrowLeft' ? -5 : null;
      if (step !== null) setWipe(wipePct + step); else if (e.key === 'Home') setWipe(0); else if (e.key === 'End') setWipe(100); else return;
      e.preventDefault();
    });
  }
  function removeWipeLine() {
    composed.depth.wrap.classList.remove('vw-wipe-top');
    composed.line.remove(); for (const c of composed.chips) c.remove();
    composed.line = null; composed.chips = null;
  }

  const viewButtons = new Map();
  function applyView() {
    if (!viewsOn) return;
    const v = effectiveView();
    if (v === 'wipe' || v === 'sbs') enterCompose(v); else leaveCompose();
    view.dataset.view = v;
    for (const [name, b] of viewButtons) { b.setAttribute('aria-pressed', String(name === v)); b.disabled = !available(name); }
  }
  function setView(name) {
    if (!viewsOn || !VIEW_NAMES.some(([k]) => k === name)) return false;
    wanted = name;
    applyView();
    return true;
  }

  // a stage whose size changed (a view, a resize) draws its overlays again at the new size: these are page draws of the latest detections message, not new data
  const resizeWatch = extras ? new ResizeObserver(() => { drawOverlay(); drawNearest(); for (const p of panels.values()) if (p.grid) drawGrid(p); }) : null;   // only with an extra: the default path stays as it was

  function gridFor(p) {
    if (p.grid) return p.grid;
    const canvas = el('canvas', { class: 'vw-gridov', 'aria-hidden': 'true' });
    p.stage.append(canvas);
    p.grid = { canvas, ctx: canvas.getContext('2d') };
    return p.grid;
  }
  // thirds, as the camera apps draw them: one path, one stroke
  function drawGrid(p) {
    const g = p.grid;
    if (!g) return;
    g.canvas.hidden = !ov.grid;
    const dpr = window.devicePixelRatio || 1, r = p.stage.getBoundingClientRect();
    if (!ov.grid || !r.width) return;
    const w = Math.round(r.width * dpr), h = Math.round(r.height * dpr);
    if (g.canvas.width !== w || g.canvas.height !== h) { g.canvas.width = w; g.canvas.height = h; } else g.ctx.clearRect(0, 0, w, h);
    g.ctx.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--text-1').trim() || 'CanvasText';
    g.ctx.globalAlpha = 0.5;
    g.ctx.lineWidth = dpr;
    g.ctx.beginPath();
    for (const f of [1 / 3, 2 / 3]) { g.ctx.moveTo(Math.round(w * f) + 0.5, 0); g.ctx.lineTo(Math.round(w * f) + 0.5, h); g.ctx.moveTo(0, Math.round(h * f) + 0.5); g.ctx.lineTo(w, Math.round(h * f) + 0.5); }
    g.ctx.stroke();
  }
  function setOverlay(name, on) {
    if (!OVERLAY_NAMES.some(([k]) => k === name)) return false;
    ov[name] = !!on;
    if (name === 'region') view.dataset.ovRegion = ov.region ? 'on' : 'off';
    else if (name === 'nearest') drawNearest();
    else if (name === 'grid') { for (const p of panels.values()) if (p.kind === 'colour') { if (ov.grid) gridFor(p); drawGrid(p); } }
    else drawOverlay();
    const box = toolbar && toolbar.querySelector(`input[data-ov="${name}"]`);
    if (box) box.checked = ov[name];
    return true;
  }

  if (toolbar) {
    if (viewsOn) {
      const seg = el('div', { class: 'vw-seg', role: 'group', 'aria-label': 'View' });
      for (const [k, name] of VIEW_NAMES) {
        const b = el('button', { type: 'button', class: 'vw-btn', 'data-view-button': k, 'aria-pressed': 'false', text: name, disabled: '' });
        b.addEventListener('click', () => setView(k));
        viewButtons.set(k, b); seg.append(b);
      }
      toolbar.append(seg);
    }
    // a popover: its button, the open state, Escape (from anywhere in the tool bar, so it works where a page has moved the bar out of the viewer's box) and a pointer outside close it
    const popover = (btn, pop) => {
      const open = (on) => { pop.hidden = !on; btn.setAttribute('aria-expanded', String(on)); };
      btn.addEventListener('click', () => open(pop.hidden));
      for (const where of new Set([toolbar, view])) where.addEventListener('keydown', (e) => { if (e.key === 'Escape' && !pop.hidden) { open(false); btn.focus(); } });
      const outside = (e) => { if (!pop.hidden && !pop.contains(e.target) && e.target !== btn) open(false); };
      document.addEventListener('pointerdown', outside);
      const was = closeOutside;
      closeOutside = () => { if (was) was(); document.removeEventListener('pointerdown', outside); };
    };
    if (overlaysOn) {
      const btn = el('button', { type: 'button', class: 'vw-btn vw-ov-btn', 'aria-haspopup': 'true', 'aria-expanded': 'false', text: 'Overlays' });
      const pop = el('div', { class: 'vw-pop', role: 'group', 'aria-label': 'Overlays', hidden: '' },
        ...OVERLAY_NAMES.map(([k, name]) => {
          const input = el('input', { type: 'checkbox', 'data-ov': k });
          input.checked = ov[k];
          input.addEventListener('change', () => setOverlay(k, input.checked));
          return el('label', {}, input, name);
        }), ...(overlayFold ? [overlayFold] : []));
      popover(btn, pop);
      toolbar.append(el('div', { class: 'vw-ov' }, btn, pop));
      view.dataset.ovRegion = ov.region ? 'on' : 'off';
    }
    if (bare) {
      foldBtn.append('Depth controls');
      const pop = el('div', { class: 'vw-pop vw-fold-pop', role: 'group', 'aria-label': 'Depth controls', hidden: '' }, depthFold);
      popover(foldBtn, pop);
      toolbar.append(el('div', { class: 'vw-ov' }, foldBtn, pop));
    }
    applyView();
  }

  const rebuildTheme = () => {
    lut = buildLut(document.documentElement);
    shade = buildShade(document.documentElement);
    if (depthPanel && depthPanel.last) paintDepth(depthPanel, depthPanel.last);
    paintHeld();
    for (const p of panels.values()) {
      if (p.grid) drawGrid(p);
      if (p.kind === 'scan' && p.last) paintScan(p, p.last);
      else if (p.kind === 'imu') paintImu(p);
      else if (p.kind === 'pose' && p.last) paintPose(p);
    }
    if (cloud) cloud.theme();
  };
  const staleTimer = setInterval(() => { for (const p of panels.values()) if (p.kind === 'pose') paintPoseStatus(p); }, 500);
  const mo = new MutationObserver(rebuildTheme);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  const mq = matchMedia('(prefers-color-scheme: light)');
  mq.addEventListener('change', rebuildTheme);
  if (!controlUrl && !isRecorded) headerEl.textContent = 'view only';

  return {
    counters,
    debug,
    player,   // a recorded source's playhead: play(), pause(), seek(ms), position, duration; null for a live one
    get stats() { return statsMsg; },
    // this connection's own region as the reader last measured it, or null: { id, stream, x0, y0, x1, y1, pixels, valid, fill, mean_mm, std_mm }
    get region() { return regionId === null || !statsMsg ? null : statsMsg.regions.find((x) => x.id === regionId) || null; },
    onStats(fn) { statsListeners.add(fn); return () => statsListeners.delete(fn); },
    // a LEGO sensor's readings: `onReading(fn)` calls fn(topic, reading) for each one, `readings(topic)` is the last READING_KEEP of a stream (oldest first), each
    // { t (seconds, the driver's receipt), kind, mode, valid, values: {name: {value, unit, text}} }
    onReading(fn) { readingListeners.add(fn); return () => readingListeners.delete(fn); },
    readings(topic) { const p = panels.get(topic); return p && p.kind === 'reading' ? p.history.slice() : []; },
    hold,
    release,
    // the extras (null/false-y when the option is off): the view showing ('all' without `views`), setView(name) -> whether it was taken, the divider's place in percent,
    // the overlay switches, setOverlay(name, on)
    get view() { return viewsOn ? view.dataset.view : 'all'; },
    setView,
    get wipe() { return wipePct; },
    setWipe,
    get overlays() { return { ...ov }; },
    setOverlay,
    // `depthScale` and `depthError` as mount options, set or cleared later (null): see CONTRACT.md "The depth scale" and "The depth error"
    get depthScale() { return dscale ? { mode: 'inverse', near_m: dscale.near_m, far_m: dscale.far_m } : null; },
    setDepthScale,
    get depthError() { return derr ? { dd_px: derr.dd_px, label: derr.label, models: derr.models.map((m) => ({ label: m.label, error_at_1m_mm: m.c })) } : null; },
    setDepthError,
    // `scanView` as a mount option, set or cleared later (null): see CONTRACT.md "The scan view"
    get scanView() { return scanView ? { gap_at_1m_mm: scanView.gap, along_mm: scanView.along, blind_m: scanView.blindM, label: scanView.label, rings: scanView.rings, blind: scanView.blind, along: scanView.alongBar, spacing: scanView.spacingBar } : null; },
    setScanView,
    // `ruler`, opt-in: set with { onPoints(p) } or cleared (null); the clicks so far and the image's size, or null: see CONTRACT.md "The ruler"
    get ruler() { return ruler ? { points: ruler.points.map((q) => ({ ...q })) } : null; },
    setRuler,
    // `pixelFootprint` as a mount option, set or cleared later (null): see CONTRACT.md "The pixel footprint"
    get pixelFootprint() { return footprint ? { mm_per_m: footprint.mmPerM, fallback_m: footprint.fallbackM } : null; },
    setPixelFootprint,
    // opt-in reads for a page that asks the Workshop's API about what the viewer holds: the latest depth frame as millimetres (a time-of-flight grid), and `imuHistory`'s samples between two times
    // of the device's clock (seconds) as [t, wx, wy, wz, ax, ay, az (, qx, qy, qz, qw)], or null when no history is kept
    depthGrid() {
      if (!depthPanel || !depthPanel.last) return null;
      const { m, samples } = depthPanel.last, mm = [];
      for (let y = 0; y < m.height; y++) for (let x = 0; x < m.width; x++) mm.push(samples.u16[y * samples.stride + x]);
      return { width: m.width, height: m.height, mm };
    },
    // `detectionHistory`: the latest message's boxes and the window's, or null when no history is kept; `modelPicture`: the network's input picture as a canvas to copy from, or null
    detections() {
      if (!detKeepS) return null;
      const colour = [...panels.values()].find((x) => isColourImage(x) && det.prefix && x.topic.startsWith(det.prefix));
      const last = det.last ? boxesOf(det.last) : [];
      return { width: colour ? colour.canvas.width : 0, height: colour ? colour.canvas.height : 0, seen: Boolean(det.last), modelSha256: det.model['model.sha256'] || null, boxes: last, history: detHistory.map(([t, b]) => [t, b.map((x) => ({ ...x }))]), clock: performance.now() / 1000 };
    },
    // the device's own K for the colour stream (the reader's CameraCalibration of its frame): { fx, fy, width, height }, or null before it has arrived
    colourCalibration() {
      const p = [...panels.values()].find((x) => isColourImage(x));
      if (!p) return null;
      const stream = p.topic.slice(p.topic.lastIndexOf('/') + 1);
      for (const [id, c] of calibrations) if (id.endsWith(`_${stream}`)) return { fx: c.K[0], fy: c.K[4], width: c.width, height: c.height };
      return null;
    },
    // the latest depth image as the page has it, for a page that sends it on (the Workshop's "Find in 3D" uploads it beside the colour frame): its size, its device-clock time and its samples, contiguous, as the reader's
    // 16UC1 gives them (millimetres, 0 is no reading), or null before one has come. A copy: the viewer's own buffer is not handed out. `topic` is the stream it is from.
    depthImage() {
      const p = depthPanel;
      if (!p || !p.last) return null;
      const { m, samples } = p.last, w = m.width, h = m.height, u16 = new Uint16Array(w * h);
      for (let y = 0; y < h; y++) u16.set(samples.u16.subarray(y * samples.stride, y * samples.stride + w), y * w);
      const t = stampS(m.timestamp);
      return { topic: p.topic, width: w, height: h, u16, device_s: Number.isNaN(t) ? null : t };
    },
    // the device-clock time (seconds) of the colour picture the canvas holds, or null: with `depthImage().device_s` a page says whether the two frames were taken together
    colourDeviceTime() { const p = [...panels.values()].find((x) => isColourImage(x)); return p && p.shown && !Number.isNaN(p.stampS) ? p.stampS : null; },
    // the colour image's canvas (the picture the boxes are over), or null when none has been drawn: a page copies from it (the Workshop's "Ask a model" uploads the frame the person is looking at)
    colourCanvas() { const p = [...panels.values()].find((x) => isColourImage(x)); return p && p.shown ? p.canvas : null; },
    modelPictureCanvas() { return modelPic && modelPic.shown ? modelPic.canvas : null; },
    imuClock() { const h = imuHistory_(); return h && h.length ? h[h.length - 1][0] : null; },
    imuSamples(t0 = -Infinity, t1 = Infinity) {
      const h = imuHistory_();
      return h ? h.filter((x) => x[0] >= t0 && x[0] <= t1).map((x) => x.slice()) : null;
    },
    get held() { return held ? { topic: held.topic, width: held.width, height: held.height } : null; },
    destroy() {
      destroyed = true;
      clearInterval(staleTimer);
      statsListeners.clear();
      readingListeners.clear();
      if (closeOutside) closeOutside();
      if (extras) resizeWatch.disconnect();
      client.close(); mo.disconnect(); mq.removeEventListener('change', rebuildTheme);
      if (rafId !== null) cancelAnimationFrame(rafId);
      if (cloud) { cloud.ro.disconnect(); cloud.renderer.dispose(); cloud.geometry.dispose(); }
      view.remove();
    },
  };
}
