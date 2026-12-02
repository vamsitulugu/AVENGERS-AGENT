import * as THREE from '../vendor/three.module.js';
import { M } from './materials.js';
import { screenMaterial } from './screens.js';
// One workstation = desk + curved ultra-wide + two side monitors + keyboard slab.
// `anchor` is an empty Object3D in front of the desk: the future home of an agent character.
function station(id, i) {
  const g = new THREE.Group(); g.name = 'station_' + id;
  const desk = new THREE.Mesh(new THREE.BoxGeometry(5, 0.2, 2.2), M.metal); desk.position.y = 1.1; desk.castShadow = desk.receiveShadow = true; g.add(desk);
  const base = new THREE.Mesh(new THREE.BoxGeometry(4.6, 1.1, 1.8), M.graphite); base.position.y = 0.55; base.castShadow = true; g.add(base);
  const edge = new THREE.Mesh(new THREE.BoxGeometry(5, 0.05, 0.05), M.cyanGlow); edge.position.set(0, 1.22, 1.1); g.add(edge);
  const curved = new THREE.Mesh(new THREE.CylinderGeometry(3.2, 3.2, 1.7, 24, 1, true, Math.PI - 0.55, 1.1), screenMaterial(i, true));
  curved.material.side = THREE.BackSide; curved.scale.x = -1; curved.position.set(0, 2.55, 3.2 - 0.6); curved.rotation.y = 0; g.add(curved);
  const frame = new THREE.Mesh(new THREE.BoxGeometry(3.6, 0.1, 0.1), M.metal); frame.position.set(0, 1.65, 0.65); g.add(frame);
  for (const sx of [-1, 1]) { const s = new THREE.Mesh(new THREE.PlaneGeometry(1.5, 1.1), screenMaterial(i + 2 + sx)); s.position.set(sx * 2.35, 2.2, 0.2); s.rotation.y = -sx * 0.55; g.add(s); }
  const kb = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.04, 0.5), M.light); kb.material = M.graphite; kb.position.set(0, 1.23, 0.55); g.add(kb);
  const anchor = new THREE.Object3D(); anchor.name = 'anchor_' + id; anchor.position.set(0, 0, 2.2); anchor.rotation.y = Math.PI; g.add(anchor);
  g.userData.anchor = anchor; return g;
}
// five stations on a shallow arc across the north half of the lab (one per future specialist)
export function buildWorkstations() {
  const g = new THREE.Group(); g.name = 'workstations'; const anchors = {};
  ['ironman', 'captain', 'spiderman', 'hulk', 'blackwidow'].forEach((id, i) => {
    const a = (i - 2) * 0.42, R = 21;
    const s = station(id, i); s.position.set(Math.sin(a) * R, 0, -Math.cos(a) * R + 3); s.rotation.y = -a; g.add(s); anchors[id] = s.userData.anchor;
  });
  g.userData.anchors = anchors; return g;
}
