// node tests/lab_js/chatfold.test.mjs - the chat panel shows answers and folds the work. Rows below are copied from a real session.
import { foldTurns, foldLabel } from '../../lab/js/chatfold.js';
let fails = 0; const ok = (c, m) => { if (!c) { fails++; console.log('FAIL', m); } else console.log('ok  ', m); };
let id = 0; const R = (kind, text) => ({ id: ++id, kind, text });
const texts = (rows) => rows.map((r) => r.text);

// 1. a voice request that searched YouTube
const rows = [
  R('plain', 'Heard: Hey Captain, search MrBeast in YouTube.'), R('you', 'Hey Captain, search MrBeast in YouTube.'),
  R('tool', "[Brain:Hulk] open_url(url='https://www.youtube.com/results?search_query=music')"),
  R('plain', '-> Opened https://www.youtube.com/results?search_query=music in the browser.'),
  R('plain', 'HULK: (brain mode: answering his question)'), R('agent', 'HULK: The YouTube search results for "music" are now displayed in your browser.'),
  R('plain', 'Actions: 1 done'), R('ok', "[OK] open_url(url='https://www.youtube.com/results?search_query=music')"),
  R('plain', '[Hulk says] Hello boss! YouTube showed music results. What should I do next with those?'),
  R('dim', '(speech to text took 1.6s)'), R('dim', '(ignored, not a command: In the browser, search for animatum.)'),
];
const t = foldTurns(rows);
ok(t.length === 1, 'Heard + you + answers are ONE request');
ok(t[0].head.length === 1 && t[0].head[0].kind === 'you', 'your message stays at the top');
ok(t[0].body.length === 2 && t[0].body.some((r) => r.kind === 'agent') && t[0].body.some((r) => /says\]/.test(r.text)), 'both answer lines stay visible');
ok(t[0].details.length === rows.length - 3, 'every technical line is folded');
ok(foldLabel(t[0].details) === 'Show work · 1 action', 'label counts the actions');

// 2. a command with no agent answer (a slash command / list result): its lines are the answer, so nothing is hidden
const r2 = [R('you', '/help'), R('plain', 'Commands: /team /tools /plan'), R('plain', '  /undo  put back organised files')];
const t2 = foldTurns(r2);
ok(t2[0].body.length === 2 && t2[0].details.length === 0, 'a command result with no hero reply is not folded away');

// 3. two requests: the second one's work must not land in the first one's block
const r3 = [R('you', 'one'), R('tool', '[Hulk] x'), R('agent', 'HULK: done one'), R('you', 'two'), R('ok', '[OK] y'), R('agent', 'HULK: done two')];
const t3 = foldTurns(r3);
ok(t3.length === 2 && t3[0].details.length === 1 && t3[1].details.length === 1, 'each request has its own block');
ok(texts(t3[1].body)[0] === 'HULK: done two', 'answers keep their order');

// 4. permission questions and errors are never hidden
const r4 = [R('you', 'x'), R('perm', '[PERMISSION] Send this WHATSAPP message to 1234567890?'), R('bad', 'ERROR: boom'), R('dim', '(note)')];
const t4 = foldTurns(r4);
ok(t4[0].body.length === 2 && t4[0].details.length === 1, 'permission and error lines stay visible');

// 5. no details -> no block; empty input is fine
ok(foldTurns([R('you', 'hi'), R('agent', 'CHAT: hello')])[0].details.length === 0, 'nothing to fold, no block');
ok(foldTurns([]).length === 0, 'empty chat');
ok(foldLabel([R('plain', 'a'), R('plain', 'b')]) === 'Show details · 2 lines', 'label without actions');
process.exit(fails ? 1 : 0);
