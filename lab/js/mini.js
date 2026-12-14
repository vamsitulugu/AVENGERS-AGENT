import * as THREE from '../vendor/three.module.js';
import { GLTFLoader } from '../vendor/GLTFLoader.js';
import { DRACOLoader } from '../vendor/DRACOLoader.js';
import { MeshoptDecoder } from '../vendor/meshopt_decoder.module.js';
import { CONFIG, makeEnv, prepare, normalise, SpecGlossPlugin } from './avatars.js';
import { createAnimator } from './anim.js?v=4';
import { createPerformer } from './performer.js';
import { PERSONA, analyse } from './emotion.js';
import { AGENT_META, IDS, stationView } from './livestate.js';
// AVENGERS MINI (page): ONE hero, upper body only, on a transparent canvas. It is shown by the little desktop shell in mini_app/ (Electron) as a
// floating window above every app. It reads the same /api/state and /api/panel as the lab, so it always shows the hero who is working, acts out
// what that hero says (mood, head, hands) and shows the live step. Same character code as the lab (anim.js arms, performer.js head and face).
const $ = (id) => document.getElementById(id);
const api = window.miniApi || { ignoreMouse() {}, drag() {}, activity() {}, hide() {}, offline() {} };
const post = (name) => fetch('/api/do/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).catch(() => {});
const labelToId = Object.fromEntries(IDS.map((i) => [AGENT_META[i].label, i]));
const FRAME = { hulk: 1.32, ironman: 1.05 };   // how much of the body fits the window (wide heroes need more room)

// ---------------------------------------------------------------- scene
const canvas = $('c');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.max(1, Math.min(devicePixelRatio, 1.5))); renderer.setSize(innerWidth, innerHeight, false); renderer.setClearColor(0x000000, 0);
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1; renderer.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(24, innerWidth / innerHeight, 0.05, 200), env = makeEnv(renderer);
const hemi = new THREE.HemisphereLight(0xcfeeff, 0x1a2128, 0.9), key = new THREE.DirectionalLight(0xffffff, 2.2), rim = new THREE.DirectionalLight(0x2fd6ff, 1.6);
scene.add(hemi, key, rim, key.target, rim.target);
const loader = new GLTFLoader().register((p) => new SpecGlossPlugin(p)).setMeshoptDecoder(MeshoptDecoder).setDRACOLoader(new DRACOLoader().setDecoderPath('vendor/draco/'));
let TUNING = {}, files = [];
const heroes = new Map();   // id -> hero (at most two stay in memory)
let cur = null, loading = null, wantId = 'ironman'; const failedAt = {};   // a hero that could not load is retried after 15 s, not every frame

