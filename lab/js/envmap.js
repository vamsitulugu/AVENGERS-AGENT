import * as THREE from '../vendor/three.module.js';
// A small made-up room used ONLY for reflections: warm concrete walls, bright warm ceiling lamps, cool daylight bands, a few blue screens.
// Built once at start-up (a fraction of a second); it makes the polished floor and the dark steel look real.
export function buildEnvironment(renderer) {
  const s = new THREE.Scene();
  const mat = (r, g, b) => new THREE.MeshBasicMaterial({ color: new THREE.Color(r, g, b), side: THREE.DoubleSide });
  s.add(new THREE.Mesh(new THREE.BoxGeometry(60, 28, 60), mat(0.42, 0.36, 0.28)));            // concrete room
  const box = (w, h, d, x, y, z, m) => { const o = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), m); o.position.set(x, y, z); s.add(o); };
  for (const x of [-16, -8, 0, 8, 16]) box(0.6, 0.2, 50, x, 13.5, 0, mat(7, 6.2, 4.8));      // ceiling lamps (warm white)
  for (const x of [-29.5, 29.5]) for (const z of [-20, -4, 12]) box(0.3, 3, 10, x, 8, z, mat(1.6, 2.0, 2.6));   // daylight windows (cool)
  for (const x of [-12, 0, 12]) box(10, 4, 0.3, x, 6, -29.5, mat(0.25, 1.0, 1.6));            // blue wall screens
  const pm = new THREE.PMREMGenerator(renderer), rt = pm.fromScene(s, 0.035); pm.dispose();
  s.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
  return rt.texture;
}
