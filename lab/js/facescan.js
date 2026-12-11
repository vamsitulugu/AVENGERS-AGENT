import * as THREE from '../vendor/three.module.js';
import { VIEWS } from './camera.js?v=10';
// Face scan hologram: a small screen in front of Iron Man's face showing your camera, with scan rays from his eyes.
// Eye position can be tuned: ?eyes=side,height,front (metres), e.g. ?eyes=0.07,2.96,0.25
const [EX, EY, EZ] = (new URLSearchParams(location.search).get('eyes') || '0.075,2.96,0.24').split(',').map(Number);
const W = 0.96, H = 0.78, DIST = 1.15, COLORS = { scan: '#35d8ff', enroll: '#35d8ff', ok: '#3dff9a', fail: '#ff4d5e' };

export function createFaceScan({ avatars, view }) {
  const canvas = Object.assign(document.createElement('canvas'), { width: 480, height: 390 }), g = canvas.getContext('2d');
  const tex = new THREE.CanvasTexture(canvas); tex.colorSpace = THREE.SRGBColorSpace;
  const glow = (o) => ({ transparent: true, depthWrite: false, toneMapped: false, side: THREE.DoubleSide, ...o });
  const root = new THREE.Group(); root.visible = false;
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(W, H), new THREE.MeshBasicMaterial(glow({ map: tex, opacity: 0.94 })));
  screen.position.set(0, EY, EZ + DIST); root.add(screen);
  const rays = [-EX, EX].map((x) => {
    const geo = new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(9), 3));
    const fan = new THREE.Mesh(geo, new THREE.MeshBasicMaterial(glow({ opacity: 0.2, blending: THREE.AdditiveBlending })));
    const edge = new THREE.LineLoop(geo, new THREE.LineBasicMaterial(glow({ opacity: 0.85 })));
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.022, 12, 8), new THREE.MeshBasicMaterial(glow({})));
    eye.position.set(x, EY, EZ); fan.frustumCulled = edge.frustumCulled = false; root.add(fan, edge, eye);
    return { x, geo, mats: [fan.material, edge.material, eye.material] };
  });
  let data = { phase: '' }, face = null, active = false;
  const poll = async () => {
    try { data = await (await fetch('/api/face', { cache: 'no-store' })).json(); } catch (e) { data = { phase: '' }; }
    if (data.jpg) { const im = new Image(); im.onload = () => { face = im; }; im.src = 'data:image/jpeg;base64,' + data.jpg; }
    setTimeout(poll, data.phase ? 140 : 500);
  };
  poll();
  const aim = () => {   // three-quarter shot so both his face and the screen are visible
    root.updateWorldMatrix(true, false);
    const at = (x, y, z) => root.localToWorld(new THREE.Vector3(x, y, z)).toArray();
    VIEWS.facescan = [at(2.7, EY + 0.25, EZ + 2.9), at(0, EY - 0.15, EZ + 0.6)]; view.go('facescan', 1.1);
  };
  document.querySelectorAll('#bar button[data-cmd]').forEach((b) => b.onclick = () => fetch('/api/do/send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: b.dataset.cmd }) }));

  function draw(t, color, sweep) {
    g.fillStyle = '#031019'; g.fillRect(0, 0, 480, 390);
    if (face) {
      g.drawImage(face, 20, 20, 440, 300); g.globalAlpha = 0.16; g.fillStyle = color; g.fillRect(20, 20, 440, 300); g.globalAlpha = 1;
      if (data.box) { const [x, y, w, h] = data.box, X = 20 + x * 440, Y = 20 + y * 300, bw = w * 440, bh = h * 300; g.strokeStyle = color; g.lineWidth = 5;
        for (const [cx, cy, dx, dy] of [[X, Y, 1, 1], [X + bw, Y, -1, 1], [X, Y + bh, 1, -1], [X + bw, Y + bh, -1, -1]]) { g.beginPath(); g.moveTo(cx + 28 * dx, cy); g.lineTo(cx, cy); g.lineTo(cx, cy + 28 * dy); g.stroke(); } }
    }
    g.fillStyle = color; if (sweep != null) g.fillRect(20, 20 + sweep * 297, 440, 3);
    g.fillRect(20, 332, 440 * (data.progress || 0), 5);
    g.font = '600 26px Segoe UI, sans-serif'; g.textAlign = 'center'; g.fillText(data.text || '', 240, 372);
    g.strokeStyle = color; g.lineWidth = 3; g.strokeRect(4, 4, 472, 382); tex.needsUpdate = true;
  }

  return {
    update(t) {
      const iron = avatars.by.ironman, on = !!data.phase && !!iron;
      if (iron && root.parent !== iron.pivot) iron.pivot.add(root);
      if (on && !active) { face = null; aim(); setTimeout(() => { if (data.phase) aim(); }, 800); }  // again, after the task camera has moved
      active = on; root.visible = on; if (!on) return;
      const color = COLORS[data.phase] || COLORS.scan, busy = data.phase === 'scan' || data.phase === 'enroll';
      const sweep = busy ? 0.5 + 0.5 * Math.sin(t * 2.6) : null;
      draw(t, color, sweep);
      const y = EY + H / 2 - (20 + (sweep ?? 0.5) * 297) / 390 * H, z = EZ + DIST - 0.01;
      for (const r of rays) {
        r.geo.attributes.position.array.set([r.x, EY, EZ, -W * 0.46, y, z, W * 0.46, y, z]); r.geo.attributes.position.needsUpdate = true;
        r.mats.forEach((m) => m.color.set(color)); r.mats[0].opacity = busy ? 0.18 + 0.07 * Math.sin(t * 17) : 0.07;
      }
    },
  };
}
