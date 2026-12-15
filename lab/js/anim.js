import * as THREE from '../vendor/three.module.js';
import { findBody } from './performer.js?v=2';
import * as LAYOUT from './layout.js';   // namespace import: a stale cached layout.js can never break the whole lab
// Hand gestures and keyboard typing for a character (Iron Man by default).
//  * If the .glb has a skeleton (arm / forearm / hand bones, any common naming: Mixamo, Rigify, Unreal, Blender .L/.R ...), the arms are moved
//    with two-bone IK (works whatever the bind pose) and the fingers curl, so the REAL hands of the model type and gesture.
//  * If the model has no usable skeleton, glowing holographic hands do the same thing instead, so the effect still shows.
// Everything is computed in the character's own frame (left / up / forward), so a model turned with ?yaw= still works.
const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const ease = (x) => x * x * (3 - 2 * x);

// ------------------------------------------------------------------ finding the bones
const tok = (n) => n.replace(/^mixamorig:?/i, '').replace(/([a-z0-9])([A-Z])/g, '$1 $2').toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
const JUNK = /twist|roll|helper|correct|ctrl|control|socket|jiggle|attach|weapon/;
export function classify(name) {
  const t = tok(name || ''); if (!t.length || t.some((x) => JUNK.test(x) || ['ik', 'fk', 'pole', 'target', 'end', 'nub', 'tip', 'top'].includes(x))) return null;
  const j = t.join('');
  let side = t.includes('left') || t.includes('l') ? 'L' : t.includes('right') || t.includes('r') ? 'R' : null;
  if (!side) for (const x of t) {  // LHand, handL, RUpperArm ...
    let m = x.match(/^(l|r)(hand|arm|forearm|upperarm|lowerarm|clavicle|shoulder|thumb|index|middle|ring|pinky)/) || x.match(/^(?:hand|arm|forearm|upperarm|lowerarm|clavicle|shoulder)(l|r)$/);
    if (m) { side = m[1] === 'l' ? 'L' : 'R'; break; }
  }
  let finger = j.match(/(thumb|index|middle|ring|pinky|pinkie|little)/), bip = null;
  if (!finger) for (const x of t) { const m = x.match(/^finger(\d)\d?$/); if (m && +m[1] <= 4) { bip = ['thumb', 'index', 'middle', 'ring', 'pinky'][+m[1]]; finger = [bip, bip]; break; } }   // 3ds Max Biped: Finger0 = thumb ... Finger4 = little finger, Finger01 = its second joint
  if (!side) return t.includes('head') ? { kind: 'head' } : t.includes('neck') ? { kind: 'neck' } : null;
  if (finger && (bip || t.some((x) => /^(thumb|index|middle|ring|pinky|pinkie|little)\d*$/.test(x) || /^l?r?(thumb|index|middle|ring|pinky)/.test(x)))) return { side, kind: 'finger', finger: finger[1].replace('pinkie', 'pinky').replace('little', 'pinky') };
  if (t.some((x) => x === 'hand' || x === 'wrist' || /^hand\d*$/.test(x) || /^[lr]hand$/.test(x))) return { side, kind: 'hand' };
  if (/forearm|lowerarm/.test(j) || (t.includes('fore') && t.includes('arm')) || (t.includes('lower') && t.includes('arm'))) return { side, kind: 'fore' };
  if (/upperarm|uparm/.test(j) || (t.includes('upper') && t.includes('arm')) || t.some((x) => /^(arm\d*|[lr]arm)$/.test(x))) return { side, kind: 'upper' };
  if (/clavicle|shoulder|collar/.test(j)) return { side, kind: 'clav' };
  return null;
}
const depthOf = (o) => { let d = 0; for (let p = o.parent; p; p = p.parent) d++; return d; };
const isUnder = (o, anc) => { for (let p = o.parent; p; p = p.parent) if (p === anc) return true; return false; };

// Last resort for models whose bones have unusual names: find the arms from the SHAPE of the skeleton (a hand = a bone that carries several finger chains, far out to the side).
function structuralArms(root, lat, missing) {
  root.updateWorldMatrix(true, true);
  const bones = []; root.traverse((o) => { if (o.isBone) bones.push(o); });
  if (bones.length < 12 || !missing.length) return {};
  const kids = (b) => b.children.filter((c) => c.isBone), dBelow = (b) => kids(b).reduce((m, c) => Math.max(m, 1 + dBelow(c)), 0);
  const val = new Map(bones.map((b) => [b, lat(b)])), ys = bones.map((b) => b.getWorldPosition(new THREE.Vector3()).y), ymin = Math.min(...ys), ymax = Math.max(...ys);
  const sorted = [...val.values()].sort((a, b) => a - b), mid = sorted[sorted.length >> 1], out = {};
  for (const side of missing) {
    const sg = side === 'L' ? 1 : -1, cand = bones.filter((b) => (val.get(b) - mid) * sg > 0.05 * (ymax - ymin) && b.getWorldPosition(new THREE.Vector3()).y > ymin + 0.35 * (ymax - ymin));
    let hand = cand.filter((b) => kids(b).length >= 3 && kids(b).filter((c) => dBelow(c) >= 1).length >= 3).sort((a, b) => Math.abs(val.get(b) - mid) - Math.abs(val.get(a) - mid))[0];
    if (!hand) {   // hand without finger bones: the outermost bone, climbed out of any finger chain
      const tip = cand.filter((b) => !kids(b).length).sort((a, b) => Math.abs(val.get(b) - mid) - Math.abs(val.get(a) - mid))[0]; if (!tip) continue; hand = tip;
    }
    let fore = hand.parent, hops = 0; while (fore && JUNK.test(fore.name.toLowerCase()) && hops++ < 3) fore = fore.parent;
    let upper = fore && fore.parent; hops = 0; while (upper && JUNK.test(upper.name.toLowerCase()) && hops++ < 3) upper = upper.parent;
    if (!fore || !upper || !fore.isBone || !upper.isBone || upper === hand) continue;
    out[side] = { upper, fore, hand, fingers: {} };
  }
  return out;
}