async function loadHero(id) {
  const cfg = CONFIG[id], f = files.find((x) => cfg.match.test(x)); if (!f) throw new Error('no .glb for ' + id);
  const gltf = await loader.loadAsync('/avatars/' + encodeURIComponent(f)), root = gltf.scene, holder = new THREE.Group(), pivot = new THREE.Group();
  if (cfg.hide) { const dead = []; root.traverse((o) => { if (cfg.hide.test(o.name) || (o.material && cfg.hide.test([].concat(o.material).map((m) => m.name).join()))) dead.push(o); }); dead.forEach((o) => o.parent && o.parent.remove(o)); }
  prepare(root, env, {}); normalise(holder, root, cfg.height); pivot.add(root); holder.add(pivot); holder.updateWorldMatrix(true, true);
  let mixer = null; const clips = gltf.animations || [], clip = clips.find((a) => /idle|stand|breath/i.test(a.name)) || (clips.length === 1 ? clips[0] : null);
  if (clip) { mixer = new THREE.AnimationMixer(root); mixer.clipAction(clip).play(); }
  let anim = null, perf = null; const H = cfg.height, col = new THREE.Color(AGENT_META[id].color);
  try { anim = createAnimator({ pivot, root, holder, H, label: AGENT_META[id].name, back: 0, tune: { ...(cfg.anim || {}), ...(TUNING[id] || {}), breath: !mixer } }); anim.setAuto(false); anim.setAmp((PERSONA[id] || {}).amp || 1); }
  catch (e) { console.warn('[mini] hands off for', id, e); }
  try { perf = createPerformer({ id, root, pivot, holder, H, color: col.getHex(), getCamera: () => camera }); } catch (e) { console.warn('[mini] face off for', id, e); }
  const hero = { id, holder, pivot, root, mixer, anim, perf, H, k: 0, lean: 0, baseScaleY: root.scale.y, gk: 0 };
  if (anim && anim.screen) anim.screen.traverse((o) => o.layers.set(1));   // the lab's big touch screen is not drawn here (camera sees layer 0 only)
  scene.add(holder); holder.visible = false; heroes.set(id, hero); return hero;
}
function dispose(h) {
  scene.remove(h.holder);
  h.holder.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); for (const m of [].concat(o.material)) { for (const k in m) if (m[k] && m[k].isTexture) m[k].dispose(); m.dispose(); } } });
  heroes.delete(h.id);
}
function show(h) {
  for (const o of heroes.values()) o.holder.visible = o === h;
  cur = h; const F = FRAME[h.id] || 1.1, vh = 0.56 * h.H * F, cy = 0.735 * h.H - 0.02 * h.H * F, d = vh / 2 / Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
  camera.position.set(0, cy, d); camera.lookAt(0, cy, 0);
  key.position.set(h.H * 0.7, h.H * 1.2, h.H * 1.4); key.target.position.set(0, cy, 0); rim.position.set(-h.H * 0.8, h.H * 0.9, -h.H * 0.9); rim.target.position.set(0, cy, 0);
  const c = '#' + new THREE.Color(AGENT_META[h.id].color).getHexString(); document.documentElement.style.setProperty('--c', c); $('name').textContent = AGENT_META[h.id].name;
}
async function switchTo(id) {
  if (loading || (cur && cur.id === id) || performance.now() - (failedAt[id] || -1e9) < 15000) return;
  const have = heroes.get(id);
  if (have) { show(have); return; }
  loading = id; $('load').textContent = 'LOADING ' + AGENT_META[id].name + '…'; $('load').classList.remove('hide');
  try {
    const h = await loadHero(id);
    for (const o of [...heroes.values()]) if (heroes.size > 2 && o !== h && o !== cur) dispose(o);
    show(h);
  } catch (e) { console.error('[mini] could not load', id, e); failedAt[id] = performance.now(); $('load').textContent = 'COULD NOT LOAD ' + AGENT_META[id].name; setTimeout(() => $('load').classList.add('hide'), 4000); loading = null; return; }
  $('load').classList.add('hide'); loading = null;
}

// ---------------------------------------------------------------- what the team is doing
let state = { agents: {} }, panel = {}, gotState = false, gotPanel = false, since = 0, lastOk = performance.now(), say = { who: '', text: '', id: 0, at: 0 }, script = null, frame = { mood: 'neutral', headKey: 0, head: null };
const rows = (r) => r.filter((x) => x.kind === 'agent' && x.text);
async function pollState() {
  try { const r = await fetch('/api/state', { cache: 'no-store' }); if (r.ok) { state = await r.json(); lastOk = performance.now(); gotState = true; } } catch (e) { /* the lab may be restarting */ }
  setTimeout(pollState, 600);
}
async function pollPanel() {
  try {
    const r = await fetch('/api/panel?since=' + since, { cache: 'no-store' });
    if (r.ok) {
      const p = await r.json(); lastOk = performance.now(); gotPanel = true;
      if (!p.unchanged) {
        const first = panel.epoch === undefined, fresh = rows(p.console || []), last = fresh[fresh.length - 1];
        since = p.seq;
        if (last && last.id !== say.id) { if (first) say = { who: last.who, text: last.text, id: last.id, at: -1e9 }; else onSay(last); }   // old rows are remembered, not acted out again
        panel = { ...p, console: undefined };
      }
    }
  } catch (e) { /* ignore */ }
  setTimeout(pollPanel, 450);
}
function onSay(row) {   // a hero said something: act it out (mood, head move, one hand gesture)
  say = { who: row.who, text: row.text, id: row.id, at: performance.now() };
  const id = labelToId[row.who]; if (id) wantId = id;
  try {
    script = analyse(row.text, id || wantId); const s0 = script.sentences[0];
    frame.mood = script.mood; frame.headKey++; frame.head = s0 ? s0.head : null;
    if (cur && cur.anim && s0 && s0.gesture) cur.anim.play(s0.gesture, Math.min(3, Math.max(1.2, s0.t1 - s0.t0)));
  } catch (e) { script = null; }
}

