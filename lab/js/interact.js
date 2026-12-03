import * as THREE from '../vendor/three.module.js';
import { VIEWS } from './camera.js';
import { IDS } from './livestate.js';
// Click a workstation (or the central platform) to fly there; keys 5-9 jump to the five stations; W/A/S/D (or arrows) walk the camera.
export const STATION_KEYS = Object.fromEntries(IDS.map((id, i) => [String(5 + i), 'st_' + id]));
export function createInteract({ canvas, view, stations, command }) {
  const up = new THREE.Vector3(0, 1, 0);
  for (const s of stations.children) {  // a view in front of each station, named st_<id>
    const f = new THREE.Vector3(0, 0, 1).applyAxisAngle(up, s.rotation.y), p = s.position;
    const r = new THREE.Vector3(f.z, 0, -f.x);  // 3/4 view from the station's right, so the character and the console are both visible
    VIEWS['st_' + s.name.slice(8)] = [[p.x + f.x * 8.6 + r.x * 3.2, 3.0, p.z + f.z * 8.6 + r.z * 3.2], [p.x + f.x * 2.2, 2.5, p.z + f.z * 2.2]];
  }
  const ray = new THREE.Raycaster(), v = new THREE.Vector2(); let down = null;
  const pick = (e) => {
    const r = canvas.getBoundingClientRect(); v.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(v, view.cam);
    const hit = ray.intersectObjects([stations, command], true)[0]; if (!hit) return null;
    let o = hit.object; while (o && o !== command && !o.name.startsWith('station_')) o = o.parent;
    return o === command ? 'command' : o ? 'st_' + o.name.slice(8) : null;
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
