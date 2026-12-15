// node tests/lab_js/minilogic.test.mjs - the mini hero's approval card, plan progress, preload choice and reactions (no THREE, no DOM)
import { headroomView, currentAsk, progressOf, nextLikely, toDispose, createReactions, MAX_KEEP } from '../../lab/js/minilogic.js';
import { analyse } from '../../lab/js/emotion.js';
import { AGENT_META, IDS } from '../../lab/js/livestate.js';
let fails = 0; const ok = (c, m) => { if (!c) { fails++; console.log('FAIL', m); } else console.log('ok  ', m); };
const eq = (a, b, m) => ok(JSON.stringify(a) === JSON.stringify(b), m + (JSON.stringify(a) === JSON.stringify(b) ? '' : '  got ' + JSON.stringify(a)));
const labelToId = Object.fromEntries(IDS.map((i) => [AGENT_META[i].label, i]));

// ---- the card shows the question the voice answers
const panel = { prompts: [{ id: 'p1', kind: 'confirm', text: "Click control 'Save' in window 'Notepad'" }],
  approvals: { pending: [{ id: 'r1', title: 'Run command in ~:\n    pip install x', warn: 'runs a command', agent: 'HULK' }] },
  voice_ask: { id: 'p1', via: 'answer', need: 'yes', n: 2 } };
let a = currentAsk(panel);
ok(a && a.id === 'p1' && a.via === 'answer' && a.n === 2 && /Notepad/.test(a.text), 'the oldest question is on the card (a prompt)');
ok(/"yes"/.test(a.hint), 'low risk: the hint says yes / no');
panel.voice_ask = { id: 'r1', via: 'decide', need: 'approve', n: 1 };
a = currentAsk(panel);
ok(a.via === 'decide' && /pip install x/.test(a.text) && a.warn === 'runs a command', 'a computer-service request shows its command and warning');
ok(/"approve"/.test(a.hint), 'risky: the hint says approve');
panel.voice_ask.need = 'screen'; ok(/Tap a button/.test(currentAsk(panel).hint), 'voice approval off: tap a button');
panel.voice_ask = { id: 'gone', via: 'decide', need: 'yes', n: 1 }; ok(currentAsk(panel) === null, 'a question that disappeared leaves no card');
ok(currentAsk({}) === null && currentAsk(null) === null, 'nothing waiting: no card');
const w = currentAsk({ prompts: [{ id: 'x', kind: 'confirm', text: "Press ctrl+s in Notepad\n    Warning: deletes data" }], voice_ask: { id: 'x', via: 'answer', need: 'approve', n: 1 } });
ok(w.warn === 'deletes data' && !/Warning/.test(w.text), 'a Warning: line moves to the warning row');
ok(currentAsk({ prompts: [{ id: 'x', kind: 'confirm', text: 'a'.repeat(500) }], voice_ask: { id: 'x', via: 'answer', need: 'yes', n: 1 } }).text.length <= 150, 'long text is cut');

// ---- progress
eq(progressOf({ plan: { state: 'running', index: 2, total: 4, task: 'open calculator' } }, true), { text: 'STEP 2/4  open calculator', frac: 0.25 }, 'step 2 of 4 is a quarter done');
ok(progressOf({ plan: { state: 'running', index: 1, total: 4, task: '' } }, true).frac >= 0.04, 'the bar is never empty while running');
ok(progressOf({ plan: { state: 'done', index: 4, total: 4 } }, true) === null && progressOf({ plan: { state: 'running', index: 1, total: 2 } }, false) === null && progressOf({}, true) === null, 'no bar when done, idle or no plan');

// ---- who to load next
const idle = { agents: {} };
eq(nextLikely({ here: 'ironman', prevId: null, state: idle, panel: {}, labelToId }), 'captain', 'default: the team leader');
eq(nextLikely({ here: 'captain', prevId: null, state: idle, panel: {}, labelToId }), 'ironman', 'default when the leader is already shown');
eq(nextLikely({ here: 'ironman', prevId: 'hulk', state: idle, panel: {}, labelToId }), 'hulk', 'talk goes back and forth: the previous hero');
eq(nextLikely({ here: 'ironman', prevId: 'hulk', state: idle, panel: { forced: 'SPIDER_MAN' }, labelToId }), 'spiderman', 'a pinned hero beats the previous one');
eq(nextLikely({ here: 'ironman', prevId: 'hulk', state: { agents: { BLACK_WIDOW: { status: 'thinking', detail: '' } } }, panel: { forced: 'SPIDER_MAN' }, labelToId }), 'blackwidow', 'a hero who is already picked beats everything');
eq(nextLikely({ here: 'ironman', prevId: 'ironman', state: idle, panel: { forced: 'IRON_MAN' }, labelToId }), 'captain', 'never the hero on screen');

