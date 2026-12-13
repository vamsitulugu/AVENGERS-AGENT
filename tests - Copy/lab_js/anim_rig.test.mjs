// Runs the arm IK on a synthetic Mixamo-style skeleton (no browser, no .glb needed): node tests/lab_js/anim_rig.test.mjs
import * as THREE from '../../lab/vendor/three.module.js';
import { createAnimator } from '../../lab/js/anim.js';

function makeRig(scale = 1, bind = 'A') {
  const pivot = new THREE.Group(), root = new THREE.Group(); pivot.add(root);
  const bone = (name, parent, x, y, z) => { const b = new THREE.Bone(); b.name = name; b.position.set(x, y, z); parent.add(b); return b; };
  const hips = bone('mixamorig:Hips', root, 0, 1.6 * scale, 0), spine = bone('mixamorig:Spine', hips, 0, 0.5 * scale, 0), head = bone('mixamorig:Head', spine, 0, 0.7 * scale, 0);
  for (const [side, sx] of [['Left', 1], ['Right', -1]]) {
    const up = bone(`mixamorig:${side}Arm`, spine, 0.4 * sx * scale, 0.35 * scale, 0);
    // bind pose: arms hanging down (A) or straight out (T); bone positions are what matters to the IK
    const dir = bind === 'T' ? [sx, 0, 0] : [0.15 * sx, -1, 0.05];
    const n = Math.hypot(...dir), d = dir.map((v) => (v / n) * 0.5 * scale);
    const fore = bone(`mixamorig:${side}ForeArm`, up, ...d), hand = bone(`mixamorig:${side}Hand`, fore, ...d);
    const hd = d.map((v) => v * 0.3);
    for (const [f, off] of [['Thumb', [0.05 * sx, 0, 0.04]], ['Index', [0.03 * sx, 0, 0.03]], ['Middle', [0, 0, 0.03]], ['Ring', [-0.02 * sx, 0, 0.03]], ['Pinky', [-0.04 * sx, 0, 0.02]]]) {
      let p = hand; for (let i = 1; i <= 3; i++) p = bone(`mixamorig:${side}Hand${f}${i}`, p, ...(i === 1 ? hd.map((v, k) => v + off[k] * scale) : hd.map((v) => v * 0.45)));
    }
  }
  const mesh = new THREE.SkinnedMesh(new THREE.BoxGeometry(1, 1, 1), new THREE.MeshBasicMaterial()); root.add(mesh);
  pivot.updateMatrixWorld(true);
  return { pivot, root, hips, head };
}

let fails = 0, clock = 0;
globalThis.performance = { now: () => clock * 1000 };   // the animator reads the wall clock: drive it with simulated time
for (const bind of ['A', 'T']) {
  const { pivot, root } = makeRig(1, bind), holder = new THREE.Group();
  const a = createAnimator({ pivot, root, holder, H: 3.2 });
  console.log(`[${bind}-pose]`, a.report);
  if (a.mode !== 'rig') { console.log('FAIL: rig not found'); fails++; continue; }
  const piv = new THREE.Matrix4().copy(pivot.matrixWorld).invert(), La = a.reach;
  for (const g of a.GESTURES.filter((x) => x !== 'idle')) {
    a.setAuto(false); a.play(g, 1e6);
    let t = 0; const dt = 1 / 60;
    for (let i = 0; i < 150; i++) { t += dt; clock = t; a.update(dt, t, 0); }
    const want = { L: 0, R: 0 }; let worst = 0;
    for (const s of ['L', 'R']) {
      const d = a.arms[s]; if (!d) continue; const p = a.poseFn(g, s, t);
      if (a.pose.w[s] < 0.9) continue;                                           // this pose does not use this arm
      pivot.updateMatrixWorld(true);
      const W = d.a.hand.getWorldPosition(new THREE.Vector3()).applyMatrix4(piv), S = d.S.clone();
      const to = p.T.clone().sub(S), len = Math.min(to.length(), (d.L1 + d.L2) * 0.998), goal = S.clone().addScaledVector(to.normalize(), len);
      worst = Math.max(worst, W.distanceTo(goal) / La); want[s] = 1;
    }
    const ok = worst < 0.06 && (want.L || want.R);
    if (!ok) fails++;
    console.log(`  ${ok ? 'ok  ' : 'FAIL'} ${g.padEnd(10)} arms L${want.L}R${want.R}  wrist error ${(worst * 100).toFixed(1)}% of arm length`);
    a.stop(); for (let i = 0; i < 90; i++) { t += dt; clock = t; a.update(dt, t, 0); }
  }
}
console.log(fails ? `${fails} FAILED` : 'all gestures reach their targets');
process.exit(fails ? 1 : 0);
