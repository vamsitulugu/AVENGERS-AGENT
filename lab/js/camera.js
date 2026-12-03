import * as THREE from '../vendor/three.module.js';
import { OrbitControls } from '../vendor/OrbitControls.js';
import { ROOM } from './architecture.js';
export const VIEWS = {  // pos / target pairs; edit here to retune shots
  wide: [[0, 10.5, 28], [0, 2.5, -4]], command: [[0, 6, 9], [0, 2.2, -2]], racks: [[-6, 4.5, 6], [-21, 2.5, -2]], west: [[10, 5.5, 16], [-24, 6, -3]], team: [[0, 6.5, -5], [0, 2.4, -19]], task: [[3.8, 3.5, 12.5], [0, 2.9, -1.1]],
};
export function createCamera(renderer) {
  const cam = new THREE.PerspectiveCamera(62, innerWidth / innerHeight, 0.1, 140);
  const ctl = new OrbitControls(cam, renderer.domElement);
  ctl.enableDamping = true; ctl.dampingFactor = 0.07; ctl.minDistance = 3; ctl.maxDistance = 38; ctl.maxPolarAngle = Math.PI * 0.49; ctl.minPolarAngle = 0.25;
  const lim = new THREE.Box3(new THREE.Vector3(-ROOM.w / 2 + 2, 0.3, -ROOM.d / 2 + 2), new THREE.Vector3(ROOM.w / 2 - 2, ROOM.h - 2, ROOM.d / 2 - 1));
  let tween = null;
  const set = (v) => { cam.position.set(...VIEWS[v][0]); ctl.target.set(...VIEWS[v][1]); ctl.update(); };
  const go = (v, secs = 1.6) => { const [p, t] = VIEWS[v]; tween = { t0: performance.now(), d: secs * 1000, p0: cam.position.clone(), t0v: ctl.target.clone(), p1: new THREE.Vector3(...p), t1: new THREE.Vector3(...t) }; };
  const ease = (x) => x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
  const update = () => {
    if (tween) { const k = Math.min(1, (performance.now() - tween.t0) / tween.d), e = ease(k); cam.position.lerpVectors(tween.p0, tween.p1, e); ctl.target.lerpVectors(tween.t0v, tween.t1, e); if (k >= 1) tween = null; }
    ctl.target.clamp(lim.min, lim.max); cam.position.clamp(lim.min, lim.max); ctl.update();
  };
  ctl.addEventListener('start', () => { tween = null; });
  set('wide'); return { cam, ctl, go, set, update, stop: () => { tween = null; } };
}
