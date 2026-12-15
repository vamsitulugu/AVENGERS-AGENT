import * as THREE from '../vendor/three.module.js';
import { GLTFLoader } from '../vendor/GLTFLoader.js';
import { DRACOLoader } from '../vendor/DRACOLoader.js';
import { MeshoptDecoder } from '../vendor/meshopt_decoder.module.js';
import { IDS, AGENT_META, IDLE_COLOR, stationView } from './livestate.js';
import { createAnimator } from './anim.js?v=4';
import { createPerformer } from './performer.js?v=2';
import { PERSONA } from './emotion.js';
import { BACK, DESK } from './layout.js';
// The five character avatars (.glb files in 5_characters-Avatars/, served read-only at /avatars/ by avengers_lab.py).
// Each model is auto-scaled to a heroic height and stands at its slot in the team lineup on the central platform, facing the viewer.
// They never walk anywhere: when their agent is chosen / working their floor ring and a light beam switch on in the agent colour.
// Tuning without editing code: open the lab with ?yaw=ironman:180,hulk:90 (turn a model) and/or ?h=hulk:2.8 (height in metres).
export const CONFIG = {  // heights are deliberately heroic-scale (about 1.7x life) so the characters read clearly from the wide shot
  ironman: { match: /iron/i, height: 3.2, yaw: 0, perf: { mouth: false }, anim: { fingers: 0.5, armsDown: { out: 0.24, fwd: 0.04 } } },
  captain: { match: /captain|america/i, height: 3.3, yaw: 0, hide: /thor|hammer|mjolnir/i, perf: { autoJaw: true } },  // the supplied file also contains Thor's hammer
  spiderman: { match: /spider/i, height: 3.0, yaw: 0, perf: { mouth: false }, anim: { fingers: 0.9, armsDown: { out: 0.16, fwd: 0.04 } } },
  hulk: { match: /hulk/i, height: 4.4, yaw: 0, anim: { handFollow: true, fingers: 0.8, roll: 0.6, bend: 0.35, screenDist: 1.08, screenDrop: 0.34, handLen: 0.34, armsDown: { out: 0.32, fwd: 0.06 } } },   // Hulk's hands stay in their model pose (curling them crushes the mesh); arms nearly straight
  blackwidow: { match: /widow|natasha/i, height: 3.0, yaw: 0, perf: { autoJaw: true } },
};
export const HEIGHTS = Object.fromEntries(Object.entries(CONFIG).map(([k, v]) => [k, v.height]));
const SHOW_BEAM = false;
const TEX_MAX = 1024, SHADOW_TRIS = 150000;  // laptop-GPU budget: textures capped at 1024 px, only light models cast shadows
const param = (name) => Object.fromEntries((new URLSearchParams(location.search).get(name) || '').split(',').filter(Boolean).map((p) => p.split(':')));
const MAPS = ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap', 'emissiveMap', 'alphaMap', 'bumpMap', 'lightMap'];