// ---------------------------------------------------------------- card + window behaviour
let lastBits = '';
function paintCard() {
  const id = (cur && cur.id) || wantId, label = AGENT_META[id].label, ag = (state.agents || {})[label] || {};
  const online = performance.now() - lastOk < 4000, busy = !!panel.busy, speaking = !!panel.speaking, mic = String(panel.mic || ''), approvals = ((panel.approvals && panel.approvals.pending) || []).length + (panel.prompts || []).length;
  const level = online ? stationView(state, id).level : 0, listening = /listen/i.test(mic) && !busy && !speaking;
  const stt = !online ? 'LAB OFFLINE' : approvals ? 'NEEDS YOUR OK' : speaking ? 'SPEAKING' : busy || level ? (level === 2 ? 'WORKING' : 'THINKING') : listening ? 'LISTENING' : 'STANDING BY';
  const cls = !online ? '' : speaking ? 'talk' : busy || level ? 'work' : listening ? 'listen' : '';
  const plan = String(panel.plan || '').replace(/^Plan:\s*/i, ''), step = approvals ? 'Say yes or no, or open AVENGERS LAB to approve.' : (busy || level) ? (ag.detail || plan || '') : '';
  const recent = performance.now() - say.at < 45000 || speaking, text = recent && say.text ? String(say.text).replace(/^[A-Z_ ]+:\s*/, '') : '';
  const nm = AGENT_META[id].name; if ($('name').textContent !== nm) { $('name').textContent = nm; document.documentElement.style.setProperty('--c', '#' + new THREE.Color(AGENT_META[id].color).getHexString()); }
  const bits = [stt, cls, step, text, busy, speaking, mic.slice(0, 6)].join('|'); if (bits === lastBits) return; lastBits = bits;
  $('stt').textContent = stt; $('state').className = cls; $('step').textContent = step; $('say').textContent = text;
  $('dots').classList.toggle('on', busy); $('stop').classList.toggle('on', busy || speaking); $('mic').classList.toggle('on', /listen|hear/i.test(mic) || !!(panel.toggles && panel.toggles.talk));
}
$('stop').onclick = () => post('stopjob'); $('mic').onclick = () => post('mic');

// click-through: the window passes every click to the app underneath, except over the hero's body (not the empty background) and the card
let over = false, dragging = false, locked = false, menuTimer = null; const menu = $('menu');
try { locked = localStorage.getItem('miniLocked') === '1'; } catch (e) { /* not saved */ }
function paintLock() { document.body.classList.toggle('locked', locked); $('m-slide').classList.toggle('sel', !locked); $('m-fixed').classList.toggle('sel', locked); }
function setLocked(v) { locked = v; try { localStorage.setItem('miniLocked', v ? '1' : '0'); } catch (e) { /* not saved */ } paintLock(); closeMenu(); }
function closeMenu() { clearTimeout(menuTimer); menu.classList.remove('on'); }
function openMenu(x, y) {   // right-click menu: Slide / Fixed / Close
  paintLock(); menu.classList.add('on'); clearTimeout(menuTimer);
  menu.style.left = Math.max(4, Math.min(x, innerWidth - menu.offsetWidth - 6)) + 'px'; menu.style.top = Math.max(4, Math.min(y, innerHeight - menu.offsetHeight - 6)) + 'px';
  over = true; api.ignoreMouse(false); menuTimer = setTimeout(closeMenu, 8000);
}
menu.addEventListener('mouseleave', () => { clearTimeout(menuTimer); menuTimer = setTimeout(closeMenu, 500); });
menu.addEventListener('mouseenter', () => clearTimeout(menuTimer));
$('m-slide').onclick = () => setLocked(false); $('m-fixed').onclick = () => setLocked(true); $('m-close').onclick = () => { closeMenu(); api.hide(); };
addEventListener('contextmenu', (e) => { e.preventDefault(); if (over || (e.target.closest && e.target.closest('.ui'))) openMenu(e.clientX, e.clientY); });
paintLock();
function interactiveAt(x, y) {
  const el = document.elementFromPoint(x, y); if (el && el.closest && el.closest('.ui') && el.id !== 'load') return true;
  try {
    const gl = renderer.getContext(), c = renderer.domElement, px = new Uint8Array(4);
    gl.readPixels(Math.round((x / innerWidth) * c.width), Math.round(c.height - (y / innerHeight) * c.height), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); return px[3] > 24;
  } catch (e) { return false; }
}
addEventListener('mousemove', (e) => { if (dragging) return; const on = interactiveAt(e.clientX, e.clientY); if (on !== over) { over = on; api.ignoreMouse(!on); } });
document.addEventListener('mouseleave', () => { if (!dragging && over) { over = false; api.ignoreMouse(true); } });
addEventListener('mousedown', (e) => { if (!(e.target.closest && e.target.closest('#menu'))) closeMenu(); if (!locked && e.button === 0 && over && !(e.target.closest && e.target.closest('button, #menu'))) { dragging = true; api.drag(true); } });
addEventListener('mouseup', () => { if (dragging) { dragging = false; api.drag(false); } });
addEventListener('blur', () => { if (dragging) { dragging = false; api.drag(false); } });

