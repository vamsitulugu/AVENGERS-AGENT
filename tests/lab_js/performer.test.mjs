// node tests/lab_js/performer.test.mjs - head / face / body motion on a synthetic skeleton
import * as THREE from '../../lab/vendor/three.module.js';
import { createPerformer, findBody } from '../../lab/js/performer.js';
import { createAnimator } from '../../lab/js/anim.js';
import { rig } from './rig.mjs';
let fails = 0, clock = 0; const ok = (c, m) => { if (!c) { fails++; console.log('FAIL', m); } else console.log('ok  ', m); };
globalThis.performance = { now: () => clock * 1000 };

const { holder, pivot, root, head, jaw, s2 } = rig(), body = findBody(root);
ok(body.head === head && body.jaw === jaw && body.neck && body.spine === s2, 'finds head, neck, jaw and upper chest by name (not HeadTop_End)');
ok(body.morph.smile.length === 1 && body.morph.jaw.length === 1 && body.morph.blink.length === 1, 'finds smile / jaw / blink morph targets');
const cam = new THREE.PerspectiveCamera(); cam.position.set(4, 3, 6); cam.updateMatrixWorld(true);
const P = createPerformer({ id: 'ironman', root, pivot, holder, H: 3.2, color: 0xf85149, getCamera: () => cam });
const A = createAnimator({ pivot, root, holder, H: 3.2 }); A.setAuto(false);
const fwd = () => new THREE.Vector3(0, 0, 1).applyQuaternion(head.getWorldQuaternion(new THREE.Quaternion()));
const rest = fwd(); let t = 0; const dt = 1 / 60;
const run = (n, f) => { for (let i = 0; i < n; i++) { t += dt; clock = t; P.update(dt, t, typeof f === 'function' ? f(i) : f); A.update(dt, t, 0); } };
run(180, { listening: true, mouth: 0, smile: 0.1, brow: 0, energy: 0.3, mood: 'neutral', level: 0 });
const turned = fwd(); ok(turned.x > rest.x + 0.15, `head turns toward the camera on the right (x ${rest.x.toFixed(2)} -> ${turned.x.toFixed(2)})`);
run(240, { talking: true, mouth: 0.9, smile: 0.9, brow: 0.3, energy: 0.8, mood: 'success', level: 0, head: 'nod', headKey: 1 });
const mm = root.children.find((c) => c.isSkinnedMesh).morphTargetInfluences;
ok(mm[0] > 0.7 && mm[1] > 0.4, `smile ${mm[0].toFixed(2)} and jaw ${mm[1].toFixed(2)} morphs follow the director`);
ok(jaw.quaternion.angleTo(new THREE.Quaternion()) > 0.05, 'jaw bone opens while talking');
ok(P.state.halo > 0.9, 'voice ring is on while talking');
A.play('explain', 100); run(120, { talking: true, mouth: 0.5, smile: 0.5, brow: 0, energy: 0.8, mood: 'neutral', level: 0 });
// arms follow a leaning torso: the wrist of an arm at 'present' stays at the same place relative to the shoulder
const R = A.arms.R, piv = new THREE.Matrix4().copy(pivot.matrixWorld).invert();
const rel = () => { pivot.updateMatrixWorld(true); return R.a.hand.getWorldPosition(new THREE.Vector3()).applyMatrix4(piv).sub(R.a.upper.getWorldPosition(new THREE.Vector3()).applyMatrix4(piv)); };
A.play('present', 100); run(90, { talking: false, level: 0, mouth: 0, smile: 0.1, brow: 0, energy: 0.2, mood: 'neutral' }); const r0 = rel();
run(90, { talking: true, level: 0, mouth: 0.5, smile: 0.1, brow: 0, energy: 1, mood: 'angry' });   // angry => leans forward
const r1 = rel(); ok(r0.distanceTo(r1) < 0.15, `hand keeps its place relative to the shoulder while the body leans (moved ${r0.distanceTo(r1).toFixed(3)} m)`);
// returns to rest with no drift
A.stop(); run(300, { talking: false, level: 0, mouth: 0, smile: 0.1, brow: 0, energy: 0.2, mood: 'neutral' });
let drift = 0; for (let i = 0; i < 600; i++) { t += dt; clock = t; P.update(dt, t, { level: 0, mouth: 0, smile: 0.1, brow: 0, energy: 0.2, mood: 'neutral' }); }
const rest2 = head.quaternion.clone(); for (let i = 0; i < 600; i++) { t += dt; clock = t; P.update(dt, t, { level: 0, mouth: 0, smile: 0.1, brow: 0, energy: 0.2, mood: 'neutral' }); }
ok(rest2.angleTo(head.quaternion) < 0.35, 'head motion stays bounded (no accumulating rotation)');
// a clip that animates the head is respected
const clipQ = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), 0.5); const before = P.state.yaw;
for (let i = 0; i < 60; i++) { t += dt; clock = t; head.quaternion.copy(clipQ); P.update(dt, t, { level: 0, mouth: 0, smile: 0, brow: 0, energy: 0.2, mood: 'neutral' }); }
ok(head.quaternion.angleTo(clipQ) < 0.5, 'works on top of an animation clip without fighting it');
console.log(fails ? fails + ' FAILED' : 'all good'); process.exit(fails ? 1 : 0);
