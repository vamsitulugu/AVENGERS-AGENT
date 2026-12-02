import * as THREE from '../vendor/three.module.js';
const tex = (w, h, draw, rep) => {
  const c = document.createElement('canvas'); c.width = w; c.height = h; draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4;
  if (rep) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(...rep); } return t;
};
const floorTex = tex(512, 512, (g, w, h) => {
  g.fillStyle = '#161c23'; g.fillRect(0, 0, w, h);
  g.strokeStyle = '#3a4a58'; g.lineWidth = 4; g.strokeRect(0, 0, w, h);
  g.strokeStyle = '#222c36'; g.lineWidth = 1; g.beginPath(); g.moveTo(w / 2, 0); g.lineTo(w / 2, h); g.moveTo(0, h / 2); g.lineTo(w, h / 2); g.stroke();
}, [12, 15]);
const panelTex = tex(256, 256, (g, w, h) => {
  g.fillStyle = '#12161b'; g.fillRect(0, 0, w, h); g.strokeStyle = '#1e262e'; g.lineWidth = 2;
  g.strokeRect(2, 2, w - 4, h - 4); g.beginPath(); g.moveTo(0, h / 2); g.lineTo(w, h / 2); g.stroke();
}, [10, 3]);
export const C = { cyan: 0x2fd6ff, red: 0xff3b3b, white: 0xdff6ff };
const std = (o) => new THREE.MeshStandardMaterial(o);
export const M = {
  floor: std({ map: floorTex, roughness: 0.22, metalness: 0.5 }),
  wall: std({ map: panelTex, color: 0xc4ccd3, roughness: 0.6, metalness: 0.4 }),
  metal: std({ color: 0x1a1f25, roughness: 0.4, metalness: 0.85 }),
  graphite: std({ color: 0x0f1317, roughness: 0.6, metalness: 0.5 }),
  light: new THREE.MeshBasicMaterial({ color: C.white }),
  cyanGlow: new THREE.MeshBasicMaterial({ color: C.cyan }),
  redGlow: new THREE.MeshBasicMaterial({ color: C.red }),
  holo: new THREE.MeshBasicMaterial({ color: C.cyan, wireframe: true, transparent: true, opacity: 0.55, depthWrite: false }),
  holoFill: new THREE.MeshBasicMaterial({ color: C.cyan, transparent: true, opacity: 0.08, side: THREE.DoubleSide, depthWrite: false }),
};
