// A world in 3D, drawn from its file (metres, z up): a still picture for a tile, and the view one turns by hand. The walls are drawn as high as the file says. A scene of the
// repository names no colours, no ground and perhaps no start: it is drawn in one plain colour, with no robot. The Workshop and Mission Control draw their worlds with this.
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const token = (name) => getComputedStyle(document.documentElement).getPropertyValue('--world-' + name).trim();
// a file's colour is three numbers; one of ours is a token's text
const paint = (c) => typeof c === 'string' ? new THREE.Color(c) : new THREE.Color().setRGB(c[0], c[1], c[2], THREE.SRGBColorSpace);

// one mesh for all the things of a shape: a stadium has 1400 of them
function solids(list, geometry) {
  const mesh = new THREE.InstancedMesh(geometry, new THREE.MeshStandardMaterial({ roughness: 0.85 }), list.length);
  const plain = token('plain'), m = new THREE.Matrix4(), q = new THREE.Quaternion(), up = new THREE.Vector3(0, 0, 1);
  list.forEach((b, i) => {
    q.setFromAxisAngle(up, b.yaw || 0);
    m.compose(new THREE.Vector3(b.cx, b.cy, (b.z0 + b.z1) / 2), q, new THREE.Vector3(2 * b.hx, 2 * b.hy, Math.max(0.001, b.z1 - b.z0)));
    mesh.setMatrixAt(i, m);
    mesh.setColorAt(i, paint(b.colour || plain));
  });
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

// a thing to be found: one box, or the parts it is made of
const loose = (o) => o.parts ? o.parts.map((p) => ({ cx: o.pose.x + Math.cos(o.pose.yaw) * p.at[0] - Math.sin(o.pose.yaw) * p.at[1], cy: o.pose.y + Math.sin(o.pose.yaw) * p.at[0] + Math.cos(o.pose.yaw) * p.at[1],
  z0: p.at[2] - p.size[2] / 2, z1: p.at[2] + p.size[2] / 2, hx: p.size[0] / 2, hy: p.size[1] / 2, yaw: o.pose.yaw, colour: p.colour, shape: p.shape })) : [looseBox(o)];
const looseBox = (o) => ({ cx: o.pose.x, cy: o.pose.y, z0: 0, z1: o.size_m[2], hx: o.size_m[0] / 2, hy: o.size_m[1] / 2, yaw: o.pose.yaw, colour: o.colour });

function floorOf(s) {
  const [x0, x1, y0, y1] = s.bounds, hills = s.terrain;
  const g = new THREE.PlaneGeometry(x1 - x0, y1 - y0, hills ? 80 : 1, hills ? 80 : 1);
  if (hills) {        // their height and width are the file's; where each hill stands is the simulator's, so the page says that they are drawn roughly
    const p = g.attributes.position, k = Math.PI / hills.wide, a = hills.seed % 7;
    for (let i = 0; i < p.count; i++) p.setZ(i, hills.high * (0.5 + 0.25 * (Math.sin(p.getX(i) * k + a) + Math.cos(p.getY(i) * k * 0.8 - a))));
    g.computeVertexNormals();
  }
  const f = new THREE.Mesh(g, new THREE.MeshStandardMaterial({ color: paint((s.ground && s.ground.colour) || token('floor')), roughness: 1 }));
  f.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0);
  f.receiveShadow = true;
  return f;
}

// where the robot is, [x, y, turn]; null draws none
function stand(robot, s, at) {
  robot.visible = !!at;
  if (!at) return;
  robot.position.set(at[0], at[1], robot.geometry.parameters.radius + (s.terrain ? s.terrain.high : 0));
  robot.rotation.z = at[2] || 0;
}

function build(s, at) {
  const root = new THREE.Scene(), [x0, x1, y0, y1] = s.bounds, wide = Math.max(x1 - x0, y1 - y0);
  root.add(floorOf(s));
  const drop = token('drop'), orange = token('robot');
  const marks = (s.markings || []).map((m, i) => ({ ...m, z0: 0, z1: wide * (2e-4 + 2e-5 * i) }));
  const drops = (s.hazards || []).map((d) => ({ cx: (d.x0 + d.x1) / 2, cy: (d.y0 + d.y1) / 2, hx: (d.x1 - d.x0) / 2, hy: (d.y1 - d.y0) / 2, z0: 0, z1: wide * 1e-3, colour: drop }));
  const all = [...marks, ...drops, ...(s.boxes || []), ...(s.objects || []).flatMap(loose)];
  const round = all.filter((b) => b.shape === 'cylinder'), balls = all.filter((b) => b.shape === 'ball'), square = all.filter((b) => b.shape !== 'cylinder' && b.shape !== 'ball');
  if (square.length) root.add(solids(square, new THREE.BoxGeometry(1, 1, 1)));
  if (round.length) root.add(solids(round, new THREE.CylinderGeometry(0.5, 0.5, 1, 24).rotateX(Math.PI / 2)));
  if (balls.length) root.add(solids(balls, new THREE.SphereGeometry(0.5, 24, 16)));
  const r = Math.max(0.12, wide / 90), start = at === undefined ? s.starts && s.starts.default : at;
  const robot = new THREE.Mesh(new THREE.ConeGeometry(r, 2.6 * r, 20).rotateZ(-Math.PI / 2), new THREE.MeshStandardMaterial({ color: orange, emissive: orange, emissiveIntensity: 0.35 }));
  robot.name = 'robot';
  stand(robot, s, start);
  root.add(robot);
  // walls stand between the camera and a robot in a narrow hall: its shape is drawn faintly through them, so where it is can always be seen
  const through = new THREE.Mesh(robot.geometry, new THREE.MeshBasicMaterial({ color: orange, transparent: true, opacity: 0.55, depthTest: false, depthWrite: false }));
  through.renderOrder = 9;
  robot.add(through);
  root.add(new THREE.HemisphereLight(token('sky'), token('ground'), 2.1));
  const sun = new THREE.DirectionalLight(token('sun'), 2.7);
  sun.position.set((x0 + x1) / 2 - 0.5 * wide, (y0 + y1) / 2 - 0.7 * wide, 1.3 * wide);
  sun.target.position.set((x0 + x1) / 2, (y0 + y1) / 2, 0);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  sun.shadow.normalBias = 0.0006 * wide;
  Object.assign(sun.shadow.camera, { left: -0.8 * wide, right: 0.8 * wide, top: 0.8 * wide, bottom: -0.8 * wide, near: 0.05 * wide, far: 3.5 * wide });
  root.add(sun, sun.target);
  return root;
}

