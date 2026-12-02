import * as THREE from '../vendor/three.module.js';
const KINDS = ['graph', 'text', 'grid', 'radar', 'bars', 'map'];
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const pool = [];
function draw(g, w, h, kind, t) {
  g.fillStyle = '#04090e'; g.fillRect(0, 0, w, h);
  g.strokeStyle = '#2fd6ff'; g.fillStyle = '#2fd6ff'; g.lineWidth = 2; g.font = '14px Consolas,monospace';
  g.globalAlpha = 0.9; g.strokeRect(6, 6, w - 12, h - 12); g.globalAlpha = 1;
  if (kind === 'graph') { g.beginPath(); for (let x = 12; x < w - 12; x += 6) { const y = h / 2 + Math.sin(x * 0.03 + t) * h * 0.25 + Math.sin(x * 0.11 - t * 2) * 12; x === 12 ? g.moveTo(x, y) : g.lineTo(x, y); } g.stroke(); }
  if (kind === 'text') for (let i = 0; i < 14; i++) { g.globalAlpha = 0.4 + 0.6 * ((i * 7 + Math.floor(t)) % 5) / 5; g.fillRect(16, 18 + i * 16, 30 + ((i * 53) % 140), 6); g.fillRect(200, 18 + i * 16, 20 + ((i * 29) % 60), 6); } 
  if (kind === 'grid') for (let i = 0; i < 12; i++) for (let j = 0; j < 6; j++) { g.globalAlpha = 0.15 + 0.85 * Math.abs(Math.sin(i * 3.1 + j * 1.7 + t)); g.fillRect(16 + i * 20, 20 + j * 20, 14, 14); }
  if (kind === 'radar') { const r = Math.min(w, h) * 0.38; for (let k = 1; k <= 3; k++) { g.beginPath(); g.arc(w / 2, h / 2, r * k / 3, 0, 7); g.stroke(); } g.beginPath(); g.moveTo(w / 2, h / 2); g.lineTo(w / 2 + Math.cos(t * 2) * r, h / 2 + Math.sin(t * 2) * r); g.stroke(); }
  if (kind === 'bars') for (let i = 0; i < 16; i++) { const v = 0.2 + 0.7 * Math.abs(Math.sin(i * 1.3 + t * 0.8)); g.fillRect(16 + i * 14, h - 14 - v * (h - 40), 9, v * (h - 40)); }
  if (kind === 'map') for (let i = 0; i < 60; i++) { g.globalAlpha = 0.3 + 0.7 * rnd(); g.fillRect(12 + rnd() * (w - 24), 12 + rnd() * (h - 24), 3, 3); }
  g.globalAlpha = 1;
}
export function screenMaterial(i, live = false) {
  const kind = KINDS[i % KINDS.length];
  const c = document.createElement('canvas'); c.width = 256; c.height = 128;
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace;
  const m = new THREE.MeshBasicMaterial({ map: t, toneMapped: false });
  const s = { c, t, kind, live, g: c.getContext('2d') }; draw(s.g, 256, 128, kind, i); t.needsUpdate = true; pool.push(s); return m;
}
let acc = 0;
export function updateScreens(dt, time) {  // live screens refresh at ~3 fps, everything else stays static
  acc += dt; if (acc < 0.33) return; acc = 0;
  for (const s of pool) if (s.live) { draw(s.g, 256, 128, s.kind, time); s.t.needsUpdate = true; }
}
