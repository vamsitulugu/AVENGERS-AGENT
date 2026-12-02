import * as THREE from '../vendor/three.module.js';
import { M, C } from './materials.js';
import { screenMaterial } from './screens.js';
export const CORE_POS = new THREE.Vector3(0, 0, -2);
// Central AVENGERS CORE: raised platform, floor rings, holographic table, ring of displays,
// and an open ring of five pads (anchors) reserved for the future characters.
export function buildCommand() {
  const g = new THREE.Group(); g.name = 'command'; g.position.copy(CORE_POS); const anchors = {};
  const plat = new THREE.Mesh(new THREE.CylinderGeometry(9, 9.4, 0.35, 64), M.metal); plat.position.y = 0.175; plat.receiveShadow = plat.castShadow = true; g.add(plat);
  for (const [r, m] of [[8.6, M.cyanGlow], [6.2, M.cyanGlow], [3.6, M.redGlow]]) { const ring = new THREE.Mesh(new THREE.RingGeometry(r - 0.06, r, 96), m); ring.rotation.x = -Math.PI / 2; ring.position.y = 0.37; g.add(ring); }
  const table = new THREE.Mesh(new THREE.CylinderGeometry(2.6, 3, 1.1, 48), M.graphite); table.position.y = 0.9; table.castShadow = true; g.add(table);
  const top = new THREE.Mesh(new THREE.CylinderGeometry(2.5, 2.5, 0.05, 48), M.cyanGlow); top.position.y = 1.48; g.add(top);
  // hologram: wireframe globe + tilted rings + light cone, animated in updateCommand
  const holo = new THREE.Group(); holo.position.y = 3.2; g.add(holo);
  holo.add(new THREE.Mesh(new THREE.IcosahedronGeometry(1.1, 2), M.holo));
  for (const t of [0.4, -0.4]) { const r = new THREE.Mesh(new THREE.TorusGeometry(1.7, 0.015, 6, 80), M.cyanGlow); r.rotation.set(Math.PI / 2 + t, 0, t); holo.add(r); }
  const cone = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 0.4, 2.4, 40, 1, true), M.holoFill); cone.position.y = 2.2; g.add(cone);
  // ring of 4 floor-standing display towers around the table (open toward the camera and the workstations)
  [-2.2, -1.2, 1.2, 2.2].forEach((a, i) => {
    const t = new THREE.Group(); t.position.set(Math.sin(a) * 7.6, 0.35, -Math.cos(a) * 7.6 * 0.9); t.rotation.y = -a;
    const body = new THREE.Mesh(new THREE.BoxGeometry(3, 2.2, 0.15), M.metal); body.position.y = 1.9; t.add(body);
    const s = new THREE.Mesh(new THREE.PlaneGeometry(2.8, 2), screenMaterial(i + 1, true)); s.position.set(0, 1.9, 0.09); t.add(s);
    const post = new THREE.Mesh(new THREE.BoxGeometry(0.2, 1, 0.2), M.metal); post.position.y = 0.5; t.add(post); g.add(t);
  });
  // five reserved character pads on the front arc of the platform, facing the table
  ['ironman', 'captain', 'spiderman', 'hulk', 'blackwidow'].forEach((id, i) => {
    const a = (i - 2) * 0.55, pad = new THREE.Object3D(); pad.name = 'coreSlot_' + id;
    pad.position.set(Math.sin(a) * 5, 0.37, Math.cos(a) * 5); pad.rotation.y = a + Math.PI; g.add(pad); anchors[id] = pad;
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.55, 0.65, 40), M.cyanGlow); ring.rotation.x = -Math.PI / 2; ring.position.copy(pad.position); ring.position.y += 0.01; g.add(ring);
  });
  g.userData = { holo, anchors }; return g;
}
export function updateCommand(g, time) { const h = g.userData.holo; h.rotation.y = time * 0.35; h.children[0].rotation.x = time * 0.12; h.position.y = 3.2 + Math.sin(time) * 0.06; }
