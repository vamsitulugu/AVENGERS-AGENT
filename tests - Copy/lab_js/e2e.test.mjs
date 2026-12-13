// node tests/lab_js/e2e.test.mjs - the same loop avatars.js runs, on a synthetic hero: an answer arrives, the hero acts it out
import * as THREE from '../../lab/vendor/three.module.js';
import { createAnimator } from '../../lab/js/anim.js';
import { createPerformer } from '../../lab/js/performer.js';
import { createDirector } from '../../lab/js/director.js';
import { rig } from './rig.mjs';
let fails = 0, clock = 100; const ok = (c, m) => { if (!c) { fails++; console.log('FAIL', m); } else console.log('ok  ', m); };
globalThis.performance = { now: () => clock * 1000 };
const IDS = ['ironman', 'hulk'], heroes = {};
for (const id of IDS) { const r = rig(); heroes[id] = { ...r, anim: createAnimator({ pivot: r.pivot, root: r.root, holder: r.holder, H: 3.2 }), gk: 0 }; heroes[id].anim.setAuto(false);
  heroes[id].perf = createPerformer({ id, root: r.root, pivot: r.pivot, holder: r.holder, H: 3.2, color: 0xffffff, getCamera: () => null }); }
const D = createDirector({ ids: IDS, now: () => clock });
const seen = { ironman: new Set(), hulk: new Set() }, peak = { smile: 0, jaw: 0, arm: 0 };
function frame(dt, level = { ironman: 0, hulk: 0 }) {   // = Avatars.update
  clock += dt;
  for (const id of IDS) {
    const a = heroes[id], f = D.sample(id);
    a.perf.update(dt, clock, f);
    if (f.gestureKey !== a.gk) { a.gk = f.gestureKey; if (f.gesture) { a.anim.play(f.gesture, f.gestureSecs); seen[id].add(f.gesture); } }
    a.anim.update(dt, clock, level[id]);
    if (id === 'ironman') { const m = a.root.children.find((c) => c.isSkinnedMesh).morphTargetInfluences; peak.smile = Math.max(peak.smile, m[0]); peak.jaw = Math.max(peak.jaw, m[1]); peak.arm = Math.max(peak.arm, a.anim.pose.w.R); }
  }
}
D.setVoice(true); D.setActive('ironman', 1);
for (let i = 0; i < 90; i++) frame(1 / 60, { ironman: 1, hulk: 0 });
ok(heroes.ironman.anim.pose.w.R > 0.9, 'while thinking, the hero scrubs a hologram (right arm active)');
D.setActive(null, 0); D.onResult('ok');
D.onReply('ironman', 'Hello! I opened Notepad. Done, I wrote fifty lines. Anything else?');
for (let i = 0; i < 120; i++) frame(1 / 60);
D.setSpeaking(true);
for (let i = 0; i < 60 * 12; i++) frame(1 / 60);
D.setSpeaking(false);
for (let i = 0; i < 60 * 4; i++) frame(1 / 60);
ok(seen.ironman.size >= 2, 'several gestures during one answer: ' + [...seen.ironman].join(', '));
ok(peak.smile > 0.6 && peak.jaw > 0.3 && peak.arm > 0.9, `smile ${peak.smile.toFixed(2)}, jaw ${peak.jaw.toFixed(2)}, arms ${peak.arm.toFixed(2)}`);
ok(D.sample('ironman').phase === 'idle' && heroes.ironman.anim.pose.w.R < 0.05, 'afterwards: idle, arms back down');
ok(seen.hulk.size === 0 && D.sample('hulk').phase === 'idle', 'the other hero stays quiet');
D.setVoice(false); D.onReply('hulk', 'Sorry, I could not open that. It failed.');
for (let i = 0; i < 60 * 8; i++) frame(1 / 60);
ok([...seen.hulk].some((g) => ['fist', 'smash', 'shrug', 'head'].includes(g)), 'Hulk reacts to an error with: ' + [...seen.hulk].join(', '));
console.log(fails ? fails + ' FAILED' : 'all good'); process.exit(fails ? 1 : 0);
