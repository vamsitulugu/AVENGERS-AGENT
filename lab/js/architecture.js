import * as THREE from '../vendor/three.module.js';
import { M } from './materials.js';
import { screenMaterial } from './screens.js';
export const ROOM = { w: 48, d: 60, h: 14 };
const box = (w, h, d, m, x, y, z, parent, shadow = false) => { const o = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); o.position.set(x, y, z); o.castShadow = o.receiveShadow = shadow; parent.add(o); return o; };

export function buildArchitecture() {
  const g = new THREE.Group(); g.name = 'architecture';
  const { w, d, h } = ROOM;
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), M.floor); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; g.add(floor);
  const ceil = new THREE.Mesh(new THREE.PlaneGeometry(w, d), M.graphite); ceil.rotation.x = Math.PI / 2; ceil.position.y = h; g.add(ceil);
  // walls (inside faces) with a darker plinth and a glowing baseboard
  for (const [x, z, ry, len] of [[0, -d / 2, 0, w], [0, d / 2, Math.PI, w], [-w / 2, 0, Math.PI / 2, d], [w / 2, 0, -Math.PI / 2, d]]) {
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(len, h), M.wall); wall.position.set(x, h / 2, z); wall.rotation.y = ry; wall.receiveShadow = true; g.add(wall);
    const strip = new THREE.Mesh(new THREE.PlaneGeometry(len, 0.12), M.cyanGlow); strip.position.set(x, 0.35, z); strip.rotation.y = ry; strip.translateZ(0.02); g.add(strip);
  }
  // ceiling: instanced cross-beams + main trusses + recessed light strips
  const beams = new THREE.InstancedMesh(new THREE.BoxGeometry(w, 0.5, 0.6), M.metal, 11);
  const dummy = new THREE.Object3D();
  for (let i = 0; i < 11; i++) { dummy.position.set(0, h - 0.35, -d / 2 + 3 + i * 5.4); dummy.updateMatrix(); beams.setMatrixAt(i, dummy.matrix); }
  g.add(beams);
  for (const x of [-16, -8, 0, 8, 16]) { box(0.7, 0.9, d, M.metal, x, h - 0.6, 0, g); box(0.25, 0.06, d - 4, M.light, x, h - 1.08, 0, g); }
  // emissive floor lanes leading to the core (cheap guidance lines, no extra lights)
  for (const x of [-4, 4]) box(0.08, 0.02, 26, M.cyanGlow, x, 0.012, 17, g);
  for (const z of [-12, 16]) box(34, 0.02, 0.08, M.cyanGlow, 0, 0.012, z, g);
  // structural columns with light seams
  for (const sx of [-1, 1]) for (let i = 0; i < 4; i++) { const z = -22 + i * 14; box(1.6, h, 1.6, M.metal, sx * 22.4, h / 2, z, g, true); box(0.12, h - 2, 0.12, M.cyanGlow, sx * 21.55, h / 2, z, g); }
  // red accent line at the ceiling edge, one per long wall
  for (const sx of [-1, 1]) box(0.1, 0.1, d - 2, M.redGlow, sx * 23.9, h - 1.2, 0, g);
  return g;
}

// giant wall displays: one monolithic back wall + wing screens on the side walls
export function buildWallDisplays() {
  const g = new THREE.Group(); g.name = 'wallDisplays';
  const { w, d } = ROOM;
  const big = (mat, W, H, x, y, z, ry) => { const f = new THREE.Mesh(new THREE.BoxGeometry(W + 0.5, H + 0.5, 0.3), M.metal); f.position.set(x, y, z); f.rotation.y = ry; g.add(f);
    const s = new THREE.Mesh(new THREE.PlaneGeometry(W, H), mat); s.position.set(0, 0, 0.17); f.add(s); return f; };
  for (let i = 0; i < 3; i++) big(screenMaterial(i * 2, true), 12, 6, -13 + i * 13, 7, -d / 2 + 0.2, 0);
  for (let i = 0; i < 3; i++) { big(screenMaterial(i + 1, i === 1), 9, 4.5, -w / 2 + 0.2, 6.5, -16 + i * 13, Math.PI / 2); big(screenMaterial(i + 3, i === 0), 9, 4.5, w / 2 - 0.2, 6.5, -16 + i * 13, -Math.PI / 2); }
  return g;
}
