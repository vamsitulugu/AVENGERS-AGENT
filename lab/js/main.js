import * as THREE from '../vendor/three.module.js';
import { buildArchitecture, buildWallDisplays } from './architecture.js';
import { buildResearch } from './research.js';
import { createBoards } from './boards.js';
import { createInteract, STATION_KEYS, addCharacterViews } from './interact.js?v=10';
import { buildRacks, updateRacks } from './racks.js';
import { buildCommand, updateCommand } from './command.js?v=10';
import { buildLighting } from './lighting.js';
import { createCamera, VIEWS } from './camera.js?v=10';
import { updateScreens } from './screens.js';
import { createLive } from './live.js';
import { createAvatars, HEIGHTS } from './avatars.js?v=10';
import { createQuality } from './quality.js';
import { createHolos } from './holo.js?v=10';
import { AGENT_META, IDS } from './livestate.js';
try {
  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 1.5)); renderer.setSize(innerWidth, innerHeight);
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05; renderer.outputColorSpace = THREE.SRGBColorSpace;
  document.body.appendChild(renderer.domElement);
  const scene = new THREE.Scene(); scene.background = new THREE.Color(0x05070a); scene.fog = new THREE.Fog(0x05070a, 40, 90);
  const lab = new THREE.Group(); lab.name = 'avengersLab'; scene.add(lab);
  const command = buildCommand();
  lab.add(buildArchitecture(), buildWallDisplays(), buildRacks(), command, buildResearch(), buildLighting());
  const view = createCamera(renderer);
  // Extension surface for later phases: named anchors where characters, status panels and animations will attach.
  window.AvengersLab = { THREE, scene, lab, camera: view.cam, controls: view.ctl, goTo: view.go,
    anchors: { core: command.userData.anchors } };
  const live = createLive({ lab, command }); window.AvengersLab.live = live;
  const avatars = createAvatars({ renderer, lab, command, live }); window.AvengersLab.avatars = avatars;  // Phase 2: the five characters  // live agent status (Phase 1b)
  const holos = createHolos({ lab, live, command });  // one live glass screen per character
  // Task camera: when a task goes to a character the camera flies to them and stays on them (no return to the wide shot) until the next task is assigned.
  addCharacterViews(command, HEIGHTS);
  let lastId = null;
  live.onChange((st, on) => {
    const id = on ? IDS.find((i) => AGENT_META[i].label === st.active) : null;
    if (id && id !== lastId) view.go('st_' + id, 1.4);
    lastId = id;
  });
  const boards = createBoards({ lab, live }), interact = createInteract({ canvas: renderer.domElement, view, command });
  const quality = createQuality(renderer, scene, live.setQualityText); window.AvengersLab.quality = quality;
  document.querySelectorAll('#bar button').forEach((b) => b.onclick = () => view.go(b.dataset.v === 'reset' ? 'wide' : b.dataset.v));
  addEventListener('keydown', (e) => { const k = { 1: 'wide', 2: 'command', 3: 'racks', 4: 'west', t: 'team', Home: 'wide', r: 'wide', ...STATION_KEYS }[e.key]; if (k) view.go(k); });
  addEventListener('resize', () => { view.cam.aspect = innerWidth / innerHeight; view.cam.updateProjectionMatrix(); renderer.setSize(innerWidth, innerHeight); });
  const clock = new THREE.Clock();
  renderer.setAnimationLoop(() => { const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime; updateScreens(dt, t); updateRacks(dt); updateCommand(command, t); live.update(t); avatars.update(dt, t); boards.update(dt, t); holos.update(dt, t); interact.update(dt); quality.frame(dt); view.update(); renderer.render(scene, view.cam); });
} catch (e) { const el = document.getElementById('err'); el.style.display = 'flex'; el.textContent = 'AVENGERS LAB could not start: ' + e.message; console.error(e); }
