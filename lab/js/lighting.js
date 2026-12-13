import * as THREE from '../vendor/three.module.js';
import { ROOM } from './architecture.js';
// Budget: 1 hemisphere, 1 shadow-casting spot over the core, 4 cheap point lights. Everything else is emissive.
// Warm workshop light (like the reference); the two cool lights sit by the big wall screens so only they glow blue.
export function buildLighting() {
  const g = new THREE.Group(); g.name = 'lighting';
  g.add(new THREE.HemisphereLight(0xe3e8ee, 0x7d756a, 2.1));   // daylight from above, warm bounce from the floor
  const spot = new THREE.SpotLight(0xfff0dc, 1100, 44, 0.8, 0.6, 1.4); spot.position.set(0, ROOM.h - 1, -2); spot.target.position.set(0, 0, -2);
  spot.castShadow = true; spot.shadow.mapSize.set(1536, 1536); spot.shadow.bias = -0.0004; g.add(spot, spot.target);
  for (const [x, z, c, i] of [[-17, -17, 0x8fd4ff, 70], [17, -17, 0x8fd4ff, 70], [-14, 12, 0xffe6c4, 240], [14, 12, 0xffe6c4, 240]]) { const p = new THREE.PointLight(c, i, 26, 1.6); p.position.set(x, 4.5, z); g.add(p); }
  return g;
}
