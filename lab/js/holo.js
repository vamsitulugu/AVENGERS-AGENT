import * as THREE from '../vendor/three.module.js';
import { AGENT_META, IDS, stationView } from './livestate.js';
import { TEAM } from './command.js?v=8';
// Transparent glass screens showing LIVE agent data (same /api/state snapshot as the status plates): one behind and above each character.
// Drawn on transparent canvases (no opaque background), refreshed only on state change (plus ~4 fps while a task runs).
const hex = (n) => '#' + n.toString(16).padStart(6, '0'), TXT = '#cfefff', DIM = '#5d8aa0';
const fit = (g, s, w) => { s = String(s || ''); if (g.measureText(s).width <= w) return s; while (s.length > 1 && g.measureText(s + '...').width > w) s = s.slice(0, -1); return s + '...'; };
function wrap(g, s, w, max) { const out = []; let line = ''; for (const word of String(s || '').split(/\s+/)) { const t = line ? line + ' ' + word : word; if (g.measureText(t).width > w && line) { out.push(line); line = word; } else line = t; if (out.length >= max) break; } if (line && out.length < max) out.push(line); return out; }
function glass(g, w, h, col) {
  g.clearRect(0, 0, w, h); const gr = g.createLinearGradient(0, 0, w, h); gr.addColorStop(0, 'rgba(120,200,255,0.20)'); gr.addColorStop(1, 'rgba(8,30,46,0.30)'); g.fillStyle = gr; g.fillRect(0, 0, w, h);
  g.fillStyle = 'rgba(255,255,255,0.10)'; g.beginPath(); g.moveTo(0, 0); g.lineTo(w * 0.16, 0); g.lineTo(0, h * 0.3); g.fill();  // glass glint
  g.strokeStyle = col; g.lineWidth = 3; g.strokeRect(4, 4, w - 8, h - 8); g.lineWidth = 7; const L = 46;
  for (const [x, y, dx, dy] of [[4, 4, 1, 1], [w - 4, 4, -1, 1], [4, h - 4, 1, -1], [w - 4, h - 4, -1, -1]]) { g.beginPath(); g.moveTo(x + dx * L, y); g.lineTo(x, y); g.lineTo(x, y + dy * L); g.stroke(); }
}
function drawStation(g, w, h, t, state, online, id) {
  const v = online ? stationView(state, id) : { name: AGENT_META[id].name, status: 'OFFLINE', detail: '', step: '', color: 0x884444, level: 0 }, base = AGENT_META[id].color, col = hex(v.level ? v.color : base);
  glass(g, w, h, col); g.textBaseline = 'alphabetic';
  g.font = 'bold 50px Consolas,monospace'; g.fillStyle = col; g.fillText(v.name, 34, 78);
  g.font = 'bold 28px Consolas,monospace'; g.textAlign = 'right'; g.fillStyle = v.level ? '#ffffff' : DIM; g.fillText(v.status + (v.step ? '  ' + v.step : ''), w - 34, 76); g.textAlign = 'left';
  g.fillStyle = col; g.globalAlpha = 0.5; g.fillRect(34, 96, w - 68, 2); g.globalAlpha = 1;
  g.font = '30px Consolas,monospace'; g.fillStyle = v.level ? TXT : DIM;
  const lines = v.level ? wrap(g, v.detail, w - 68, 2) : ['awaiting assignment']; lines.forEach((l, i) => g.fillText(l, 34, 144 + i * 38));
  const amp = v.level === 2 ? 46 : v.level === 1 ? 20 : 3; g.strokeStyle = col; g.lineWidth = 4; g.beginPath();  // activity wave
  for (let x = 34; x <= w - 34; x += 6) { const y = 262 + Math.sin(x * 0.045 + t * 6) * amp * Math.sin(x * 0.011 + 1); x === 34 ? g.moveTo(x, y) : g.lineTo(x, y); } g.stroke();
  for (let i = 0; i < 18; i++) { const a = v.level ? 0.25 + 0.75 * Math.abs(Math.sin(t * (1.5 + v.level) + i * 0.8)) : 0.08; g.fillStyle = col; g.globalAlpha = 0.75; g.fillRect(34 + i * 22, 360 - 60 * a, 14, 60 * a + 3); } g.globalAlpha = 1;
  g.font = '22px Consolas,monospace'; const own = online ? (state.log || []).filter((l) => l.label === AGENT_META[id].label).slice(-3) : [];
  g.fillStyle = col; g.globalAlpha = 0.5; g.fillRect(34, 398, w - 68, 2); g.globalAlpha = 1;
  if (!own.length) { g.fillStyle = DIM; g.fillText('no activity yet', 34, 438); } own.forEach((l, i) => { g.fillStyle = i === own.length - 1 ? TXT : DIM; g.fillText(fit(g, `${l.kind} ${l.detail || ''}`, w - 68), 34, 434 + i * 30); });
}
function panel(w, h, cw, ch, draw) {
  const c = document.createElement('canvas'); c.width = cw; c.height = ch; const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }));
  mesh.renderOrder = 5; return { mesh, g: c.getContext('2d'), tex, cw, ch, draw };
}
export function createHolos({ lab, live, command }) {
  const list = [], anchors = command.userData.anchors;
  for (const id of IDS) {  // behind and above each character, facing the viewer
    const a = anchors[id]; if (!a) continue;
    const p = panel(TEAM.panelW, TEAM.panelW * 0.519, 1024, 531, (g, w, h, t, s, on) => drawStation(g, w, h, t, s, on, id));
    p.mesh.position.set(0, TEAM.panelUp - a.position.y, (TEAM.face === 'in' ? 1 : -1) * TEAM.panelBack); a.add(p.mesh); list.push(p); p.anchor = a;
  }
  let state = live.state, online = live.online, dirty = true, acc = 9;
  live.onChange((s, o) => { state = s; online = o; dirty = true; });
  const cam = () => window.AvengersLab && window.AvengersLab.camera, wp = new THREE.Vector3();
  return { update(dt, t) {
    const c = cam(); if (c) for (const p of list) { p.mesh.getWorldPosition(wp); p.mesh.rotation.y = Math.atan2(c.position.x - wp.x, c.position.z - wp.z) - p.anchor.rotation.y; }  // screens always turn to face the camera, so text is never mirrored
    acc += dt; const busy = online && state.active; if (acc < (busy ? 0.25 : 0.5) || (!dirty && !busy)) return; acc = 0; dirty = false;
    for (const p of list) { p.draw(p.g, p.cw, p.ch, t, state, online, p); p.tex.needsUpdate = true; }
  } };
}