export function findRig(root, lat) {
  const c = {}; let head = null; const names = [];
  root.traverse((o) => {
    if (o === root) return; if (o.isBone) names.push(o.name);
    const k = classify(o.name); if (!k) return;
    if (k.kind === 'head') { if (!head || (o.isBone && !head.isBone)) head = o; return; }
    if (k.kind === 'neck') return;
    (c[k.side + '.' + k.kind] ||= []).push(o);
  });
  const pick = (l) => l && [...l].sort((a, b) => (b.isBone - a.isBone) || depthOf(a) - depthOf(b))[0];
  const arms = {};
  for (const s of ['L', 'R']) {
    const upper = pick(c[s + '.upper']), fore = pick(c[s + '.fore']), hand = pick(c[s + '.hand']);
    if (!upper || !fore || !hand || !isUnder(fore, upper) || !isUnder(hand, fore)) continue;
    const fingers = {};
    for (const f of ['thumb', 'index', 'middle', 'ring', 'pinky']) {
      const l = (c[s + '.finger'] || []).filter((o) => classify(o.name).finger === f && isUnder(o, hand)).sort((a, b) => depthOf(a) - depthOf(b));
      const chain = []; for (const o of l) if (!chain.length || o.parent === chain[chain.length - 1]) chain.push(o);
      if (chain.length) fingers[f] = chain;
    }
    arms[s] = { upper, fore, hand, fingers };
  }
  const missing = ['L', 'R'].filter((s) => !arms[s]);
  if (missing.length && lat) { try { const st = structuralArms(root, lat, missing); for (const s of Object.keys(st)) arms[s] = st[s]; if (Object.keys(st).length) console.info('[anim] arms found from the skeleton shape (bone names were unusual):', Object.keys(st).join('+')); } catch (e) { console.warn('[anim] structural arm search failed', e); } }
  return { arms, head, boneNames: names };
}

