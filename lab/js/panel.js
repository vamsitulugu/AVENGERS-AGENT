// The command centre: everything the old desktop window did, talking to lab_backend.py through avengers_lab.py.
export function createPanel(focus, IDS, META) {
  const root = document.getElementById('panel');
  const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const btn = (text, onclick, className = '') => el('button', { type: 'button', textContent: text, onclick, className });
  const post = (name, data = {}) => fetch('/api/do/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }).then((r) => r.json()).catch(() => ({ ok: false, error: 'lab server offline' }));
  const status = el('div', { id: 'status', textContent: 'Connecting…' }), plan = el('div', { id: 'plan' }), asks = el('div', { id: 'asks' }), log = el('div', { id: 'log' });
  const heroes = {}, switches = {}, tabs = {};
  const heroRow = el('div', { className: 'row' }, ...IDS.map((id) => (heroes[META[id].label] = btn(META[id].name, () => { focus(id); post('force', { agent: META[id].label }); }))));
  const stop = btn('Emergency stop', () => post('stop'), 'danger');
  const switchRow = el('div', { className: 'row' }, ...Object.entries({ talk: 'Talk mode', voice: 'Spoken replies', telugu: 'Telugu', autorun: 'Auto-run voice' })
    .map(([k, label]) => (switches[k] = btn(label, () => post('toggle', { name: k, on: !switches[k].classList.contains('on') })))), stop);
  let tab = 'Chat', snap = {}, since = 0, epoch = 0, prefill = 0, askKey = '';
  const rows = new Map(), side = el('div');
  const show = async (name) => {
    tab = name; for (const n in tabs) tabs[n].classList.toggle('on', n === name);
    if (name === 'Chat') { log.replaceChildren(...rows.values()); log.scrollTop = log.scrollHeight; return; }
    let text = name === 'Tasks' ? snap.tasks : snap.memory;
    if (name === 'History') { const a = await (await fetch('/api/audit')).json(); text = a.error || a.rows.join('\n'); }
    if (tab === name) { side.textContent = text || 'Nothing here yet.'; log.replaceChildren(side); }
  };
  const tabRow = el('div', { className: 'row' }, ...['Chat', 'Tasks', 'Memory', 'History'].map((n) => (tabs[n] = btn(n, () => show(n)))), btn('Clear chat', () => post('clear')));
  const input = el('input', { placeholder: 'Ask the team, or type /help', maxLength: 2000 });
  const send = async () => {
    const text = input.value.trim(); if (!text) return;
    const r = await post('send', { text });
    if (r.ok) { input.value = ''; show('Chat'); } else plan.textContent = r.error === 'busy' ? 'The team is still working. Send again when they finish.' : 'Not sent: ' + r.error;
  };
  input.onkeydown = (e) => { if (e.key === 'Enter') send(); };
  root.append(el('h1', { textContent: 'Command center' }), status, heroRow, switchRow, asks, tabRow, log, plan, el('div', { className: 'row' }, input, btn('Mic', () => post('mic')), btn('Send', send)));
  // typing here must not move the camera
  for (const type of ['keydown', 'keyup']) root.addEventListener(type, (e) => e.stopPropagation());
  const ask = (text, yes, no, onYes, onNo) => el('div', { className: 'ask' }, el('div', { textContent: text }), el('div', { className: 'row' }, btn(yes, onYes), btn(no, onNo)));

  const apply = (s) => {
    snap = s;
    if (s.epoch !== epoch) { epoch = s.epoch; rows.clear(); if (tab === 'Chat') log.replaceChildren(); }
    const bottom = log.scrollHeight - log.scrollTop - log.clientHeight < 40;
    for (const [id, node] of rows) if (id < s.first) { node.remove(); rows.delete(id); }
    for (const r of s.console) {
      let node = rows.get(r.id);
      if (!node) { node = el('div', { className: 'm ' + r.kind }); rows.set(r.id, node); if (tab === 'Chat') log.append(node); }
      const id = IDS.find((i) => META[i].label === r.who);
      if (id) node.style.setProperty('--c', '#' + META[id].color.toString(16).padStart(6, '0'));
      node.textContent = (id ? META[id].name + ': ' : '') + r.text;
    }
    if (bottom && tab === 'Chat') log.scrollTop = log.scrollHeight;
    status.textContent = s.init_error ? 'Agents not running: ' + s.init_error : !s.ready ? 'Starting the agents…' : `${s.model}: ${s.ollama.text}. ${s.mic || (s.busy ? 'Working…' : 'Ready')}`;
    plan.textContent = s.plan;
    for (const k in switches) switches[k].classList.toggle('on', s.toggles[k]);
    for (const k in heroes) heroes[k].classList.toggle('on', s.forced === k);
    const a = s.approvals || { pending: [], running: [] };
    stop.textContent = a.stopped ? 'Resume' : 'Emergency stop';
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
  const poll = async () => {
    try {
      const s = await (await fetch('/api/panel?since=' + since)).json();
      if (!s.unchanged) apply(s);
      since = s.seq;
    } catch (e) { status.textContent = 'Lab server offline.'; since = 0; }
    setTimeout(poll, 400);
  };
  show('Chat'); poll();
}
