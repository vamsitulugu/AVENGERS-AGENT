import * as THREE from '../vendor/three.module.js';
import { GLTFLoader } from '../vendor/GLTFLoader.js';
import { DRACOLoader } from '../vendor/DRACOLoader.js';
import { MeshoptDecoder } from '../vendor/meshopt_decoder.module.js';
import { CONFIG, makeEnv, prepare, normalise, SpecGlossPlugin } from './avatars.js?v=14';
import { createAnimator } from './anim.js?v=4';
import { createPerformer } from './performer.js?v=2';
import { PERSONA, analyse } from './emotion.js';
import { AGENT_META, IDS, stationView } from './livestate.js';
import { MAX_KEEP, headroomView, currentAsk, progressOf, nextLikely, toDispose, createReactions } from './minilogic.js?v=2';
// AVENGERS MINI (page): ONE hero, upper body only, on a transparent canvas. It is shown by the little desktop shell in mini_app/ (Electron) as a
// floating window above every app. It reads the same /api/state and /api/panel as the lab, so it always shows the hero who is working, acts out
// what that hero says (mood, head, hands) and shows the live step. Same character code as the lab (anim.js arms, performer.js head and face).
const $ = (id) => document.getElementById(id);
const api = window.miniApi || { ignoreMouse() {}, drag() {}, activity() {}, close() {}, offline() {}, menu() {}, onLock() {} };
const post = (name, body) => fetch('/api/do/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) }).catch(() => {});
const labelToId = Object.fromEntries(IDS.map((i) => [AGENT_META[i].label, i]));
const BASE_FOV = 24, BASE_PAGE_H = 500;   // the original window was 500 page pixels tall; the window is now taller (extra room above the head) and the hero keeps his size
const FRAME = { hulk: 1.32, ironman: 1.05 };   // how much of the body fits the window (wide heroes need more room)

// ---------------------------------------------------------------- scene
const canvas = $('c');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.max(1, Math.min(devicePixelRatio, 1.5))); renderer.setSize(innerWidth, innerHeight, false); renderer.setClearColor(0x000000, 0);
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.1; renderer.outputColorSpace = THREE.SRGBColorSpace;
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(BASE_FOV, innerWidth / innerHeight, 0.05, 200), env = makeEnv(renderer);
const hemi = new THREE.HemisphereLight(0xcfeeff, 0x1a2128, 0.9), key = new THREE.DirectionalLight(0xffffff, 2.2), rim = new THREE.DirectionalLight(0x2fd6ff, 1.6);
scene.add(hemi, key, rim, key.target, rim.target);
const loader = new GLTFLoader().register((p) => new SpecGlossPlugin(p)).setMeshoptDecoder(MeshoptDecoder).setDRACOLoader(new DRACOLoader().setDecoderPath('vendor/draco/'));
let TUNING = {}, files = [];
const heroes = new Map();   // id -> hero (at most two stay in memory)
let cur = null, loading = null, preloading = null, prevId = null, wantId = 'ironman'; const failedAt = {};   // a hero that could not load is retried after 15 s, not every frame