function shrink(tex) {  // 4K textures x 5 characters would not fit a 6 GB laptop GPU comfortably
  const im = tex && tex.image; if (!im || !im.width || tex.userData.shrunk) return; tex.userData.shrunk = true;
  const big = Math.max(im.width, im.height); if (big <= TEX_MAX) return;
  const k = TEX_MAX / big, c = document.createElement('canvas'); c.width = Math.max(1, Math.round(im.width * k)); c.height = Math.max(1, Math.round(im.height * k));
  const g = c.getContext('2d'); g.imageSmoothingQuality = 'high'; g.drawImage(im, 0, 0, c.width, c.height);
  tex.image = c; tex.needsUpdate = true; if (im.close) im.close();
}
export function makeEnv(renderer) {  // tiny studio-style reflection map in the lab's colours, so metal (Iron Man) is not black
  const sc = new THREE.Scene(); sc.background = new THREE.Color(0x05080c);
  const panel = (hex, k, w, h, x, y, z) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(hex).multiplyScalar(k), side: THREE.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); sc.add(m); };
  panel(0xdff6ff, 5, 16, 3, 0, 9, 0); panel(0x2fd6ff, 3, 3, 9, -9, 3, 0); panel(0x2fd6ff, 3, 3, 9, 9, 3, 0); panel(0xdff6ff, 1.5, 12, 4, 0, 2, 10); panel(0xff3b3b, 1.5, 8, 1.2, 0, 1, -10);
  const pm = new THREE.PMREMGenerator(renderer), env = pm.fromScene(sc, 0.03).texture; pm.dispose(); return env;
}
export function prepare(root, env, stats) {
  let tris = 0; const seen = new Set();
  root.traverse((o) => {
    if (!o.isMesh) return;
    o.raycast = () => {};  // dense meshes must never be ray-tested (hover/click uses a cheap hit proxy instead)
    if (o.isSkinnedMesh) o.frustumCulled = false;
    const g = o.geometry; tris += (g.index ? g.index.count : g.attributes.position.count) / 3;
    for (const m of [].concat(o.material)) {
      if (seen.has(m)) continue; seen.add(m);
      for (const k of MAPS) if (m[k]) { shrink(m[k]); m[k].anisotropy = 4; }
      if (m.isMeshStandardMaterial) { m.envMap = env; m.envMapIntensity = 1.6; if (m.metalness > 0.6) m.metalness = 0.6; }
    }
  });
  stats.tris = Math.round(tris); root.traverse((o) => { if (o.isMesh) o.castShadow = tris < SHADOW_TRIS; });
}
export function normalise(holder, root, height) {
  root.updateMatrixWorld(true); const box = new THREE.Box3().setFromObject(root), v = new THREE.Vector3(); box.getSize(v);
  root.scale.multiplyScalar(height / (v.y || 1)); root.updateMatrixWorld(true);
  box.setFromObject(root); box.getCenter(v); root.position.x -= v.x; root.position.z -= v.z; root.position.y -= box.min.y;
}

// three r160 dropped KHR_materials_pbrSpecularGlossiness, so such files (the Captain America model) lost every texture and rendered pale grey.
// This loader plugin converts those materials to MeshStandardMaterial: diffuse texture -> map, glossiness -> roughness, non-metal.
export class SpecGlossPlugin {
  constructor(parser) { this.parser = parser; this.name = 'KHR_materials_pbrSpecularGlossiness'; }
  getMaterialType(i) { const e = this.parser.json.materials[i].extensions; return e && e[this.name] ? THREE.MeshStandardMaterial : null; }
  extendMaterialParams(i, params) {
    const e = (this.parser.json.materials[i].extensions || {})[this.name]; if (!e) return Promise.resolve();
    const d = e.diffuseFactor || [1, 1, 1, 1]; params.color = new THREE.Color().setRGB(d[0], d[1], d[2], THREE.LinearSRGBColorSpace); params.opacity = d[3];
    params.roughness = Math.min(1, Math.max(0.55, 1 - (e.glossinessFactor ?? 0.2) * 0.6)); params.metalness = 0.05;
    return e.diffuseTexture ? this.parser.assignTexture(params, 'map', e.diffuseTexture, THREE.SRGBColorSpace).then(() => {}) : Promise.resolve();
  }
}

let TUNING = {};  // optional lab/avatar_tuning.json, e.g. {"hulk": {"fingers": 0, "roll": 0.6}}: change hand behaviour without touching code
const turn = (a, b) => Math.atan2(Math.sin(b - a), Math.cos(b - a));

