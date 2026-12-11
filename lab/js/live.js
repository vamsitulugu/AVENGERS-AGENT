import * as THREE from '../vendor/three.module.js';
import { M } from './materials.js';
import { AGENT_META, IDS, stationView, coreView, EMPTY, CORE_COLOR } from './livestate.js';
// Live link: polls /api/state (written by avengers_lab.py from the desktop window's agent events) and shows it on
// 3D status plates above each workstation, glowing pad discs + ring on the command platform, a tinted hologram and a
// small HUD (toggle with H). Only status is shown here: no characters, no changes to the AI backend.
const POLL_MS = 600, STALE_MS = 4000;
const hex = (n) => '#' + n.toString(16).padStart(6, '0');
const lerpC = (a, b, k) => new THREE.Color(a).lerp(new THREE.Color(b), k);

function plate(id) {
  const c = document.createElement('canvas'); c.width = 512; c.height = 128;
  const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(3.2, 0.8), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false }));
  const bar = new THREE.Mesh(new THREE.BoxGeometry(3.2, 0.07, 0.07), new THREE.MeshBasicMaterial({ color: 0x2b5566, toneMapped: false }));
  mesh.position.set(0, 3.95, -0.6); bar.position.set(0, 3.45, -0.55);
  return { id, c, g: c.getContext('2d'), tex, mesh, bar, key: '' };
}
function paint(p, v) {
  const key = [v.name, v.status, v.detail, v.step, v.color].join('|'); if (key === p.key) return; p.key = key;
  const g = p.g, col = hex(v.color); g.fillStyle = '#04090e'; g.fillRect(0, 0, 512, 128);
  g.strokeStyle = col; g.lineWidth = 4; g.strokeRect(3, 3, 506, 122);
  g.fillStyle = col; g.font = 'bold 34px Consolas,monospace'; g.fillText(v.name, 18, 48);
  g.fillStyle = v.level ? '#e6f7ff' : '#6f8796'; g.font = '26px Consolas,monospace'; g.fillText(v.status + (v.step ? '  ' + v.step : ''), 18, 84);
  g.fillStyle = '#9fb4c4'; g.font = '22px Consolas,monospace'; g.fillText(v.detail.slice(0, 34), 18, 114);
  p.tex.needsUpdate = true;
}

export function createLive({ lab, command }) {
  let state = EMPTY, online = false, lastOk = 0, lastSeq = -1, dirty = true; const subs = [];
  const plates = {}, pads = {};
  for (const id of IDS) { const st = lab.getObjectByName('station_' + id); if (!st) continue; const p = plate(id); st.add(p.mesh, p.bar); plates[id] = p; }
  const ring = new THREE.Mesh(new THREE.RingGeometry(3.15, 3.3, 96), new THREE.MeshBasicMaterial({ color: CORE_COLOR, transparent: true, opacity: 0.8, toneMapped: false }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.375; command.add(ring);
  for (const [id, anchor] of Object.entries(command.userData.anchors)) {
    const d = new THREE.Mesh(new THREE.CircleGeometry(0.5, 32), new THREE.MeshBasicMaterial({ color: AGENT_META[id].color, transparent: true, opacity: 0, depthWrite: false, toneMapped: false }));
    d.rotation.x = -Math.PI / 2; d.position.copy(anchor.position); d.position.y += 0.005; command.add(d); pads[id] = d;
  }
  const holoMesh = command.userData.holo.children[0]; holoMesh.material = holoMesh.material.clone();

  const hud = document.createElement('div');
  hud.style.cssText = 'position:fixed;left:14px;top:12px;width:300px;font:11px Consolas,monospace;color:#9fb4c4;background:rgba(5,9,14,.82);border:1px solid #1d2a36;padding:8px 10px;letter-spacing:.05em;pointer-events:none';
  hud.innerHTML = '<div id="h-t" style="font-size:13px;color:#2fd6ff"></div><div id="h-s"></div><div id="h-bar" style="height:3px;background:#12202a;margin:6px 0"><div id="h-fill" style="height:3px;width:0;background:#2fd6ff"></div></div><div id="h-p"></div><pre id="h-l" style="margin:6px 0 0;white-space:pre-wrap;color:#5d7486;font:inherit"></pre><div id="h-q" style="margin-top:4px;color:#3f5565"></div>';
  hud.style.display = 'none'; document.body.appendChild(hud);   const $ = (i) => hud.querySelector('#' + i);  // the control panel replaces this box (H shows it)
  addEventListener('keydown', (e) => { if (e.key === 'h' || e.key === 'H') hud.style.display = hud.style.display === 'none' ? '' : 'none'; });

  const render = () => {
    dirty = false; const cv = coreView(state, online);
    for (const id of IDS) if (plates[id]) paint(plates[id], online ? stationView(state, id) : { name: AGENT_META[id].name, status: 'LINK OFFLINE', detail: '', step: '', color: 0x884444, level: 0 });
    ring.material.color.setHex(cv.color); holoMesh.material.color.copy(lerpC(CORE_COLOR, cv.color, 0.7));
    $('h-t').textContent = cv.title; $('h-t').style.color = hex(cv.color); $('h-s').textContent = cv.sub;
    $('h-fill').style.width = cv.progress == null ? '0' : Math.round(cv.progress * 100) + '%'; $('h-fill').style.background = hex(cv.color);
    $('h-p').textContent = cv.planText;
    $('h-l').textContent = (state.log || []).slice(-4).reverse().map((l) => `${l.kind.padEnd(9)} ${l.label} ${l.detail || ''}`).join('\n');
    subs.forEach((f) => f(state, online));
  };
  const poll = async () => {
    try {
      if (!document.hidden) {
        const r = await fetch('/api/state', { cache: 'no-store' }); if (!r.ok) throw new Error(r.status);
        const s = await r.json(); lastOk = performance.now();
        if (!online || s.seq !== lastSeq) { state = s; lastSeq = s.seq; online = true; dirty = true; }
      }
    } catch (e) { if (online) { online = false; dirty = true; } }
    setTimeout(poll, POLL_MS);
  };
  poll(); render();
  return {
    get state() { return state; }, get online() { return online; }, onChange: (f) => subs.push(f), setQualityText: (t) => { $('h-q').textContent = t; },
    update(t) {
      if (online && performance.now() - lastOk > STALE_MS) { online = false; dirty = true; }
      if (dirty) render();
      const pulse = 0.55 + 0.45 * Math.sin(t * 5);
      for (const id of IDS) {
        const v = stationView(state, id), b = plates[id] && plates[id].bar; if (!b) continue;
        b.material.color.setHex(online ? v.color : 0x884444).multiplyScalar(v.level ? 0.5 + 0.5 * (v.level === 2 ? pulse : 1) : 0.6);
        pads[id].material.opacity = online && v.level ? 0.25 + 0.35 * (v.level === 2 ? pulse : 0.8) : 0;
      }
      ring.material.opacity = 0.55 + 0.35 * (state.status === 'idle' ? 0.5 : pulse);
    },
  };
}
