// Hand view: the gesture camera picture floats just above the hologram screen of the hero being viewed.
import * as THREE from '../vendor/three.module.js';

import { IDS } from './livestate.js';

export function createHandView({ avatars, view }) {
  const canvas = document.createElement('canvas'); canvas.width = 480; canvas.height = 360;
  const ctx = canvas.getContext('2d');
  const tex = new THREE.CanvasTexture(canvas); tex.colorSpace = THREE.SRGBColorSpace;
  const panel = new THREE.Mesh(new THREE.PlaneGeometry(4 / 3, 1), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false, side: THREE.DoubleSide }));
  panel.add(new THREE.LineSegments(new THREE.EdgesGeometry(panel.geometry), new THREE.LineBasicMaterial({ color: 0x7fe9ff, toneMapped: false })));
  let live = false, busy = false, next = 0;

  async function pull() {
    busy = true;
    try {
      const r = await fetch('/api/hands', { cache: 'no-store' });
      live = r.status === 200;
      if (live) {
        const img = await createImageBitmap(await r.blob());
        if (canvas.height !== img.height) { canvas.height = img.height; tex.dispose(); }
        ctx.drawImage(img, 0, 0); img.close(); tex.needsUpdate = true;
      }
    } catch { live = false; }
    next = performance.now() + (live ? 66 : 700);
    busy = false;
  }

  const spot = new THREE.Vector3();
  const distance = (id) => {   // how far that hero's screen is from what the camera looks at
    const a = avatars.by[id];
    return a && a.anim && a.anim.screen ? a.anim.screen.getWorldPosition(spot).distanceTo(view.ctl.target) : Infinity;
  };

  return {
    update() {
      if (!busy && performance.now() >= next) pull();
      const id = IDS.reduce((best, i) => (distance(i) < distance(best) ? i : best), IDS[0]);
      const anim = distance(id) < Infinity ? avatars.by[id].anim : null;
      panel.visible = live && !!anim;
      if (!panel.visible) return;
      if (panel.parent !== anim.screen) anim.screen.add(panel);
      const h = anim.screenH * 0.75;
      panel.scale.setScalar(h);
      panel.scale.x = h * (canvas.width / canvas.height) / (4 / 3);
      panel.position.set(0, anim.screenH / 2 + h / 2 + anim.screenH * 0.06, 0);
    },
  };
}
