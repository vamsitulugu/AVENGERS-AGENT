import { POWERS } from './powers.js';
import { createPlanner } from './planner.js?v=4';
import { foldTurns, foldLabel } from './chatfold.js?v=1';
// The command centre: everything the old desktop window did, talking to lab_backend.py through avengers_lab.py.
export function createPanel(focus, IDS, META) {
  const root = document.getElementById('panel');
  const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const btn = (text, onclick, className = '') => el('button', { type: 'button', textContent: text, onclick, className });
  const post = (name, data = {}) => fetch('/api/do/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then((r) => r.json()).catch(() => ({ ok: false, error: 'lab server offline' }));
  const hex = (id) => '#' + META[id].color.toString(16).padStart(6, '0');
  const ART = { IRON_MAN: 'tech-armor', CAPTAIN: 'star-shield', SPIDER_MAN: 'web-mask', HULK: 'gamma-fist', BLACK_WIDOW: 'hourglass-emblem' };
  const hero = (id) => {
    const b = btn('', () => { focus(id); post('force', { agent: META[id].label }); }, 'hero');
    b.style.setProperty('--c', hex(id));
    b.title = META[id].name; b.setAttribute('aria-label', META[id].name);
    const face = icon(META[id].label), file = ART[META[id].label];
    // your own picture in lab/assets/ covers the built-in icon; a missing file leaves the icon showing
    face.append(el('img', { src: `assets/${file}.png`, alt: '', onload: (e) => face.classList.add('art'), onerror: (e) => e.target.remove() }));
    b.append(face, el('span', { textContent: META[id].name }));
    return b;
  };
  // Agents tab: one card per hero with what that hero can do and things to try
  const agentCard = (id) => {
    const P = POWERS[META[id].label], c = el('div', { className: 'acard' });
    c.style.setProperty('--c', hex(id));
    if (!P) return hero(id);
    c.append(hero(id), el('p', { className: 'role', textContent: P.role }),
      el('ul', { className: 'powers' }, ...P.powers.map(([t, d]) => el('li', {}, el('b', { textContent: t }), el('span', { textContent: d })))),
      el('div', { className: 'try' }, el('em', { textContent: 'Try saying' }), ...P.try.map((q) => btn(q, () => { input.value = q; input.focus(); }, 'chip'))));
    return c;
  };
  const ICONS = { // one icon per specialist job: engineering, planning, communication, execution, research
    IRON_MAN: 'M8 6l-6 6 6 6M16 6l6 6-6 6M14 4l-4 16', CAPTAIN: 'M8 4H5v17h14V4h-3M8 2h8v4H8zM8 11l2 2 3-4M8 17h8', SPIDER_MAN: 'M3 4h18v13H10l-5 4v-4H3zM8 10.500h.1M12 10.500h.1M16 10.500h.1',
    HULK: 'M13 2L4 14h7l-1 8 10-13h-7z', BLACK_WIDOW: 'M10 3a7 7 0 100 14 7 7 0 000-14zM15 15l6 6',
    Home: 'M3 11l9-8 9 8v10h-6v-6H9v6H3z', Agents: 'M9 11a4 4 0 100-8 4 4 0 000 8zM2 21c0-9 14-9 14 0M16 4a4 4 0 010 7M18 14c3 1 4 3 4 7', Commands: 'M2 6h20v12H2zM6 10h1M11 10h1M16 10h1M7 14h10',
    Planner: 'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4', Tasks: 'M4 4h16v17H4zM8 12l3 3 5-6', History: 'M4 12a8 8 0 108-8 8 8 0 00-7 4M4 3v5h5M12 8v5l3 2', Memory: 'M4 6c0-4 16-4 16 0s-16 4-16 0v12c0 4 16 4 16 0V6M4 12c0 4 16 4 16 0',
    Settings: 'M12 8a4 4 0 100 8 4 4 0 000-8zM12 2v4M12 18v4M2 12h4M18 12h4M5 5l3 3M16 16l3 3M19 5l-3 3M8 16l-3 3', 'Talk mode': 'M9 5a3 3 0 016 0v6a3 3 0 01-6 0zM5 11c0 9 14 9 14 0M12 18v4',
    'Spoken replies': 'M3 9h4l6-5v16l-6-5H3zM17 8c3 2 3 6 0 8', Telugu: 'M12 2a10 10 0 100 20 10 10 0 000-20zM2 12h20M12 2c-7 7-7 13 0 20 7-7 7-13 0-20', 'Auto-run voice': 'M7 4l13 8-13 8z',
    'Emergency stop': 'M12 3l10 18H2zM12 10v5M12 18v.5', Send: 'M3 11l18-8-8 18-2-8z', Bell: 'M6 17V10a6 6 0 0112 0v7l2 1H4zM10 21h4', Info: 'M12 2a10 10 0 100 20 10 10 0 000-20zM12 11v6M12 7v.5', Emblem: 'M12 1.500l9 5.200v10.600l-9 5.200-9-5.200V6.700zM12 7a5 5 0 100 10 5 5 0 000-10zM12 1.500V7M12 17v5.500', Logo: 'M12 2l9 3v7c0 5-4 8-9 10-5-2-9-5-9-10V5zM12 7l1.500 3.500 3.500.500-2.500 2.500.500 3.500-3-1.700-3 1.700.500-3.500L7 11l3.500-.500z' };
  const icon = (n) => el('i', { innerHTML: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${ICONS[n]}"/></svg>` });
  const status = el('div', { id: 'status', textContent: 'Connecting…' }), plan = el('div', { id: 'plan' }), asks = el('div', { id: 'asks' }), missionBox = el('div', { id: 'missions' }), log = el('div', { id: 'log' });
  const heroes = {}, switches = {}, tabs = {};
  const heroRow = el('div', { className: 'row' }, ...IDS.map((id) => (heroes[META[id].label] = hero(id))));
  const stop = btn('⚠ Emergency stop', () => post('stop'), 'danger');
  const switchRow = el('div', { className: 'row' }, ...Object.entries({ talk: '🎙 Talk mode', voice: '🔊 Spoken replies', telugu: '🌐 Telugu', autorun: '▶ Auto-run voice' })
    .map(([k, label]) => (switches[k] = btn(label, () => post('toggle', { name: k, on: !switches[k].classList.contains('on') })))));
  let tab = 'Home', snap = {}, since = 0, epoch = 0, prefill = 0, askKey = '', primed = false, wasSpeaking = false, wasVoice = null;
  const rows = new Map(), side = el('div');
  // Phase 13: answers stay visible, the work behind them folds into a closed "Show work" block per request (nodes are reused, so an open block stays open)
  const folds = new Map();
  const paint = () => {
    const list = [...rows.values()].sort((a, b) => a._r.id - b._r.id);
    const kids = [];
    for (const t of foldTurns(list.map((n) => n._r))) {
      const byId = (r) => rows.get(r.id);
      kids.push(...t.head.map(byId));
      if (t.details.length) {
        let d = folds.get(t.key);
        if (!d) { d = el('details', { className: 'steps' }, el('summary'), el('div')); folds.set(t.key, d); }
        d.firstChild.textContent = foldLabel(t.details);
        d.lastChild.replaceChildren(...t.details.map(byId));
        kids.push(d);
      }
      kids.push(...t.body.map(byId));
    }
    if (working && tab === 'Home') kids.push(thinking);
    const now = [...log.childNodes];
    if (kids.length !== now.length || kids.some((k, i) => k !== now[i])) log.replaceChildren(...kids);
  };
  const show = async (name) => {
    tab = name; for (const n in tabs) tabs[n].classList.toggle('on', n === name);
    title.textContent = name === 'Home' ? '' : name;
    if (name === 'Home') { paint(); log.scrollTop = log.scrollHeight; return; }
    if (name === 'Commands') return log.replaceChildren(...['/help', '/team', '/tools', '/plan', '/memory', '/undo', '/selftest', '/mictest']
      .map((c) => btn(c, () => { input.value = c; input.focus(); }, 'cmd')));
    if (name === 'Agents') return log.replaceChildren(...IDS.map(agentCard));
    if (name === 'Settings') return log.replaceChildren(el('p', { textContent: 'Voice and safety switches are in the left bar.' }), btn('Clear chat', () => post('clear'), 'cmd'));
    let text = name === 'Tasks' ? snap.tasks : snap.memory;
    if (name === 'History') { const a = await (await fetch('/api/audit')).json(); text = a.error || a.rows.join('\n'); }
    if (tab === name) { side.textContent = text || 'Nothing here yet.'; log.replaceChildren(side); }
  };
  const planner = createPlanner();
  let uiSeen = null;
  // "open planner", "close settings tab": the agents ask the window to change screen
  const screen = ({ screen: name, action }) => {
    const inPlanner = ['Today', 'Calendar', 'Reminders', 'Routine', 'Timetable'].includes(name);
    if (inPlanner && action !== 'close') return planner.open(name);
    planner.close();
    if (!inPlanner) show(action === 'close' ? 'Home' : name);
  };
  const nav = el('nav', {}, ...Object.entries({ Home: '🏠', Agents: '👥', Commands: '⌨', Tasks: '✅', History: '🕘', Memory: '🗄', Planner: '📅', Settings: '⚙' })
    .map(([n, icon]) => (tabs[n] = btn(icon + ' ' + n, () => (n === 'Planner' ? planner.open() : show(n))))), el('hr'), switchRow, el('hr'), stop);
  for (const b of nav.querySelectorAll('button')) { const [, ...words] = b.textContent.split(' '); b.title = words.join(' '); b.replaceChildren(icon(b.title), el('span', { textContent: b.title })); }
  const input = el('input', { placeholder: 'Ask the team, or type /help…   (Ctrl+K)', maxLength: 2000 });
  const send = async () => {
    const text = input.value.trim(); if (!text) return;
    const r = await post('send', { text });
    if (r.ok) { input.value = ''; show('Home'); } else plan.textContent = r.error === 'busy' ? 'The team is still working. Send again when they finish.' : 'Not sent: ' + r.error;
  };
  input.onkeydown = (e) => { if (e.key === 'Enter') send(); };
  const title = el('b'), online = el('b', { textContent: 'CONNECTING' }), clock = el('time'), wave = el('div', { className: 'wave' });
  for (let i = 0; i < 24; i++) wave.append(el('u', { style: `animation-delay:${(i % 7) * -0.13}s` }));
  const bell = btn('', () => asks.scrollIntoView(), 'round');
  const gear = btn('', () => show('Settings'), 'round'); gear.append(icon('Settings')); bell.append(icon('Info')); bell.title = 'Approvals and commands'; bell.onclick = () => (asks.childElementCount ? asks.scrollIntoView() : show('Commands'));
  // control-room backdrop with a wireframe globe, all drawn here
  const lines = (n, f) => Array.from({ length: n }, (_, i) => f(i)).join('');
  const scene = el('div', { className: 'scene', innerHTML: `<svg viewBox="-510 0 1920 130" preserveAspectRatio="xMidYMid meet"><g stroke="#2f8cff" fill="none">
    ${lines(15, (i) => `<path d="M450 66L${i * 150 - 600} 130" opacity=".35"/>`)}${lines(14, (i) => `<rect x="${i < 7 ? i * 48 + 20 : i * 48 + 210}" y="${28 + (i % 3) * 9}" width="34" height="${30 + (i % 2) * 14}" fill="#0b3a80" opacity=".45"/>`)}
    <ellipse cx="450" cy="4" rx="230" ry="20" opacity=".6"/><ellipse cx="450" cy="120" rx="130" ry="14" stroke-width="3"/>
    </g><g id="globe" stroke="#8fd0ff" fill="none"><clipPath id="globeClip"><circle cx="450" cy="60" r="51"/></clipPath><circle cx="450" cy="60" r="52" fill="#0a4fc0" fill-opacity=".55" stroke-width="2"/>
    <g clip-path="url(#globeClip)"><g class="land" fill="#9fe0ff" stroke="none" opacity=".75"><path transform="translate(-110 0)" d="M418 34l14-12 16 3-3 10-11 3-4 12-9-5zM436 62l12 4 6 11-8 20-6-12zM458 28l20 5 12 14-10 8-8-9-9 3-7-10zM466 62l14-2 9 9-9 20-8-12z"/><path transform="translate(0 0)" d="M418 34l14-12 16 3-3 10-11 3-4 12-9-5zM436 62l12 4 6 11-8 20-6-12zM458 28l20 5 12 14-10 8-8-9-9 3-7-10zM466 62l14-2 9 9-9 20-8-12z"/></g></g>
    ${lines(4, (i) => `<ellipse class="meridian" cx="450" cy="60" rx="${i * 13 + 6}" ry="52" opacity=".6"/><ellipse cx="450" cy="${24 + i * 24}" rx="${i % 3 ? 50 : 38}" ry="6" opacity=".6"/>`)}</g></svg>` });
  let goRunning = false;   // the Send button turns into a spinning Stop button while the team works or talks
  const mic = btn('', () => post('mic'), 'round mic'), go = btn('', () => (goRunning ? post('stopjob') : send()), 'primary'); mic.append(icon('Talk mode')); go.append(icon('Send'), 'Send');
  const setGo = (on) => {
    if (on === goRunning) return;
    goRunning = on; go.classList.toggle('running', on); go.title = on ? 'Stop' : 'Send';
    go.replaceChildren(...(on ? [el('i', { className: 'spin' }), 'Stop'] : [icon('Send'), 'Send']));
  };
  // "thinking" row at the end of the chat while the team works (three bouncing dots + a moving shine on the words)
  const thinking = el('div', { className: 'thinking' }, el('span', { className: 'dots' }, el('u'), el('u'), el('u')), el('em', { textContent: 'Thinking…' }));
  let working = false;
  const header = el('header', {}, scene, el('img', { className: 'brand', src: 'banner.png?v=1', alt: 'Avengers Agent' }),
    el('div', { className: 'name' }),
    el('div', { className: 'card' }, el('div', { className: 'row' }, online, clock), status), gear, bell);
  const main = el('main', {}, el('b', { textContent: 'AGENT SELECTOR' }), heroRow, missionBox, asks,
    el('section', {}, el('div', { className: 'bar' }, title, plan), log, wave),
    el('div', { className: 'row send' }, mic, input, go));
  // Face gate: the whole panel under the banner is blurred and locked until your face is recognised; loading goes on behind it
  const gBig = el('h1'), gSub = el('p'), gLoad = el('ul'), gBtns = el('div', { className: 'row' });
  const gate = el('div', { id: 'gate' }, el('div', { className: 'gbox' }, el('div', { className: 'gring' }), gBig, gSub, gLoad, gBtns));
  root.append(header, nav, main, gate);
  root.classList.add('locked'); nav.inert = main.inert = true;   // locked from the first frame, so nothing flashes before the first poll
  let skipped = false, welcomeAt = 0; const gateSince = Date.now();
  const gateBtn = (text, fn) => btn(text, fn, 'gbtn');
  const setGate = (s) => {
    const f = s.face || {}, st = f.state || 'idle', ok = st === 'ok', bad = st === 'fail' || st === 'none' || !!s.init_error;
    let locked = !!s.gate && !ok && !skipped;
    if (ok && s.gate && !skipped) { if (!welcomeAt) welcomeAt = Date.now(); locked = Date.now() - welcomeAt < 1100; }   // show "Welcome" for a moment, then open
    gate.style.top = header.offsetHeight + 'px';
    root.classList.toggle('locked', locked); nav.inert = main.inert = locked;
    gate.classList.toggle('on', locked); gate.dataset.state = ok ? 'ok' : bad ? 'bad' : 'wait';
    if (!locked) return;
    gBig.textContent = ok ? 'WELCOME, ' + (f.name || 'BOSS').toUpperCase() : s.init_error ? 'AGENTS DID NOT START' : st === 'fail' ? (f.text === 'Access denied' ? 'FACE NOT RECOGNISED' : 'SCAN FAILED') : st === 'none' ? 'NO FACE SAVED YET' : 'SCAN YOUR FACE';
    gSub.textContent = ok ? 'Access granted' : s.init_error ? s.init_error : st === 'fail' ? (f.text || '') + '. Look straight at the camera in good light.' : st === 'none' ? 'Press Skip, then use ENROLL FACE (bottom left of the lab).' : !s.ready ? 'Starting up… the camera opens in a moment' : 'Look at the camera';
    const L = s.loaded || {};
    gLoad.replaceChildren(...[['Agents', L.agents], ['Speech model', L.speech]].map(([n, d]) => el('li', { className: d ? 'done' : '', textContent: (d ? '✓ ' : '… ') + n })));
    const keys = (bad || Date.now() - gateSince > 25000) && !ok ? [...(s.ready && st === 'fail' ? [gateBtn('Try again', () => post('autoscan', { retry: true }))] : []), gateBtn('Skip for now', () => { skipped = true; post('skipface'); setGate(snap); })] : [];
    gBtns.replaceChildren(...keys);
  };
  addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); input.focus(); } });
  setInterval(() => { clock.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); }, 1000);
  // typing here must not move the camera
  for (const type of ['keydown', 'keyup']) root.addEventListener(type, (e) => e.stopPropagation());
  const ask = (text, yes, no, onYes, onNo) => el('div', { className: 'ask' }, el('div', { textContent: text }), el('div', { className: 'row' }, btn(yes, onYes), btn(no, onNo)));

  const apply = (s) => {
    snap = s;
    setGate(s);
    working = !!s.busy; setGo(!!(s.busy || s.speaking));
    thinking.lastChild.textContent = s.plan ? s.plan.replace(/^Plan: /, '') : 'Thinking…';
    if (s.epoch !== epoch) { epoch = s.epoch; rows.clear(); folds.clear(); if (tab === 'Home') log.replaceChildren(); }
    const bottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    for (const [id, node] of rows) if (id < s.first) { node.remove(); rows.delete(id); }
    for (const [k, d] of folds) if (k < s.first) { d.remove(); folds.delete(k); }
    for (const r of s.console) {
      // the 3D characters act out new lines (not the history that is loaded when the page opens)
      if (primed && Date.now() / 1000 - r.t < 40) dispatchEvent(new CustomEvent('avengers:row', { detail: { id: r.id, kind: r.kind, who: r.who, text: r.text } }));
      let node = rows.get(r.id);
      if (!node) { node = el('div', { className: 'm ' + r.kind }); rows.set(r.id, node); }
      node._r = r;
      const id = IDS.find((i) => META[i].label === r.who);
      if (id) node.style.setProperty('--c', hex(id));
      const forced = r.text.match(/^\s*Forced specialist: (.+?) (\(.*)$/);
      if (forced) {
        const who = IDS.find((i) => META[i].name.toLowerCase() === forced[1].toLowerCase());
        node.replaceChildren(el('mark', { textContent: 'FORCED SPECIALIST' }), el('b', { textContent: ` ${forced[1]} ` }), forced[2]);
        if (who) node.style.setProperty('--c', hex(who));
      } else node.textContent = (id ? META[id].name + ': ' : '') + r.text;
    }
    if (tab === 'Home') paint();
    if (bottom && tab === 'Home') log.scrollTop = log.scrollHeight;
    const up = s.ready && !s.init_error && !/offline/i.test(s.ollama.text);
    online.textContent = up ? 'System Online' : s.ready || s.init_error ? 'System Offline' : 'Starting';
    online.className = up ? 'up' : 'down';
    status.textContent = s.init_error || (!s.ready ? 'Starting the agents…' : !up ? s.ollama.text : s.mic || (s.busy ? 'Working…' : 'Ready for your command…'));
    if (s.ui && s.ui.id !== uiSeen) { uiSeen = s.ui.id; if (primed) screen(s.ui); }
    primed = true;
    if (!!s.speaking !== wasSpeaking) { wasSpeaking = !!s.speaking; dispatchEvent(new CustomEvent('avengers:speaking', { detail: { on: wasSpeaking } })); }
    if (s.toggles && s.toggles.voice !== wasVoice) { wasVoice = s.toggles.voice; dispatchEvent(new CustomEvent('avengers:voice', { detail: { on: !!wasVoice } })); }
    wave.classList.toggle('live', /listening|hearing|speaking/i.test(s.mic || ''));
    bell.dataset.n = s.prompts.length + (s.approvals?.pending.length || 0) || '';
    plan.textContent = s.plan;
    const ms = s.missions || [], mkey = JSON.stringify(ms);
    if (mkey !== missionBox.dataset.key) {   // Avengers, assemble: one line per background mission
      missionBox.dataset.key = mkey;
      missionBox.replaceChildren(...ms.map((m) => el('div', { className: 'mission ' + m.state, textContent: `${m.hero}: ${m.task} - ${m.state}${m.detail && m.state !== 'done' ? ' (' + m.detail + ')' : ''}` })),
        ...ms.filter((m) => m.state === 'running' || m.state === 'waiting').length ? [btn('Cancel missions', () => post('send', { text: 'cancel missions' }), 'chip')] : []);
    }
    for (const k in switches) switches[k].classList.toggle('on', s.toggles[k]);
    for (const k in heroes) for (const c of ['on', 'active']) heroes[k].classList.toggle(c, s.forced === k);
    const a = s.approvals || { pending: [], running: [] };
    stop.querySelector('span').textContent = a.stopped ? 'Resume' : 'Emergency stop';
    if (s.prefill.id !== prefill) { prefill = s.prefill.id; input.value = s.prefill.text; input.focus(); }
    const key = JSON.stringify([s.prompts, a.pending.map((p) => p.id), a.running]);
    if (key !== askKey) {  // only rebuild on change, so a click is never lost
      askKey = key;
      asks.replaceChildren(
        ...s.prompts.map((p) => ask(p.text, p.kind === 'delete' ? 'Move to Recycle Bin' : 'Allow', 'Deny', () => post('answer', { id: p.id, ok: true }), () => post('answer', { id: p.id, ok: false }))),
        ...a.pending.map((p) => ask([`${p.agent}: ${p.title}`, p.warn, p.affects].filter(Boolean).join('\n'), 'Approve', 'Reject', () => post('decide', { id: p.id, ok: true }), () => post('decide', { id: p.id, ok: false }))),
        ...a.running.map((r) => el('div', { className: 'ask' }, r.text + ' ', btn('Cancel', () => post('cancel', { id: r.id })))));
    }
    if (tab === 'Tasks' || tab === 'Memory') show(tab);
  };
  setInterval(() => { if (welcomeAt && snap.gate) setGate(snap); }, 300);
  const poll = async () => {
    try {
      const s = await (await fetch('/api/panel?since=' + since)).json();
      if (!s.unchanged) apply(s);
      since = s.seq;
    } catch (e) { status.textContent = 'Lab server offline.'; since = 0; }
    setTimeout(poll, 400);
  };
  show('Home'); poll();
}
