import * as THREE from '../vendor/three.module.js';
import { ROOM } from './architecture.js';
import { C } from './materials.js';
// Budget: 1 hemisphere, 1 shadow-casting spot over the core, 4 cheap point lights. Everything else is emissive.
export function buildLighting() {
  const g = new THREE.Group(); g.name = 'lighting';
  g.add(new THREE.HemisphereLight(0x8fb0c8, 0x10151a, 1.5));
  const spot = new THREE.SpotLight(0xcfeeff, 900, 40, 0.75, 0.6, 1.4); spot.position.set(0, ROOM.h - 1, -2); spot.target.position.set(0, 0, -2);
  spot.castShadow = true; spot.shadow.mapSize.set(1536, 1536); spot.shadow.bias = -0.0004; g.add(spot, spot.target);
  for (const [x, z, c, i] of [[-17, -17, C.cyan, 260], [17, -17, C.cyan, 260], [-14, 12, C.cyan, 220], [14, 12, C.cyan, 220]]) { const p = new THREE.PointLight(c, i, 24, 1.6); p.position.set(x, 8, z); g.add(p); }
  return g;
}
