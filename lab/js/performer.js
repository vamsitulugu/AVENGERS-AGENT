import * as THREE from '../vendor/three.module.js';
import { PERSONA } from './emotion.js';
// Head, face and body language for one character, driven by the director's frame (see director.js).
//  * bones (any common naming): neck / head nod, turn and tilt, chest lean, jaw opens while talking. Added on top of whatever animation clip plays.
//  * face morph targets (ARKit / VRM / Mixamo-style names): smile, frown, jaw open, brows, blinking - used when the model has them.
//  * a thin "voice ring" around the head pulses while the hero talks, so helmeted / masked heroes (no mouth to move) still visibly speak.
//  * no skeleton at all: the whole body leans and bobs instead.
// Everything is applied as a world-space rotation converted to the bone's own frame, so it works whatever way the model's bones point.
const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
const bump = (x) => (x <= 0 || x >= 1 ? 0 : Math.sin(Math.PI * x));
const strip = (n) => (n || '').replace(/^mixamorig:?/i, '').replace(/[_.\-: ]+/g, ' ').replace(/([a-z0-9])([A-Z])/g, '$1 $2').toLowerCase();
const BAD = /\b(top|end|nub|tip|ik|fk|pole|target|ctrl|control|socket|attach|helper|twist|hair|lid|brow|lash|tongue|teeth|eye)\b/;

// one bone we add rotation to every frame without drifting, even while an animation clip also drives it
class Layer {
  constructor(bone) { this.b = bone; this.base = bone.quaternion.clone(); this.last = bone.quaternion.clone(); }
  apply(Qw, pw, tmp) {   // Qw: rotation in world axes. local' = parent^-1 * Qw * parent * base
    const q = this.b.quaternion; if (!q.equals(this.last)) this.base.copy(q);   // a clip moved it: that is the new base
    this.b.parent.updateWorldMatrix(true, false); this.b.parent.getWorldQuaternion(pw);
    q.copy(tmp.copy(pw).invert().multiply(Qw).multiply(pw).multiply(this.base)); this.last.copy(q); this.b.updateWorldMatrix(false, true);
  }
}
const MORPHS = {   // what each facial control is called, in the usual rigs
  smile: /smile|happy|joy|grin/i, frown: /frown|sad|mouthdown|unhappy/i, jaw: /jawopen|mouthopen|mouth open|viseme.?aa|^aa$|^ah$|openmouth|^a$|vrc.v_aa/i,
  blink: /blink|eyes?.?clos/i, browUp: /brow.*(up|raise)|innerup|outerup/i, browDown: /brow.*down|angry|browlower/i,
};

export function findBody(root) {
  const bones = []; root.traverse((o) => { if (o.isBone) bones.push(o); });
  const depth = (o) => { let d = 0; for (let p = o.parent; p; p = p.parent) d++; return d; };
  const named = (re, bad = BAD) => bones.filter((b) => { const n = strip(b.name); return re.test(n) && !bad.test(n.replace(/\bhead\b|\bneck\b|\bjaw\b/g, '')); });
  const pick = (l, deepest = false) => l.sort((a, b) => (deepest ? depth(b) - depth(a) : depth(a) - depth(b)))[0] || null;
  const head = pick(named(/\bhead\d*\b/)), neck = pick(named(/\bneck\d*\b/)), jaw = pick(named(/\b(jaw|chin)\b/), false);
  const spines = named(/\b(spine|chest|torso)\d*\b/), up = spines.find((b) => /\b(spine ?2|spine ?02|chest|upper ?chest|spine ?3|spine ?03)\b/.test(strip(b.name))) || pick(spines, true);
  const meshes = []; root.traverse((o) => { if (o.isMesh && o.morphTargetDictionary && o.morphTargetInfluences) meshes.push(o); });
  const morph = Object.fromEntries(Object.keys(MORPHS).map((k) => [k, []]));
  for (const m of meshes) for (const [name, i] of Object.entries(m.morphTargetDictionary)) for (const k in MORPHS) if (MORPHS[k].test(name) && !(k === 'frown' && MORPHS.smile.test(name))) morph[k].push([m, i]);
  return { head, neck, jaw, spine: up, morph, bones: bones.length };
}