// ---------------------------------------------------------------- loop
function pickHero() {   // who should be on screen: runs even while the window is hidden, so the hero is already loaded when it appears
  const want = (labelToId[state.active]) || (performance.now() - say.at < 60000 && labelToId[say.who]) || labelToId[panel.forced] || wantId; if (want !== wantId) wantId = want;
  if (gotState && gotPanel && (!cur || (wantId !== cur.id && !loading))) switchTo(wantId);   // not before the first answer: no wasted load of the wrong hero
}
setInterval(pickHero, 500);
const clock = new THREE.Clock();
function tick() {
  if (document.hidden) { clock.getDelta(); return; }
  const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime, a = cur;
  if (a) {
    const online = performance.now() - lastOk < 4000, v = online ? stationView(state, a.id) : { level: 0 }, talking = !!panel.speaking && online;
    a.k += ((v.level ? 1 : 0) - a.k) * Math.min(1, dt * 5); a.lean += ((v.level ? 0.07 : 0.03) - a.lean) * Math.min(1, dt * 4);
    a.pivot.rotation.x = a.lean + 0.01 * Math.sin(t * 1.3); a.holder.rotation.y = 0.04 * Math.sin(t * 0.45);
    if (a.mixer) a.mixer.update(dt); else a.root.scale.y = a.baseScaleY * (1 + 0.005 * Math.sin(t * 1.6));
    const s0 = script && script.sentences[0], mouth = talking ? Math.min(1, 0.2 + 0.6 * Math.abs(Math.sin(t * 11)) * (0.6 + 0.4 * Math.sin(t * 3.1 + 1))) : 0;
    const f = { mouth, smile: talking && s0 ? s0.smile : 0.1, brow: talking && s0 ? s0.brow : 0, energy: talking ? 0.6 : 0.3, mood: talking ? frame.mood : 'neutral', talking, level: v.level, listening: /listen/i.test(String(panel.mic || '')) && !panel.busy && !talking, headKey: frame.headKey, head: frame.head };
    if (a.perf) { try { a.perf.update(dt, t, f); } catch (e) { console.error('[mini] face stopped', e); a.perf = null; } }
    if (a.anim) { try { a.anim.update(dt, t, v.level); } catch (e) { console.error('[mini] hands stopped', e); try { a.anim.relax(); } catch (e2) { /* ignore */ } a.anim = null; } }
    renderer.render(scene, camera);
  }
  paintCard();
}
setInterval(() => { api.activity(!!(panel.busy || panel.speaking)); if (performance.now() - lastOk > 20000) api.offline(); }, 700);
addEventListener('resize', () => { renderer.setSize(innerWidth, innerHeight, false); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); });
(async () => {
  try { TUNING = await (await fetch('avatar_tuning.json', { cache: 'no-store' })).json(); } catch (e) { TUNING = {}; }
  try { files = (await (await fetch('/avatars/index.json', { cache: 'no-store' })).json()).files || []; } catch (e) { files = []; }
  pollState(); pollPanel(); renderer.setAnimationLoop(tick);
})();
