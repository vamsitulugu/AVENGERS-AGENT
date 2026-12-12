// Globe link: while a hero is using a tool (searching, reading, doing a task) the globe in the top bar turns and green data
// streams between it and that hero's touch screen: a request goes up to the globe, data packets come back down to the screen.
// Test without the AI: Shift+G (or AvengersLab.globeDemo('hulk')).
import * as THREE from '../vendor/three.module.js';
import { IDS, AGENT_META, stationView } from './livestate.js';
import { createGlobeSound } from './globesound.js';
const HOLD = 3.5;          // seconds the animation stays after a tool call, so a very quick one is still seen
const GREEN = '#3dff9a';
const RESULT = { ok: '#eafff4', bad: '#ff4d5e' };   // the flash when a task succeeds (white-green) or fails (red)
const FLASH = 2.5;
const now = () => performance.now() / 1000;

export function createGlobeLink({ avatars, view, renderer, live }) {
  const cv = document.createElement('canvas'), g = cv.getContext('2d');
  cv.style.cssText = 'position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:40';
  document.body.appendChild(cv);
  const until = {}, power = {};   // per hero: keep-alive time and eased strength 0..1
  const sound = createGlobeSound();
  window.AvengersLab.globeSound = () => sound.report;
  let lastLog = null, spin = 0, speed = 0, clean = true;
  const fire = (id, secs = HOLD) => { until[id] = Math.max(until[id] || 0, now() + secs); };

  let result = { kind: 'ok', until: 0 };
  const flash = () => (result.until > now() ? result.kind : null);
  const showResult = (kind) => {
    if (kind === 'ok' && flash() === 'bad') return;   // one failed step keeps it red
    result = { kind, until: now() + FLASH };
    for (const id of IDS) if ((until[id] || 0) > now() - 1.5) fire(id, FLASH);   // keep the strands up long enough to see the colour
  };
  addEventListener('avengers:row', (e) => { if (e.detail.kind === 'ok' || e.detail.kind === 'bad') showResult(e.detail.kind); });
  window.AvengersLab.globeResult = showResult;   // test: Shift+S = success, Shift+F = failed
  addEventListener('keydown', (e) => { if (e.shiftKey && !e.ctrlKey && (e.key === 'S' || e.key === 'F')) { fire(looking(), FLASH); showResult(e.key === 'S' ? 'ok' : 'bad'); } });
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
  function screenPoint(anim, u, v) {   // a spot on the hero's touch screen (u, v: -0.5..0.5 across and up), in page pixels, kept inside the 3D view
    world.set(u * anim.screenW, v * anim.screenH, 0).applyMatrix4(anim.screen.matrixWorld).project(view.cam);
    const r = renderer.domElement.getBoundingClientRect(), behind = world.z > 1;
    const x = behind ? r.width * (0.5 + u * 0.4) : (world.x + 1) / 2 * r.width, y = behind ? r.height - 20 : (1 - world.y) / 2 * r.height;
    const bar = document.querySelector('#panel header'), top = bar ? bar.getBoundingClientRect().bottom - r.top : 0;   // the top bar covers the 3D view
    return { x: r.left + Math.max(20, Math.min(r.width - 20, x)), y: r.top + Math.max(top + 20, Math.min(r.height - 20, y)) };
  }

  function turnGlobe(dt, active) {
    speed += ((active ? 2.2 : 0) - speed) * Math.min(1, dt * 3); spin += speed * dt;
    const el = document.getElementById('globe'); if (!el) return null;
    el.querySelectorAll('.meridian').forEach((m, i) => m.setAttribute('rx', (52 * Math.abs(Math.cos(spin + i * Math.PI / 4 + 0.15))).toFixed(1)));
    el.querySelector('.land').setAttribute('transform', `translate(${((spin * 33) % 110).toFixed(1)} 0)`);
    const kind = flash();
    el.style.filter = kind ? `drop-shadow(0 0 14px ${RESULT[kind]}) drop-shadow(0 0 6px ${RESULT[kind]})` : speed > 0.1 ? `drop-shadow(0 0 ${(speed * 5).toFixed(1)}px ${GREEN})` : '';
    el.querySelector(':scope > circle').setAttribute('fill', kind === 'bad' ? '#b0101f' : kind === 'ok' ? '#12a36a' : '#0a4fc0');
    return el.querySelector(':scope > circle').getBoundingClientRect();
  }

  // ---- the data fountain: many strands rise from all along the touch screen, fan out above it and gather into the globe
  const STRANDS = 28;
  const at = (s, k) => { const q = 1 - k, A = q * q * q, B = 3 * q * q * k, C = 3 * q * k * k, D = k * k * k;
    return { x: A * s[0].x + B * s[1].x + C * s[2].x + D * s[3].x, y: A * s[0].y + B * s[1].y + C * s[2].y + D * s[3].y }; };
  const dot = (p, r, alpha) => { g.globalAlpha = alpha; g.beginPath(); g.arc(p.x, p.y, r, 0, 7); g.fill(); };

  function stream(anim, to, radius, k, t) {
    anim.screen.updateWorldMatrix(true, false);
    const base = screenPoint(anim, 0, 0.1);
    g.globalCompositeOperation = 'lighter';   // where strands cross they glow brighter
    for (let i = 0; i < STRANDS; i++) {
      const f = i / (STRANDS - 1) - 0.5, n = (i * 0.618) % 1;   // f: place across the fan, n: a fixed random-looking number per strand
      const from = screenPoint(anim, f * 0.9, 0.1 + 0.4 * n);
      const end = { x: to.x + f * radius * 1.7, y: to.y + radius * (0.85 - 1.3 * f * f) };   // each one attaches to its own spot under the globe
      const sway = Math.sin(t * 1.4 + i * 1.9) * 12;
      const s = [from, { x: from.x + f * 420 + sway, y: from.y - 120 - 140 * n }, { x: end.x + f * 300 - sway, y: end.y + 60 + 90 * n }, end];
      g.strokeStyle = g.fillStyle = flash() ? RESULT[flash()] : i % 3 ? GREEN : '#3de8d0';
      g.beginPath(); g.moveTo(s[0].x, s[0].y); g.bezierCurveTo(s[1].x, s[1].y, s[2].x, s[2].y, s[3].x, s[3].y);
      g.lineWidth = 5; g.globalAlpha = 0.07 * k; g.stroke();   // soft glow
      g.lineWidth = 1.2; g.globalAlpha = 0.45 * k; g.stroke();
      for (let j = 0; j < 2; j++) {   // data: packets with short tails run down from the globe to the screen
        const u = 1 - (t * (0.35 + 0.25 * n) + n + j / 2) % 1;
        for (let m = 0; m < 4; m++) { const w = u + m * 0.016; if (w < 1) dot(at(s, w), 3 - m * 0.55, k * (1 - m * 0.23)); }
      }
      dot(end, 2.5, k);
    }
    g.strokeStyle = flash() ? RESULT[flash()] : GREEN; g.lineWidth = 2;
    for (let i = 0; i < 3; i++) {   // rings: around the globe, and spreading from the foot of the fountain
      const u = (t * 0.8 + i / 3) % 1;
      g.globalAlpha = k * (1 - u); g.beginPath(); g.arc(to.x, to.y, radius + u * 18, 0, 7); g.stroke();
      g.beginPath(); g.ellipse(base.x, base.y, 20 + u * 90, 5 + u * 22, 0, 0, 7); g.stroke();
    }
    g.globalAlpha = 1; g.globalCompositeOperation = 'source-over';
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
      sound.update(Math.max(0, ...on.map((id) => power[id])));
      const kind = flash();
      if (!on.length && !kind && clean) return;
      const dpr = Math.min(devicePixelRatio, 1.5), W = Math.round(innerWidth * dpr), H = Math.round(innerHeight * dpr);
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, innerWidth, innerHeight); clean = !on.length && !kind;
      if (!globe || !globe.width) return;
      const to = { x: globe.left + globe.width / 2, y: globe.top + globe.height / 2 };
      if (kind) {   // one burst ring from the globe
        const p = 1 - (result.until - time) / FLASH;
        g.strokeStyle = RESULT[kind]; g.lineWidth = 4 * (1 - p); g.globalAlpha = 1 - p; g.beginPath(); g.arc(to.x, to.y, globe.width / 2 + p * 110, 0, 7); g.stroke(); g.globalAlpha = 1;
      }
      for (const id of on) { const a = avatars.by[id]; if (a && a.anim && a.anim.screen) stream(a.anim, to, globe.width / 2, power[id], t); }
    },
  };
}
