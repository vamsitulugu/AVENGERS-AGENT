import { AGENT_META, stationView } from './livestate.js';
// Drawing of one hologram screen (pure canvas, no THREE). Each screen belongs to ONE character and mirrors the desktop
// "command center": that character's conversation on the left, and Approvals / Open tasks / Memory on the right.
// There is no side navigation: the character's name heads its own screen.
// Everything is drawn on a transparent canvas; letters get a dark outline so they stay readable over the glass and the characters.
export const CW = 1600, CH = 830;
const FONT = "'Segoe UI','Nirmala UI',Arial,sans-serif";
const INK = '#f2fbff', DIM = '#9cc0d2', GOLD = '#ffe08a', GREEN = '#5be08a', RED = '#ff6b63', AMBER = '#ffc94d', HALO = 'rgba(0,8,16,0.88)';
const hex = (n) => '#' + n.toString(16).padStart(6, '0');

function txt(g, s, x, y, color, size, weight = 400, align = 'left') {
  g.font = `${weight} ${size}px ${FONT}`; g.textAlign = align; g.lineJoin = 'round';
  g.lineWidth = Math.max(4, size * 0.22); g.strokeStyle = HALO; g.strokeText(s, x, y);
  g.fillStyle = color; g.fillText(s, x, y);
}
// Word-wrap `text` (honours line breaks) into lines no wider than w, using the font already set on g.
function layout(g, text, w) {
  const out = [];
  for (const para of String(text || '').split('\n')) {
    let line = '';
    for (const word of para.split(/\s+/).filter(Boolean)) {
      let t = line ? line + ' ' + word : word;
      while (!line && g.measureText(t).width > w && t.length > 1) {  // one very long word: break it
        let k = t.length; while (k > 1 && g.measureText(t.slice(0, k)).width > w) k--;
        out.push(t.slice(0, k)); t = t.slice(k);
      }
      if (line && g.measureText(t).width > w) { out.push(line); line = word; } else line = t;
    }
    if (line) out.push(line);
  }
  return out;
}
const ellipsis = (g, s, w) => { while (s.length > 1 && g.measureText(s + '...').width > w) s = s.slice(0, -1); return s + '...'; };
function card(g, x, y, w, h, col, alpha) {
  g.beginPath(); g.roundRect(x, y, w, h, 14);
  g.fillStyle = `rgba(4,18,30,${alpha})`; g.fill(); g.lineWidth = 2; g.strokeStyle = col; g.globalAlpha = 0.55; g.stroke(); g.globalAlpha = 1;
}
function frame(g, w, h, col) {
  const gr = g.createLinearGradient(0, 0, w, h); gr.addColorStop(0, 'rgba(120,200,255,0.10)'); gr.addColorStop(1, 'rgba(8,30,46,0.14)');
  g.fillStyle = gr; g.fillRect(0, 0, w, h);
  g.strokeStyle = col; g.lineWidth = 3; g.strokeRect(4, 4, w - 8, h - 8); g.lineWidth = 8; const L = 54;
  for (const [x, y, dx, dy] of [[4, 4, 1, 1], [w - 4, 4, -1, 1], [4, h - 4, 1, -1], [w - 4, h - 4, -1, -1]]) { g.beginPath(); g.moveTo(x + dx * L, y); g.lineTo(x, y); g.lineTo(x, y + dy * L); g.stroke(); }
}
// A list of text lines inside a box; shows as many as fit and ends with "..." when more were cut.
function textBlock(g, text, x, y, w, h, size, lh, color) {
  g.font = `400 ${size}px ${FONT}`; let lines = layout(g, text, w); const max = Math.max(1, Math.floor(h / lh));
  if (lines.length > max) { lines = lines.slice(0, max); lines[max - 1] = ellipsis(g, lines[max - 1], w); }
  lines.forEach((l, i) => txt(g, l, x, y + i * lh, color, size));
}