export function createAvatars({ renderer, lab, command, live, director }) {
  const anchors = command.userData.anchors, by = {}, stats = {}, yawOv = param('yaw'), hOv = param('h');
  const note = document.createElement('div');
  note.style.cssText = 'position:fixed;left:14px;bottom:64px;z-index:99999;font:11px Consolas,monospace;letter-spacing:.04em;color:#a9defa;background:rgba(0,10,20,.72);padding:6px 9px;border-radius:4px;transition:opacity 1s;pointer-events:none;text-align:left;max-width:46vw;line-height:1.4';
  document.body.appendChild(note);
  const rigNotes = [];
  note.style.opacity = 0;   // phase 22: the status box only shows real errors; loading/READY text goes to the console
  const say = (t, ms) => { if (!/FAIL|ERROR|NO AVATAR/i.test(t)) { console.info('[avatars]', t); return; } note.style.opacity = 1; note.textContent = t; setTimeout(() => { note.style.opacity = 0; }, ms || 8000); };
  const env = makeEnv(renderer);
  const loader = new GLTFLoader().register((p) => new SpecGlossPlugin(p)).setMeshoptDecoder(MeshoptDecoder).setDRACOLoader(new DRACOLoader().setDecoderPath('vendor/draco/'));
  lab.updateMatrixWorld(true);

  function place(id, gltf) {
    const cfg = CONFIG[id], root = gltf.scene, holder = new THREE.Group(), pivot = new THREE.Group(); holder.name = 'avatar_' + id;
    if (cfg.hide) root.traverse((o) => { if (cfg.hide.test(o.name) || (o.material && cfg.hide.test([].concat(o.material).map((m) => m.name).join()))) o.userData.kill = true; });
    const dead = []; root.traverse((o) => { if (o.userData.kill) dead.push(o); }); dead.forEach((o) => o.parent && o.parent.remove(o));
    const st = {}; prepare(root, env, st);
    normalise(holder, root, parseFloat(hOv[id]) || cfg.height);
    pivot.add(root); pivot.rotation.y = THREE.MathUtils.degToRad(parseFloat(yawOv[id]) || cfg.yaw); holder.add(pivot);
    const anchor = anchors[id], H = parseFloat(hOv[id]) || cfg.height, col = new THREE.Color(AGENT_META[id].color), crew = new THREE.Group(); crew.position.z = -(BACK[id] || 0); anchor.add(crew);   // crew = the hero + ring + beam + stand: it can slide back and forth without moving the desk screen that belongs to the anchor
    const ring = new THREE.Mesh(new THREE.RingGeometry(0.8, 0.95, 64), new THREE.MeshBasicMaterial({ color: IDLE_COLOR, transparent: true, opacity: 0.7, toneMapped: false, depthWrite: false }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.02; crew.add(ring);
    const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.8, 0.95, H * 1.5, 40, 1, true), new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, toneMapped: false }));
    beam.position.y = H * 0.75; crew.add(beam);  // soft light column that switches on while this agent works
    const hit = new THREE.Mesh(new THREE.CylinderGeometry(1.3, 1.3, H, 8), new THREE.MeshBasicMaterial({ visible: false })); hit.name = 'hit_' + id; hit.position.y = H / 2; crew.add(hit);
    const key = new THREE.SpotLight(0xcfeeff, 90, 18, 0.34, 0.9, 1.4), aim = new THREE.Object3D(); key.position.set(0, H * 1.5, 5); aim.position.set(0, H * 0.5, 0); crew.add(key, aim); key.target = aim;  // narrow front-top spotlight: dark suits stay readable, no glare on the floor
    crew.add(holder);
    let mixer = null; const clips = gltf.animations || [];
    if (clips.length) {
      const clip = clips.find((a) => /idle|stand|breath/i.test(a.name)) || (clips.length === 1 ? clips[0] : null);
      if (clip) { mixer = new THREE.AnimationMixer(root); mixer.clipAction(clip).play(); }
      console.info(`[avatar ${id}] animations: ${clips.map((a) => a.name).join(', ')}${clip ? ' (playing ' + clip.name + ')' : ' (none played)'}`);
    }
    // Acting: hands / keyboard / gestures (anim.js) and head / face / body language (performer.js), both driven by the director.
    // Either one failing on an unusual model switches only itself off; the character still stands there as before.
    holder.updateWorldMatrix(true, true);
    let anim = null, perf = null;
    try { anim = createAnimator({ pivot, root, holder, H, say, label: AGENT_META[id].name, back: BACK[id] || 0, tune: { ...(cfg.anim || {}), ...(TUNING[id] || {}), breath: !mixer } }); anim.setAuto(false); anim.setAmp((PERSONA[id] || {}).amp || 1); }
    catch (e) { console.warn(`[avatar ${id}] hand animation off:`, e); rigNotes.push(`${AGENT_META[id].name}: HANDS OFF (${String(e.message || e).slice(0, 80)})`); }
    if (BACK[id]) rigNotes.push(`${AGENT_META[id].name}: BACK ${BACK[id]} m`);   // proof in the bottom-left note that the new layout.js was loaded
    if (anim) rigNotes.push(anim.mode === 'rig' ? `${AGENT_META[id].name}: arms ${Object.keys(anim.rig.arms).join('+')}` : `${AGENT_META[id].name}: NO ARMS FOUND, bones: ${anim.rig.boneNames.slice(0, 14).join(', ') || 'none (no skeleton)'}`);
    // stand for the touch screen: a rod from the desk top (or the platform floor) up to the bottom edge of the screen
    if (anim && anim.screen) {
      try {
        command.updateMatrixWorld(true); pivot.updateMatrixWorld(true);
        const bot = new THREE.Vector3(0, -anim.screenH / 2, 0).applyMatrix4(anim.screen.matrixWorld); command.worldToLocal(bot);
        const r = Math.hypot(bot.x, bot.z), onDesk = r > DESK.inner + 0.15 && r < DESK.outer - 0.15, y0 = onDesk ? DESK.top : DESK.floor, top = bot.y - 0.02;
        if (top - y0 > 0.04) {
          const metal = new THREE.MeshStandardMaterial({ color: 0x0a1016, metalness: 0.6, roughness: 0.4 }), glow = new THREE.MeshBasicMaterial({ color: 0x4fdcff, toneMapped: false }), st = new THREE.Group(), len = top - y0;
          const base = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.5, 0.07, 32), metal); base.position.y = 0.035;
          const ringB = new THREE.Mesh(new THREE.TorusGeometry(0.38, 0.014, 6, 48), glow); ringB.rotation.x = Math.PI / 2; ringB.position.y = 0.075;
          const col = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.07, len, 16), metal); col.position.y = len / 2;
          const strip = new THREE.Mesh(new THREE.BoxGeometry(0.012, len * 0.8, 0.012), glow); strip.position.set(0, len / 2, 0.062);
          const collar = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.09, 0.1, 24), metal); collar.position.y = len - 0.05;
          const ringT = new THREE.Mesh(new THREE.TorusGeometry(0.17, 0.012, 6, 40), glow); ringT.rotation.x = Math.PI / 2; ringT.position.y = len;
          st.add(base, ringB, col, strip, collar, ringT); st.traverse((o) => { if (o.isMesh) o.castShadow = true; });
          st.position.set(bot.x, y0, bot.z); st.rotation.y = Math.atan2(bot.x, bot.z); command.add(st);
        }
        command.attach(anim.screen);   // the touch screen is no longer tied to the hero: it stands on its rod in the scene and does not sway with him
      } catch (e) { console.warn(`[avatar ${id}] screen stand off:`, e); }
    }
    try { perf = createPerformer({ id, root, pivot, holder, H, color: col.getHex(), getCamera: () => window.AvengersLab && window.AvengersLab.camera, tune: { ...(cfg.perf || {}), ...((TUNING[id] || {}).perf || {}) } }); }
    catch (e) { console.warn(`[avatar ${id}] face / head animation off:`, e); }
    by[id] = { id, holder, pivot, root, ring, beam, mixer, anim, perf, gk: 0, lean: 0, k: 0, baseScaleY: root.scale.y, stats: st };
    stats[id] = st; console.info(`[avatar ${id}] ${st.tris.toLocaleString()} triangles`);
  }

  const ready = (async () => {
    try { TUNING = await (await fetch('avatar_tuning.json', { cache: 'no-store' })).json(); } catch (e) { TUNING = {}; }
    let files = []; try { files = (await (await fetch('/avatars/index.json', { cache: 'no-store' })).json()).files || []; } catch (e) { /* server without avatars */ }
    if (!files.length) { say('NO AVATAR FILES FOUND (5_characters-Avatars/*.glb)', 6000); return; }
    let n = 0;
    for (const id of IDS) {
      const f = files.find((x) => CONFIG[id].match.test(x)); if (!f) { console.warn(`[avatar ${id}] no .glb name matches`); continue; }
      try {
        say(`LOADING AVATARS ${n + 1}/${IDS.length}  ${AGENT_META[id].name}`);
        place(id, await loader.loadAsync('/avatars/' + encodeURIComponent(f), (e) => { if (e.total) say(`LOADING AVATARS ${n + 1}/${IDS.length}  ${AGENT_META[id].name}  ${Math.round((100 * e.loaded) / e.total)}%`); }));
        n++;
      } catch (e) { console.error(`[avatar ${id}] failed to load ${f}:`, e); say(`AVATAR FAILED: ${AGENT_META[id].name} - ${String(e.message || e).slice(0, 90)}`); await new Promise((r) => setTimeout(r, 2500)); }
    }
    say(`AVATARS ${n}/${IDS.length} READY  |  ${rigNotes.join('  |  ')}`, 30000);
  })();

  return {
    by, stats, ready,
    update(dt, t) {
      let n = 0;
      for (const id in by) {
        const a = by[id], v = live.online ? stationView(live.state, id) : { level: 0, color: IDLE_COLOR }, s = n++;
        a.k += ((v.level ? 1 : 0) - a.k) * Math.min(1, dt * 5);  // 0 = standing by, 1 = working (eased)
        a.lean += ((v.level ? 0.07 : 0.03) - a.lean) * Math.min(1, dt * 4);
        a.pivot.rotation.x = a.lean + 0.01 * Math.sin(t * 1.3 + s); a.holder.rotation.y = 0.04 * Math.sin(t * 0.45 + s * 1.7);  // faint idle sway
        if (a.mixer) a.mixer.update(dt); else a.root.scale.y = a.baseScaleY * (1 + 0.005 * Math.sin(t * 1.6 + s));  // gentle breathing when the model has no idle clip
        const f = director ? director.sample(id) : null;   // what this hero should be doing now (talking, smiling, gesturing...)
        if (a.perf) { try { a.perf.update(dt, t, f); } catch (e) { console.error(`[avatar ${id}] head / face animation stopped:`, e); a.perf = null; } }
        if (a.anim) {
          try { if (f && f.gestureKey !== a.gk) { a.gk = f.gestureKey; if (f.gesture) a.anim.play(f.gesture, f.gestureSecs); } a.anim.update(dt, t, v.level); }
          catch (e) { console.error(`[avatar ${id}] hand animation stopped:`, e); say(`HANDS ERROR ${AGENT_META[id].name}: ${String(e.message || e).slice(0, 110)}`, 30000); try { a.anim.relax(); } catch (e2) { /* ignore */ } a.anim = null; }
        }
        a.ring.material.color.setHex(v.level ? v.color : IDLE_COLOR); a.ring.material.opacity = v.level ? 0.55 + 0.4 * Math.sin(t * (v.level === 2 ? 8 : 4)) : 0.6;
        a.beam.visible = SHOW_BEAM && a.k > 0.01; if (a.beam.visible) a.beam.material.opacity = a.k * (0.1 + 0.05 * Math.sin(t * 5));   // the glowing light column around a working hero is switched off (set SHOW_BEAM = true to bring it back)
      }
    },
  };
}