// far enough that every corner of the world is inside the picture
function aim(camera, s, from, turn = 0) {
  const [x0, x1, y0, y1] = s.bounds, mid = new THREE.Vector3((x0 + x1) / 2, (y0 + y1) / 2, 0), wide = Math.max(x1 - x0, y1 - y0);
  const top = Math.min(Math.max(0.5, ...(s.boxes || []).map((b) => b.z1)), 0.4 * wide);
  const dir = from === 'top' ? new THREE.Vector3(0, -0.0001, 1) : new THREE.Vector3(-0.36, -0.8, 0.72).normalize().applyAxisAngle(new THREE.Vector3(0, 0, 1), turn * Math.PI / 180);
  let far = 0.5 * wide;
  for (let i = 0; i < 100; i++, far *= 1.03) {
    camera.position.copy(mid).addScaledVector(dir, far);
    camera.lookAt(mid);
    camera.near = far / 100; camera.far = far * 10;
    camera.updateProjectionMatrix(); camera.updateMatrixWorld();
    const inside = [x0, x1].every((x) => [y0, y1].every((y) => [0, top].every((z) => { const p = new THREE.Vector3(x, y, z).project(camera); return Math.abs(p.x) < 0.96 && Math.abs(p.y) < 0.96; })));
    if (inside) break;
  }
  return mid;
}

function free(root) {
  root.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); o.dispose?.(); });
}

function renderer(canvas) {
  const r = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, preserveDrawingBuffer: true });
  r.shadowMap.enabled = true;
  r.shadowMap.type = THREE.PCFShadowMap;
  return r;
}

// stills, one after another on one renderer: a browser allows few of them
let still = null;
export function picture(scene, width = 640, height = 360, turn = 0) {      // turn: degrees round the world, where the usual side hides what is in it
  still ??= renderer(document.createElement('canvas'));
  still.setSize(width, height, false);
  const root = build(scene), camera = new THREE.PerspectiveCamera(35, width / height, 0.1, 1000);
  camera.up.set(0, 0, 1);
  aim(camera, scene, 'above', turn);
  still.render(root, camera);
  const url = still.domElement.toDataURL('image/png');
  free(root);
  return url;
}

// the view one turns: {show(scene, at), robot(at), from('above' | 'top'), stop()}; `at` is [x, y, turn], null for no robot, or left out for the file's own start
export function live(box) {
  const canvas = document.createElement('canvas');
  canvas.tabIndex = 0;
  box.append(canvas);
  const r = renderer(canvas), camera = new THREE.PerspectiveCamera(35, 1, 0.1, 1000);
  camera.up.set(0, 0, 1);
  const hand = new OrbitControls(camera, canvas);
  hand.maxPolarAngle = 1.5;
  let root = null, scene = null, waiting = false, moved = false, side = 'above';
  const draw = () => { waiting = false; if (root) r.render(root, camera); };
  const later = () => { if (!waiting) { waiting = true; requestAnimationFrame(draw); } };
  const place = () => { if (scene) { hand.target.copy(aim(camera, scene, side)); hand.update(); later(); } };
  hand.addEventListener('change', later);
  hand.addEventListener('start', () => { moved = true; });
  const size = new ResizeObserver(() => {
    const w = box.clientWidth, h = box.clientHeight;
    if (!w || !h) return;
    r.setPixelRatio(Math.min(2, devicePixelRatio));
    r.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    if (moved) later(); else place();
  });
  size.observe(box);
  return {
    show(next, at) {
      const same = scene && JSON.stringify(scene.bounds) === JSON.stringify(next.bounds);
      if (root) free(root);
      scene = next; root = build(next, at);
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', `${next.name}, in 3D. Drag to turn it.`);
      if (same && moved) later(); else { moved = false; place(); }
    },
    robot(at) { if (root) { stand(root.getObjectByName('robot'), scene, at); later(); } },
    from(which) { side = which === 'top' ? 'top' : 'above'; moved = false; place(); },
    stop() { size.disconnect(); hand.dispose(); if (root) free(root); r.dispose(); canvas.remove(); },
  };
}