// ------------------------------------------------------------------ the animator
export function createAnimator({ pivot, root, holder, H, say = () => {}, label = 'IRON MAN', fingers = 1, back = 0, tune = {} }) {
  const fingerK = tune.fingers ?? fingers;                      // finger curl strength from the avatar config (was ignored before)
  const REL = tune.armsDown ? { out: 0.2, fwd: 0.04, ...tune.armsDown } : null;   // models whose rest pose is a T-pose: hang the arms down instead
  pivot.updateMatrixWorld(true);
  const piv = new THREE.Matrix4().copy(pivot.matrixWorld).invert();
  const toPivot = (o, v) => o.getWorldPosition(v).applyMatrix4(piv);
  // character frame inside the pivot: facing = where holder's +Z points
  const F = V(0, 0, 1).applyQuaternion(pivot.quaternion.clone().invert()).normalize(), U = V(0, 1, 0), Lf = V().crossVectors(U, F).normalize();
  const rig = findRig(root, (o) => toPivot(o, V()).dot(Lf)), L = [], used = Object.keys(rig.arms);
  const mode = used.length ? 'rig' : 'holo';
  const at = (l, u, f) => V().addScaledVector(Lf, l).addScaledVector(U, u).addScaledVector(F, f);
  const wq = (o, out) => o.getWorldQuaternion(out);
  const pq = new THREE.Quaternion(), tq = new THREE.Quaternion(), tq2 = new THREE.Quaternion();
  const pivInvQ = () => pivot.getWorldQuaternion(pq).invert().clone();

  // ---- rest data (bind pose) for every arm
  const arm = {};
  for (const s of used) {
    const a = rig.arms[s], sd = s === 'L' ? 1 : -1;
    const S = toPivot(a.upper, V()), E = toPivot(a.fore, V()), W = toPivot(a.hand, V());
    const d = { s, sd, a, S, E, W, L1: S.distanceTo(E), L2: E.distanceTo(W) };
    d.dirU = E.clone().sub(S).normalize(); d.dirF = W.clone().sub(E).normalize();
    const q0 = (o) => wq(o, new THREE.Quaternion()).premultiply(pivInvQ());
    d.qU = q0(a.upper); d.qF = q0(a.fore); d.qH = q0(a.hand);
    d.rest = { u: a.upper.quaternion.clone(), f: a.fore.quaternion.clone(), h: a.hand.quaternion.clone() };   // the relaxed pose, remembered once, to come back to
    // hand direction (towards the knuckles) and palm side
    const kn = [a.fingers.middle, a.fingers.index, a.fingers.ring, a.fingers.pinky].filter(Boolean).map((c) => toPivot(c[0], V()));
    d.dirH = kn.length ? kn.reduce((p, c) => p.add(c), V()).multiplyScalar(1 / kn.length).sub(W).normalize() : d.dirF.clone();
    // Palm direction. Taken from the KNUCKLE LINE (index base to little-finger base) and the finger direction: that works for every hand.
    // The old thumb-based version failed on models whose thumb bone sits low and behind the knuckles (Iron Man, Spider-Man): the palm came out
    // 25-50 degrees off and the "corrected" hand ended up with its palm facing forward. ({ palmFrom: 'thumb' } in avatar_tuning.json restores the old way.)
    d.palm = null;
    const kp = (n) => (a.fingers[n] ? toPivot(a.fingers[n][0], V()) : null), pI = kp('index'), pM = kp('middle'), pR = kp('ring'), pP = kp('pinky'), pT = kp('thumb');
    let across = null;
    if (tune.palmFrom !== 'thumb') across = pI && pP ? pI.clone().sub(pP) : pI && pR ? pI.clone().sub(pR) : pM && pP ? pM.clone().sub(pP) : null;
    if (!across && pT && pM) across = pT.clone().sub(pM);   // no usable knuckle line: fall back to thumb versus middle finger
    if (across && across.length() > 1e-9) {
      const cr = V().crossVectors(d.dirH, across); d.palm = cr.lengthSq() > 0.04 * across.lengthSq() ? cr.multiplyScalar(sd).normalize() : null;   // knuckle line almost parallel to the fingers: no reliable palm
    }
    if (d.palm) console.info(`[anim] ${label} ${s} palm (bind pose): ${d.palm.toArray().map((x) => x.toFixed(2)).join(', ')}`);
    d.fing = [];
    for (const [fname, chain] of Object.entries(a.fingers)) {
      chain.forEach((b, i) => {
        const p0 = toPivot(b, V()), next = chain[i + 1] ? toPivot(chain[i + 1], V()) : null;
        let dir = next ? next.sub(p0).normalize() : (d.fing.length && d.fing[d.fing.length - 1].chain === fname ? d.fing[d.fing.length - 1].dir.clone() : d.dirH.clone());
        d.fing.push({ bone: b, chain: fname, i, dir, thumb: fname === 'thumb' });
      });
    }
    d.twist = [];
    if (tune.handFollow) {
      for (const f of d.fing) f.bone.userData.restQ ||= f.bone.quaternion.clone();   // bind pose = open hand, captured before any clip runs
      for (const tw of a.upper.children.filter((c) => c.isBone && /fore\s*twist|(fore|lower)\s*arm\s*twist/i.test(c.name))) { a.fore.attach(tw); tw.userData.rp = tw.position.clone(); tw.userData.rq = tw.quaternion.clone(); d.twist.push(tw); }
    }
    arm[s] = d;
  }
  if (mode === 'rig') {
    const nf = Object.values(arm).reduce((n, d) => n + d.fing.length, 0);
    L.push(`${label} RIG: ${used.join('+')} arm${used.length > 1 ? 's' : ''}, ${nf} finger bones`);
  } else L.push(`${label}: no arm bones found, using holographic hands` + (rig.boneNames.length ? ` (bones: ${rig.boneNames.slice(0, 40).join(', ')})` : ' (model has no skeleton)'));
  console.info('[anim] ' + L[0]);
  const shoulderPts = used.length ? null : null;
  void shoulderPts;

  // ---- reference measures (works with or without a rig)
  const SL = arm.L ? arm.L.S.clone() : at(0.13 * H, 0.8 * H, 0).add(V(0, 0, 0)), SR = arm.R ? arm.R.S.clone() : at(-0.13 * H, 0.8 * H, 0);
  const ref = { L: arm.L ? arm.L.S : SL, R: arm.R ? arm.R.S : SR };
  if (arm.L && !arm.R) { ref.R = arm.L.S.clone().addScaledVector(Lf, -2 * arm.L.S.dot(Lf)); }   // mirror the missing side across the middle
  if (arm.R && !arm.L) { ref.L = arm.R.S.clone().addScaledVector(Lf, -2 * arm.R.S.dot(Lf)); }
  const La = arm.L ? arm.L.L1 + arm.L.L2 : arm.R ? arm.R.L1 + arm.R.L2 : 0.33 * H;
  const mid = ref.L.clone().add(ref.R).multiplyScalar(0.5);
  const hw = Math.max(0.12 * La, Math.abs(ref.L.clone().sub(ref.R).dot(Lf)) / 2);   // half the shoulder width

  // ---- holographic keyboard (floats under the wrists, keys light up when pressed)
  const kb = new THREE.Group(); kb.visible = false;   // never added to the scene: the hands use the lab's real keyboard (command.js)
  // The touch screen stands at a FIXED place on the desk (SCREEN_R in layout.js), whatever the hero's size or arm length: it does not depend on the character.
  // The hands simply reach towards it as far as the arms go.
  const Df = (LAYOUT.SCREEN_R ?? 7.7) - (6.6 - (LAYOUT.GAP ?? 0)) + back, HANDL = 0.22;   // + back: a hero slid away from the screen (BACK in layout.js) must see it just as far away, because the screen stays fixed in the room
  const K = at(0, 0.7 * H, Df), Wk = 1.35, Dk = 0.40 * La, COLS = 14, ROWS = 5;
  kb.position.copy(K); kb.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(Lf, U, F));
  const glowMat = (c, o) => new THREE.MeshBasicMaterial({ color: c, transparent: true, opacity: o, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false, side: THREE.DoubleSide });
  const plate = new THREE.Mesh(new THREE.PlaneGeometry(Wk * 1.08, Dk * 1.25), glowMat(0x2fd6ff, 0.16)); plate.rotation.x = -Math.PI / 2; plate.position.y = -0.012 * La; kb.add(plate);
  const frame = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.BoxGeometry(Wk * 1.08, 0.006 * La, Dk * 1.25)), new THREE.LineBasicMaterial({ color: 0x7fe9ff, transparent: true, opacity: 0.75, toneMapped: false })); kb.add(frame);
  const kw = Wk / COLS * 0.82, kd = Dk / ROWS * 0.8;
  const keys = new THREE.InstancedMesh(new THREE.BoxGeometry(kw, 0.012 * La, kd), new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.95, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }), COLS * ROWS);
  const m4 = new THREE.Matrix4(), glow = new Float32Array(COLS * ROWS), c0 = new THREE.Color(0x0b5f78), c1 = new THREE.Color(0xdfffff), cc = new THREE.Color();
  for (let r = 0; r < ROWS; r++) for (let c = 0; c < COLS; c++) { m4.makeTranslation((c / (COLS - 1) - 0.5) * Wk * 0.96, 0, (r / (ROWS - 1) - 0.5) * Dk * 0.9); keys.setMatrixAt(r * COLS + c, m4); keys.setColorAt(r * COLS + c, c0); }
  kb.add(keys);
  const keyPos = (col, row) => at((0.5 - col / (COLS - 1)) * Wk * 0.96, 0, (row / (ROWS - 1) - 0.5) * Dk * 0.9).add(K);   // l axis points to the character's left, keys run the other way round (see below)

  // ---- big holographic touch screen (replaces the keyboard): stands upright where the keyboard used to be; the hands tap it from behind
  const Ws = 0.52 * H, Hs = 0.34 * H, screen = new THREE.Group(); screen.name = 'touchScreen';
  screen.position.copy(K).add(at(0, 0.02 * H, 0)); screen.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(Lf, U, F));
  const cv = document.createElement('canvas'); cv.width = 1024; cv.height = Math.round(1024 * Hs / Ws);
  {
    const g = cv.getContext('2d'), W = cv.width, Hh = cv.height;
    g.fillStyle = 'rgba(6,46,70,0.40)'; g.fillRect(0, 0, W, Hh);
    g.strokeStyle = 'rgba(80,220,255,0.15)'; g.lineWidth = 1;
    for (let i = 0; i <= 16; i++) { g.beginPath(); g.moveTo(i * W / 16, 0); g.lineTo(i * W / 16, Hh); g.stroke(); }
    for (let i = 0; i <= 10; i++) { g.beginPath(); g.moveTo(0, i * Hh / 10); g.lineTo(W, i * Hh / 10); g.stroke(); }
    g.fillStyle = 'rgba(60,210,255,0.30)'; g.fillRect(0, 0, W, Hh * 0.1);
    g.fillStyle = '#c9f6ff'; g.textBaseline = 'middle'; g.font = `600 ${Math.round(Hh * 0.055)}px Consolas, monospace`;
    g.fillText('AVENGERS // TASK CONSOLE', W * 0.03, Hh * 0.05); g.textAlign = 'right'; g.fillText('TOUCH TO EXECUTE', W * 0.97, Hh * 0.05); g.textAlign = 'center';
    g.strokeStyle = 'rgba(110,235,255,0.85)'; g.lineWidth = 3;   // HUD rings on the left
    for (const [r, a0, a1] of [[0.30, 0.2, 2.6], [0.30, 3.3, 5.9], [0.22, 1.0, 4.4], [0.14, 0, 6.28]]) { g.beginPath(); g.arc(W * 0.23, Hh * 0.56, Hh * r, a0, a1); g.stroke(); }
    g.fillStyle = 'rgba(150,245,255,0.9)'; g.beginPath(); g.arc(W * 0.23, Hh * 0.56, Hh * 0.05, 0, 6.28); g.fill();
    const tiles = ['OPEN APP', 'FIND FILE', 'TYPE TEXT', 'SEARCH', 'RUN TASK', 'SCAN'];
    tiles.forEach((tx, i) => {   // task buttons on the right
      const cx = W * (0.55 + (i % 3) * 0.145), cy = Hh * (0.31 + Math.floor(i / 3) * 0.26), bw = W * 0.125, bh = Hh * 0.2;
      g.fillStyle = 'rgba(40,190,240,0.16)'; g.fillRect(cx - bw / 2, cy - bh / 2, bw, bh); g.strokeStyle = 'rgba(110,235,255,0.8)'; g.lineWidth = 2; g.strokeRect(cx - bw / 2, cy - bh / 2, bw, bh);
      g.fillStyle = '#c9f6ff'; g.font = `600 ${Math.round(Hh * 0.04)}px Consolas, monospace`; g.fillText(tx, cx, cy);
    });
    g.fillStyle = 'rgba(80,220,255,0.55)';   // status bars along the bottom
    for (let i = 0; i < 22; i++) { const bh = Hh * (0.04 + 0.1 * Math.abs(Math.sin(i * 1.7))); g.fillRect(W * (0.5 + i * 0.021), Hh * 0.96 - bh, W * 0.012, bh); }
  }
  const tex = new THREE.CanvasTexture(cv); if (THREE.SRGBColorSpace) tex.colorSpace = THREE.SRGBColorSpace;
  const scan = { on: false, tex: null };   // face scan (facescan.js): while on, this big screen shows the camera instead of the task console
  const scrMat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0.6, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });
  screen.add(new THREE.Mesh(new THREE.PlaneGeometry(Ws, Hs), scrMat));
  const scrFrame = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(Ws, Hs)), new THREE.LineBasicMaterial({ color: 0x7fe9ff, transparent: true, opacity: 0.9, toneMapped: false })); screen.add(scrFrame);
  const sweep = new THREE.Mesh(new THREE.PlaneGeometry(Ws, 0.012 * Hs), glowMat(0x7fe9ff, 0.35)); sweep.position.z = 0.002; screen.add(sweep);
  const spin = new THREE.Mesh(new THREE.RingGeometry(0.27 * Hs, 0.285 * Hs, 48, 1, 0, 4.2), glowMat(0xdfffff, 0.6)); spin.position.set((0.23 - 0.5) * Ws, (0.5 - 0.56) * Hs, 0.003); screen.add(spin);
  const ripples = { L: new THREE.Mesh(new THREE.RingGeometry(0.5, 0.62, 32), glowMat(0xdfffff, 0)), R: new THREE.Mesh(new THREE.RingGeometry(0.5, 0.62, 32), glowMat(0xdfffff, 0)) };   // a ring flashes where a finger touches
  for (const s of ['L', 'R']) { ripples[s].userData.a = 0; ripples[s].visible = false; ripples[s].position.z = -0.004; screen.add(ripples[s]); }
  pivot.add(screen);
  const scrOff = at(0, 0.02 * H, 0), scrTmp = V();   // once the screen is set free in the scene (avatars.js) it stands still; the hands then follow it

  // ---- fallback: glowing hands made of boxes
  const holo = {};
  if (mode === 'holo') for (const s of ['L', 'R']) {
    const g = new THREE.Group(), hs = H * 0.045, mat = glowMat(0x7fe9ff, 0.55); g.visible = false; g.userData.f = [];
    g.add(new THREE.Mesh(new THREE.BoxGeometry(hs * 1.7, hs * 0.5, hs * 1.8), mat));
    for (let i = 0; i < 5; i++) {
      const f = new THREE.Group(), len = hs * (i === 0 ? 1.0 : 1.35 - Math.abs(i - 2) * 0.12); f.position.set((i === 0 ? -1 : (i - 3) * 0.42 + 0.0) * hs * (i === 0 ? 0.95 : 1), 0, hs * (i === 0 ? 0.3 : 0.9));
      f.add(new THREE.Mesh(new THREE.BoxGeometry(hs * 0.3, hs * 0.3, len), mat)); f.children[0].position.z = len / 2; g.userData.f.push(f); g.add(f);
    }
    g.userData.sd = s === 'L' ? 1 : -1; pivot.add(g); holo[s] = g;
  }

  // ---- state
  const st = { mode: 'idle', prev: 'idle', modeAt: 0, auto: true, amp: 1, sm: { L: null, R: null }, until: 0, nextIdle: 8 + Math.random() * 8, w: { L: 0, R: 0 }, kbOp: 0, tap: { L: tapNew(), R: tapNew() }, key: { L: V(), R: V() } };
  function tapNew() { return { next: 0, col: 0, row: 2, finger: 0, env: 0, curl: [0, 0, 0, 0, 0], x: 0 }; }
  const play = (name, secs = 3) => { st.mode = name; st.until = performance.now() / 1000 + secs; };

  // ---- poses: wrist target, where the hand points, which way the palm faces, elbow hint
  const pose = (name, s, t) => {
    const sd = s === 'L' ? 1 : -1, S = ref[s], out = at(sd * 1, 0, 0), res = { T: null, dir: F.clone(), palm: V().copy(U).multiplyScalar(-1), pole: at(sd * 0.5, -1, -0.5).normalize(), curl: 0.15 };
    if (name === 'type') {   // each hand taps its own half of the upright touch screen, fingertips just touching it from the hero's side
      const tp = st.tap[s], sx = sd * 0.2 * Ws + tp.x * 0.14 * Ws, sy = (tp.row - 2) * 0.1 * H;
      res.abs = true; res.dir = at(0, 0.08, 1).normalize(); res.palm = at(-sd * 0.2, -1, 0).normalize(); res.curl = 0.32;
      res.T = K.clone().add(at(sx, sy, -0.03 * La * (1 - tp.env) - 0.004 * La)).addScaledVector(res.dir, -(tune.handLen ?? 0.24) * La);   // wrist = fingertip minus the length of the hand (tune.handLen: Hulk's mesh hands are longer, so his fingertips used to poke through the glass)
    } else if (name === 'wave') {
      const sway = Math.sin(t * 13) * 0.13; res.T = S.clone().add(at(sd * (0.5 + sway) * La, 0.62 * La, 0.28 * La)); res.dir = at(sd * sway * 2, 1, 0.1).normalize(); res.palm = F.clone(); res.pole = at(sd * 0.6, -0.8, -0.2).normalize(); res.curl = 0.05;
    } else if (name === 'think') {
      const a = t * 4.2, cx = sd < 0 ? 1 : 0;   // the right hand scrubs through a hologram in front of the chest, the left rests
      res.T = S.clone().add(at(-sd * (0.2 + 0.1 * Math.cos(a)) * La * cx - sd * 0.1 * La * (1 - cx), (-0.05 + 0.1 * Math.sin(a)) * La, 0.74 * La)); res.dir = at(0, 0.25, 1).normalize(); res.palm = F.clone(); res.curl = 0.12;
    } else if (name === 'explain') {   // talking with the hands: small beats in front of the chest, palms up and slightly in
      const ph = sd * 1.7, e = 0.5 + 0.5 * Math.sin(t * 3.1 + ph), g = Math.sin(t * 5.3 + ph * 2), k = st.amp;
      res.T = S.clone().add(at(-sd * (0.04 + 0.1 * e * k) * La, (-0.24 + 0.16 * e * k + 0.03 * g * k) * La, (0.6 + 0.1 * g * k) * La)); res.dir = at(-sd * 0.15, 0.25, 1).normalize(); res.palm = at(-sd * 0.25, 0.9, 0.15).normalize(); res.curl = 0.18 + 0.1 * e;
    } else if (name === 'point') {   // right arm out, index finger straight, a small jab now and then
      const jab = Math.max(0, Math.sin(t * 5.5)) * 0.05;
      res.T = S.clone().add(at(sd * 0.08 * La, 0.14 * La, (0.86 + jab) * La)); res.dir = at(sd * 0.05, 0.1, 1).normalize(); res.palm = at(-sd, 0, 0); res.fcurl = [0.35, 0, 1, 1, 1]; res.pole = at(sd * 0.6, -1, -0.2).normalize(); res.curl = 0.9;
    } else if (name === 'shrug') {   // both hands out, palms up, shoulders-up bounce: "no idea" / "sorry"
      const b = 0.5 + 0.5 * Math.sin(t * 3.5);
      res.T = S.clone().add(at(sd * 0.55 * La, (-0.46 + 0.1 * b) * La, 0.38 * La)); res.dir = at(sd * 0.6, 0.2, 0.8).normalize(); res.palm = U.clone(); res.pole = at(sd * 0.9, -0.6, -0.3).normalize(); res.curl = 0.1;
    } else if (name === 'salute') {   // right hand to the brow
      res.T = S.clone().add(at(-sd * 0.12 * La, 0.52 * La, 0.4 * La)); res.dir = at(-sd * 0.55, 0.15, 0.8).normalize(); res.palm = at(-sd * 0.3, -0.9, 0.3).normalize(); res.pole = at(sd * 0.9, -0.1, -0.3).normalize(); res.curl = 0.05;
    } else if (name === 'celebrate') {   // both arms up
      res.T = S.clone().add(at(sd * 0.38 * La, (0.78 + 0.06 * Math.sin(t * 9 + sd)) * La, 0.12 * La)); res.dir = at(sd * 0.15, 1, 0.1).normalize(); res.palm = at(-sd, 0, 0.2).normalize(); res.pole = at(sd * 0.9, -0.3, -0.2).normalize(); res.curl = 0.45;
    } else if (name === 'smash') {   // fists pound down one after the other
      const down = Math.max(0, Math.sin(t * 4.5 + (s === 'L' ? 0 : Math.PI)));
      res.T = S.clone().add(at(sd * 0.28 * La, (0.3 - 0.78 * down) * La, (0.55 + 0.1 * down) * La)); res.dir = at(0, -0.4 - 0.5 * down, 1).normalize(); res.palm = at(-sd, 0, 0); res.pole = at(sd * 0.8, -0.5, -0.4).normalize(); res.curl = 1;
    } else if (name === 'fist') {   // both fists raised and trembling
      const tr = Math.sin(t * 38 + sd) * 0.012;
      res.T = S.clone().add(at(sd * (0.2 + tr) * La, (0.12 + tr) * La, 0.62 * La)); res.dir = at(0, 0.3, 1).normalize(); res.palm = at(-sd, 0, 0); res.pole = at(sd * 0.8, -0.6, -0.3).normalize(); res.curl = 1;
    } else if (name === 'thumbs') {   // right thumb up
      res.T = S.clone().add(at(sd * 0.12 * La, 0.05 * La, 0.62 * La)); res.dir = at(0, 1, 0.3).normalize(); res.palm = at(-sd, 0, 0.2).normalize(); res.fcurl = [0, 1, 1, 1, 1]; res.pole = at(sd * 0.7, -1, -0.2).normalize(); res.curl = 1;
    } else if (name === 'head') {   // hand to the forehead: facepalm / "oh no"
      res.T = S.clone().add(at(-sd * 0.08 * La, 0.5 * La, 0.34 * La)); res.dir = at(-sd * 0.2, 0.7, 0.6).normalize(); res.palm = F.clone().multiplyScalar(-1); res.pole = at(sd * 0.8, -0.6, 0).normalize(); res.curl = 0.3;
    } else if (name === 'cross') {   // arms folded: composed, confident
      const front = s === 'R' ? 0.54 : 0.44;
      res.T = mid.clone().add(at(-sd * 0.7 * hw, -0.38 * La, front * La)); res.dir = at(-sd * 0.8, 0, 0.5).normalize(); res.palm = F.clone().multiplyScalar(-1); res.pole = at(sd * 0.2, -1, 0.3).normalize(); res.curl = 0.35;
    } else if (name === 'clap') {
      const c = 0.5 + 0.5 * Math.cos(t * 10);
      res.T = mid.clone().add(at(sd * (0.02 + 0.14 * c) * La, -0.05 * La, 0.55 * La)); res.dir = at(0, 0.5, 1).normalize(); res.palm = at(-sd, 0, 0); res.pole = at(sd * 0.7, -1, -0.2).normalize(); res.curl = 0.1;
    } else if (name === 'relax') {   // arms hanging down at the sides, elbows softly bent, fingers loose (the resting pose of T-pose models)
      const o = REL ? REL.out : 0.2, f = REL ? REL.fwd : 0.04;
      res.T = S.clone().add(at(sd * o * La, -0.93 * La, f * La)); res.dir = at(sd * 0.08, -1, 0.12).normalize(); res.palm = at(-sd, 0, -0.1).normalize(); res.pole = at(sd * 0.5, -0.1, -1).normalize(); res.curl = 0.25; res.fcurl = [0.15, 0.2, 0.27, 0.34, 0.42];   // palm to the thigh, fingers loosely curled index -> little finger
    } else {   // present: both palms open, offering
      res.T = S.clone().add(at(sd * 0.32 * La, -0.34 * La + 0.04 * La * Math.sin(t * 2.6), 0.7 * La)); res.dir = F.clone(); res.palm = U.clone(); res.curl = 0.05;
    }
    return res;
  };
  const BOTH = ['type', 'present', 'explain', 'shrug', 'celebrate', 'smash', 'fist', 'cross', 'clap'], RIGHT = ['think', 'wave', 'point', 'salute', 'thumbs', 'head'];
  const wanted = (name) => BOTH.includes(name) ? { L: 1, R: 1 } : RIGHT.includes(name) ? { L: 0, R: 1 } : { L: 0, R: 0 };
  // a pose changes gradually: the target, direction, palm and finger curl glide from the previous pose (typing is exempt: it needs the quick taps)
  const glide = (s, p, dt, fast) => {
    const g = st.sm[s], k = fast ? 1 : 1 - Math.exp(-dt * 11);
    if (!g || st.w[s] < 0.03) { st.sm[s] = { T: p.T.clone(), dir: p.dir.clone(), palm: p.palm.clone(), pole: p.pole.clone(), curl: p.curl, fcurl: p.fcurl ? p.fcurl.slice() : null }; return st.sm[s]; }
    g.T.lerp(p.T, k); g.dir.lerp(p.dir, k).normalize(); g.palm.lerp(p.palm, k).normalize(); g.pole.lerp(p.pole, k).normalize(); g.curl += (p.curl - g.curl) * k;
    if (p.fcurl) { g.fcurl = g.fcurl || p.fcurl.slice(); for (let i = 0; i < 5; i++) g.fcurl[i] += (p.fcurl[i] - g.fcurl[i]) * k; } else g.fcurl = null;
    return g;
  };

  // ---- applying a pose to the real bones
  const setWorld = (bone, finalQ) => {   // finalQ is in the pivot frame
    bone.parent.updateWorldMatrix(true, false);
    wq(bone.parent, tq).premultiply(pivInvQ()); bone.quaternion.copy(tq.invert().multiply(finalQ));
    bone.updateWorldMatrix(false, true);
  };
  const ax = V(), cur = V(), tmpQ = new THREE.Quaternion();
  const solveArm = (d, T, p, w) => {
    const keepE = d.rest.f, keepU = d.rest.u, keepH = d.rest.h; d.dirty = true;   // blend back towards the RELAXED pose (not the last pose: that left the hands stuck after a gesture)
    const Sl = pivot.worldToLocal(d.a.upper.getWorldPosition(V())), sh = Sl.sub(d.S); d = { ...d, S: d.S.clone().add(sh) }; if (!p.abs) T = T.clone().add(sh);   // follow the live shoulder (torso lean / breathing / clips)
    const to = T.clone().sub(d.S), dist = to.length(), u = to.normalize(), max = (d.L1 + d.L2) * 0.998, min = Math.abs(d.L1 - d.L2) * 1.002 + 1e-4, dc = clamp(dist, min, max);
    const a = (d.L1 * d.L1 - d.L2 * d.L2 + dc * dc) / (2 * dc), h = Math.sqrt(Math.max(0, d.L1 * d.L1 - a * a));
    let pole = p.pole.clone().addScaledVector(u, -p.pole.dot(u)); if (pole.lengthSq() < 1e-6) pole = at(0, -1, 0).addScaledVector(u, u.y); pole.normalize();
    const E = d.S.clone().addScaledVector(u, a).addScaledVector(pole, h), Wp = d.S.clone().addScaledVector(u, dc);
    const dirU = E.clone().sub(d.S).normalize(), dirF = Wp.clone().sub(E).normalize();
    const fU = new THREE.Quaternion().setFromUnitVectors(d.dirU, dirU).multiply(d.qU); setWorld(d.a.upper, fU);
    const fF = new THREE.Quaternion().setFromUnitVectors(d.dirF, dirF).multiply(d.qF); setWorld(d.a.fore, fF);
    if (tune.handFollow) {   // heavy-mesh models (Hulk): the hand rides rigidly on the forearm (no wrist twist); the fingers are reset to the model's open hand (his idle clip clenches fists) and then curled loosely
      d.a.hand.quaternion.copy(d.rest.h); d.a.hand.updateWorldMatrix(false, true);
      for (const tw of d.twist) { tw.position.copy(tw.userData.rp); tw.quaternion.copy(tw.userData.rq); tw.updateWorldMatrix(false, true); }   // forearm twist bones follow the forearm (they used to stay behind on the upper arm = crushed forearm)
      const fH0 = wq(d.a.hand, new THREE.Quaternion()).premultiply(pivInvQ()), hs0 = fH0.clone().multiply(d.qH.clone().invert());
      for (const f of d.fing) {
        f.bone.quaternion.copy(f.bone.userData.restQ); f.bone.updateWorldMatrix(false, true);
        if (!(fingerK && d.palm)) continue;
        const c = (p.fcurl ? p.fcurl[['thumb', 'index', 'middle', 'ring', 'pinky'].indexOf(f.chain)] : p.curl) ?? p.curl, ang = fingerK * c * (f.thumb ? 0.55 : 1);
        ax.crossVectors(f.dir, d.palm).normalize().applyQuaternion(hs0);
        f.bone.parent.updateWorldMatrix(true, false); wq(f.bone.parent, tq).premultiply(pivInvQ()); tq2.setFromAxisAngle(ax, ang);
        f.bone.quaternion.copy(tq.clone().invert().multiply(tq2).multiply(tq).multiply(f.bone.userData.restQ)); f.bone.updateWorldMatrix(false, true);
      }
      return;
    }
    // hand: point along p.dir, then roll so the palm faces p.palm
    const sw = new THREE.Quaternion().setFromUnitVectors(d.dirH, p.dir);
    if (d.palm) {
      const n1 = d.palm.clone().applyQuaternion(sw), proj = (v) => v.clone().addScaledVector(p.dir, -v.dot(p.dir)).normalize();
      const a1 = proj(n1), a2 = proj(p.palm); if (a1.lengthSq() > 0.5 && a2.lengthSq() > 0.5) { const ang = Math.atan2(V().crossVectors(a1, a2).dot(p.dir), a1.dot(a2)); sw.premultiply(tmpQ.setFromAxisAngle(p.dir, ang)); }
    }
    // a real wrist barely twists: the forearm takes most of the roll, and the wrist bend is limited
    const N = fF.clone().multiply(d.qF.clone().invert()).multiply(d.qH);   // hand as the forearm carries it
    const D = sw.clone().multiply(d.qH).multiply(N.clone().invert()); if (D.w < 0) D.set(-D.x, -D.y, -D.z, -D.w);
    const roll = clamp(2 * Math.atan2(D.x * dirF.x + D.y * dirF.y + D.z * dirF.z, D.w), -2.0, 2.0);
    const full = new THREE.Quaternion().setFromAxisAngle(dirF, 2 * Math.atan2(D.x * dirF.x + D.y * dirF.y + D.z * dirF.z, D.w));
    const bend = D.clone().multiply(full.invert()), ang = new THREE.Quaternion().angleTo(bend);
    if (ang > 0.8) bend.copy(new THREE.Quaternion().slerp(bend, 0.8 / ang));
    setWorld(d.a.fore, new THREE.Quaternion().setFromAxisAngle(dirF, 0.65 * roll).multiply(fF));
    const fH = bend.multiply(new THREE.Quaternion().setFromAxisAngle(dirF, roll)).multiply(N); setWorld(d.a.hand, fH);
    // fingers curl towards the palm, carried with the hand
    const handSwing = fH.clone().multiply(d.qH.clone().invert());
    if (fingerK && d.palm) for (const f of d.fing) {
      const c = (p.fcurl ? p.fcurl[['thumb', 'index', 'middle', 'ring', 'pinky'].indexOf(f.chain)] : p.curl) ?? p.curl, ang = fingerK * c * (f.thumb ? 0.55 : 1);
      ax.crossVectors(f.dir, d.palm).normalize().applyQuaternion(handSwing);
      f.bone.parent.updateWorldMatrix(true, false); wq(f.bone.parent, tq).premultiply(pivInvQ());
      tq2.setFromAxisAngle(ax, ang);   // world rotation of this joint, on top of what the parent carries
      const rest = f.bone.userData.restQ || (f.bone.userData.restQ = f.bone.quaternion.clone());
      f.bone.quaternion.copy(tq.clone().invert().multiply(tq2).multiply(tq).multiply(rest));
      f.bone.updateWorldMatrix(false, true);
    }
    if (w < 0.999) {   // blend with whatever pose the bones had (rest / clip)
      d.a.upper.quaternion.slerp(keepU, 1 - w); d.a.fore.quaternion.slerp(keepE, 1 - w); d.a.hand.quaternion.slerp(keepH, 1 - w);
      for (const f of d.fing) f.bone.quaternion.slerp((f.bone.userData.restQ || f.bone.quaternion), 1 - w);
      d.a.upper.updateWorldMatrix(false, true);
    }
  };
  const liveShift = (d) => pivot.worldToLocal(d.a.upper.getWorldPosition(V())).sub(d.S);
  const mixPose = (a, b, k, d) => {   // k = 0 -> relaxed pose a, k = 1 -> gesture pose b
    const abs = !!b.abs, Ta = a.T.clone(); if (abs) Ta.add(liveShift(d));
    const mv = (x, y) => { const v = x.clone().lerp(y, k); return v.lengthSq() < 1e-4 ? y.clone() : v.normalize(); };
    return { T: Ta.lerp(b.T, k), abs, dir: mv(a.dir, b.dir), palm: mv(a.palm, b.palm), pole: mv(a.pole, b.pole), curl: a.curl + (b.curl - a.curl) * k, fcurl: (a.fcurl || b.fcurl) ? [0, 1, 2, 3, 4].map((i) => { const ca = a.fcurl ? a.fcurl[i] : a.curl, cb = b.fcurl ? b.fcurl[i] : b.curl; return ca + (cb - ca) * k; }) : null };
  };
  const holoHand = (g, T, p, w, curl) => {
    g.visible = false; return;   // no fake glowing hands any more
    // eslint-disable-next-line no-unreachable
    g.visible = w > 0.02; if (!g.visible) return;
    const z = p.dir.clone().normalize(), y = p.palm.clone().multiplyScalar(-1).addScaledVector(z, p.palm.dot(z)).normalize(), x = V().crossVectors(y, z).normalize();
    g.position.copy(T); g.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z));
    g.userData.f.forEach((f, i) => { f.rotation.x = (p.fcurl ? p.fcurl[i] : curl) * 1.3; });
    g.children.forEach((c) => { if (c.material) c.material.opacity = 0.55 * w; });
    g.userData.f.forEach((f) => { f.children[0].material.opacity = 0.55 * w; });
  };

  // ---- breathing for models with no idle clip: a slow, small rocking of the lower spine bones (the ones performer.js does not drive); the arms follow the live shoulders
  const breathBones = [];
  if (tune.breath) {
    try {
      const skip = findBody(root).spine, bn = []; root.traverse((o) => { if (o.isBone) bn.push(o); });
      const nm = (b) => b.name.replace(/^mixamorig:?/i, '').toLowerCase();
      let t0 = bn.filter((b) => /spine|chest|torso/.test(nm(b)) && !JUNK.test(nm(b)) && !/end|top|nub|tip/.test(nm(b)) && b !== skip).sort((a, b) => depthOf(a) - depthOf(b)).slice(0, 2);
      if (!t0.length) t0 = bn.filter((b) => { const k = classify(b.name); return k && k.kind === 'clav'; });
      t0.forEach((b, i) => breathBones.push({ b, rest: b.quaternion.clone(), amp: i ? 0.018 : 0.03 }));
    } catch (e) { console.warn('[anim] breathing setup failed', e); }
    if (breathBones.length) { L.push(`${label} breathing: ${breathBones.map((x) => x.b.name).join(', ')}`); console.info('[anim] ' + L[L.length - 1]); }
  }
  const lfW = V(), bq = new THREE.Quaternion(), bpw = new THREE.Quaternion(), bR = new THREE.Quaternion();
  function breathe(t) {
    if (!breathBones.length) return;
    pivot.getWorldQuaternion(bpw); lfW.copy(Lf).applyQuaternion(bpw);
    const ph = Math.sin(t * 1.7) + 0.25 * Math.sin(t * 3.4 + 1);   // in, a little hold, out
    for (const x of breathBones) {
      x.b.parent.updateWorldMatrix(true, false); x.b.parent.getWorldQuaternion(bpw);
      bR.setFromAxisAngle(lfW, x.amp * ph);
      x.b.quaternion.copy(bq.copy(bpw).invert().multiply(bR).multiply(bpw).multiply(x.rest)); x.b.updateWorldMatrix(false, true);
    }
  }

  // ---- per-frame
  const tmpT = V();
  function update(dt, t, level) {
    if (screen.parent !== pivot) { pivot.updateWorldMatrix(true, false); screen.updateWorldMatrix(true, false); scrTmp.setFromMatrixPosition(screen.matrixWorld); pivot.worldToLocal(scrTmp); K.copy(scrTmp).sub(scrOff); }
    const now = performance.now() / 1000;
    if (st.mode !== 'idle' && now > st.until && !(st.mode === 'type' && level === 2) && !(st.mode === 'think' && level === 1)) st.mode = 'idle';
    let m = st.mode; if (m === 'idle') { m = level === 2 ? 'type' : level === 1 ? 'think' : 'idle'; }
    if (st.auto && m === 'idle' && level === 0 && now > st.nextIdle) { play(Math.random() < 0.5 ? 'present' : 'wave', 3); st.nextIdle = now + 14 + Math.random() * 16; m = st.mode; }
    const want = wanted(m); for (const s of ['L', 'R']) st.w[s] += (want[s] - st.w[s]) * Math.min(1, dt * 6);
    st.kbOp += ((m === 'type' ? 1 : 0) - st.kbOp) * Math.min(1, dt * 7); kb.visible = st.kbOp > 0.02; plate.material.opacity = 0.16 * st.kbOp; frame.material.opacity = 0.75 * st.kbOp; keys.material.opacity = 0.95 * st.kbOp;
    // typing: each hand presses a random key every ~0.1 s; the key under it lights up
    const mt = m === 'type' ? 'type' : m;
    if (mt !== st.prev) { st.prev = mt; st.modeAt = now; }   // glide only for the first moments of a new pose; after that follow it exactly (waves are fast)
    const settled = mt === 'type' || now - st.modeAt > 0.35;
    for (const s of ['L', 'R']) {
      const tp = st.tap[s];
      if (m === 'type' && t > tp.next) {
        tp.next = t + 0.08 + Math.random() * 0.12; tp.finger = Math.floor(Math.random() * 4); tp.col = clamp(tp.col + Math.floor(Math.random() * 5) - 2, 0, 5); tp.row = 1 + Math.floor(Math.random() * 3); tp.env = 1;
        const gc = s === 'L' ? COLS - 1 - Math.round(tp.col / 5 * 6) - 1 : Math.round(tp.col / 5 * 6) + 1 + 0, key = clamp(gc + (s === 'L' ? 0 : 6), 0, COLS - 1) + tp.row * COLS;
        glow[clamp(key, 0, glow.length - 1)] = 1;
        const rp = ripples[s]; rp.userData.a = 1; rp.position.set((s === 'L' ? 1 : -1) * 0.2 * Ws + ((tp.col / 5 - 0.5) * 2) * 0.14 * Ws, (tp.row - 2) * 0.1 * H - 0.02 * H, -0.004);
      }
      tp.env = Math.max(0, tp.env - dt * 7); tp.x += ((tp.col / 5 - 0.5) * 2 - tp.x) * Math.min(1, dt * 12);
      tp.curl = [0.3, 0.3, 0.3, 0.3, 0.3].map((c, i) => c + (i === tp.finger + 1 ? 0.55 * tp.env : 0));
    }
    const showScan = scan.on && !!scan.tex; if (scrMat.map !== (showScan ? scan.tex : tex)) scrMat.map = showScan ? scan.tex : tex;
    scrMat.opacity = showScan ? 0.97 : 0.55 + 0.35 * st.kbOp; sweep.visible = spin.visible = !showScan;
    if (!showScan) { sweep.position.y = ((t * 0.22) % 1 - 0.5) * Hs; spin.rotation.z = t * 0.9; }
    for (const s of ['L', 'R']) { const rp = ripples[s]; rp.userData.a = Math.max(0, rp.userData.a - dt * 2.6); rp.visible = rp.userData.a > 0.01; rp.scale.setScalar(0.03 * H * (1.8 - rp.userData.a)); rp.material.opacity = 0.9 * rp.userData.a; }
    if (kb.visible) {
      for (let i = 0; i < glow.length; i++) { glow[i] = Math.max(0, glow[i] - dt * 4.5); cc.copy(c0).lerp(c1, glow[i]); keys.setColorAt(i, cc); }
      keys.instanceColor.needsUpdate = true; kb.children[0].position.y = -0.012 * La + 0.003 * Math.sin(t * 3);
    }
    if (mode === 'rig') {
      breathe(t);
      pivot.updateMatrixWorld(true);
      for (const s of used) {
        if (REL) {   // arms-down models: the arm is ALWAYS posed; a gesture blends in from the relaxed pose and back out again
          const w0 = ease(clamp(st.w[s], 0, 1)), pr = pose('relax', s, t); let p = pr;
          if (w0 > 0.005) { const pg = pose(mt, s, t); pg.fcurl = mt === 'type' ? st.tap[s].curl : pg.fcurl || null; p = mixPose(pr, pg, w0, arm[s]); }
          solveArm(arm[s], p.T, p, 1); continue;
        }
        const w = st.w[s]; if (w < 0.01) { st.sm[s] = null; const dd = arm[s]; if (dd.dirty) { dd.dirty = false; dd.a.upper.quaternion.copy(dd.rest.u); dd.a.fore.quaternion.copy(dd.rest.f); dd.a.hand.quaternion.copy(dd.rest.h); for (const f of dd.fing) if (f.bone.userData.restQ) f.bone.quaternion.copy(f.bone.userData.restQ); dd.a.upper.updateWorldMatrix(false, true); } continue; } const p0 = pose(mt, s, t); p0.fcurl = mt === 'type' ? st.tap[s].curl : p0.fcurl || null; const p = glide(s, p0, dt, settled); solveArm(arm[s], p.T, p, ease(clamp(w, 0, 1)));
      }
    } else {
      for (const s of ['L', 'R']) { const w = st.w[s], p0 = pose(mt === 'idle' ? 'present' : mt, s, t); p0.fcurl = mt === 'type' ? st.tap[s].curl : p0.fcurl || null; const p = glide(s, p0, dt, settled); holoHand(holo[s], p.T || tmpT, p, w, p.curl); }
    }
  }
  const stop = () => { st.mode = 'idle'; st.until = 0; };
  const relax = () => {   // put every arm back into its relaxed pose right now
    for (const s of used) { const dd = arm[s]; if (!dd || !dd.rest) continue; dd.a.upper.quaternion.copy(dd.rest.u); dd.a.fore.quaternion.copy(dd.rest.f); dd.a.hand.quaternion.copy(dd.rest.h); for (const f of dd.fing) if (f.bone.userData.restQ) f.bone.quaternion.copy(f.bone.userData.restQ); dd.a.upper.updateWorldMatrix(false, true); }
  };
  return { mode, report: L[0], rig, play, stop, relax, update, pose: st, poseFn: pose, GESTURES: [...BOTH, ...RIGHT, 'idle'], reach: La, keyboard: kb, screen, scan, screenW: Ws, screenH: Hs, arms: arm,
    setAuto: (on) => { st.auto = !!on; }, setAmp: (a) => { st.amp = a; }, get gesture() { return st.mode; } };
}
