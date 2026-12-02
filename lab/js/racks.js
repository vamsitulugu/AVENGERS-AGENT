import * as THREE from '../vendor/three.module.js';
import { M } from './materials.js';
// Server racks: one InstancedMesh for bodies, one for LED rows (per-instance colour, blinked at ~4 Hz).
const COLS = [[-21.4, 1], [21.4, -1]], PER_SIDE = 6, LEDS = 12;
let leds, bodies, base = [];
export function buildRacks() {
  const g = new THREE.Group(); g.name = 'racks';
  const n = COLS.length * PER_SIDE;
  bodies = new THREE.InstancedMesh(new THREE.BoxGeometry(1.4, 4.6, 1.1), M.metal, n); bodies.castShadow = bodies.receiveShadow = true;
  leds = new THREE.InstancedMesh(new THREE.BoxGeometry(0.05, 0.05, 0.02), new THREE.MeshBasicMaterial({ toneMapped: false }), n * LEDS * 2);
  const d = new THREE.Object3D(), col = new THREE.Color(); let r = 0, l = 0;
  for (const [x, dir] of COLS) for (let i = 0; i < PER_SIDE; i++, r++) {
    const z = 7 + i * 2.1 - 4 + (i > 2 ? 1.2 : 0) + 6;  // grouped bays south of the workstation arc
    d.rotation.y = dir > 0 ? Math.PI / 2 : -Math.PI / 2; d.position.set(x, 2.3, z - 14); d.updateMatrix(); bodies.setMatrixAt(r, d.matrix);
    for (let k = 0; k < LEDS; k++) for (const side of [-1, 1]) {
      const p = new THREE.Object3D(); p.position.set(x + dir * 0.58, 0.9 + k * 0.32, z - 14 + side * 0.5); p.updateMatrix(); leds.setMatrixAt(l, p.matrix);
      const c = Math.random() < 0.08 ? 0xff3b3b : 0x2fd6ff; base.push(c); leds.setColorAt(l, col.set(c)); l++;
    }
  }
  const bays = new THREE.InstancedMesh(new THREE.BoxGeometry(0.02, 4.0, 1.2), new THREE.MeshBasicMaterial({ color: 0x0a1a24 }), n); const q = new THREE.Object3D(); r = 0;
  for (const [x, dir] of COLS) for (let i = 0; i < PER_SIDE; i++, r++) { q.position.set(x + dir * 0.56, 2.3, 7 + i * 2.1 - 4 + (i > 2 ? 1.2 : 0) + 6 - 14); q.updateMatrix(); bays.setMatrixAt(r, q.matrix); }
  g.add(bodies, bays, leds); return g;
}
let acc = 0;
export function updateRacks(dt) {
  acc += dt; if (acc < 0.25 || !leds) return; acc = 0;
  const c = new THREE.Color();
  for (let i = 0; i < base.length; i++) { const on = Math.random() > 0.35; leds.setColorAt(i, c.set(on ? base[i] : 0x06131a)); }
  leds.instanceColor.needsUpdate = true;
}