export function drawStation(g, w, h, state, online, id, glass = 0.3) {
  const meta = AGENT_META[id];
  const v = online ? stationView(state, id) : { name: meta.name, status: 'LINK OFFLINE', detail: '', step: '', color: 0x884444, level: 0 };
  const col = hex(v.level ? v.color : meta.color);
  g.clearRect(0, 0, w, h); g.textBaseline = 'alphabetic'; frame(g, w, h, col);

  // header: the character's name + what it is doing right now
  txt(g, v.name, 44, 92, col, 64, 700);
  txt(g, v.status + (v.step ? '   ' + v.step : ''), w - 44, 70, v.level ? INK : DIM, 32, 700, 'right');
  if (v.detail) { g.font = `400 26px ${FONT}`; txt(g, ellipsis(g, v.detail, 560), w - 44, 112, DIM, 26, 400, 'right'); }
  g.fillStyle = col; g.globalAlpha = 0.6; g.fillRect(40, 132, w - 80, 3); g.globalAlpha = 1;

  // left: conversation (this character's lines only), newest at the bottom
  const CX = 36, CY = 156, CWD = 900, CHT = h - CY - 28, PAD = 26, TXW = CWD - PAD * 2, SZ = 30, LH = 38, TOP = 84;
  card(g, CX, CY, CWD, CHT, col, glass);
  txt(g, 'Conversation', CX + PAD, CY + 44, DIM, 28, 700);
  const rows = [];
  g.font = `400 ${SZ}px ${FONT}`;
  for (const e of (state.chat || []).filter((c) => c.label === meta.label)) {
    const color = e.k === 'you' ? GOLD : e.k === 'sys' ? DIM : INK;
    g.font = `${e.k === 'you' ? 600 : 400} ${SZ}px ${FONT}`;  // measure with the same weight it is drawn with
    layout(g, (e.k === 'you' ? 'You: ' : '') + e.text, TXW).forEach((t, i) => rows.push({ t, color, gap: i === 0 && rows.length ? 10 : 0, weight: e.k === 'you' ? 600 : 400 }));
  }
  const room = CHT - TOP - 18; let used = 0, from = rows.length;
  while (from > 0 && used + rows[from - 1].gap + LH <= room) { from--; used += rows[from].gap + LH; }
  if (!rows.length) {
    const msg = online ? [`Nothing yet. Ask ${v.name} in the desktop window,`, `or say the name out loud.`] : ['Link offline.', 'Start the AVENGERS desktop window to see live data.'];
    msg.forEach((m, i) => txt(g, m, CX + PAD, CY + TOP + 20 + i * LH, DIM, SZ));
  } else { let y = CY + TOP + LH - 10; for (let i = from; i < rows.length; i++) { y += rows[i].gap; txt(g, rows[i].t, CX + PAD, y, rows[i].color, SZ, rows[i].weight); y += LH; } }

  // right: Approvals, Open tasks, Memory (same data as the desktop window's side panels)
  const RX = 960, RW = w - RX - 36, TS = 25, TL = 31;
  const ap = state.approvals, pend = (ap && ap.pending) || [], run = (ap && ap.running) || [];
  card(g, RX, 156, RW, 176, col, glass);
  txt(g, 'Approvals', RX + 24, 200, INK, 30, 700);
  const svc = !ap ? 'service: waiting' : ap.online ? 'service: online' : 'service: offline'; txt(g, svc, RX + RW - 24, 198, !ap ? DIM : ap.online ? GREEN : RED, 24, 600, 'right');
  const stopped = !!(ap && ap.stopped);
  g.beginPath(); g.roundRect(RX + 24, 216, 300, 40, 8); g.fillStyle = stopped ? 'rgba(227,179,65,0.85)' : 'rgba(218,54,51,0.85)'; g.fill();
  txt(g, stopped ? 'STOPPED - RESUME IN APP' : 'EMERGENCY STOP', RX + 174, 244, stopped ? '#1b1400' : '#ffffff', 22, 700, 'center');
  const alerts = [...pend.map((t) => ({ t, c: AMBER })), ...run.map((t) => ({ t, c: INK }))];
  if (!alerts.length) txt(g, 'Nothing waiting.', RX + 24, 298, DIM, TS);
  else textBlock(g, alerts.map((a) => a.t).join('\n'), RX + 24, 292, RW - 48, 34, TS, TL, alerts[0].c);

  card(g, RX, 346, RW, 290, col, glass);
  txt(g, 'Open tasks', RX + 24, 390, INK, 30, 700);
  textBlock(g, state.tasks || '(nothing yet)', RX + 24, 432, RW - 48, 190, TS, TL, TXT_TASK);

  card(g, RX, 650, RW, h - 650 - 28, col, glass);
  txt(g, 'Memory', RX + 24, 694, INK, 30, 700);
  textBlock(g, state.memory || '(nothing yet)', RX + 24, 734, RW - 48, h - 734 - 40, TS, TL, TXT_TASK);
}
const TXT_TASK = '#dff3ff';