export function createPerformer({ id, root, pivot, holder, H, color, getCamera }) {
  const body = findBody(root), persona = PERSONA[id] || PERSONA.ironman, hasBones = body.bones > 0 && !!body.head;
  const L = {}; for (const k of ['head', 'neck', 'spine', 'jaw']) if (body[k]) L[k] = new Layer(body[k]);
  const nm = Object.values(body.morph).reduce((n, l) => n + l.length, 0);
  const report = `${id}: ${hasBones ? `head ${body.head.name}` + (body.neck ? `, neck ${body.neck.name}` : '') + (body.spine ? `, chest ${body.spine.name}` : '') + (body.jaw ? `, jaw ${body.jaw.name}` : ', no jaw bone') : 'no skeleton (whole-body motion only)'}; face morphs: ${nm ? Object.entries(body.morph).filter(([, l]) => l.length).map(([k, l]) => `${k}(${l.length})`).join(' ') : 'none (voice ring shows speech)'}`;
  console.info('[perform] ' + report);

  // voice ring around the head
  const ring = new THREE.Mesh(new THREE.TorusGeometry(H * 0.1, H * 0.0035, 6, 48), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false }));
  ring.rotation.x = Math.PI / 2; ring.visible = false; holder.add(ring);

  const S = { yaw: 0, pitch: 0, roll: 0, lean: 0, smile: 0.1, brow: 0, mouth: 0, blink: 0, nextBlink: 2 + Math.random() * 3, look: 0.2, cue: null, cueKey: 0, bounce: 0, halo: 0 };
  const q = { w: new THREE.Quaternion(), a: new THREE.Quaternion(), b: new THREE.Quaternion(), pw: new THREE.Quaternion(), tmp: new THREE.Quaternion(), hq: new THREE.Quaternion() };
  const v = { F: new THREE.Vector3(), Lf: new THREE.Vector3(), Up: new THREE.Vector3(0, 1, 0), hp: new THREE.Vector3(), cp: new THREE.Vector3(), d: new THREE.Vector3() };
  const rot = (axis, ang, out) => out.setFromAxisAngle(axis, ang);
  const lerpK = (cur, to, dt, rate) => cur + (to - cur) * (1 - Math.exp(-dt * rate));

  function cueValue(t) {   // the head move being played right now -> {pitch, yaw, roll}
    const c = S.cue, r = { pitch: 0, yaw: 0, roll: 0 }; if (!c) return r;
    const tau = t - c.t0, a = persona.amp;
    if (c.kind === 'nod') { if (tau > 1.6) S.cue = null; else r.pitch = 0.2 * a * Math.sin(2 * Math.PI * 2.1 * tau) * Math.exp(-1.2 * tau); }
    else if (c.kind === 'shake') { if (tau > 2) S.cue = null; else r.yaw = 0.34 * a * Math.sin(2 * Math.PI * 2.4 * tau) * Math.exp(-1.2 * tau); }
    else if (c.kind === 'tilt') { if (tau > 1.8) S.cue = null; else r.roll = 0.2 * a * bump(tau / 1.8) * (0.4 + 0.6 * Math.min(1, tau * 4)); }
    else if (c.kind === 'lookUp') { if (tau > 1.8) S.cue = null; else r.pitch = -0.17 * bump(tau / 1.8); }
    else if (c.kind === 'down') { if (tau > 2) S.cue = null; else r.pitch = 0.22 * bump(tau / 2); }
    else S.cue = null;
    return r;
  }

  function update(dt, t, f) {
    if (!f) f = { mouth: 0, smile: 0.1, brow: 0, energy: 0.3, mood: 'neutral', talking: false, level: 0, listening: false, headKey: 0, head: null };
    if (f.headKey !== S.cueKey) { S.cueKey = f.headKey; if (f.head) S.cue = { kind: f.head, t0: t }; }
    holder.updateWorldMatrix(true, false); holder.getWorldQuaternion(q.hq); v.F.set(0, 0, 1).applyQuaternion(q.hq).setY(0).normalize(); v.Lf.crossVectors(v.Up, v.F).normalize();
    const talk = f.talking, c = cueValue(t);

    // --- where the head looks: the camera when listening / talking, up-aside while thinking, down at the keyboard while typing
    let wantLook = talk ? 0.75 : f.listening ? 0.95 : f.level === 2 ? 0 : f.level === 1 ? 0.1 : 0.22, yawT = 0, pitchT = 0;
    const cam = getCamera && getCamera();
    if (cam) {
      (body.head || holder).getWorldPosition(v.hp); cam.getWorldPosition(v.cp); v.d.copy(v.cp).sub(v.hp).setY(0).normalize();
      yawT = clamp(Math.atan2(v.d.dot(v.Lf), v.d.dot(v.F)), -0.7, 0.7);
    }
    S.look = lerpK(S.look, wantLook, dt, 3);
    yawT *= S.look;
    if (f.level === 1) { yawT += 0.28 + 0.06 * Math.sin(t * 0.9); pitchT -= 0.12; }      // thinking: gazes up and aside
    if (f.level === 2) { yawT = 0.04 * Math.sin(t * 1.3); pitchT += 0.2; }                 // working: eyes on the keyboard
    const idle = 0.07 * Math.sin(t * 0.37 + id.length) + 0.04 * Math.sin(t * 0.91);        // never perfectly still
    const talkSway = talk ? 0.05 * Math.sin(t * 1.9) * (0.5 + f.energy) : 0, accent = talk ? 0.045 * f.mouth * (0.6 + f.energy) : 0;
    const mood = { sad: 0.14, error: 0.08, angry: 0.1, excited: -0.07, happy: -0.03, success: -0.04, warning: 0.03 }[f.mood] || 0;
    S.yaw = lerpK(S.yaw, yawT + idle + talkSway, dt, 6); S.pitch = lerpK(S.pitch, pitchT + mood + accent, dt, 6);
    S.roll = lerpK(S.roll, (f.mood === 'question' || f.mood === 'happy' ? 0.07 : 0) + 0.025 * Math.sin(t * 0.6) * (talk ? 1.5 : 1), dt, 4);
    S.lean = lerpK(S.lean, (talk ? 0.035 + 0.05 * f.energy : 0.01) + (f.level === 2 ? 0.07 : 0) + (f.mood === 'angry' ? 0.07 : 0) + (f.mood === 'sad' ? 0.04 : 0), dt, 3);

    // --- face
    S.smile = lerpK(S.smile, f.smile, dt, 5); S.brow = lerpK(S.brow, f.brow + (f.listening ? 0.3 : 0), dt, 5); S.mouth = lerpK(S.mouth, f.mouth, dt, 22);
    S.nextBlink -= dt; if (S.nextBlink < 0) { S.blink = 1; S.nextBlink = 2 + Math.random() * 4; } S.blink = Math.max(0, S.blink - dt * 7);
    const set = (list, val) => { for (const [m, i] of list) m.morphTargetInfluences[i] = clamp(val, 0, 1); };
    if (nm) { set(body.morph.smile, Math.max(0, S.smile)); set(body.morph.frown, Math.max(0, -S.smile)); set(body.morph.jaw, S.mouth * 0.75); set(body.morph.browUp, Math.max(0, S.brow)); set(body.morph.browDown, Math.max(0, -S.brow)); set(body.morph.blink, S.blink); }

    // --- bones
    if (hasBones) {
      const turn = (key, yaw, pitch, roll) => {   // yaw about up, pitch about the character's left, roll about the facing direction
        if (!L[key]) return; rot(v.Up, yaw, q.w); rot(v.Lf, pitch, q.b); q.w.multiply(q.b); rot(v.F, roll, q.b); q.w.multiply(q.b); L[key].apply(q.w, q.pw, q.tmp);
      };
      const y = S.yaw + c.yaw, p = S.pitch + c.pitch, r = S.roll + c.roll, hasNeck = !!L.neck;
      turn('spine', y * 0.15, S.lean, 0.02 * Math.sin(t * 0.8));
      turn('neck', y * (hasNeck ? 0.4 : 0), p * (hasNeck ? 0.4 : 0), r * (hasNeck ? 0.4 : 0));
      turn('head', y * (hasNeck ? 0.6 : 0.85), p * (hasNeck ? 0.6 : 0.85), r * (hasNeck ? 0.6 : 0.85));
      if (L.jaw) turn('jaw', 0, S.mouth * 0.28, 0);
    } else {   // static model: lean and sway the whole body a little
      pivot.rotation.z = S.roll * 0.15 + 0.01 * Math.sin(t * 0.7);
    }
    S.bounce = lerpK(S.bounce, talk ? persona.bounce * (0.4 + f.energy) : 0, dt, 5);
    holder.position.y = S.bounce * 0.035 * H * 0.3 * Math.abs(Math.sin(t * 6.3));

    // --- voice ring
    S.halo = lerpK(S.halo, talk ? 1 : 0, dt, 8); ring.visible = S.halo > 0.02;
    if (ring.visible) {
      (body.head || holder).getWorldPosition(v.hp); holder.worldToLocal(v.hp); ring.position.set(v.hp.x, v.hp.y + H * 0.03, v.hp.z);
      ring.scale.setScalar(1 + 0.25 * S.mouth + 0.04 * Math.sin(t * 9)); ring.material.opacity = S.halo * (0.12 + 0.55 * S.mouth);
    }
  }
  return { update, report, body, state: S, dispose() { holder.remove(ring); ring.geometry.dispose(); ring.material.dispose(); } };
}