async function loadFiles() { try { const j = await (await fetch('/avatars/index.json', { cache: 'no-store' })).json(); files = j.files || []; } catch (e) { /* try again at the next load */ } }
async function loadHero(id) {
  const cfg = CONFIG[id]; if (!files.length) await loadFiles();   // the list was empty at start (lab still warming up): ask again instead of failing forever
  const f = files.find((x) => cfg.match.test(x)); if (!f) throw new Error('no .glb for ' + id);
  const gltf = await loader.loadAsync('/avatars/' + encodeURIComponent(f)), root = gltf.scene, holder = new THREE.Group(), pivot = new THREE.Group();
  if (cfg.hide) { const dead = []; root.traverse((o) => { if (cfg.hide.test(o.name) || (o.material && cfg.hide.test([].concat(o.material).map((m) => m.name).join()))) dead.push(o); }); dead.forEach((o) => o.parent && o.parent.remove(o)); }
  prepare(root, env, {}); normalise(holder, root, cfg.height); pivot.add(root); holder.add(pivot); holder.updateWorldMatrix(true, true);
  let mixer = null; const clips = gltf.animations || [], clip = clips.find((a) => /idle|stand|breath/i.test(a.name)) || (clips.length === 1 ? clips[0] : null);
  if (clip) { mixer = new THREE.AnimationMixer(root); mixer.clipAction(clip).play(); }
  let anim = null, perf = null; const H = cfg.height, col = new THREE.Color(AGENT_META[id].color);
  try { anim = createAnimator({ pivot, root, holder, H, label: AGENT_META[id].name, back: 0, tune: { ...(cfg.anim || {}), ...(TUNING[id] || {}), breath: !mixer } }); anim.setAuto(false); anim.setAmp((PERSONA[id] || {}).amp || 1); }
  catch (e) { console.warn('[mini] hands off for', id, e); }
  try { perf = createPerformer({ id, root, pivot, holder, H, color: col.getHex(), getCamera: () => camera, tune: { ...(cfg.perf || {}), ...((TUNING[id] || {}).perf || {}) } }); } catch (e) { console.warn('[mini] face off for', id, e); }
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
  if (cur && cur.id !== h.id) prevId = cur.id;
  cur = h; const F = FRAME[h.id] || 1.1, vh = 0.56 * h.H * F, cy0 = 0.735 * h.H - 0.02 * h.H * F, d = vh / 2 / Math.tan(THREE.MathUtils.degToRad(BASE_FOV / 2)), cy = cy0;
  const hv = headroomView(vh, cy0, d, innerHeight / BASE_PAGE_H); camera.fov = hv.fov; camera.updateProjectionMatrix();   // same hero size and same bottom edge, only more room on top
  camera.position.set(0, hv.cy, d); camera.lookAt(0, hv.cy, 0);
  key.position.set(h.H * 0.7, h.H * 1.2, h.H * 1.4); key.target.position.set(0, cy, 0); rim.position.set(-h.H * 0.8, h.H * 0.9, -h.H * 0.9); rim.target.position.set(0, cy, 0);
  const c = '#' + new THREE.Color(AGENT_META[h.id].color).getHexString(); document.documentElement.style.setProperty('--c', c); $('name').textContent = AGENT_META[h.id].name;
}
function nextId() { return nextLikely({ here: cur && cur.id, prevId, state, panel, labelToId }); }
function trim(keepNow) {   // drop the oldest heroes beyond MAX_KEEP, but never the one on screen, the one just asked for, the one loading, or (if possible) the previous and the next
  for (const id of toDispose([...heroes.keys()], [cur && cur.id, keepNow, preloading], [prevId, nextId()])) { const o = heroes.get(id); if (o) dispose(o); }
}
async function switchTo(id) {
  if (loading || (cur && cur.id === id) || performance.now() - (failedAt[id] || -1e9) < 15000) return;
  const have = heroes.get(id);
  if (have) { show(have); trim(id); return; }
  if (preloading === id) { $('load').textContent = 'LOADING ' + AGENT_META[id].name + '…'; $('load').classList.remove('hide'); return; }   // already on its way: pickHero asks again in 0.5 s
  loading = id; $('load').textContent = 'LOADING ' + AGENT_META[id].name + '…'; $('load').classList.remove('hide'); console.info('[mini] loading', id);
  try {
    const h = await loadHero(id);
    show(h); trim(id); console.info('[mini] showing', id, 'window', innerWidth + 'x' + innerHeight);
  } catch (e) { console.error('[mini] could not load', id, e); failedAt[id] = performance.now(); $('load').textContent = 'COULD NOT LOAD ' + AGENT_META[id].name; setTimeout(() => $('load').classList.add('hide'), 4000); loading = null; return; }
  $('load').classList.add('hide'); loading = null;
}

