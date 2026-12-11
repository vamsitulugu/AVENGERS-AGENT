// The director decides what every character is doing, from what the agents are doing and saying. No THREE, no DOM:
// it only receives events and answers "what should hero X be doing right now?" (sample), so it can be tested alone.
//
//   events in : setActive(id, level)  who is picked / thinking / using a tool   (from the live state)
//               onUser(text)          you typed or said something
//               onReply(id, text)     a hero's answer arrived (may grow while more lines are printed)
//               onResult(kind)        'ok' | 'bad' | 'perm' lines from the tools
//               setSpeaking(on)       a hero's voice started / stopped          (from the backend)
//               setVoice(on)          spoken replies switched on / off
//   state out : sample(id) -> { phase, talking, mouth, smile, brow, energy, mood, gesture, gestureKey, gestureSecs, head, headKey, listening, ... }
import { analyse, at, estimateSeconds } from './emotion.js';

const SETTLE = 0.7;       // wait this long after the last text line before acting (a reply is printed line by line)
const VOICE_WAIT = 5;     // with spoken replies on, wait up to this long for the voice to start before acting anyway
const READ_WPS = 3.2;     // silent replies are "said" a little faster than a voice would

export function createDirector({ ids, now = () => performance.now() / 1000 }) {
  const H = {}, empty = () => ({
    phase: 'idle', script: null, text: '', rowId: null, pendingAt: 0, voiceSeen: false, start: 0, idx: -1, endAt: 0,
    gesture: null, gestureKey: 0, gestureSecs: 0, head: null, headKey: 0, ack: 0, listenUntil: 0, level: 0, react: null,
    smile: 0.1, brow: 0, energy: 0.3, mood: 'neutral',
  });
  for (const id of ids) H[id] = empty();
  let speaking = false, voiceOn = true, lastActive = null, lastReply = null, speakStart = 0;
  const cue = (h, g, secs, head) => { if (g) { h.gesture = g; h.gestureKey++; h.gestureSecs = secs; } if (head) { h.head = head; h.headKey++; } };

  function begin(id, t) {
    const h = H[id]; if (!h.pending) return;
    const text = h.pending; h.pending = null;
    h.script = analyse(text, id, { wps: voiceOn ? 2.6 : READ_WPS }); h.text = text;
    h.phase = voiceOn ? 'await' : 'speaking'; h.voiceSeen = false; h.start = t; h.idx = -1; h.react = null;
    lastReply = id;
    if (!h.script.sentences.length) { h.phase = 'idle'; return; }
    if (voiceOn && speaking && t - speakStart < VOICE_WAIT) { h.phase = 'speaking'; h.voiceSeen = true; h.start = speakStart; }
  }
  function finish(id, t) {
    const h = H[id], c = h.script && h.script.closing;
    h.phase = 'closing'; h.endAt = t + (c && c.secs ? c.secs : 0.5);
    if (c && c.secs) { h.mood = c.mood; cue(h, c.gesture, c.secs, c.head); }
  }

  function tick(t) {
    for (const id of ids) {
      const h = H[id];
      if (h.pending && t - h.pendingAt > SETTLE) {
        if (h.phase === 'await' || h.phase === 'speaking') {   // more lines of the reply I am already acting out: re-read the whole text, keep the timing
          h.script = analyse(h.pending, id, { wps: voiceOn ? 2.6 : READ_WPS }); h.text = h.pending; h.pending = null;
        } else begin(id, t);
      }
      if (h.phase === 'await' && t - h.start > VOICE_WAIT) { h.phase = 'speaking'; h.start = t; }
      if (h.phase === 'speaking') {
        const el = t - h.start, sc = h.script;
        if (el > sc.duration + (h.voiceSeen ? Math.max(4, sc.duration * 0.8) : 0.2)) finish(id, t);   // a voice runs long: wait for its end, but not forever
        else {
          const w = at(sc, el);
          if (w && w.i !== h.idx) { h.idx = w.i; h.mood = w.s.mood; h.smile = w.s.smile; h.brow = w.s.brow; h.energy = w.s.energy; cue(h, w.s.gesture, Math.max(1, w.s.t1 - w.s.t0 - 0.1), w.s.head); }
        }
      } else if (h.phase === 'closing' && t > h.endAt) { h.phase = 'idle'; h.script = null; h.mood = 'neutral'; h.smile = 0.1; h.brow = 0; h.energy = 0.3; }
      if (h.react && t > h.react.until) { h.react = null; if (h.phase === 'idle') { h.mood = 'neutral'; h.smile = 0.1; h.brow = 0; } }
      if (h.phase === 'idle' && !h.react && h.ackUntil && t > h.ackUntil) { h.ackUntil = 0; h.smile = 0.1; }
    }
  }

  return {
    setVoice(on) { voiceOn = !!on; },
    setActive(id, level) {
      for (const k of ids) { const h = H[k], was = h.level; h.level = k === id ? level : 0; if (k === id && level && !was) { cue(h, k === 'captain' ? 'salute' : null, 1.1, 'nod'); h.ack = now(); h.ackUntil = now() + 3; h.smile = 0.3; } }
      if (id) lastActive = id;
    },
    onUser(text) { const t = now(); for (const id of ids) H[id].listenUntil = t + 2.2 + Math.min(3, estimateSeconds(text) * 0.5); },
    onReply(id, text, rowId = null) {
      const h = H[id]; if (!h || !text || !text.trim()) return;
      if (rowId !== null && rowId === h.rowId && text === h.rowText) return;      // the same line again (the panel re-sends rows after a reconnect)
      if (h.pending === text || (rowId === null && h.phase !== 'idle' && h.text === text)) return;
      h.rowId = rowId; h.rowText = text; h.pending = text; h.pendingAt = now();
    },
    onResult(kind) {   // a tool finished ('ok'), failed ('bad') or needs your permission ('perm'): the hero who was working reacts
      const id = lastActive || lastReply, h = id && H[id]; if (!h || h.phase === 'speaking' || h.phase === 'await' || h.pending) return;
      const t = now(); if (h.lastReact && t - h.lastReact < 2.5) return;   // a self-test prints many [OK] lines: do not thumbs-up at every one
      h.lastReact = t;
      if (kind === 'bad') { h.react = { until: t + 2.2, mood: 'error' }; h.mood = 'error'; h.smile = -0.55; h.brow = -0.2; cue(h, id === 'hulk' ? 'fist' : 'shrug', 1.8, 'shake'); }
      else if (kind === 'ok') { h.react = { until: t + 1.6, mood: 'success' }; h.mood = 'success'; h.smile = 0.8; h.brow = 0.3; cue(h, id === 'captain' ? 'salute' : id === 'blackwidow' ? null : 'thumbs', 1.4, 'nod'); }
      else if (kind === 'perm') { h.react = { until: t + 3, mood: 'warning' }; h.mood = 'warning'; h.smile = -0.1; h.brow = -0.3; cue(h, 'point', 2.4, 'tilt'); }
    },
    setSpeaking(on) {
      const t = now(); on = !!on; if (on === speaking) return; speaking = on;
      if (on) {
        speakStart = t;
        const id = Object.keys(H).filter((k) => H[k].script && (H[k].phase === 'await' || H[k].phase === 'speaking')).sort((a, b) => H[b].start - H[a].start)[0];
        if (id) { const h = H[id]; h.voiceSeen = true; h.phase = 'speaking'; h.start = t; h.idx = -1; }
      } else for (const id of ids) { const h = H[id]; if (h.phase === 'speaking' && h.voiceSeen) finish(id, t); }
    },
    tick,
    sample(id) {
      const h = H[id], t = now(); tick(t);
      const talking = h.phase === 'speaking';
      let mouth = 0;
      if (talking) {   // mouth: syllables about 4 times a second, with pauses between sentences
        const el = t - h.start, w = at(h.script, el), tau = el, pause = w && w.frac > 0.92 ? 0.08 : 1;
        mouth = Math.min(1, Math.pow(Math.abs(Math.sin(Math.PI * 4.3 * tau)), 0.8) * (0.55 + 0.45 * Math.sin(2 * Math.PI * 1.3 * tau + 1.7)) * (0.5 + 0.5 * h.energy) * pause * 1.15);
      }
      return { id, phase: h.phase, talking, awaiting: h.phase === 'await', mouth, smile: h.smile, brow: h.brow, energy: h.energy, mood: h.mood, level: h.level,
        gesture: h.gesture, gestureKey: h.gestureKey, gestureSecs: h.gestureSecs, head: h.head, headKey: h.headKey,
        listening: t < h.listenUntil && h.phase === 'idle', reacting: !!h.react, ackAge: t - h.ack };
    },
    debug() { return Object.fromEntries(ids.map((i) => [i, { phase: H[i].phase, mood: H[i].mood, idx: H[i].idx, text: (H[i].text || '').slice(0, 50) }])); },
  };
}
