// Keeps the lab smooth on a laptop GPU: starts sensible, steps quality DOWN if the frame rate stays low (never up,
// so it cannot flicker back and forth). Press Q to cycle manually, or open the page with ?q=0..4 (0 = best).
const LEVELS = [
  { pr: 1.5, shadows: true, name: 'HIGH' }, { pr: 1.25, shadows: true, name: 'MEDIUM' }, { pr: 1.0, shadows: true, name: 'BALANCED' },
  { pr: 1.0, shadows: false, name: 'LOW' }, { pr: 0.75, shadows: false, name: 'MINIMAL' },
];
export function createQuality(renderer, scene, onText = () => {}) {
  const lights = []; scene.traverse((o) => { if (o.isLight && o.castShadow) lights.push(o); });
  const q0 = parseInt(new URLSearchParams(location.search).get('q'), 10);
  let level = Number.isInteger(q0) ? Math.max(0, Math.min(LEVELS.length - 1, q0)) : 0, frames = 0, sum = 0, cool = 0, fps = 0;
  const apply = () => {
    const L = LEVELS[level]; renderer.setPixelRatio(Math.min(devicePixelRatio, L.pr)); renderer.setSize(innerWidth - (document.getElementById("panel")?.offsetWidth || 0), innerHeight);
    lights.forEach((l) => { l.castShadow = L.shadows; }); renderer.shadowMap.enabled = L.shadows;
    scene.traverse((o) => { if (o.material) [].concat(o.material).forEach((m) => { m.needsUpdate = true; }); });
    cool = 3; onText(`${L.name} QUALITY  ${fps ? fps + ' FPS' : ''}  (Q to change, H hides this)`);
  };
  addEventListener('keydown', (e) => { if (e.key === 'q' || e.key === 'Q') { level = (level + 1) % LEVELS.length; apply(); } });
  apply();
  return {
    get level() { return LEVELS[level].name; },
    frame(dt) {  // call every frame with the frame time in seconds
      sum += dt; frames++; cool = Math.max(0, cool - dt);
      if (sum < 2) return; fps = Math.round(frames / sum); const slow = fps < 40; frames = 0; sum = 0;
      if (slow && cool === 0 && level < LEVELS.length - 1 && !document.hidden) { level++; apply(); } else onText(`${LEVELS[level].name} QUALITY  ${fps} FPS  (Q to change, H hides this)`);
    },
  };
}
