import * as THREE from '../vendor/three.module.js';
import { M, C } from './materials.js';
import { screenMaterial } from './screens.js';
import { HEIGHTS } from './avatars.js?v=13';
import { GAP } from './layout.js';
export const CORE_POS = new THREE.Vector3(0, 0, -2);
// TEAM RING: the five characters stand in a circle on the platform, equally spaced (72 degrees apart); each has its own live glass screen.
// Retune the whole formation here. Units are metres, in the platform's own frame (x = right, z = towards the viewer).
export const TEAM = {
  radius: 6.6 - GAP,     // radius of the circle the characters stand on (platform rings are at 3.6 / 6.2 / 8.6). Originally 5.0; raise to stand closer to the desk, lower to stand further back
  face: 'out',     // 'out' = everyone faces away from the centre (faces visible from outside); 'in' = everyone faces the centre
  deskIn: 7.4,     // inner radius of the round desk (its outer edge sits on the platform's outer blue ring, r = 8.6)
  deskOut: 8.6,    // outer radius of the round desk
  deskTop: 1.4,    // height of the desk top above the platform
  panelUp: 2.55,   // height of each glass screen's centre above the platform (it stands on the desk)
  panelFront: 1.65 + GAP, // how far each screen stands in FRONT of its character. Keep radius + panelFront = 8.25 so the desk, keyboards and screens stay put when you move the characters
  panelW: 4.0,     // screen width (the gap between neighbouring screens on the desk is about 9 m)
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
  // round command desk: a full ring along the platform's outer blue circle, in front of all five characters
  const dm = new THREE.MeshStandardMaterial({ color: 0x0d151c, metalness: 0.7, roughness: 0.35, side: THREE.DoubleSide }), y0 = 0.36;
  const desk = new THREE.Mesh(new THREE.LatheGeometry([[TEAM.deskOut, y0], [TEAM.deskOut, TEAM.deskTop], [TEAM.deskIn, TEAM.deskTop], [TEAM.deskIn, y0]].map(([r, y]) => new THREE.Vector2(r, y)), 128), dm);
  desk.castShadow = desk.receiveShadow = true; g.add(desk);
  const band = (r, y, h) => { const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, 128, 1, true), M.cyanGlow); m.position.y = y; return m; };
  g.add(band(TEAM.deskOut + 0.01, TEAM.deskTop * 0.55, 0.07), band(TEAM.deskIn - 0.01, TEAM.deskTop * 0.55, 0.05));  // glowing blue lines on the outer and inner wall
  for (const [r0, r1, m] of [[TEAM.deskOut - 0.12, TEAM.deskOut, M.cyanGlow], [TEAM.deskIn, TEAM.deskIn + 0.08, M.cyanGlow]]) { const e = new THREE.Mesh(new THREE.RingGeometry(r0, r1, 128), m); e.rotation.x = -Math.PI / 2; e.position.y = TEAM.deskTop + 0.01; g.add(e); }  // blue edge lines on the desk top
  // a glowing work pad on the desk in front of every character, where its screen stands
  for (let i = 0; i < 5; i++) { const s = slot(i), th = Math.atan2(s.x, s.z), len = 0.5, mid = (TEAM.deskIn + TEAM.deskOut) / 2;
    const pad = new THREE.Mesh(new THREE.RingGeometry(mid - 0.45, mid + 0.45, 32, 1, th - Math.PI / 2 - len / 2, len), M.cyanGlow); pad.rotation.x = -Math.PI / 2; pad.position.y = TEAM.deskTop + 0.012; g.add(pad); }
  // keyboard + small instruments on the desk in front of every character (local frame: +z = outwards, x = sideways)
  const kbm = new THREE.MeshStandardMaterial({ color: 0x0a1016, metalness: 0.6, roughness: 0.4 });
  const box = (w, h, d, x, y, z, m = kbm) => { const o = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); o.position.set(x, y, z); o.castShadow = true; return o; };
  for (let i = 0; i < 5; i++) { const s = slot(i), th = Math.atan2(s.x, s.z), r = TEAM.radius + TEAM.panelFront - 0.55, u = TEAM.deskTop, set = new THREE.Group();
    set.position.set(Math.sin(th) * r, u, Math.cos(th) * r); set.rotation.y = th;
    // keyboard on its own stand at this hero's hand height (same 0.6 H up, 0.25 H forward as anim.js)
    const h = HEIGHTS[['ironman', 'captain', 'spiderman', 'hulk', 'blackwidow'][i]], ky = 0.6 * h + 0.37 - u, kz = TEAM.radius + 0.25 * h + GAP - r;
    set.add(box(1.35, 0.06, 0.46, 0, ky - 0.03, kz));  // keyboard body
    set.add(box(0.07, 0.6 * h, 0.07, 0, ky - 0.06 - 0.3 * h, kz + 0.12));  // stand
    for (let k = 0; k < 4; k++) set.add(box(1.2, 0.012, 0.06, 0, ky + 0.006, kz - 0.16 + k * 0.105, M.cyanGlow));  // glowing key rows
    set.add(box(0.28, 0.03, 0.2, 1.0, 0.015, 0.02));  // mouse pad
    set.add(box(0.12, 0.05, 0.18, 1.0, 0.055, 0.02, M.cyanGlow));  // mouse
    set.add(box(0.7, 0.14, 0.44, -1.2, 0.07, 0));  // control module with knobs and a slider
    for (let k = 0; k < 3; k++) { const kn = new THREE.Mesh(new THREE.CylinderGeometry(0.07, 0.07, 0.07, 16), M.cyanGlow); kn.position.set(-1.4 + k * 0.2, 0.17, -0.08); set.add(kn); }
    set.add(box(0.5, 0.012, 0.05, -1.2, 0.146, 0.12, M.cyanGlow));
    const em = new THREE.Group(); em.position.set(1.75, 0, 0.05);  // small holo emitter: base, glowing ring, light cone
    const eb = new THREE.Mesh(new THREE.CylinderGeometry(0.26, 0.3, 0.1, 24), kbm); eb.position.y = 0.05; const er = new THREE.Mesh(new THREE.TorusGeometry(0.2, 0.012, 6, 32), M.cyanGlow); er.rotation.x = Math.PI / 2; er.position.y = 0.11;
    const ec = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.04, 0.55, 24, 1, true), M.holoFill); ec.position.y = 0.4; em.add(eb, er, ec); set.add(em);
    g.add(set); }
  // five character slots (anchors), equally spaced on a circle; anchor +z is the direction the character faces
  ['ironman', 'captain', 'spiderman', 'hulk', 'blackwidow'].forEach((id, i) => {
    const s = slot(i), pad = new THREE.Object3D(); pad.name = 'coreSlot_' + id;
    pad.position.set(s.x, 0.37, s.z); pad.rotation.y = s.yaw; g.add(pad); anchors[id] = pad;
  });
  g.userData = { holo, anchors }; return g;
}
export function updateCommand(g, time) { const h = g.userData.holo; h.rotation.y = time * 0.35; h.children[0].rotation.x = time * 0.12; h.position.y = 3.2 + Math.sin(time) * 0.06; }
