import * as THREE from '../vendor/three.module.js';
// Face scan: Iron Man's big touch screen turns into the camera view while a scan runs (no extra screen): the task console is hidden,
// the camera picture, the box around your face, a scan line, a progress bar and the status text are drawn on that one screen.
const COLORS = { scan: '#35d8ff', enroll: '#35d8ff', ok: '#3dff9a', fail: '#ff4d5e' };

export function createFaceScan({ avatars, view }) {
  let canvas = null, g = null, tex = null, CW = 0, CH = 0;
  let data = { phase: '' }, face = null, active = false;
  const poll = async () => {
    try { data = await (await fetch('/api/face', { cache: 'no-store' })).json(); } catch (e) { data = { phase: '' }; }
    if (data.jpg) { const im = new Image(); im.onload = () => { face = im; }; im.src = 'data:image/jpeg;base64,' + data.jpg; }
    setTimeout(poll, data.phase ? 140 : 500);
  };
  poll();
  const aim = () => view.go('st_ironman', 1.1);   // the normal close view of his big screen
  document.querySelectorAll('#bar button[data-cmd]').forEach((b) => b.onclick = () => fetch('/api/do/send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: b.dataset.cmd }) }));

  function setup(anim) {   // a canvas with the same shape as the big screen
    CW = 1024; CH = Math.round(1024 * anim.screenH / anim.screenW);
    canvas = Object.assign(document.createElement('canvas'), { width: CW, height: CH }); g = canvas.getContext('2d');
    tex = new THREE.CanvasTexture(canvas); if (THREE.SRGBColorSpace) tex.colorSpace = THREE.SRGBColorSpace;
    anim.scan.tex = tex;
  }

  function draw(t, color, sweep) {
    const m = CH * 0.04, bar = CH * 0.2, ix = m, iy = m, iw = CW - 2 * m, ih = CH - 2 * m - bar;   // picture area, then progress bar + text below it
    g.fillStyle = '#031019'; g.fillRect(0, 0, CW, CH);
    if (face) {
      const k = Math.min(iw / face.width, ih / face.height), w = face.width * k, h = face.height * k, x = ix + (iw - w) / 2, y = iy + (ih - h) / 2;
      g.drawImage(face, x, y, w, h); g.globalAlpha = 0.14; g.fillStyle = color; g.fillRect(x, y, w, h); g.globalAlpha = 1;
      if (data.box) {
        const [bx, by, bw, bh] = data.box, X = x + bx * w, Y = y + by * h, BW = bw * w, BH = bh * h, c = Math.min(BW, BH) * 0.22;
        g.strokeStyle = color; g.lineWidth = 6;
        for (const [cx, cy, dx, dy] of [[X, Y, 1, 1], [X + BW, Y, -1, 1], [X, Y + BH, 1, -1], [X + BW, Y + BH, -1, -1]]) { g.beginPath(); g.moveTo(cx + c * dx, cy); g.lineTo(cx, cy); g.lineTo(cx, cy + c * dy); g.stroke(); }
      }
      g.fillStyle = color; if (sweep != null) g.fillRect(x, y + sweep * (h - 4), w, 4);
    } else { g.fillStyle = color; g.font = `600 ${Math.round(CH * 0.07)}px Segoe UI, sans-serif`; g.textAlign = 'center'; g.fillText('STARTING CAMERA...', CW / 2, iy + ih / 2); }
    g.fillStyle = color; g.fillRect(m, CH - bar + CH * 0.01, iw * (data.progress || 0), CH * 0.016);
    g.font = `600 ${Math.round(CH * 0.07)}px Segoe UI, sans-serif`; g.textAlign = 'center'; g.fillText(data.text || '', CW / 2, CH - CH * 0.05);
    g.strokeStyle = color; g.lineWidth = 4; g.strokeRect(3, 3, CW - 6, CH - 6); tex.needsUpdate = true;
  }

  return {
    update(t) {
      const iron = avatars.by.ironman, anim = iron && iron.anim; if (!anim || !anim.scan) return;
      const on = !!data.phase;
      if (on && !tex) setup(anim);
      if (on && !active) { face = null; aim(); setTimeout(() => { if (data.phase) aim(); }, 800); }   // again, after the task camera has moved
      active = on; anim.scan.on = on; if (!on) return;
      const color = COLORS[data.phase] || COLORS.scan, busy = data.phase === 'scan' || data.phase === 'enroll';
      draw(t, color, busy ? 0.5 + 0.5 * Math.sin(t * 2.6) : null);
    },
  };
}
