// Globe link: while a hero is using a tool (searching, reading, doing a task) the globe in the top bar turns and green data
// streams between it and that hero's touch screen: a request goes up to the globe, data packets come back down to the screen.
// Test without the AI: Shift+G (or AvengersLab.globeDemo('hulk')).
import * as THREE from '../vendor/three.module.js';
import { IDS, AGENT_META, stationView } from './livestate.js';
const HOLD = 3.5;          // seconds the animation stays after a tool call, so a very quick one is still seen
const GREEN = '#3dff9a';
const now = () => performance.now() / 1000;

export function createGlobeLink({ avatars, view, renderer, live }) {
  const cv = document.createElement('canvas'), g = cv.getContext('2d');
  cv.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:40';
  document.body.appendChild(cv);
  const until = {}, power = {};   // per hero: keep-alive time and eased strength 0..1
  let lastLog = null, spin = 0, speed = 0, clean = true;
  const fire = (id, secs = HOLD) => { until[id] = Math.max(until[id] || 0, now() + secs); };

  live.onChange((st) => {   // the log also catches tool calls that started and ended between two polls
    const log = st.log || [], newest = log.reduce((m, l) => Math.max(m, l.t), 0);
    if (lastLog !== null) for (const l of log) if (l.kind === 'tool' && l.t > lastLog) { const id = IDS.find((i) => AGENT_META[i].label === l.label); if (id) fire(id); }
    lastLog = Math.max(lastLog || 0, newest);
  });
  const looking = () => {   // the hero whose touch screen is closest to what the camera is looking at
    const v = new THREE.Vector3(), far = (id) => { const a = avatars.by[id]; return a && a.anim ? a.anim.screen.getWorldPosition(v).distanceTo(view.ctl.target) : 1e9; };
    return IDS.reduce((best, id) => (far(id) < far(best) ? id : best), IDS[0]);
  };
  window.AvengersLab.globeDemo = (id) => fire(id || looking(), 6);
  addEventListener('keydown', (e) => { if (e.key === 'G' && e.shiftKey && !e.ctrlKey) window.AvengersLab.globeDemo(); });

  const world = new THREE.Vector3();
  function screenPoint(anim) {   // top middle of the hero's touch screen, in page pixels (kept inside the 3D view)
    anim.screen.updateWorldMatrix(true, false);
    world.set(0, anim.screenH * 0.3, 0).applyMatrix4(anim.screen.matrixWorld).project(view.cam);
    const r = renderer.domElement.getBoundingClientRect(), behind = world.z > 1;
    const x = behind ? r.width / 2 : (world.x + 1) / 2 * r.width, y = behind ? r.height - 20 : (1 - world.y) / 2 * r.height;
    const bar = document.querySelector('#panel header'), top = bar ? bar.getBoundingClientRect().bottom - r.top : 0;   // the top bar covers the 3D view
    return { x: r.left + Math.max(20, Math.min(r.width - 20, x)), y: r.top + Math.max(top + 20, Math.min(r.height - 20, y)) };
  }

  function turnGlobe(dt, active) {
    speed += ((active ? 2.2 : 0) - speed) * Math.min(1, dt * 3); spin += speed * dt;
    const el = document.getElementById('globe'); if (!el) return null;
    el.querySelectorAll('.meridian').forEach((m, i) => m.setAttribute('rx', (52 * Math.abs(Math.cos(spin + i * Math.PI / 4 + 0.15))).toFixed(1)));
    el.querySelector('.land').setAttribute('transform', `translate(${((spin * 33) % 110).toFixed(1)} 0)`);
    el.style.filter = speed > 0.1 ? `drop-shadow(0 0 ${(speed * 5).toFixed(1)}px ${GREEN})` : '';
    return el.querySelector(':scope > circle').getBoundingClientRect();
  }

  const at = (a, c, b, k) => ({ x: (1 - k) ** 2 * a.x + 2 * (1 - k) * k * c.x + k * k * b.x, y: (1 - k) ** 2 * a.y + 2 * (1 - k) * k * c.y + k * k * b.y });
  const dot = (p, r, alpha) => { g.globalAlpha = alpha; g.beginPath(); g.arc(p.x, p.y, r, 0, 7); g.fill(); };

  function stream(from, to, radius, k, t) {
    const c = { x: (from.x + to.x) / 2, y: Math.min(from.y, to.y) - 30 };
    g.strokeStyle = g.fillStyle = GREEN; g.shadowColor = GREEN; g.shadowBlur = 14;
    g.lineWidth = 2; g.globalAlpha = 0.45 * k; g.beginPath(); g.moveTo(from.x, from.y); g.quadraticCurveTo(c.x, c.y, to.x, to.y); g.stroke();
    g.lineWidth = 1.5; g.setLineDash([3, 14]); g.lineDashOffset = -t * 90; g.globalAlpha = k; g.stroke(); g.setLineDash([]);   // request: dashes run up to the globe
    for (let i = 0; i < 9; i++) {   // data: packets with short tails run from the globe down to the screen
      const u = (t * 0.7 + i / 9) % 1;
      for (let j = 0; j < 5; j++) { const v = u - j * 0.018; if (v > 0) dot(at(to, c, from, v), 4.5 - j * 0.7, k * (1 - j * 0.2)); }
    }
    for (let i = 0; i < 2; i++) {   // rings: leaving the globe, arriving at the screen
      const u = (t * 0.9 + i / 2) % 1; g.lineWidth = 2;
      g.globalAlpha = k * (1 - u); g.beginPath(); g.arc(to.x, to.y, radius + u * 16, 0, 7); g.stroke();
      g.beginPath(); g.ellipse(from.x, from.y, 8 + u * 34, 3 + u * 12, 0, 0, 7); g.stroke();
    }
    g.globalAlpha = 1; g.shadowBlur = 0;
  }

  return {
    update(dt, t) {
      const time = now(), on = [];
      for (const id of IDS) {
        if (live.online && stationView(live.state, id).level === 2) fire(id);
        const active = (until[id] || 0) > time;
        power[id] = (power[id] || 0) + ((active ? 1 : 0) - (power[id] || 0)) * Math.min(1, dt * 4);
        if (power[id] > 0.02) on.push(id);
      }
      const globe = turnGlobe(dt, IDS.some((id) => (until[id] || 0) > time));
      if (!on.length && clean) return;
      const dpr = Math.min(devicePixelRatio, 1.5), W = Math.round(innerWidth * dpr), H = Math.round(innerHeight * dpr);
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, innerWidth, innerHeight); clean = !on.length;
      if (!globe || !globe.width) return;
      const to = { x: globe.left + globe.width / 2, y: globe.top + globe.height / 2 };
      for (const id of on) { const a = avatars.by[id]; if (a && a.anim && a.anim.screen) stream(screenPoint(a.anim), to, globe.width / 2, power[id], t); }
    },
  };
}
