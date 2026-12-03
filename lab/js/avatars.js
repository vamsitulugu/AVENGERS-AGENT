import * as THREE from '../vendor/three.module.js';
import { GLTFLoader } from '../vendor/GLTFLoader.js';
import { DRACOLoader } from '../vendor/DRACOLoader.js';
import { MeshoptDecoder } from '../vendor/meshopt_decoder.module.js';
import { IDS, AGENT_META, IDLE_COLOR, stationView } from './livestate.js';
import { CORE_POS } from './command.js';
// The five character avatars (.glb files in 5_characters-Avatars/, served read-only at /avatars/ by avengers_lab.py).
// Each model is auto-scaled to a real-world height, stood on the floor at its workstation anchor, and shown idle facing the core;
// when its agent is chosen / working it turns to its console and its floor ring lights up in the agent colour.
// Tuning without editing code: open the lab with ?yaw=ironman:180,hulk:90 (turn a model) and/or ?h=hulk:2.8 (height in metres).
const CONFIG = {  // heights are deliberately heroic-scale (about 1.7x life) so the characters read clearly from the wide shot
  ironman: { match: /iron/i, height: 3.2, yaw: 0 },
  captain: { match: /captain|america/i, height: 3.3, yaw: 0, hide: /thor|hammer|mjolnir/i },  // the supplied file also contains Thor's hammer
  spiderman: { match: /spider/i, height: 3.0, yaw: 0 },
  hulk: { match: /hulk/i, height: 4.4, yaw: 0 },
  blackwidow: { match: /widow|natasha/i, height: 3.0, yaw: 0 },
};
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
function makeEnv(renderer) {  // tiny studio-style reflection map in the lab's colours, so metal (Iron Man) is not black
  const sc = new THREE.Scene(); sc.background = new THREE.Color(0x05080c);
  const panel = (hex, k, w, h, x, y, z) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(hex).multiplyScalar(k), side: THREE.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); sc.add(m); };
  panel(0xdff6ff, 5, 16, 3, 0, 9, 0); panel(0x2fd6ff, 3, 3, 9, -9, 3, 0); panel(0x2fd6ff, 3, 3, 9, 9, 3, 0); panel(0xdff6ff, 1.5, 12, 4, 0, 2, 10); panel(0xff3b3b, 1.5, 8, 1.2, 0, 1, -10);
  const pm = new THREE.PMREMGenerator(renderer), env = pm.fromScene(sc, 0.03).texture; pm.dispose(); return env;
}
function prepare(root, env, stats) {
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
function normalise(holder, root, height) {
  root.updateMatrixWorld(true); const box = new THREE.Box3().setFromObject(root), v = new THREE.Vector3(); box.getSize(v);
  root.scale.multiplyScalar(height / (v.y || 1)); root.updateMatrixWorld(true);
  box.setFromObject(root); box.getCenter(v); root.position.x -= v.x; root.position.z -= v.z; root.position.y -= box.min.y;
}

// three r160 dropped KHR_materials_pbrSpecularGlossiness, so such files (the Captain America model) lost every texture and rendered pale grey.
// This loader plugin converts those materials to MeshStandardMaterial: diffuse texture -> map, glossiness -> roughness, non-metal.
class SpecGlossPlugin {
  constructor(parser) { this.parser = parser; this.name = 'KHR_materials_pbrSpecularGlossiness'; }
  getMaterialType(i) { const e = this.parser.json.materials[i].extensions; return e && e[this.name] ? THREE.MeshStandardMaterial : null; }
  extendMaterialParams(i, params) {
    const e = (this.parser.json.materials[i].extensions || {})[this.name]; if (!e) return Promise.resolve();
    const d = e.diffuseFactor || [1, 1, 1, 1]; params.color = new THREE.Color().setRGB(d[0], d[1], d[2], THREE.LinearSRGBColorSpace); params.opacity = d[3];
    params.roughness = Math.min(1, Math.max(0.55, 1 - (e.glossinessFactor ?? 0.2) * 0.6)); params.metalness = 0.05;
    return e.diffuseTexture ? this.parser.assignTexture(params, 'map', e.diffuseTexture, THREE.SRGBColorSpace).then(() => {}) : Promise.resolve();
  }
}

// Floating holographic glass panel in the agent's colour, hovering between the character and the desk (the "Stark lab" look).
function holoTexture(id) {
  const c = document.createElement('canvas'); c.width = 512; c.height = 320; const g = c.getContext('2d'), col = '#' + new THREE.Color(AGENT_META[id].color).getHexString();
  g.fillStyle = 'rgba(255,255,255,0.07)'; g.fillRect(0, 0, 512, 320); g.strokeStyle = col; g.fillStyle = col; g.lineWidth = 2; g.strokeRect(6, 6, 500, 308);
  g.globalAlpha = 0.25; for (let x = 20; x < 512; x += 32) { g.beginPath(); g.moveTo(x, 8); g.lineTo(x, 312); g.stroke(); } for (let y = 20; y < 320; y += 32) { g.beginPath(); g.moveTo(8, y); g.lineTo(504, y); g.stroke(); }
  g.globalAlpha = 1; g.font = 'bold 22px Consolas, monospace'; g.fillText(AGENT_META[id].name + ' // ONLINE', 20, 38);
  g.globalAlpha = 0.85; g.lineWidth = 3; g.beginPath(); for (let x = 0; x <= 200; x += 4) { const y = 250 + Math.sin(x * 0.09) * 26 * Math.sin(x * 0.021 + 1); x ? g.lineTo(300 + x, y) : g.moveTo(300, y); } g.stroke();
  g.beginPath(); g.arc(120, 170, 62, 0, 7); g.stroke(); g.beginPath(); g.arc(120, 170, 40, 0.6, 5.2); g.stroke();  // reactor / target rings
  for (let i = 0; i < 9; i++) { g.globalAlpha = 0.9; g.fillRect(300, 70 + i * 13, 40 + ((i * 53) % 150), 6); }
  g.globalAlpha = 0.9; for (let i = 0; i < 12; i++) g.fillRect(20 + i * 14, 300 - (20 + ((i * 37) % 60)), 9, 20 + ((i * 37) % 60));
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; return t;
}
function makeHolo(id, height) {
  const w = height * 0.95, h = w * 0.625, color = AGENT_META[id].color, g = new THREE.Group(); g.name = 'holo_' + id;
  const mat = new THREE.MeshBasicMaterial({ map: holoTexture(id), color: 0xffffff, transparent: true, opacity: 0.6, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide, toneMapped: false });
  const panel = new THREE.Mesh(new THREE.PlaneGeometry(w, h), mat); g.add(panel);
  const frame = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.PlaneGeometry(w, h)), new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.9, toneMapped: false })); g.add(frame);
  const scan = new THREE.Mesh(new THREE.PlaneGeometry(w, h * 0.04), new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.5, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false })); scan.position.z = 0.01; g.add(scan);
  const glow = new THREE.PointLight(color, 12, 6, 1.6); glow.position.z = -0.6; g.add(glow);  // lights the character's face/hands in the agent colour
  g.userData = { mat, scan, h, glow }; return g;
}
const turn = (a, b) => Math.atan2(Math.sin(b - a), Math.cos(b - a));

