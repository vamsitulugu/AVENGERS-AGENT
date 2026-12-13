import * as THREE from '../vendor/three.module.js';
// Real-room look (reference: a Stark workshop): gray panelled walls, light polished concrete floor, dark steel, warm lamps.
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
// charcoal-gray painted wall with moulded wall panels (reference: grey panelled living room)
const wallTex = tex(512, 512, (g, w, h) => {
  g.fillStyle = '#3a3d42'; g.fillRect(0, 0, w, h); grain(g, w, h, { dots: 4000, blots: 30, blotA: 0.05, dark: '8,9,11', light: '170,176,188' });
  g.strokeStyle = 'rgba(5,6,8,.5)'; g.lineWidth = 3; g.strokeRect(0, 0, w, h);
  g.strokeStyle = 'rgba(255,255,255,.08)'; g.lineWidth = 2; g.strokeRect(4, 4, w - 8, h - 8);
  // raised moulding frame: light edge top/left, shadow edge bottom/right
  const x0 = 46, y0 = 46, x1 = w - 46, y1 = h - 46; g.lineWidth = 4; g.lineCap = 'square';
  g.strokeStyle = 'rgba(255,255,255,.16)'; g.beginPath(); g.moveTo(x0, y1); g.lineTo(x0, y0); g.lineTo(x1, y0); g.stroke();
  g.strokeStyle = 'rgba(0,0,0,.5)'; g.beginPath(); g.moveTo(x1, y0); g.lineTo(x1, y1); g.lineTo(x0, y1); g.stroke();
}, [10, 3]);
const ceilTex = wallTex.clone(); ceilTex.repeat.set(10, 12); ceilTex.needsUpdate = true;
// polished concrete floor: big slabs with thin joints
const floorTex = tex(512, 512, (g, w, h) => {
  g.fillStyle = '#0c0c0d'; g.fillRect(0, 0, w, h); grain(g, w, h, { dots: 3500, blots: 30, blotA: 0.05, dark: '0,0,0', light: '120,122,126' });
  g.strokeStyle = 'rgba(0,0,0,.9)'; g.lineWidth = 3; g.strokeRect(0, 0, w, h);
  g.strokeStyle = 'rgba(255,255,255,.14)'; g.lineWidth = 1.5; g.strokeRect(3, 3, w - 6, h - 6);
}, [8, 10]);
export const C = { cyan: 0x2fd6ff, red: 0xff3b3b, white: 0xfff2dc };
const std = (o) => new THREE.MeshStandardMaterial(o);
export const M = {
  floor: std({ map: floorTex, roughness: 0.3, metalness: 0.05 }),
  wall: std({ map: wallTex, roughness: 0.92, metalness: 0 }),
  ceiling: std({ map: ceilTex, color: 0xffffff, roughness: 0.95, metalness: 0 }),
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