// ---------------------------------------------------------------- what the team is doing
const reactions = createReactions(); let reactUntil = 0, reactLook = null, answeredId = '', shownAsk = null;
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
        for (const r of p.console || []) if (r.kind === 'bad' && !/denied|refus|cancel|stopp/i.test(r.text || '')) reactions.bad();   // something went wrong during the job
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

function react(kind) {   // work finished well ('ok') or went wrong ('bad'): face, head and one gesture for about 3 s, and the card flashes green or red
  const id = (cur && cur.id) || wantId;
  try {
    const sc = analyse(kind === 'ok' ? 'All done, finished.' : 'Sorry, that failed.', id), s0 = sc.sentences[0];
    frame.mood = sc.mood; frame.headKey++; frame.head = s0 ? s0.head : null; reactLook = s0 || null; reactUntil = performance.now() + 3000;
    if (cur && cur.anim && s0 && s0.gesture) cur.anim.play(s0.gesture, 2.2);
  } catch (e) { /* the card still flashes */ }
  const c = $('card'); c.classList.remove('ok', 'bad'); void c.offsetWidth; c.classList.add(kind); setTimeout(() => c.classList.remove(kind), 3000);
}
setInterval(() => { if (!gotState || !gotPanel) return; const r = reactions.step({ busy: !!panel.busy, plan: state.plan, now: performance.now(), sayAt: say.at }); if (r) react(r); }, 500);

// ---------------------------------------------------------------- card + window behaviour
let lastBits = '';
function paintCard() {
  const id = (cur && cur.id) || wantId, label = AGENT_META[id].label, ag = (state.agents || {})[label] || {};
  const online = performance.now() - lastOk < 4000, busy = !!panel.busy, speaking = !!panel.speaking, mic = String(panel.mic || ''), approvals = ((panel.approvals && panel.approvals.pending) || []).length + (panel.prompts || []).length;
  const level = online ? stationView(state, id).level : 0, listening = /listen/i.test(mic) && !busy && !speaking;
  const ask0 = currentAsk(panel), ask = ask0 && ask0.id !== answeredId ? ask0 : null, waiting = !!ask || (approvals > 0 && !ask0), prog = progressOf(state, busy);
  const stt = !online ? 'LAB OFFLINE' : waiting ? 'NEEDS YOUR OK' : speaking ? 'SPEAKING' : busy || level ? (level === 2 ? 'WORKING' : 'THINKING') : listening ? 'LISTENING' : 'STANDING BY';
  const cls = !online ? '' : speaking ? 'talk' : busy || level ? 'work' : listening ? 'listen' : '';
  shownAsk = ask;   // a click answers the question that is on the card, never a newer one
  const plan = String(panel.plan || '').replace(/^Plan:\s*/i, ''), step = ask ? '' : waiting ? 'Open AVENGERS LAB to answer.' : prog ? prog.text : (busy || level) ? (ag.detail || plan || '') : '';
  const recent = performance.now() - say.at < 45000 || speaking, text = recent && say.text ? String(say.text).replace(/^[A-Z_ ]+:\s*/, '') : '';
  const nm = AGENT_META[id].name; if ($('name').textContent !== nm) { $('name').textContent = nm; document.documentElement.style.setProperty('--c', '#' + new THREE.Color(AGENT_META[id].color).getHexString()); }
  const bits = [stt, cls, step, text, busy, speaking, mic.slice(0, 6), ask ? ask.id + ask.need + ask.n + ask.text : '', prog ? prog.text + prog.frac.toFixed(2) : ''].join('|'); if (bits === lastBits) return; lastBits = bits;
  $('stt').textContent = stt; $('state').className = cls; $('step').textContent = step; $('say').textContent = text;
  $('ask').classList.toggle('on', !!ask);
  if (ask) { $('askt').textContent = ask.text; $('askw').textContent = ask.warn ? '⚠ ' + ask.warn : ''; $('askw').classList.toggle('on', !!ask.warn); $('askh').textContent = ask.hint + (ask.n > 1 ? `  (1 of ${ask.n})` : ''); }
  const pr = $('prog'), bar = !!prog || (busy && !ask); pr.classList.toggle('on', bar); pr.classList.toggle('ind', bar && !prog); pr.firstElementChild.style.width = prog ? Math.round(prog.frac * 100) + '%' : '';
  $('dots').classList.toggle('on', busy); $('stop').classList.toggle('on', busy || speaking); $('mic').classList.toggle('on', /listen|hear/i.test(mic) || !!(panel.toggles && panel.toggles.talk));
}
$('x').onclick = () => api.close();
$('stop').onclick = () => post('stopjob'); $('mic').onclick = () => post('mic');
const answer = (ok) => { const a = shownAsk; if (!a || a.id === answeredId) return; answeredId = a.id; post(a.via, { id: a.id, ok }); lastBits = ''; };   // tap = same as saying "yes" / "approve" / "no"
$('yes').onclick = () => answer(true); $('no').onclick = () => answer(false);

