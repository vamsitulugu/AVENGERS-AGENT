const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const btn = (text, onclick, className = '') => el('button', { type: 'button', textContent: text, onclick, className });
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const KIND = { reminders: 'Reminder', events: 'Event', classes: 'Class' };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const weekday = (s) => (new Date(s + 'T00:00').getDay() + 6) % 7;

const ICON = {
  Today: 'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4M9 15h6', Calendar: 'M4 5h16v16H4zM4 10h16M8 3v4M16 3v4', Reminders: 'M6 17v-7a6 6 0 0112 0v7l2 1H4zM10 21h4',
  Routine: 'M4 11a8 8 0 0114-5l2 2M20 3v5h-5M20 13a8 8 0 01-14 5l-2-2M4 21v-5h5', Timetable: 'M12 3a9 9 0 100 18 9 9 0 000-18zM12 7v5l4 2', Focus: 'M12 3a9 9 0 100 18 9 9 0 000-18zM12 8a4 4 0 100 8 4 4 0 000-8z',
};
const icon = (n) => el('i', { innerHTML: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${ICON[n]}"/></svg>` });
// your own pictures: lab/assets/planner-hero.png and planner-side.png; without them the built-in skyline shows
const art = (name) => el('img', { className: 'pl-art', src: `assets/${name}.png`, alt: '', onerror: (e) => e.target.remove() });

export function createPlanner() {
  let data, tab = 'Today', day = iso(new Date()), month = new Date(), query = '', pick = weekday(iso(new Date()));
  let left = 1500, timer = null;
  const body = el('div', { className: 'pl-body' }), note = el('p', { className: 'pl-note', role: 'status' }), clock = el('span', { className: 'pl-chip' });
  const go = (n) => { tab = n; note.textContent = ''; draw(); };
  const names = ['Today', 'Calendar', 'Reminders', 'Routine', 'Timetable'];
  const tabs = el('div', { className: 'pl-tabs' }, ...names.map((n) => { const b = btn('', () => go(n)); b.append(icon(n), n); return b; }));
  const search = el('input', { type: 'search', placeholder: 'Search your plans', oninput: () => { query = search.value.trim().toLowerCase(); draw(); } });
  const focusText = el('b', { textContent: '25:00' });
  const stopFocus = () => { clearInterval(timer); timer = null; };
  const focusBtn = btn('Start focus', () => {
    if (timer) { stopFocus(); focusBtn.textContent = 'Resume focus'; return; }
    let end = Date.now() + left * 1000; focusBtn.textContent = 'Pause';
    timer = setInterval(() => {
      left = Math.max(0, Math.round((end - Date.now()) / 1000)); showLeft();
      if (!left) { stopFocus(); left = 1500; focusBtn.textContent = 'Start focus'; note.textContent = 'Focus session complete. Take a short break.'; }
    }, 500);
  }, 'pl-red');
  const showLeft = () => { focusText.textContent = `${String(Math.floor(left / 60)).padStart(2, '0')}:${String(left % 60).padStart(2, '0')}`; };
  const side = el('aside', {}, el('h2', {}, 'Planner', el('small', { textContent: 'Organize, plan, achieve' })), tabs,
    el('div', { className: 'pl-focus' }, icon('Focus'), focusText, focusBtn, btn('Reset', () => { stopFocus(); left = 1500; showLeft(); focusBtn.textContent = 'Start focus'; })),
    el('div', { className: 'pl-side-art' }, art('planner-side'), el('p', { textContent: 'Dream big. Plan better.' })));
  const box = el('div', { id: 'planner', hidden: true }, side, el('main', {}, el('header', {}, search, clock, btn('Back to lab', () => { box.hidden = true; })), note, body));
  document.body.append(box);
  for (const t of ['keydown', 'keyup']) box.addEventListener(t, (e) => { e.stopPropagation(); if (e.key === 'Escape') box.hidden = true; });
  const tick = () => { clock.textContent = new Date().toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }); };
  setInterval(tick, 1000); tick();

  const call = async (msg) => {
    try {
      const r = await (await fetch('/api/do/planner', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(msg) })).json();
      if (!r.ok) { note.textContent = r.error; return false; }
      const same = msg.op === 'get' && JSON.stringify(r) === JSON.stringify(data);
      data = r; if (!same) { note.textContent = ''; draw(); } return true;
    } catch { note.textContent = 'Lab server offline.'; return false; }
  };

  const match = (r) => r.text.toLowerCase().includes(query);
  const items = (date) => [
    ...data.reminders.filter((r) => (r.repeat === 'daily' ? date >= data.today : r.date === date)).map((r) => ['reminders', r]),
    ...data.events.filter((r) => r.date === date).map((r) => ['events', r]),
    ...data.classes.filter((r) => r.day === weekday(date)).map((r) => ['classes', r]),
  ].filter((x) => match(x[1])).sort((a, b) => a[1].time.localeCompare(b[1].time));
  const row = ([kind, r], extra = '') => el('li', { className: kind }, el('time', { textContent: r.time }), el('span', { textContent: r.text }),
    el('small', { textContent: extra || KIND[kind] }), btn('✕', () => call({ op: 'delete', kind, id: r.id }), 'pl-x'));
  const list = (rows, empty) => (rows.length ? el('ul', {}, ...rows) : el('p', { className: 'pl-empty', textContent: empty }));
  const card = (cls, title, action, ...kids) => el('section', { className: 'pl-card ' + cls }, el('div', { className: 'pl-title' }, icon(cls), el('h3', { textContent: title }), ...(action ? [action] : [])), ...kids);

  const form = (kind) => {
    const text = el('input', { placeholder: KIND[kind] + ' name', maxLength: 200, required: true }), time = el('input', { type: 'time', required: true });
    const extra = kind === 'classes' ? el('select', {}, ...DAYS.map((d, i) => el('option', { value: i, textContent: d, selected: i === pick }))) : el('input', { type: 'date', value: day, required: true });
    const repeat = el('select', {}, el('option', { value: 'once', textContent: 'Once' }), el('option', { value: 'daily', textContent: 'Every day' }));
    return el('form', { onsubmit: (e) => { e.preventDefault(); call({ op: kind, text: text.value, time: time.value, date: extra.value, day: extra.value, repeat: repeat.value }); } },
      text, extra, time, ...(kind === 'reminders' ? [repeat] : []), el('button', { className: 'pl-red', textContent: 'Add ' + KIND[kind].toLowerCase() }));
  };

  const todayCard = () => {
    const now = new Date().toTimeString().slice(0, 5), all = items(data.today), next = all.find((x) => x[1].time >= now);
    let wait = '';
    if (next) { const m = (t) => t.slice(0, 2) * 60 + +t.slice(3); const d = m(next[1].time) - m(now); wait = d < 60 ? `${d} min` : `${Math.floor(d / 60)} h ${d % 60} min`; }
    return card('Today', "Today’s plan", btn('Add reminder', () => go('Reminders'), 'pl-red'),
      el('div', { className: 'pl-hero' }, art('planner-hero'), el('strong', { textContent: next ? next[1].text : all.length ? 'All done for today.' : 'Nothing planned today.' }),
        el('span', { textContent: next ? `Next at ${next[1].time}, in ${wait}` : 'Add a reminder to get started.' })),
      ...(all.length ? [el('ul', {}, ...all.map((x) => { const li = row(x); if (x[1].time < now) li.classList.add('past'); return li; }))] : []));
  };

  const calendarCard = () => {
    const y = month.getFullYear(), m = month.getMonth(), move = (n) => () => { month = new Date(y, m + n, 1); draw(); };
    const start = (new Date(y, m, 1).getDay() + 6) % 7, total = Math.ceil((start + new Date(y, m + 1, 0).getDate()) / 7) * 7;
    const cells = DAYS.map((d) => el('b', { textContent: d.slice(0, 3) }));
    for (let n = 0; n < total; n++) {
      const date = new Date(y, m, n - start + 1), d = iso(date);
      const c = btn(String(date.getDate()), () => { day = d; month = date; go('Calendar'); }, [d === day && 'sel', d === data.today && 'today', date.getMonth() !== m && 'out'].filter(Boolean).join(' '));
      if (data.events.some((e) => e.date === d) || data.reminders.some((r) => r.repeat !== 'daily' && r.date === d)) c.append(el('em'));
      cells.push(c);
    }
    const nav = el('div', {}, btn('‹', move(-1)), btn('Today', () => { month = new Date(); day = data.today; draw(); }), btn('›', move(1)));
    return card('Calendar', month.toLocaleDateString([], { month: 'long', year: 'numeric' }), nav, el('div', { className: 'pl-grid' }, ...cells));
  };

  const reminderCard = (full) => {
    const rows = data.reminders.filter(match).sort((a, b) => a.time.localeCompare(b.time)).map((r) => row(['reminders', r], r.repeat === 'daily' ? 'Every day' : r.date));
    return card('Reminders', `Reminders (${data.reminders.length})`, full ? null : btn('View all', () => go('Reminders')),
      ...(full ? [form('reminders')] : []), list(full ? rows : rows.slice(0, 3), 'No reminders yet.'), ...(full ? [] : [btn('Add reminder', () => go('Reminders'), 'pl-red')]));
  };

  const routineBlock = ([name, steps]) => {
    const done = data.log[name] || [], n = steps.filter((s) => done.includes(s)).length, pct = steps.length ? Math.round((n / steps.length) * 100) : 0;
    const ring = el('div', { className: 'pl-ring' }, el('b', { textContent: pct + '%' }), el('small', { textContent: `${n} of ${steps.length}` }));
    ring.style.setProperty('--p', pct);
    return el('div', { className: 'pl-routine' }, el('div', {}, el('h4', { textContent: name }),
      ...steps.map((s) => el('label', {}, el('input', { type: 'checkbox', checked: done.includes(s), onchange: () => call({ op: 'tick', name, text: s }) }), el('span', { textContent: s })))), ring);
  };

  const routineCard = (full) => {
    const all = Object.entries(data.routines);
    const name = el('input', { placeholder: 'Routine name', required: true }), steps = el('input', { placeholder: 'Steps, separated by commas', required: true });
    return card('Routine', 'Routine', full ? null : btn('Manage', () => go('Routine')),
      ...(all.length ? (full ? all : all.slice(0, 1)).map((r) => (full ? el('div', {}, routineBlock(r), btn('Delete routine', () => call({ op: 'unroutine', name: r[0] }))) : routineBlock(r))) : [el('p', { className: 'pl-empty', textContent: 'No routine yet.' })]),
      ...(full ? [el('form', { onsubmit: (e) => { e.preventDefault(); call({ op: 'routine', name: name.value, text: steps.value }); } }, name, steps, el('button', { className: 'pl-red', textContent: 'Save routine' }))] : []));
  };

  const timetableCard = (full) => {
    const of = (i) => data.classes.filter((c) => c.day === i && match(c)).sort((a, b) => a.time.localeCompare(b.time));
    const week = el('div', { className: 'pl-week' }, ...DAYS.map((d, i) => {
      const b = btn('', () => { pick = i; draw(); }, i === pick ? 'sel' : '');
      b.append(el('b', { textContent: d.slice(0, 3) }), el('small', { textContent: of(i).length || 'Free' }));
      return b;
    }));
    return card('Timetable', 'Class timetable', full ? null : btn('Add class', () => go('Timetable'), 'pl-red'), week,
      list(of(pick).map((c) => row(['classes', c])), `No classes on ${DAYS[pick]}.`), ...(full ? [form('classes')] : []));
  };

  const upcomingCard = () => {
    const rows = [];
    for (let n = 1; n <= 7; n++) {
      const d = new Date(); d.setDate(d.getDate() + n);
      for (const x of items(iso(d))) if (x[0] === 'events' || (x[0] === 'reminders' && x[1].repeat === 'once')) rows.push(row(x, d.toLocaleDateString([], { weekday: 'short', day: 'numeric' })));
    }
    return card('Calendar', 'Next 7 days', btn('Add event', () => go('Calendar')), list(rows, 'No events or one-time reminders coming up.'));
  };

  const views = {
    Today: () => [todayCard(), calendarCard(), reminderCard(), routineCard(), timetableCard(), upcomingCard()],
    Calendar: () => [calendarCard(), card('Today', new Date(day + 'T00:00').toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' }), null, list(items(day).map((x) => row(x)), 'Nothing on this day.'), form('events'))],
    Reminders: () => [reminderCard(true)],
    Routine: () => [routineCard(true)],
    Timetable: () => [timetableCard(true)],
  };

  function draw() {
    [...tabs.children].forEach((b, i) => b.classList.toggle('on', names[i] === tab));
    body.dataset.tab = tab;
    if (data) body.replaceChildren(...views[tab]());
  }
  // picks up what the agents add while the planner is open, without wiping a form you are typing in
  setInterval(() => { if (!box.hidden && !body.contains(document.activeElement)) call({ op: 'get' }); }, 5000);
  return {
    open: (name) => { if (name) tab = name; box.hidden = false; draw(); call({ op: 'get' }); },
    close: () => { box.hidden = true; },
  };
}
