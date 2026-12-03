import * as THREE from '../vendor/three.module.js';
import { AGENT_META, IDS, stationView, coreView } from './livestate.js';
// Big transparent glass monitors showing LIVE agent data (same /api/state snapshot as the status plates):
// one in front of every workstation, and one very large one in front of the central platform where the assigned agent works.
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
function drawCentre(g, w, h, t, state, online, done) {
  const cv = coreView(state, online), col = hex(cv.color); glass(g, w, h, col); g.textBaseline = 'alphabetic';
  g.font = 'bold 40px Consolas,monospace'; g.fillStyle = '#2fd6ff'; g.fillText('AVENGERS CORE // TASK CONTROL', 40, 70);
  g.font = 'bold 28px Consolas,monospace'; g.textAlign = 'right'; g.fillStyle = done ? '#3fb950' : online ? '#3fb950' : '#f85149'; g.fillText(done ? 'TASK COMPLETE' : online ? 'AGENTS LINKED' : 'LINK OFFLINE', w - 40, 68); g.textAlign = 'left';
  g.fillStyle = '#2fd6ff'; g.globalAlpha = 0.5; g.fillRect(40, 92, w - 80, 2); g.globalAlpha = 1;
  IDS.forEach((id, i) => {
    const v = online ? stationView(state, id) : { name: AGENT_META[id].name, status: 'OFFLINE', detail: '', color: 0x884444, level: 0 }, y = 140 + i * 74, c = hex(AGENT_META[id].color), on = v.level > 0;
    g.fillStyle = on ? c : DIM; g.beginPath(); g.arc(58, y + 20, 13, 0, 7); if (on) g.fill(); else { g.lineWidth = 3; g.strokeStyle = DIM; g.stroke(); }
    g.font = 'bold 28px Consolas,monospace'; g.fillStyle = on ? '#ffffff' : DIM; g.fillText(v.name, 88, y + 16); g.font = '22px Consolas,monospace'; g.fillStyle = on ? c : '#46687a'; g.fillText(fit(g, on ? (v.detail || v.status) : v.status, 380), 88, y + 46);
  });
  g.fillStyle = '#2fd6ff'; g.globalAlpha = 0.4; g.fillRect(520, 120, 2, 400); g.globalAlpha = 1;
  const p = online ? state.plan : null;
  if (online && state.active) {
    g.font = 'bold 54px Consolas,monospace'; g.fillStyle = col; g.fillText(cv.title, 560, 176); g.font = '28px Consolas,monospace'; g.fillStyle = '#ffffff'; g.fillText(cv.sub.split(' - ')[0], 560, 216);
    g.font = '26px Consolas,monospace'; g.fillStyle = TXT; wrap(g, state.detail || (p && p.task) || '', w - 600, 2).forEach((l, i) => g.fillText(l, 560, 262 + i * 34));
    if (p && p.total) {
      const fin = p.state === 'done' || p.state === 'failed', ok = p.state === 'done';
      for (let i = 0; i < Math.min(p.total, 5); i++) { const cur = p.state === 'running' && i + 1 === p.index, done = fin ? (ok || i < p.index) : i + 1 < p.index; g.font = '24px Consolas,monospace'; g.fillStyle = cur ? '#ffffff' : done ? '#3fb950' : DIM; g.fillText(`${cur ? '>' : done ? '+' : '-'} ${fit(g, (p.steps && p.steps[i]) || (cur ? p.task : '') || 'step ' + (i + 1), w - 620)}`, 560, 350 + i * 32); }
      g.fillStyle = 'rgba(255,255,255,0.15)'; g.fillRect(560, 520, w - 600, 12); g.fillStyle = fin ? (ok ? '#3fb950' : '#f85149') : col; g.fillRect(560, 520, (w - 600) * (cv.progress || 0), 12);
    } else { g.fillStyle = col; for (let i = 0; i < 24; i++) { const a = Math.abs(Math.sin(t * 3 + i * 0.6)); g.fillRect(560 + i * 24, 470 - 70 * a, 14, 70 * a + 4); } }
  } else {
    g.font = 'bold 54px Consolas,monospace'; g.fillStyle = DIM; g.fillText('AWAITING TASK', 560, 200); g.strokeStyle = '#2fd6ff'; g.lineWidth = 3; g.globalAlpha = 0.6;
    for (let k = 1; k <= 3; k++) { g.beginPath(); g.arc(w - 230, 360, 40 * k + 6 * Math.sin(t * 2 + k), 0, 7); g.stroke(); } g.globalAlpha = 1;
    g.font = '26px Consolas,monospace'; g.fillStyle = DIM; g.fillText('Give the team a task to see an Avenger take the floor.', 560, 250);
  }
  g.font = '22px Consolas,monospace'; const lg = online ? (state.log || []).slice(-3) : []; g.fillStyle = '#2fd6ff'; g.globalAlpha = 0.4; g.fillRect(40, 560, w - 80, 2); g.globalAlpha = 1;
  lg.forEach((l, i) => { g.fillStyle = i === lg.length - 1 ? TXT : DIM; g.fillText(fit(g, `${l.kind.padEnd(9)} ${l.label} ${l.detail || ''}`, w - 80), 40, 596 + i * 28); });
}
function panel(w, h, cw, ch, draw) {
  const c = document.createElement('canvas'); c.width = cw; c.height = ch; const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }));
  mesh.renderOrder = 5; return { mesh, g: c.getContext('2d'), tex, cw, ch, draw };
}
let holdState = null;
export function createHolos({ lab, live, command }) {
  const list = [];
  for (const id of IDS) {  // in front of each workstation: the character stands in front of it, back to the room
    const st = lab.getObjectByName('station_' + id); if (!st) continue;
    const p = panel(5.4, 2.8, 1024, 531, (g, w, h, t, s, on) => drawStation(g, w, h, t, s, on, id)); p.mesh.position.set(0, 2.4, 0.9); p.mesh.rotation.x = -0.1; st.add(p.mesh);
    const l = new THREE.PointLight(AGENT_META[id].color, 14, 8, 1.6); l.position.set(0, 3, 1.6); st.add(l); list.push(p);
  }
  const big = panel(11.5, 5.9, 1280, 657, (g, w, h, t, s, on) => drawCentre(g, w, h, t, s, on, s === holdState)); big.mesh.position.set(0, 4.45, 3.5); big.mesh.rotation.x = -0.07; command.add(big.mesh); list.push(big);
  let state = live.state, online = live.online, dirty = true, acc = 9, last = null, lastAt = 0, wasHold = false;
  live.onChange((s, o) => { state = s; online = o; dirty = true; if (o && s.active) { last = s; lastAt = performance.now(); } });
  const holding = () => online && !state.active && last && performance.now() - lastAt < 7000;
  return { update(dt, t) {
    const hd = holding(); if (hd !== wasHold) { wasHold = hd; dirty = true; } holdState = hd ? last : null;
    acc += dt; const busy = online && state.active; if (acc < (busy ? 0.25 : 0.5) || (!dirty && !busy)) return; acc = 0; dirty = false;
    for (const p of list) { p.draw(p.g, p.cw, p.ch, t, p === list[list.length - 1] && holdState ? holdState : state, online, p); p.tex.needsUpdate = true; }
  } };
}