// click-through: the window passes every click to the app underneath, except over the hero's body (not the empty background) and the card
let over = false, dragging = false, locked = false;   // locked = "Fixed" chosen in the right-click menu (the menu itself is native, made by mini_app/main.js)
if (api.onLock) api.onLock((v) => { locked = !!v; document.body.classList.toggle('locked', locked); if (locked && dragging) { dragging = false; api.drag(false); } });
addEventListener('contextmenu', (e) => { e.preventDefault(); if (over || (e.target.closest && e.target.closest('.ui'))) { endDrag(); if (api.menu) api.menu(); } });
function interactiveAt(x, y) {
  const el = document.elementFromPoint(x, y); if (el && el.closest && el.closest('.ui') && el.id !== 'load') return true;
  try {
    const gl = renderer.getContext(), c = renderer.domElement, px = new Uint8Array(4);
    gl.readPixels(Math.round((x / innerWidth) * c.width), Math.round(c.height - (y / innerHeight) * c.height), 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); return px[3] > 24;
  } catch (e) { return false; }
}
function hover(x, y) { if (dragging) return; const on = interactiveAt(x, y); over = on; api.ignoreMouse(!on); }   // the shell remembers the state, so asking again is free
if (api.onCursor) api.onCursor((p) => { if (p) hover(p.x, p.y); });   // the shell reads the cursor every 40 ms: works even when Windows does not forward mouse-moves
addEventListener('mousemove', (e) => hover(e.clientX, e.clientY));
document.addEventListener('mouseleave', () => { if (!dragging) { over = false; api.ignoreMouse(true); } });
let beat = null;
function endDrag() { if (!dragging) return; dragging = false; clearInterval(beat); beat = null; api.drag(false); }
addEventListener('pointerdown', (e) => {
  if (locked || e.button !== 0 || dragging || (e.target.closest && e.target.closest('button'))) return;
  if (!over && !interactiveAt(e.clientX, e.clientY)) return;   // the empty background is not grabbable
  dragging = true; over = true; try { document.documentElement.setPointerCapture(e.pointerId); } catch (err) { /* the shell's heartbeat still ends the drag */ }
  api.drag(true); clearInterval(beat); beat = setInterval(() => api.dragBeat && api.dragBeat(), 200);
});
addEventListener('pointermove', (e) => { if (dragging && e.buttons === 0) endDrag(); });   // the button was released somewhere we did not see
addEventListener('pointerup', endDrag); addEventListener('pointercancel', endDrag); addEventListener('lostpointercapture', endDrag);
addEventListener('blur', endDrag); addEventListener('mouseup', endDrag);
if (api.onShown) api.onShown(() => { try { renderer.setSize(innerWidth, innerHeight, false); camera.aspect = innerWidth / innerHeight; camera.updateProjectionMatrix(); renderer.render(scene, camera); } catch (e) { /* next frame */ } });   // a hidden transparent window can come back blank: repaint it

