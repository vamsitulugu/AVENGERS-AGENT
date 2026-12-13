// node tests/lab_js/acting.test.mjs  - answer text -> mood -> gestures, and the director's timeline (simulated clock)
import { analyse, moodOf, estimateSeconds, cleanText } from '../../lab/js/emotion.js';
import { createDirector } from '../../lab/js/director.js';
let fails = 0; const ok = (c, m) => { if (!c) { fails++; console.log('FAIL', m); } else console.log('ok  ', m); };

const MOODS = {
  'Hello! I am Iron Man, how can I help?': 'greeting',
  'Done. I moved 12 files to Documents.': 'success',
  'Sorry, I could not find that file.': 'error',
  'Warning: this will permanently delete the folder. Are you sure?': 'warning',
  'Would you like me to open it?': 'question',
  'Great job, that is perfect!': 'excited',
  'Let me check that for you.': 'thinking',
  'Thanks, happy to help.': 'happy',
  'The capital of France is Paris.': 'neutral',
  'HULK SMASH, I am furious!': 'angry',
};
for (const [t, m] of Object.entries(MOODS)) ok(moodOf(t) === m, `mood "${t}" -> ${m} (got ${moodOf(t)})`);

const a = analyse('Hello! I opened Notepad. Done, I wrote 50 lines. Anything else?', 'ironman');
ok(a.sentences.length === 4 && a.sentences[0].mood === 'greeting' && a.sentences[3].mood === 'question', 'sentences split and tagged: ' + a.sentences.map((s) => s.mood + ':' + s.gesture).join(' '));
ok(analyse('Sorry. I failed to open it.', 'captain').closing.head === 'shake', 'error ends with a head shake');
ok(analyse('Hello there!', 'captain').sentences[0].gesture === 'salute', 'Captain America salutes a greeting');
ok(analyse('Done, all set.', 'hulk').closing.gesture === 'fist', 'Hulk finishes success with a fist');
ok(analyse('Hello there!', 'blackwidow').sentences[0].gesture === 'cross', 'Black Widow keeps arms folded');
ok(analyse('x', 'spiderman').persona.bounce > analyse('x', 'captain').persona.bounce, 'Spider-Man bounces more than Captain');
ok(JSON.stringify(analyse('Done! Opened it.', 'ironman')) === JSON.stringify(analyse('Done! Opened it.', 'ironman')), 'same answer -> same acting (deterministic)');
ok(cleanText('Run `rm -rf x` see https://a.b/c and C:\\Users\\v\\f.txt ok') === 'Run see and ok', 'code, links and paths are not "spoken": ' + cleanText('Run `rm -rf x` see https://a.b/c and C:\\Users\\v\\f.txt ok'));
ok(estimateSeconds('one two three four five six seven eight nine ten') > 3, 'ten words take a few seconds');
ok(analyse('', 'hulk').sentences.length === 0, 'empty answer -> no acting');

// director, with a fake clock
let T = 100; const d = createDirector({ ids: ['ironman', 'captain'], now: () => T });
d.setVoice(true);
d.onReply('ironman', 'Done! I moved 12 files to Documents.');
T += 0.3; ok(d.sample('ironman').phase === 'idle', 'waits for the rest of the text before acting');
T += 0.6; ok(d.sample('ironman').phase === 'await', 'then waits for the voice');
const k0 = d.sample('ironman').gestureKey;
T += 1.0; d.setSpeaking(true); let f = d.sample('ironman');
ok(f.phase === 'speaking' && f.talking, 'voice starts -> talking');
ok(f.mood === 'success' && f.smile > 0.5 && f.gesture && f.gestureKey > k0, `smiles and gestures on success (${f.gesture}, smile ${f.smile})`);
let mouth = 0; for (let i = 0; i < 60; i++) { T += 0.03; mouth = Math.max(mouth, d.sample('ironman').mouth); }
ok(mouth > 0.3, 'mouth opens while talking (peak ' + mouth.toFixed(2) + ')');
ok(d.sample('captain').phase === 'idle', 'other heroes do not talk');
T += 1.0; d.setSpeaking(false); f = d.sample('ironman');
ok(f.phase === 'closing' && f.gesture === 'thumbs' || f.gesture === 'present', `closing gesture after the voice ends (${f.gesture})`);
T += 3; ok(d.sample('ironman').phase === 'idle' && d.sample('ironman').smile < 0.2, 'back to idle');

// no voice: runs on the estimate
d.setVoice(false); d.onReply('captain', 'Sorry, I could not open that. Please check the name.'); T += 1;
f = d.sample('captain'); ok(f.talking && f.mood === 'error' && f.smile < 0, 'silent mode: talks straight away, sad face on error');
T += 30; ok(d.sample('captain').phase !== 'speaking', 'silent performance ends by itself');
T += 5;
// tool results
d.setActive('captain', 2); T += 0.1; d.setActive(null, 0); d.onResult('bad'); f = d.sample('captain');
ok(f.reacting && f.gesture === 'shrug' && f.head === 'shake', 'tool failure -> shrug + head shake');
// text that keeps growing is one performance
T += 5; d.setVoice(false); d.onReply('ironman', 'Here is line one.'); T += 0.4; d.onReply('ironman', 'Here is line one.\nAnd line two.'); T += 0.8;
ok(d.sample('ironman').phase === 'speaking', 'a reply printed in several lines is acted once');
// a reconnect re-sends the same row: it must not be acted twice; a new row with the same words must be
T += 20; d.setVoice(false); d.onReply('ironman', 'Done.', 7); T += 1; d.sample('ironman'); T += 10; d.sample('ironman');
const k1 = d.sample('ironman').gestureKey; d.onReply('ironman', 'Done.', 7); T += 1; ok(d.sample('ironman').gestureKey === k1, 'same row sent again -> not acted twice');
d.onReply('ironman', 'Done.', 8); T += 1; ok(d.sample('ironman').gestureKey > k1, 'a new row with the same words is acted');
T += 20; d.sample('ironman'); d.setActive('captain', 2); d.onResult('ok'); const kk = d.sample('captain').gestureKey; d.onResult('ok'); ok(d.sample('captain').gestureKey === kk, 'a burst of [OK] lines reacts once');
T += 5; ok(d.sample('captain').smile < 0.2, 'smile fades after a reaction');
console.log(fails ? fails + ' FAILED' : 'all good'); process.exit(fails ? 1 : 0);
