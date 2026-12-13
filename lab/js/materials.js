import * as THREE from '../vendor/three.module.js';
// Real-room look (reference: a Stark workshop): warm concrete walls, light polished concrete floor, dark steel, warm lamps.
// Blue is kept ONLY for screens, holograms, tube lights and LEDs (C.cyan / M.cyanGlow / M.holo).
let seed = 11; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const tex = (w, h, draw, rep) => {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  if (rep) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(...rep); } return t;
};
// speckle + soft blotches so a flat colour reads as real concrete
function grain(g, w, h, { dots = 9000, blots = 40, dark = '40,30,20', light = '255,245,225', blotA = 0.07 } = {}) {
  for (let i = 0; i < blots; i++) {
    const x = rnd() * w, y = rnd() * h, r = 30 + rnd() * 110, d = rnd() < 0.55, gr = g.createRadialGradient(x, y, 0, x, y, r);
    gr.addColorStop(0, `rgba(${d ? dark : light},${blotA * (0.4 + rnd())})`); gr.addColorStop(1, `rgba(${d ? dark : light},0)`);
    g.fillStyle = gr; g.fillRect(x - r, y - r, r * 2, r * 2);
  }
  for (let i = 0; i < dots; i++) { g.fillStyle = `rgba(${rnd() < 0.5 ? dark : light},${0.04 + rnd() * 0.1})`; g.fillRect(rnd() * w, rnd() * h, 1 + rnd() * 2, 1 + rnd() * 2); }
}
// poured-concrete wall: formwork panel seams and tie holes
const wallTex = tex(512, 512, (g, w, h) => {
  g.fillStyle = '#b29d80'; g.fillRect(0, 0, w, h); grain(g, w, h);
  g.strokeStyle = 'rgba(60,45,30,.55)'; g.lineWidth = 3; g.strokeRect(0, 0, w, h);
  g.strokeStyle = 'rgba(255,240,215,.18)'; g.lineWidth = 2; g.strokeRect(4, 4, w - 8, h - 8);
  g.fillStyle = 'rgba(45,33,22,.55)'; for (const x of [w * 0.2, w * 0.8]) for (const y of [h * 0.25, h * 0.75]) { g.beginPath(); g.arc(x, y, 5, 0, 7); g.fill(); }
}, [10, 3]);
const ceilTex = wallTex.clone(); ceilTex.repeat.set(10, 12); ceilTex.needsUpdate = true;
// polished concrete floor: big slabs with thin joints
const floorTex = tex(512, 512, (g, w, h) => {
  g.fillStyle = '#8c8880'; g.fillRect(0, 0, w, h); grain(g, w, h, { dots: 5000, blots: 45, blotA: 0.05, dark: '55,50,44', light: '255,255,250' });
  g.strokeStyle = 'rgba(40,36,30,.7)'; g.lineWidth = 3; g.strokeRect(0, 0, w, h);
  g.strokeStyle = 'rgba(255,255,255,.12)'; g.lineWidth = 1.5; g.strokeRect(3, 3, w - 6, h - 6);
}, [8, 10]);
export const C = { cyan: 0x2fd6ff, red: 0xff3b3b, white: 0xfff2dc };
const std = (o) => new THREE.MeshStandardMaterial(o);
export const M = {
  floor: std({ map: floorTex, roughness: 0.3, metalness: 0.05 }),
  wall: std({ map: wallTex, roughness: 0.92, metalness: 0 }),
  ceiling: std({ map: ceilTex, color: 0x6c6a67, roughness: 0.95, metalness: 0 }),
  metal: std({ color: 0x2f2e2d, roughness: 0.4, metalness: 0.85 }),
  graphite: std({ color: 0x23211f, roughness: 0.55, metalness: 0.45 }),
  graphiteBothSides: std({ color: 0x23211f, roughness: 0.5, metalness: 0.5, side: THREE.DoubleSide }),
  skirt: std({ color: 0x2b2927, roughness: 0.6, metalness: 0.5 }),
  paintRed: std({ color: 0x8e2420, roughness: 0.5, metalness: 0.25 }),
  light: new THREE.MeshBasicMaterial({ color: C.white }),
  cyanGlow: new THREE.MeshBasicMaterial({ color: C.cyan }),
  redGlow: new THREE.MeshBasicMaterial({ color: C.red }),
  holo: new THREE.MeshBasicMaterial({ color: C.cyan, wireframe: true, transparent: true, opacity: 0.55, depthWrite: false }),
  holoFill: new THREE.MeshBasicMaterial({ color: C.cyan, transparent: true, opacity: 0.08, side: THREE.DoubleSide, depthWrite: false }),
};
// reflections for the room's own surfaces only (characters keep their own look)
export function setRoomEnvironment(envTexture) {
  for (const m of [M.floor, M.wall, M.ceiling, M.metal, M.graphite, M.graphiteBothSides, M.skirt, M.paintRed]) { m.envMap = envTexture; m.needsUpdate = true; }
  M.floor.envMapIntensity = 0.9; M.wall.envMapIntensity = 0.25; M.ceiling.envMapIntensity = 0.2; M.metal.envMapIntensity = 0.8; M.graphite.envMapIntensity = 0.8; M.skirt.envMapIntensity = 0.8; M.paintRed.envMapIntensity = 0.8;
}
