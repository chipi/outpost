// The kinds of sensor as people read them: a colour and a word each. Its own file, with no import, so a page that only names a robot's senses does not load the parts' layout store.
export const KINDS = ['depth', 'picture', 'detect', 'range', 'light', 'motion', 'touch', 'robot'];
// A kind as a list shows it: the colour it belongs to (KINDS) and its plain word. A sensor's kinds are finer than the colours: three of them measure a distance.
// One the table does not know shows the sensor's own word and no colour.
export const SENSE_LOOK = { depth_image: ['depth', 'Depth'], image: ['picture', 'Pictures'], camera: ['picture', 'Camera'], detections: ['detect', 'Finds objects'], perception: ['detect', 'Finds things'], range: ['range', 'Distance'], tof8x8: ['range', 'Distance grid'],
  scan2d: ['range', 'All round'], colour: ['light', 'Colour'], imu: ['motion', 'Motion'], gyro: ['motion', 'Turning'], odometry: ['motion', 'Travel'], touch: ['touch', 'Touch'] };

function dot(kind, word) {
  const s = document.createElement('span'), i = document.createElement('i');
  if (KINDS.includes(kind)) s.dataset.rlKind = kind;
  i.setAttribute('aria-hidden', 'true');
  s.append(i, word);
  return s;
}
// what a thing measures, each as its colour and its word: [{kind, word}]
export function kindWords(kinds) {
  const box = document.createElement('span');
  box.className = 'rl-kinds';
  box.append(...kinds.map((k) => dot(k.kind, k.word)));
  return box;
}