// ---- memory
eq(toDispose(['a', 'b', 'c'], ['a'], ['b']), [], 'three heroes fit');
eq(toDispose(['a', 'b', 'c', 'd'], ['d'], ['b']), ['a'], 'the oldest unprotected goes first');
eq(toDispose(['a', 'b', 'c', 'd'], ['c', 'd'], ['a', 'b']), ['a'], 'soft protection gives way when there is no other way');
eq(toDispose(['a', 'b', 'c', 'd', 'e'], ['d', 'e'], ['a', 'b', 'c']).length, 2, 'two go when five are loaded');
ok(!toDispose(['a', 'b', 'c', 'd'], ['a', 'b', 'c', 'd'], []).length, 'the ones on screen and loading are never dropped');
ok(MAX_KEEP === 3, 'three heroes at most');

// ---- reactions
let R = createReactions(), t = 0; const step = (o) => R.step({ busy: false, plan: null, now: t, sayAt: -1e9, ...o });
ok(step({ plan: { state: 'done' } }) === null, 'an old finished plan at start is not news');
ok(step({ plan: { state: 'running' } }) === null && step({ plan: { state: 'running' } }) === null, 'a running plan: no reaction');
ok(step({ plan: { state: 'done' } }) === 'ok', 'plan done: happy');
ok(step({ plan: { state: 'done' } }) === null, '... once');
R = createReactions(); t = 0; step({ plan: null }); ok(step({ plan: { state: 'running' } }) === null && step({ plan: { state: 'failed' } }) === 'bad', 'plan failed: sad');
// single job without a plan
R = createReactions(); t = 0; step({}); t = 1000; step({ busy: true }); t = 5000; step({ busy: true }); t = 5500; ok(step({ busy: false }) === null, 'job ended: wait to see if the hero speaks');
t = 7100; ok(step({}) === 'ok', 'a 4 s job that ends in silence: happy');
R = createReactions(); t = 0; step({}); t = 1000; step({ busy: true }); R.bad(); t = 5000; step({ busy: true }); t = 5500; step({ busy: false }); t = 7100; ok(step({}) === 'bad', 'an error row during the job: sad');
R = createReactions(); t = 0; step({}); t = 1000; step({ busy: true }); t = 5000; step({ busy: true }); t = 5500; step({ busy: false }); t = 7100; ok(step({ sayAt: 6000 }) === null, 'the hero spoke after the job: his words show the mood, no second reaction');
R = createReactions(); t = 0; step({}); t = 1000; step({ busy: true }); t = 1800; step({ busy: true }); t = 2000; step({ busy: false }); t = 4000; ok(step({}) === null, 'a job under 3 s: no fuss');
R = createReactions(); t = 0; step({}); t = 1000; step({ busy: true, plan: { state: 'running' } }); t = 6000; step({ busy: true, plan: { state: 'running' } }); t = 6100; ok(step({ busy: true, plan: { state: 'done' } }) === 'ok', 'plan reaction fires');
t = 6200; step({ busy: false, plan: { state: 'done' } }); t = 8000; ok(step({ plan: { state: 'done' } }) === null, 'and the job end adds no second one');

// ---- the words used for the two reactions really give a happy and a sad look
for (const id of ['ironman', 'captain', 'hulk', 'blackwidow', 'spiderman']) {
  const good = analyse('All done, finished.', id), bad = analyse('Sorry, that failed.', id);
  ok(good.mood === 'success' && good.sentences[0].smile > 0.5, id + ': success look (' + good.mood + ')');
  ok(bad.mood === 'error' && bad.sentences[0].smile < 0, id + ': error look (' + bad.mood + ')');
}
// ---- extra room above the head: same hero size, same bottom edge, only more sky on top
{
  const vh = 0.588, cy = 0.9, d = 1.4, base = 2 * Math.atan(vh / 2 / d) * 180 / Math.PI;
  const one = headroomView(vh, cy, d, 1); ok(Math.abs(one.cy - cy) < 1e-9 && Math.abs(one.fov - base) < 1e-9, 'headroom 1.0 changes nothing');
  const k = 1.2, v = headroomView(vh, cy, d, k), top0 = cy + vh / 2, bottom0 = cy - vh / 2;
  const bottom1 = v.cy - Math.tan(v.fov * Math.PI / 360) * d, top1 = v.cy + Math.tan(v.fov * Math.PI / 360) * d;
  ok(Math.abs(bottom1 - bottom0) < 1e-9, 'headroom: the bottom edge stays where it was');
  ok(Math.abs((top1 - bottom1) - vh * k) < 1e-9 && top1 > top0, 'headroom: the view grows upward by the same factor as the window');
  ok(Math.abs((top1 - bottom1) / k - vh) < 1e-9, 'headroom: world units per pixel are unchanged, so the hero keeps his size');
  ok(headroomView(vh, cy, d, 0.5).fov === one.fov, 'headroom: a window smaller than the original never shrinks the view');
}
console.log(fails ? fails + ' FAILED' : 'all passed'); process.exit(fails ? 1 : 0);
