import * as THREE from '../vendor/three.module.js';
import { VIEWS } from './camera.js?v=10';
import { IDS } from './livestate.js';
// Click a character (or the platform) to fly the camera to them; keys 5-9 jump to the five characters; W/A/S/D (or arrows) walk the camera.
// A camera view in front of every character (named st_<id>): close enough to fill the frame with them and their screen, slightly off-centre for depth.
export function addCharacterViews(command, heights) {
  command.updateMatrixWorld(true); const p = new THREE.Vector3(), q = new THREE.Quaternion(), f = new THREE.Vector3(), r = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0);
  for (const id of IDS) {
    const a = command.userData.anchors[id]; a.getWorldPosition(p); command.getWorldPosition(f); f.set(p.x - f.x, 0, p.z - f.z).normalize(); r.crossVectors(up, f);  // f = outwards from the centre of the ring (camera stands out there), r = sideways
    const H = heights[id] || 3.2, d = 6.2 + H * 0.9;  // taller characters get a bit more distance so they and their screen both fit
    VIEWS['st_' + id] = [[p.x + f.x * d - r.x * 1, p.y + 0.8 + H * 0.85, p.z + f.z * d - r.z * 1], [p.x - f.x * 0.8, p.y + 0.55 * H + 1, p.z - f.z * 0.8]];
  }
  VIEWS.team = [[0, 9, 15], [0, 2.8, -2]];  // whole ring
}
export const STATION_KEYS = Object.fromEntries(IDS.map((id, i) => [String(5 + i), 'st_' + id]));
export function createInteract({ canvas, view, command }) {
  const up = new THREE.Vector3(0, 1, 0);
  const ray = new THREE.Raycaster(), v = new THREE.Vector2(); let down = null;
  const pick = (e) => {
    const r = canvas.getBoundingClientRect(); v.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(v, view.cam);
    const hit = ray.intersectObject(command, true)[0]; if (!hit) return null;
    return hit.object.name.startsWith('hit_') ? 'st_' + hit.object.name.slice(4) : 'command';
  };
  canvas.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; });
  canvas.addEventListener('pointerup', (e) => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 5) { const k = pick(e); if (k) view.go(k); } down = null; });
  canvas.addEventListener('pointermove', (e) => { if (!e.buttons) canvas.style.cursor = pick(e) ? 'pointer' : ''; });
  const keys = new Set(), MAP = { w: 'f', arrowup: 'f', s: 'b', arrowdown: 'b', a: 'l', arrowleft: 'l', d: 'r', arrowright: 'r' };
  addEventListener('keydown', (e) => { const k = MAP[e.key.toLowerCase()]; if (k && !e.ctrlKey && !e.metaKey) { keys.add(k); view.stop(); } });
  addEventListener('keyup', (e) => { const k = MAP[e.key.toLowerCase()]; if (k) keys.delete(k); });
  addEventListener('blur', () => keys.clear());
  const fwd = new THREE.Vector3(), right = new THREE.Vector3(), mv = new THREE.Vector3();
  return {
    update(dt) {
      if (!keys.size) return;
      view.cam.getWorldDirection(fwd); fwd.y = 0; fwd.normalize(); right.crossVectors(fwd, up);
      mv.set(0, 0, 0); if (keys.has('f')) mv.add(fwd); if (keys.has('b')) mv.sub(fwd); if (keys.has('r')) mv.add(right); if (keys.has('l')) mv.sub(right);
      mv.multiplyScalar(9 * dt); view.cam.position.add(mv); view.ctl.target.add(mv);  // camera.update() keeps both inside the room limits
    },
  };
}