// A lost graphics context or a hero that never appears: reload the page (at most 4 times a minute) instead of leaving an empty window.
const reloadPage = (why) => { try { const now = Date.now(), t = JSON.parse(sessionStorage.getItem('mini-reloads') || '[]').filter((x) => now - x < 60000); if (t.length >= 4) return; t.push(now); sessionStorage.setItem('mini-reloads', JSON.stringify(t)); } catch (e) { /* storage off: reload anyway */ } console.warn('[mini] reloading:', why); location.reload(); };
canvas.addEventListener('webglcontextlost', (e) => { e.preventDefault(); setTimeout(() => reloadPage('graphics context lost'), 500); });
let noHeroSince = 0;
setInterval(() => { if (cur || !gotState || !gotPanel) { noHeroSince = 0; return; } if (!noHeroSince) noHeroSince = performance.now(); else if (performance.now() - noHeroSince > 20000 && !loading) { noHeroSince = 0; reloadPage('no hero after 20 s'); } }, 2000);

// ---------------------------------------------------------------- loop
let seenState = false, seenPanel = false;
function pickHero() {   // who should be on screen: runs even while the window is hidden, so the hero is already loaded when it appears
  const want = (labelToId[state.active]) || (performance.now() - say.at < 60000 && labelToId[say.who]) || labelToId[panel.forced] || wantId; if (want !== wantId) wantId = want;
  if (gotState && !seenState) { seenState = true; console.info('[mini] first state from the lab after', Math.round(performance.now()), 'ms'); }
  if (gotPanel && !seenPanel) { seenPanel = true; console.info('[mini] first panel from the lab after', Math.round(performance.now()), 'ms'); }
  // Normally wait for the lab's first answer (no wasted load of the wrong hero). But a lab that is still warming up its voice models answers slowly:
  // after 4 s load the default hero anyway, and say what we are waiting for instead of showing an empty window.
  const ready = (gotState && gotPanel) || performance.now() > 4000;
  if (!cur && !loading && !ready) { $('load').textContent = 'WAITING FOR THE LAB…'; $('load').classList.remove('hide'); }
  if (ready && (!cur || (wantId !== cur.id && !loading))) switchTo(wantId);
}
setInterval(pickHero, 500);
// While nothing is happening on screen, load the hero who is most likely to speak next (the one already picked, the one you pinned, the previous one,
// else the team leader), so switching to him is instant. Never while a hero is talking or the window is being dragged.
let lastPreload = 0;
async function preloadNext() {
  if (!cur || loading || preloading || panel.speaking || dragging || performance.now() - lastPreload < 3000) return;
  const id = nextId(); if (!id || heroes.has(id) || performance.now() - (failedAt[id] || -1e9) < 15000) return;
  preloading = id;
  try { await loadHero(id); lastPreload = performance.now(); trim(null); } catch (e) { failedAt[id] = performance.now(); console.warn('[mini] preload failed for', id, e); } finally { preloading = null; }
}
setInterval(preloadNext, 1500);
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
    const reacting = !talking && reactLook && performance.now() < reactUntil, f = { mouth, smile: talking && s0 ? s0.smile : reacting ? reactLook.smile : 0.1, brow: talking && s0 ? s0.brow : reacting ? reactLook.brow : 0, energy: talking || reacting ? 0.6 : 0.3, mood: talking || reacting ? frame.mood : 'neutral', talking, level: v.level, listening: /listen/i.test(String(panel.mic || '')) && !panel.busy && !talking, headKey: frame.headKey, head: frame.head };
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
  await loadFiles();
  pollState(); pollPanel(); renderer.setAnimationLoop(tick);
})();
