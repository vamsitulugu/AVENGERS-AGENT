import * as THREE from '../vendor/three.module.js';
import { AGENT_META, IDS, stationView, coreView } from './livestate.js';
// In-world live displays driven by the same /api/state snapshot as the status plates:
// the centre back-wall screen becomes the AVENGERS CORE board and each workstation's curved monitor becomes that agent's console.
// Canvases redraw only when the state changes (plus ~4 fps for the activity wave while something runs).
const CY = '#2fd6ff', DIM = '#1d4a5c', TXT = '#9fe8ff', hex = (n) => '#' + n.toString(16).padStart(6, '0');
const fit = (g, s, w) => { s = String(s || ''); if (g.measureText(s).width <= w) return s; while (s.length > 1 && g.measureText(s + '...').width > w) s = s.slice(0, -1); return s + '...'; };
const frame = (g, w, h, col) => { g.fillStyle = '#04090e'; g.fillRect(0, 0, w, h); g.strokeStyle = col; g.lineWidth = 3; g.strokeRect(5, 5, w - 10, h - 10); };

function drawCore(g, w, h, t, state, online) {
  frame(g, w, h, CY); const cv = coreView(state, online);
  g.font = 'bold 36px Consolas,monospace'; g.fillStyle = CY; g.fillText('AVENGERS CORE', 28, 56);
  g.font = '22px Consolas,monospace'; g.textAlign = 'right'; g.fillStyle = online ? '#3fb950' : '#f85149'; g.fillText(online ? 'AGENTS LINKED' : 'LINK OFFLINE', w - 28, 54); g.textAlign = 'left';
  g.fillStyle = DIM; g.fillRect(24, 72, w - 48, 2);
  IDS.forEach((id, i) => {
    const v = online ? stationView(state, id) : { name: AGENT_META[id].name, status: 'OFFLINE', detail: '', color: 0x884444, level: 0 }, y = 100 + i * 60, col = hex(AGENT_META[id].color), on = v.level > 0;
    g.fillStyle = on ? col : DIM; g.beginPath(); g.arc(44, y + 22, 11, 0, 7); if (on) g.fill(); else { g.lineWidth = 3; g.strokeStyle = DIM; g.stroke(); }
    g.font = 'bold 26px Consolas,monospace'; g.fillStyle = on ? '#ffffff' : '#5d7a88'; g.fillText(v.name, 70, y + 18);
    g.font = '20px Consolas,monospace'; g.fillStyle = on ? col : '#3d5666'; g.fillText(fit(g, on ? (v.detail || v.status) : v.status, 380), 70, y + 44);
  });
  g.fillStyle = DIM; g.fillRect(500, 92, 2, 300);
  g.font = 'bold 24px Consolas,monospace'; g.fillStyle = CY; g.fillText('ACTIVE PLAN', 530, 118);
  const p = online ? state.plan : null;
  if (p && p.total) {
    const run = p.state === 'running', fin = p.state === 'done' || p.state === 'failed', ok = p.state === 'done', fc = fin ? (ok ? '#3fb950' : '#f85149') : TXT;
    g.font = '20px Consolas,monospace'; g.fillStyle = fc; g.fillText(fin ? (ok ? 'COMPLETE' : 'STOPPED: A STEP FAILED') : `STEP ${p.index} OF ${p.total}`, 530, 146);
    for (let i = 0; i < Math.min(p.total, 6); i++) {
      const cur = run && i + 1 === p.index, done = fin ? (ok || i < p.index) : i + 1 < p.index;
      g.fillStyle = cur ? '#ffffff' : done ? '#3fb950' : '#4d6a78'; g.fillText(`${cur ? '>' : done ? '+' : '-'} ${fit(g, (p.steps && p.steps[i]) || (cur ? p.task : '') || `step ${i + 1}`, 420)}`, 530, 182 + i * 32);
    }
    g.fillStyle = DIM; g.fillRect(530, 378, 440, 10); g.fillStyle = fin ? fc : CY; g.fillRect(530, 378, 440 * (cv.progress || 0), 10);
  } else {
    g.font = '22px Consolas,monospace'; g.fillStyle = online && state.active ? TXT : '#4d6a78'; g.fillText(online && state.active ? `${cv.title} IS WORKING` : 'NO ACTIVE TASK', 530, 160);
    if (online && state.active) { g.fillStyle = CY; for (let i = 0; i < 12; i++) { const a = Math.abs(Math.sin(t * 3 + i * 0.7)); g.fillRect(530 + i * 22, 214 - 40 * a, 12, 40 * a + 4); } }
  }
  g.fillStyle = DIM; g.fillRect(24, 404, w - 48, 2); g.font = '19px Consolas,monospace';
  const lines = online ? (state.log || []).slice(-3) : []; if (!lines.length) { g.fillStyle = '#3d5666'; g.fillText('no activity yet', 30, 440); }
  lines.forEach((l, i) => { g.fillStyle = i === lines.length - 1 ? TXT : '#5d7a88'; g.fillText(fit(g, `${l.kind.padEnd(9)} ${l.label} ${l.detail || ''}`, w - 60), 30, 436 + i * 28); });
}
function drawConsole(g, w, h, t, state, online, id) {
  const v = online ? stationView(state, id) : { name: AGENT_META[id].name, status: 'OFFLINE', detail: '', step: '', color: 0x884444, level: 0 }, col = hex(v.level ? v.color : 0x2b5566);
  frame(g, w, h, col); g.font = 'bold 34px Consolas,monospace'; g.fillStyle = hex(v.level ? v.color : AGENT_META[id].color); g.fillText(v.name, 24, 56);
  g.font = '24px Consolas,monospace'; g.fillStyle = v.level ? '#ffffff' : '#5d7a88'; g.fillText(v.status + (v.step ? '  ' + v.step : ''), 24, 96);
  g.font = '20px Consolas,monospace'; g.fillStyle = v.level ? TXT : '#3d5666'; g.fillText(fit(g, v.level ? v.detail : 'awaiting assignment', w - 48), 24, 128);
  const amp = v.level === 2 ? 34 : v.level === 1 ? 14 : 2; g.strokeStyle = col; g.lineWidth = 3; g.beginPath();
  for (let x = 24; x <= w - 24; x += 6) { const y = 198 + Math.sin(x * 0.05 + t * 6) * amp * Math.sin(x * 0.012 + 1); x === 24 ? g.moveTo(x, y) : g.lineTo(x, y); } g.stroke();
}
function surface(w, h, draw, extra) {
  const c = document.createElement('canvas'); c.width = w; c.height = h; const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
  return { g: c.getContext('2d'), w, h, tex, draw, mat: new THREE.MeshBasicMaterial({ map: tex, toneMapped: false, ...extra }) };
}
export function createBoards({ lab, live }) {
  const list = [];
  const wall = lab.getObjectByName('wallDisplays'), centre = wall && wall.children.find((f) => Math.abs(f.position.x) < 0.5 && f.rotation.y === 0);
  if (centre) { const s = surface(1024, 512, (g, w, h, t, st, on) => drawCore(g, w, h, t, st, on)); centre.children[0].material = s.mat; list.push(s); }
  for (const id of IDS) {
    const st = lab.getObjectByName('station_' + id), mon = st && st.children.find((o) => o.geometry && o.geometry.type === 'CylinderGeometry'); if (!mon) continue;
    const s = surface(512, 256, (g, w, h, t, state, on) => drawConsole(g, w, h, t, state, on, id), { side: THREE.BackSide }); mon.material = s.mat; list.push(s);
  }
  let state = live.state, online = live.online, dirty = true, acc = 0;
  live.onChange((s, o) => { state = s; online = o; dirty = true; });
  return {
    update(dt, t) {
      acc += dt; const busy = online && state.active; if (acc < (busy ? 0.25 : 0.5) || (!dirty && !busy)) return; acc = 0; dirty = false;
      for (const s of list) { s.draw(s.g, s.w, s.h, t, state, online); s.tex.needsUpdate = true; }
    },
  };
}
