import * as THREE from '../vendor/three.module.js';
import { M, C } from './materials.js';
import { screenMaterial } from './screens.js';
export const CORE_POS = new THREE.Vector3(0, 0, -2);
// TEAM RING: the five characters stand in a circle on the platform, equally spaced (72 degrees apart); each has its own live glass screen.
// Retune the whole formation here. Units are metres, in the platform's own frame (x = right, z = towards the viewer).
export const TEAM = {
  radius: 5.0,     // radius of the circle the characters stand on (platform rings are at 3.6 / 6.2 / 8.6)
  face: 'out',     // 'out' = everyone faces away from the centre (faces visible from outside); 'in' = everyone faces the centre
  panelUp: 5.6,    // height of each glass screen above the platform
  panelBack: 2.0,  // how far each screen floats from its character, towards the centre (for face:'in' it floats on the centre side too)
  panelW: 2.6,     // screen width (keep it below the gap between neighbouring screens, about 3.5 m)
};
// Order around the circle (seen from above, left to right across the front): Iron Man, Captain America, Spider-Man (back), Hulk, Black Widow.
export const slot = (i) => {
  const th = Math.PI - (i - 2) * (2 * Math.PI / 5);  // angle from the viewer direction (+z); Spider-Man (i=2) stands at the back
  return { x: TEAM.radius * Math.sin(th), z: TEAM.radius * Math.cos(th), yaw: TEAM.face === 'in' ? th + Math.PI : th };
};
// Central AVENGERS CORE: raised platform, floor rings, holographic table, ring of displays,
// and the five character slots (see TEAM above).
export function buildCommand() {
  const g = new THREE.Group(); g.name = 'command'; g.position.copy(CORE_POS); const anchors = {};
  const plat = new THREE.Mesh(new THREE.CylinderGeometry(9, 9.4, 0.35, 64), M.metal); plat.position.y = 0.175; plat.receiveShadow = plat.castShadow = true; g.add(plat);
  for (const [r, m] of [[8.6, M.cyanGlow], [6.2, M.cyanGlow], [3.6, M.redGlow]]) { const ring = new THREE.Mesh(new THREE.RingGeometry(r - 0.06, r, 96), m); ring.rotation.x = -Math.PI / 2; ring.position.y = 0.37; g.add(ring); }
  const table = new THREE.Mesh(new THREE.CylinderGeometry(2.6, 3, 1.1, 48), M.graphite); table.position.y = 0.9; table.castShadow = true;  // (table removed: the assigned agent stands here)
  const top = new THREE.Mesh(new THREE.CylinderGeometry(2.5, 2.5, 0.05, 48), M.cyanGlow); top.position.y = 1.48;
  // hologram: wireframe globe + tilted rings + light cone, animated in updateCommand
  const holo = new THREE.Group(); holo.position.y = 3.2;  // kept detached so live.js/updateCommand stay valid
  holo.add(new THREE.Mesh(new THREE.IcosahedronGeometry(1.1, 2), M.holo));
  for (const t of [0.4, -0.4]) { const r = new THREE.Mesh(new THREE.TorusGeometry(1.7, 0.015, 6, 80), M.cyanGlow); r.rotation.set(Math.PI / 2 + t, 0, t); holo.add(r); }
  const cone = new THREE.Mesh(new THREE.CylinderGeometry(2.4, 0.4, 2.4, 40, 1, true), M.holoFill); cone.position.y = 2.2;
  // five character slots (anchors), equally spaced on a circle; anchor +z is the direction the character faces
  ['ironman', 'captain', 'spiderman', 'hulk', 'blackwidow'].forEach((id, i) => {
    const s = slot(i), pad = new THREE.Object3D(); pad.name = 'coreSlot_' + id;
    pad.position.set(s.x, 0.37, s.z); pad.rotation.y = s.yaw; g.add(pad); anchors[id] = pad;
  });
  g.userData = { holo, anchors }; return g;
}
export function updateCommand(g, time) { const h = g.userData.holo; h.rotation.y = time * 0.35; h.children[0].rotation.x = time * 0.12; h.position.y = 3.2 + Math.sin(time) * 0.06; }
