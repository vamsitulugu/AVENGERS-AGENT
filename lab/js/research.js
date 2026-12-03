import * as THREE from '../vendor/three.module.js';
import { M } from './materials.js';
import { screenMaterial } from './screens.js';
// Four research / analysis consoles in the open southern half, each with a computing cabinet and a holographic data panel.
// Shared geometry and materials; no extra lights. Holo panels are additive, so their dark areas are see-through.
function unit(i, side) {
  const g = new THREE.Group(); g.name = 'research_' + i;
  const body = new THREE.Mesh(new THREE.BoxGeometry(3.2, 1.0, 1.4), M.graphite); body.position.y = 0.5; body.castShadow = body.receiveShadow = true; g.add(body);
  const top = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.1, 1.6), M.metal); top.position.y = 1.05; top.castShadow = true; g.add(top);
  const edge = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.04, 0.04), M.cyanGlow); edge.position.set(0, 1.05, 0.8); g.add(edge);
  const slope = new THREE.Mesh(new THREE.BoxGeometry(3.0, 0.08, 0.9), M.metal); slope.position.set(0, 1.35, -0.1); slope.rotation.x = -0.5; g.add(slope);
  const scr = new THREE.Mesh(new THREE.PlaneGeometry(2.8, 0.75), screenMaterial(i + 1, true)); scr.position.set(0, 1.4, -0.06); scr.rotation.x = -0.5 - Math.PI / 2 * 0; scr.position.z += 0.02; scr.rotation.x = -0.5; scr.translateZ(0.05); g.add(scr);
  const rack = new THREE.Mesh(new THREE.BoxGeometry(1.1, 3.4, 1.2), M.metal); rack.position.set(side * 2.5, 1.7, -0.2); rack.castShadow = true; g.add(rack);
  const strip = new THREE.Mesh(new THREE.BoxGeometry(0.06, 2.8, 0.04), M.cyanGlow); strip.position.set(side * 2.5 - side * 0.3, 1.7, 0.42); g.add(strip);
  const hm = screenMaterial(i + 4, true); Object.assign(hm, { transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.75, side: THREE.DoubleSide });
  const holo = new THREE.Mesh(new THREE.PlaneGeometry(2.6, 1.5), hm); holo.position.set(0, 3.1, -0.3); g.add(holo);
  const fr = new THREE.Mesh(new THREE.BoxGeometry(2.7, 0.025, 0.025), M.cyanGlow); fr.position.set(0, 3.86, -0.3); g.add(fr);
  const fb = fr.clone(); fb.position.y = 2.34; g.add(fb);
  return g;
}
export function buildResearch() {
  const g = new THREE.Group(); g.name = 'research';
  [[-14.5, 12.5, 1], [14.5, 12.5, -1], [-14.5, 21, 1], [14.5, 21, -1]].forEach(([x, z, side], i) => {
    const u = unit(i, side); u.position.set(x, 0, z); u.rotation.y = side * (Math.PI / 2 + 0.55) * -1 + Math.PI; g.add(u);
  });
  return g;
}
