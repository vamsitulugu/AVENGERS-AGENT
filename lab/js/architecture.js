import * as THREE from '../vendor/three.module.js';
import { M } from './materials.js';
import { screenMaterial } from './screens.js';
export const ROOM = { w: 48, d: 60, h: 14 };
// a pale daylight sky for the windows (haze at the horizon, soft blue above)
const skyMat = (() => { const c = document.createElement('canvas'); c.width = 8; c.height = 64; const g = c.getContext('2d'), gr = g.createLinearGradient(0, 0, 0, 64);
  gr.addColorStop(0, '#9cc4ea'); gr.addColorStop(1, '#eef4fa'); g.fillStyle = gr; g.fillRect(0, 0, 8, 64);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return new THREE.MeshBasicMaterial({ map: t, toneMapped: false }); })();
const box = (w, h, d, m, x, y, z, parent, shadow = false) => { const o = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); o.position.set(x, y, z); o.castShadow = o.receiveShadow = shadow; parent.add(o); return o; };

export function buildArchitecture() {
  const g = new THREE.Group(); g.name = 'architecture';
  const { w, d, h } = ROOM;
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(w, d), M.floor); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; g.add(floor);
  const ceil = new THREE.Mesh(new THREE.PlaneGeometry(w, d), M.ceiling); ceil.rotation.x = Math.PI / 2; ceil.position.y = h; g.add(ceil);
  // walls (inside faces) with a dark steel skirting
  for (const [x, z, ry, len] of [[0, -d / 2, 0, w], [0, d / 2, Math.PI, w], [-w / 2, 0, Math.PI / 2, d], [w / 2, 0, -Math.PI / 2, d]]) {
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(len, h), M.wall); wall.position.set(x, h / 2, z); wall.rotation.y = ry; wall.receiveShadow = true; g.add(wall);
    const strip = new THREE.Mesh(new THREE.PlaneGeometry(len, 0.6), M.skirt); strip.position.set(x, 0.3, z); strip.rotation.y = ry; strip.translateZ(0.02); g.add(strip);
  }
  // ceiling: instanced cross-beams + main trusses + recessed light strips
  const beams = new THREE.InstancedMesh(new THREE.BoxGeometry(w, 0.5, 0.6), M.metal, 11);
  const dummy = new THREE.Object3D();
  for (let i = 0; i < 11; i++) { dummy.position.set(0, h - 0.35, -d / 2 + 3 + i * 5.4); dummy.updateMatrix(); beams.setMatrixAt(i, dummy.matrix); }
  g.add(beams);
  for (const x of [-16, -8, 0, 8, 16]) { box(0.7, 0.9, d, M.metal, x, h - 0.6, 0, g); box(0.25, 0.06, d - 4, M.light, x, h - 1.08, 0, g); }
  // daylight windows high on both long walls (between the columns), steel frames and mullions
  for (const sx of [-1, 1]) for (const z of [-15, -1, 13]) {
    const x = sx * 23.9;
    box(0.25, 2.9, 10.2, M.metal, x, 11, z, g);
    const glass = new THREE.Mesh(new THREE.PlaneGeometry(9.7, 2.4), skyMat); glass.position.set(x - sx * 0.14, 11, z); glass.rotation.y = sx * -Math.PI / 2; g.add(glass);
    for (const k of [-3.2, -1.07, 1.07, 3.2]) box(0.3, 2.5, 0.12, M.metal, x - sx * 0.1, 11, z + k, g);
    box(0.3, 0.1, 9.8, M.metal, x - sx * 0.1, 11, z, g);
  }
  // pendant work lamps on rods from the ceiling beams
  for (const x of [-11, 11]) for (const z of [-22, -10, 2, 14]) {
    box(0.05, 3.2, 0.05, M.metal, x, h - 2, z, g);
    const shade = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.85, 0.75, 20, 1, true), M.graphite); shade.material = M.graphiteBothSides; shade.position.set(x, h - 3.75, z); g.add(shade);
    const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.26, 12, 8), M.light); bulb.position.set(x, h - 4.0, z); g.add(bulb);
  }
  // structural columns with light seams
  for (const sx of [-1, 1]) for (let i = 0; i < 4; i++) { const z = -22 + i * 14; box(1.6, h, 1.6, M.metal, sx * 22.4, h / 2, z, g, true); box(0.12, h - 2, 0.12, M.cyanGlow, sx * 21.55, h / 2, z, g); }
  // red painted cable tray at the ceiling edge, one per long wall
  for (const sx of [-1, 1]) box(0.3, 0.2, d - 2, M.paintRed, sx * 23.8, h - 1.2, 0, g);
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
