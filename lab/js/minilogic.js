import { IDS, stationView } from './livestate.js';
// Pure logic of the floating mini hero (no THREE, no DOM), so node can test it: node tests/lab_js/minilogic.test.mjs

export const MAX_KEEP = 3;   // heroes kept in memory at once: the one on screen, the one before, and the one most likely next

// ---------------------------------------------------------------- the permission question on the card
const HINT = {
  yes: 'Say "yes" or "no", or tap a button',
  approve: 'Risky: say "yes" / "approve" or "no", or tap a button',
  screen: 'Tap a button, or say "no"',
};
// The backend names the question a spoken answer is for (the oldest one, panel.voice_ask); the card shows exactly that one.
export function currentAsk(panel) {
  const va = panel && panel.voice_ask; if (!va) return null;
  const list = va.via === 'answer' ? (panel.prompts || []) : ((panel.approvals && panel.approvals.pending) || []);
  const p = list.find((x) => x.id === va.id); if (!p) return null;
  const lines = String(va.via === 'answer' ? p.text : p.title || '').split('\n').map((l) => l.trim()).filter(Boolean);
  const warnLine = lines.find((l) => /^warning:/i.test(l)), body = lines.filter((l) => !/^warning:/i.test(l)).slice(0, 2).join('\n');
  const warn = String(p.warn || '') || (warnLine ? warnLine.replace(/^warning:\s*/i, '') : '');
  return { via: va.via, id: va.id, need: va.need, n: va.n || 1, text: body.slice(0, 150), warn: warn.slice(0, 80), hint: HINT[va.need] || HINT.screen };
}

// ---------------------------------------------------------------- progress of a multi-step plan
export function progressOf(state, busy) {
  const p = state && state.plan; if (!busy || !p || !p.total) return null;
  if (p.state === 'running') return { text: `STEP ${p.index}/${p.total}${p.task ? '  ' + p.task : ''}`, frac: Math.max(0.04, Math.min(1, (p.index - 1) / p.total)) };
  if (p.state === 'planning') return { text: `PLAN: ${p.total} STEPS`, frac: 0.03 };
  return null;
}

// ---------------------------------------------------------------- which hero to load before he is needed
export function nextLikely({ here, prevId, state, panel, labelToId }) {
  const other = IDS.find((i) => i !== here && stationView(state || {}, i).level > 0);   // someone else is already picked or thinking
  if (other) return other;
  const forced = labelToId && panel && labelToId[panel.forced]; if (forced && forced !== here) return forced;   // you pinned a hero
  if (prevId && prevId !== here) return prevId;                                          // talk goes back and forth
  return here === 'captain' ? 'ironman' : 'captain';                                       // otherwise the team leader
}
// Which loaded heroes to drop (oldest first) so that at most `max` stay. `strong` ones are never dropped; `soft` ones only if there is no other way.
export function toDispose(loaded, strong, soft = [], max = MAX_KEEP) {
  const s = new Set(strong.filter(Boolean)), w = new Set(soft.filter(Boolean)), out = []; let n = loaded.length;
  for (const pass of [(id) => !s.has(id) && !w.has(id), (id) => !s.has(id)]) for (const id of loaded) { if (n <= max) break; if (!out.includes(id) && pass(id)) { out.push(id); n--; } }
  return out;
}

// ---------------------------------------------------------------- how the hero reacts when work ends
// step() is called about twice a second. It returns 'ok' or 'bad' once, when the hero should react, otherwise null.
//  - a plan that finishes or fails reacts at once;
//  - a job that ran 3 s or more reacts 1.5 s after it ends, unless a hero already spoke about it (his words show the mood) or a plan reaction just fired.
export function createReactions() {
  let planKey = null, prevBusy = false, jobBad = false, jobAt = 0, pending = null, lastOut = -1e9;
  return {
    bad() { jobBad = true; },
    step({ busy, plan, now, sayAt }) {
      let out = null; const key = plan ? plan.state : '';
      if (planKey === null) planKey = key;                                  // first look: an old result is not news
      else if (key !== planKey) { if (key === 'done') out = 'ok'; else if (key === 'failed') out = 'bad'; planKey = key; }
      if (out) lastOut = now;
      if (busy && !prevBusy) { jobBad = false; jobAt = now; pending = null; }
      if (!busy && prevBusy && now - jobAt >= 3000 && now - lastOut > 4000) pending = { due: now + 1500, since: now, bad: jobBad };
      prevBusy = !!busy;
      if (pending && now >= pending.due) {
        const p = pending; pending = null;
        if (!busy && sayAt < p.since && now - lastOut > 4000) { out = p.bad ? 'bad' : 'ok'; lastOut = now; }
      }
      return out;
    },
  };
}

// ---------------------------------------------------------------- extra room above the head
// The window is `k` times taller than the original (k >= 1). The hero must keep exactly the same size and the same distance from the bottom edge,
// so the camera keeps its distance and its view simply grows upward: the same world height per pixel, more sky on top.
// vh = world height the original view showed, cy = its centre, d = camera distance. Returns the new centre and the new vertical field of view (degrees).
export function headroomView(vh, cy, d, k) {
  const kk = Math.max(1, k || 1), vh2 = vh * kk;
  return { cy: cy + (vh2 - vh) / 2, fov: 2 * Math.atan(vh2 / 2 / d) * 180 / Math.PI };
}
