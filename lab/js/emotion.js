// Reads what an agent says and turns it into a script a character can act out: a mood and, per sentence, a facial
// expression, a hand gesture and a head move, with timing. Pure functions (no THREE, no DOM), so it is easy to test.
//
//   const script = analyse("Done! I moved 12 files to Documents.", 'ironman');
//   script.mood            -> 'success'
//   script.sentences[0]    -> { text, mood: 'success', smile: .9, gesture: 'present', head: 'nod', t0, t1, ... }
//   script.closing         -> { gesture: 'thumbs', head: 'nod', secs: 1.6 }   (how to finish when the voice stops)
//
// Words are matched in English (Telugu replies shown in Roman letters fall back to punctuation and length only).

export const MOODS = ['neutral', 'happy', 'success', 'excited', 'greeting', 'question', 'thinking', 'warning', 'error', 'sad', 'angry'];

const RULES = [   // first match wins, strongest feelings first
  ['angry', /\b(smash|furious|rage|enough|hate|how dare|stop it)\b/i],
  ['error', /\b(error|errors|fail(ed|s|ure)?|cannot|can't|couldn't|could not|unable|not found|no such|denied|doesn't exist|does not exist|didn't work|timed out|time out|offline|crash(ed)?|missing|invalid|broken|went wrong)\b/i],
  ['sad', /\b(sorry|apolog(y|ies|ise|ize)|unfortunately|regret|my bad|i missed)\b/i],
  ['warning', /\b(warning|careful|caution|danger(ous)?|risk(y)?|irreversible|permanent(ly)?|delete|erase|are you sure|approval|approve|permission|confirm|be aware|heads up|watch out)\b/i],
  ['greeting', /^\s*(hello|hi|hey|yo|namaste|good (morning|afternoon|evening|night)|welcome|greetings)\b/i],
  ['excited', /\b(great|awesome|amazing|excellent|fantastic|perfect|wonderful|brilliant|congrat\w*|nice work|well done|love it|let's go|yes!)\b/i],
  ['success', /\b(done|completed?|created|saved|opened|finished|success(ful(ly)?)?|organi[sz]ed|moved|sent|installed|renamed|copied|found|all set|there you go|here (is|are)|ready|launched|started|updated)\b/i],
  ['thinking', /\b(let me|hmm+|checking|looking (for|into|at)|analy[sz]ing|searching|working on it|one moment|give me a (moment|second)|on it|calculating|figuring)\b/i],
  ['happy', /\b(thanks?|thank you|you're welcome|pleasure|glad|happy to help|enjoy|cheers|sure thing|of course|no problem)\b/i],
  ['question', /\?\s*$|\b(would you like|do you want|shall i|should i|want me to|which one|anything else|what would you)\b/i],
];

// how each mood looks: smile -1..1 (negative = frown), brow -1..1 (down..up), energy 0..1 (how big the gestures are)
const LOOK = {
  neutral: { smile: 0.12, brow: 0, energy: 0.35, gestures: ['explain', 'explain', 'present'], head: ['nod', null, 'tilt'] },
  happy: { smile: 0.75, brow: 0.3, energy: 0.5, gestures: ['present', 'explain', 'wave'], head: ['nod', 'tilt'] },
  success: { smile: 0.9, brow: 0.35, energy: 0.65, gestures: ['present', 'thumbs', 'explain'], head: ['nod'] },
  excited: { smile: 1, brow: 0.6, energy: 0.95, gestures: ['celebrate', 'thumbs', 'present', 'clap'], head: ['nod', 'lookUp'] },
  greeting: { smile: 0.85, brow: 0.4, energy: 0.6, gestures: ['wave', 'present'], head: ['nod'] },
  question: { smile: 0.2, brow: 0.55, energy: 0.45, gestures: ['present', 'explain', 'shrug'], head: ['tilt', 'tilt'] },
  thinking: { smile: 0, brow: 0.2, energy: 0.3, gestures: ['think', 'explain'], head: ['lookUp', 'tilt'] },
  warning: { smile: -0.25, brow: -0.45, energy: 0.7, gestures: ['point', 'explain', 'point'], head: ['shake', null] },
  error: { smile: -0.55, brow: -0.2, energy: 0.6, gestures: ['shrug', 'head', 'explain'], head: ['shake', 'down'] },
  sad: { smile: -0.6, brow: 0.35, energy: 0.3, gestures: ['shrug', 'explain'], head: ['down', 'shake'] },
  angry: { smile: -0.7, brow: -0.9, energy: 1, gestures: ['smash', 'fist', 'point'], head: ['shake', null] },
};

// each hero acts a little differently: remap the generic gesture, scale it, and set how they carry themselves
export const PERSONA = {
  ironman: { amp: 1.0, bounce: 0.15, remap: { greeting: 'wave', success: 'present', excited: 'celebrate' }, swap: { thumbs: 'present' }, closing: { success: 'thumbs' }, style: 'confident' },
  captain: { amp: 0.85, bounce: 0.0, remap: { greeting: 'salute', success: 'thumbs', warning: 'point' }, swap: { shrug: 'explain', celebrate: 'thumbs' }, closing: { success: 'salute', greeting: 'salute' }, style: 'upright' },
  spiderman: { amp: 1.2, bounce: 0.6, remap: { greeting: 'wave', excited: 'celebrate' }, swap: { salute: 'wave' }, closing: { success: 'thumbs', excited: 'celebrate' }, style: 'bouncy' },
  hulk: { amp: 1.25, bounce: 0.1, remap: { angry: 'smash', warning: 'fist', excited: 'smash', success: 'fist' }, swap: { think: 'head', salute: 'present', wave: 'explain', clap: 'smash' }, closing: { success: 'fist', angry: 'smash' }, style: 'heavy' },
  blackwidow: { amp: 0.6, bounce: 0.0, remap: { greeting: 'cross', success: 'cross', question: 'cross', neutral: 'cross' }, swap: { celebrate: 'thumbs', clap: 'cross', wave: 'present', salute: 'cross' }, closing: { success: 'cross' }, style: 'composed' },
};

const hash = (s) => { let h = 2166136261; for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); } return h >>> 0; };
const rng = (seed) => () => { seed = (Math.imul(seed ^ (seed >>> 15), 2246822507) + 0x9e3779b9) >>> 0; return (seed >>> 8) / 16777216; };

export function cleanText(text) {
  return String(text || '')
    .replace(/```[\s\S]*?```/g, ' ')                       // code blocks are not spoken
    .replace(/`[^`]*`/g, ' ')
    .replace(/https?:\/\/\S+/g, ' ')
    .replace(/[A-Za-z]:\\[^\s]*/g, ' ')                    // C:\paths
    .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, ' ')
    .replace(/[*_#>|~]/g, ' ')
    .replace(/[ \t]+/g, ' ').trim();
}

export function moodOf(sentence) {
  const s = sentence.trim();
  if (!s) return 'neutral';
  for (const [mood, re] of RULES) if (re.test(s)) return mood;
  if ((s.match(/!/g) || []).length >= 2) return 'excited';
  if (/!\s*$/.test(s)) return 'happy';
  return 'neutral';
}

export function words(text) {
  const t = cleanText(text);
  const latin = (t.match(/[A-Za-z0-9\u00C0-\u024F']+/g) || []).length;
  const other = (t.match(/[^\x00-\x7F\u00C0-\u024F\s]/g) || []).length;   // Telugu / Hindi letters etc.
  return latin + other / 4.5;
}

// seconds a hero needs to say this (about 160 words a minute, plus pauses)
export function estimateSeconds(text, wps = 2.6) {
  const n = words(text), pauses = (cleanText(text).match(/[.!?:;]\s|\n/g) || []).length;
  return Math.max(1.2, n / wps + pauses * 0.25);
}

export function analyse(text, who = 'ironman', opts = {}) {
  const wps = opts.wps || 2.6, persona = PERSONA[who] || PERSONA.ironman, clean = cleanText(text), rand = rng(hash(who + '|' + clean));
  if (!clean) return { mood: 'neutral', sentences: [], duration: 0, closing: null, persona, text: '' };
  // sentences and list items
  const parts = clean.split(/(?<=[.!?])\s+|\n+|\s+(?=\d+[.)]\s)/).map((x) => x.trim()).filter(Boolean).slice(0, 40);
  const list = parts.filter((p) => /^\d+[.)]\s|^[-•]\s/.test(p)).length >= 2;
  const out = []; let t = 0, prev = null, nth = 0;
  for (const p of parts) {
    let mood = moodOf(p);
    if (!out.length && mood === 'neutral' && /^\s*(hello|hi|hey)\b/i.test(p)) mood = 'greeting';
    const look = LOOK[mood], dur = Math.max(0.7, estimateSeconds(p, wps));
    let g = look.gestures[Math.floor(rand() * look.gestures.length)];
    if (list && mood === 'neutral') g = nth % 2 ? 'explain' : 'point';                  // list items: tick them off
    if (/\b(you|your|this|these|here|that one)\b/i.test(p) && mood === 'neutral' && rand() < 0.35) g = 'point';
    if (g === prev && rand() < 0.7) g = look.gestures[(look.gestures.indexOf(g) + 1) % look.gestures.length];   // avoid repeating the same move
    g = persona.remap[mood] && (!out.length || rand() < 0.6) ? persona.remap[mood] : g;
    g = persona.swap[g] || g;
    if (persona.style === 'composed' && mood === 'neutral' && rand() < 0.5) g = 'cross';
    let head = look.head[Math.floor(rand() * look.head.length)];
    if (persona.style === 'composed' && head === 'nod' && rand() < 0.5) head = null;
    out.push({ text: p, mood, smile: look.smile, brow: look.brow, energy: Math.min(1, look.energy * persona.amp), gesture: g, head, t0: t, t1: t + dur, words: words(p) });
    t += dur; prev = g; nth++;
  }
  // overall mood = the strongest one, with the last sentence counting double (that is where the answer usually lands)
  const tally = {}; out.forEach((s, i) => { tally[s.mood] = (tally[s.mood] || 0) + (i === out.length - 1 ? 2 : 1) * (s.mood === 'neutral' ? 0.5 : 1); });
  const mood = Object.entries(tally).sort((a, b) => b[1] - a[1])[0][0], last = out[out.length - 1].mood;
  const endMood = last === 'neutral' ? mood : last;
  const closeG = persona.closing[endMood] || ({ success: 'thumbs', error: 'shrug', sad: 'shrug', warning: 'point', excited: 'celebrate', greeting: 'wave', angry: 'smash', question: 'present' }[endMood] || null);
  const closing = { gesture: persona.swap[closeG] || closeG, head: ({ success: 'nod', excited: 'nod', happy: 'nod', greeting: 'nod', error: 'shake', sad: 'down', warning: 'shake', angry: 'shake', question: 'tilt' }[endMood] || null), secs: endMood === 'neutral' ? 0 : 1.6, mood: endMood };
  return { mood, endMood, sentences: out, duration: t, closing, persona, text: clean };
}

// where we are in a script at time t (seconds since the voice started)
export function at(script, t) {
  if (!script || !script.sentences.length) return null;
  const S = script.sentences;
  for (let i = 0; i < S.length; i++) if (t < S[i].t1) return { i, s: S[i], local: Math.max(0, t - S[i].t0), frac: Math.max(0, (t - S[i].t0) / Math.max(0.01, S[i].t1 - S[i].t0)) };
  return null;
}
