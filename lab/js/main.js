import * as THREE from '../vendor/three.module.js';
import { buildEnvironment } from './envmap.js';
import { setRoomEnvironment } from './materials.js';
import { buildArchitecture, buildWallDisplays } from './architecture.js';
import { buildResearch } from './research.js';
import { createBoards } from './boards.js';
import { createInteract, STATION_KEYS, addCharacterViews } from './interact.js?v=14';
import { buildRacks, updateRacks } from './racks.js';
import { buildCommand, updateCommand } from './command.js?v=14';
import { buildLighting } from './lighting.js';
import { createCamera, VIEWS } from './camera.js?v=10';
import { updateScreens } from './screens.js';
import { createLive } from './live.js?v=15';
import { createAvatars, HEIGHTS } from './avatars.js?v=14';
import { createDirector } from './director.js';
import { createQuality } from './quality.js?v=14';
import { createFaceScan } from './facescan.js?v=2';
import { createGlobeLink } from './globelink.js';
import { createHandView } from './handview.js';
import { createPanel } from './panel.js?v=20';
import { AGENT_META, IDS, stationView } from './livestate.js';
// Closing this window closes the whole app: tell the lab server we are alive, and say goodbye when the window closes
// (a refresh says goodbye too, but comes straight back, so the server waits a few seconds before it quits).
{
  const ping = (name) => fetch('/api/do/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}', keepalive: true }).catch(() => {});
  ping('alive'); setInterval(() => ping('alive'), 3000);
  addEventListener('pagehide', () => ping('bye'));
}
try {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5)); renderer.setSize(innerWidth, innerHeight);
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05; renderer.outputColorSpace = THREE.SRGBColorSpace;
  document.body.appendChild(renderer.domElement);
  const scene = new THREE.Scene(); scene.background = new THREE.Color(0x2a251f); scene.fog = new THREE.Fog(0x6b6050, 55, 130);
  setRoomEnvironment(buildEnvironment(renderer));   // reflections for the polished floor and steel
  const lab = new THREE.Group(); lab.name = 'avengersLab'; scene.add(lab);
  const command = buildCommand();
  lab.add(buildArchitecture(), buildWallDisplays(), buildRacks(), command, buildResearch(), buildLighting());
  const view = createCamera(renderer);
  // Extension surface for later phases: named anchors where characters, status panels and animations will attach.
  window.AvengersLab = { THREE, scene, lab, camera: view.cam, controls: view.ctl, goTo: view.go,
    anchors: { core: command.userData.anchors } };
  const live = createLive({ lab, command }); window.AvengersLab.live = live;
  const director = createDirector({ ids: IDS }); window.AvengersLab.director = director;   // decides what each hero is doing from what the agents do and say
  const avatars = createAvatars({ renderer, lab, command, live, director }); window.AvengersLab.avatars = avatars;  // Phase 2: the five characters  // live agent status (Phase 1b)
  // Task camera: when a task goes to a character the camera flies to them and stays on them (no return to the wide shot) until the next task is assigned.
  addCharacterViews(command, HEIGHTS);
  let lastId = null;
  live.onChange((st, on) => {
    const id = on ? IDS.find((i) => AGENT_META[i].label === st.active) : null;
    if (id && id !== lastId) view.go('st_' + id, 1.4);
    lastId = id;
    director.setActive(id, id ? stationView(st, id).level : 0);
  });
  // what the agents say reaches the characters through events from the control panel (panel.js)
  const heroOf = (label) => IDS.find((i) => AGENT_META[i].label === label);
  addEventListener('avengers:row', (e) => {
    const r = e.detail, id = heroOf(r.who);
    if (r.kind === 'agent' && id) director.onReply(id, r.text, r.id);
    else if (r.kind === 'you') director.onUser(r.text);
    else if (r.kind === 'bad' || r.kind === 'ok' || r.kind === 'perm') director.onResult(r.kind);
  });
  addEventListener('avengers:speaking', (e) => director.setSpeaking(e.detail.on));
  addEventListener('avengers:voice', (e) => director.setVoice(e.detail.on));
  // try the acting without the AI running: Shift+D (or AvengersLab.demo()) makes each hero say a line in a different mood; AvengersLab.say('hulk', 'text'), AvengersLab.act('captain', 'salute')
  const LINES = { ironman: 'Hello! I am Iron Man. Done, I opened Notepad and wrote fifty lines. Anything else?', captain: 'Warning: this will permanently delete the folder. Are you sure you want to continue?',
    spiderman: 'Great news! Everything is organised and ready. Awesome work!', hulk: 'Sorry, I could not open that file. It failed. HULK SMASH!', blackwidow: 'Let me check that for you. Here is what I found: three new messages.' };
  let demoAt = 0;
  Object.assign(window.AvengersLab, {
    say: (id, text, voice = false) => { director.setVoice(voice); director.onReply(id, text); },
    act: (id, g, secs = 3) => { const a = avatars.by[id]; if (a && a.anim) a.anim.play(g, secs); return a && a.anim ? a.anim.GESTURES : 'no hand animation for ' + id; },
    demo: () => { director.setVoice(false); IDS.forEach((id, i) => setTimeout(() => director.onReply(id, LINES[id]), i * 9000)); },
    acting: () => Object.fromEntries(Object.entries(avatars.by).map(([id, a]) => [id, { hands: a.anim ? a.anim.report : 'off', face: a.perf ? a.perf.report : 'off' }])),
  });
  addEventListener('keydown', (e) => { if (e.key === 'D' && e.shiftKey && !e.ctrlKey && performance.now() - demoAt > 1000) { demoAt = performance.now(); window.AvengersLab.demo(); } });
  const boards = createBoards({ lab, live }), interact = createInteract({ canvas: renderer.domElement, view, command });
  const quality = createQuality(renderer, scene, live.setQualityText); window.AvengersLab.quality = quality;
  document.querySelectorAll('#bar button[data-v]').forEach((b) => b.onclick = () => view.go(b.dataset.v === 'reset' ? 'wide' : b.dataset.v));
  addEventListener('keydown', (e) => { const k = { 1: 'wide', 2: 'command', 3: 'racks', 4: 'west', t: 'team', Home: 'wide', r: 'wide', ...STATION_KEYS }[e.key]; if (k) view.go(k); });
  const stage = () => Math.max(320, innerWidth - document.getElementById('panel').offsetWidth);
  const resize = () => { view.cam.aspect = stage() / innerHeight; view.cam.updateProjectionMatrix(); renderer.setSize(stage(), innerHeight); };
  addEventListener('resize', resize); resize();
  createPanel((id) => view.go('st_' + id, 1.4), IDS, AGENT_META);
  const hero = IDS.find((i) => AGENT_META[i].label === 'IRON_MAN'); view.set('st_' + hero);
  const faceScan = createFaceScan({ avatars, view });
  const globeLink = createGlobeLink({ avatars, view, renderer, live });
  const handView = createHandView({ avatars, view });
  const clock = new THREE.Clock();
  renderer.setAnimationLoop(() => { const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime; updateScreens(dt, t); updateRacks(dt); updateCommand(command, t); live.update(t); avatars.update(dt, t); faceScan.update(t); boards.update(dt, t); interact.update(dt); quality.frame(dt); view.update(); globeLink.update(dt, t); handView.update(); renderer.render(scene, view.cam); });
} catch (e) { const el = document.getElementById('err'); el.style.display = 'flex'; el.textContent = 'AVENGERS LAB could not start: ' + e.message; console.error(e); }
