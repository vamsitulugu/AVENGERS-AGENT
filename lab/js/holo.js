import * as THREE from '../vendor/three.module.js';
import { IDS } from './livestate.js';
import { CW, CH, drawStation } from './holoui.js?v=1';
import { TEAM } from './command.js?v=13';
// Transparent glass screens (fixed on the desk: they do not rotate with the camera) showing LIVE agent data (same /api/state snapshot as the status plates): one on the desk in front of each character.
// What is drawn lives in holoui.js (the desktop command center, one character per screen).
// Drawn on transparent canvases (no opaque background), refreshed only on state change (plus ~4 fps while a task runs).
function panel(w, h, cw, ch, draw) {
  const c = document.createElement('canvas'); c.width = cw; c.height = ch; const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 8;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false, toneMapped: false }));
  mesh.renderOrder = 5; return { mesh, g: c.getContext('2d'), tex, cw, ch, draw };
}
export function createHolos({ lab, live, command }) {
  const list = [], anchors = command.userData.anchors;
  for (const id of IDS) {  // on the desk, in front of each character
    const a = anchors[id]; if (!a) continue;
    const p = panel(TEAM.panelW, TEAM.panelW * CH / CW, CW, CH, (g, w, h, t, s, on) => drawStation(g, w, h, s, on, id));
    p.mesh.position.set(0, TEAM.panelUp - a.position.y, (TEAM.face === 'in' ? -1 : 1) * TEAM.panelFront); a.add(p.mesh); list.push(p);
    const back = new THREE.Mesh(p.mesh.geometry, p.mesh.material); back.rotation.y = Math.PI; p.mesh.add(back);  // the same screen read from the other side (never mirrored); the screen is fixed to the desk and does not turn with the camera
  }
  let state = live.state, online = live.online, dirty = true, acc = 9;
  live.onChange((s, o) => { state = s; online = o; dirty = true; });
  return { update(dt, t) {
    acc += dt; const busy = online && state.active; if (acc < (busy ? 0.25 : 0.5) || (!dirty && !busy)) return; acc = 0; dirty = false;
    for (const p of list) { p.draw(p.g, p.cw, p.ch, t, state, online, p); p.tex.needsUpdate = true; }
  } };
}