export function createAvatars({ renderer, lab, stations, live }) {
  const anchors = stations.userData.anchors, by = {}, stats = {}, yawOv = param('yaw'), hOv = param('h');
  const note = document.createElement('div');
  note.style.cssText = 'position:fixed;right:14px;bottom:14px;font:11px Consolas,monospace;letter-spacing:.08em;color:#5d7486;transition:opacity 1s;pointer-events:none;text-align:right;max-width:46vw';
  document.body.appendChild(note);
  const say = (t, ms) => { note.style.opacity = 1; note.textContent = t; if (ms) setTimeout(() => { note.style.opacity = 0; }, ms); };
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
    const anchor = anchors[id], ring = new THREE.Mesh(new THREE.RingGeometry(1.1, 1.3, 64), new THREE.MeshBasicMaterial({ color: IDLE_COLOR, transparent: true, opacity: 0.7, toneMapped: false, depthWrite: false }));
    ring.rotation.x = -Math.PI / 2; ring.position.y = 0.02; anchor.add(ring);
    const hit = new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1.1, parseFloat(hOv[id]) || cfg.height, 8), new THREE.MeshBasicMaterial({ visible: false })); hit.position.y = (parseFloat(hOv[id]) || cfg.height) / 2; anchor.add(hit);
    const key = new THREE.PointLight(0xcfeeff, 60, 11, 1.5); key.position.set(0, (parseFloat(hOv[id]) || cfg.height) * 0.9, 2.2); anchor.add(key);  // soft front light so dark suits stay readable
    const hh = parseFloat(hOv[id]) || cfg.height, holo = makeHolo(id, hh); holo.position.set(0, hh * 0.68, 1.1); holo.rotation.set(0.14, Math.PI, 0); anchor.add(holo);  // faces the character, tilted back like a drafting table
    anchor.add(holder); anchor.updateWorldMatrix(true, false);
    const c = anchor.worldToLocal(CORE_POS.clone()), toCore = Math.atan2(c.x, c.z);
    let mixer = null; const clips = gltf.animations || [];
    if (clips.length) {
      const clip = clips.find((a) => /idle|stand|breath/i.test(a.name)) || (clips.length === 1 ? clips[0] : null);
      if (clip) { mixer = new THREE.AnimationMixer(root); mixer.clipAction(clip).play(); }
      console.info(`[avatar ${id}] animations: ${clips.map((a) => a.name).join(', ')}${clip ? ' (playing ' + clip.name + ')' : ' (none played)'}`);
    }
    const side = Math.sign(Math.round(c.x * 10) / 10) || (id === 'spiderman' ? -1 : 1), stand = Math.atan2(0.75 * side, 1), work = Math.atan2(0.2 * side, 1);  // three-quarter view toward the room; squares up to the console when active
    by[id] = { id, holder, pivot, root, ring, mixer, toCore, holo, stand, work, yaw: stand, baseScaleY: root.scale.y, stats: st };
    stats[id] = st; console.info(`[avatar ${id}] ${st.tris.toLocaleString()} triangles`);
  }

  const ready = (async () => {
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
    say(`AVATARS ${n}/${IDS.length} READY`, 3500);
  })();

  return {
    by, stats, ready,
    update(dt, t) {
      for (const id in by) {
        const a = by[id], v = live.online ? stationView(live.state, id) : { level: 0, color: IDLE_COLOR };
        a.yaw += turn(a.yaw, v.level ? a.work : a.stand) * Math.min(1, dt * 3); a.holder.rotation.y = a.yaw;
        a.pivot.rotation.x = (v.level ? 0.16 : 0.09) + 0.012 * Math.sin(t * 1.3 + a.stand);  // leaning in to the panel
        const hu = a.holo.userData; hu.mat.opacity = v.level ? 0.9 : 0.55 + 0.08 * Math.sin(t * 2 + a.stand); hu.scan.position.y = ((t * 0.35 + a.stand) % 1 - 0.5) * hu.h; hu.glow.intensity = v.level ? 26 : 12;
        if (a.mixer) a.mixer.update(dt); else a.root.scale.y = a.baseScaleY * (1 + 0.005 * Math.sin(t * 1.6 + a.toCore));  // gentle breathing when the model has no idle clip
        a.ring.material.color.setHex(v.level ? v.color : IDLE_COLOR); a.ring.material.opacity = v.level ? 0.55 + 0.4 * Math.sin(t * (v.level === 2 ? 8 : 4)) : 0.6;
      }
    },
  };
}
