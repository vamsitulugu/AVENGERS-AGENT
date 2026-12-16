const el = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const btn = (text, onclick, className = '') => el('button', { type: 'button', textContent: text, onclick, className });
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];
const KIND = { reminders: 'Reminder', events: 'Event', classes: 'Class' };
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const weekday = (s) => (new Date(s + 'T00:00').getDay() + 6) % 7;

export function createPlanner() {
  let data, tab = 'Today', day = iso(new Date()), month = new Date();
  const body = el('div', { className: 'pl-body' }), note = el('p', { className: 'pl-note', role: 'status' });
  const tabs = el('div', { className: 'pl-tabs' }, ...['Today', 'Calendar', 'Reminders', 'Routine', 'Timetable'].map((n) => btn(n, () => { tab = n; note.textContent = ''; draw(); })));
  const box = el('div', { id: 'planner', hidden: true }, el('div', { className: 'pl-head' }, el('h2', { textContent: 'Planner' }), tabs, btn('Close', () => { box.hidden = true; })), note, body);
  document.body.append(box);
  for (const t of ['keydown', 'keyup']) box.addEventListener(t, (e) => { e.stopPropagation(); if (e.key === 'Escape') box.hidden = true; });

  const call = async (msg) => {
    try {
      const r = await (await fetch('/api/do/planner', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(msg) })).json();
      if (!r.ok) { note.textContent = r.error; return false; }
      data = r; note.textContent = ''; draw(); return true;
    } catch { note.textContent = 'Lab server offline.'; return false; }
  };

  const items = (date) => [
    ...data.reminders.filter((r) => (r.repeat === 'daily' ? date >= data.today : r.date === date)).map((r) => ['reminders', r]),
    ...data.events.filter((r) => r.date === date).map((r) => ['events', r]),
    ...data.classes.filter((r) => r.day === weekday(date)).map((r) => ['classes', r]),
  ].sort((a, b) => a[1].time.localeCompare(b[1].time));

  const row = ([kind, r], extra = '') => el('li', { className: kind }, el('time', { textContent: r.time }), el('span', { textContent: r.text }),
    el('small', { textContent: extra || KIND[kind] }), btn('Delete', () => call({ op: 'delete', kind, id: r.id })));
  const list = (rows, empty) => (rows.length ? el('ul', {}, ...rows) : el('p', { className: 'pl-empty', textContent: empty }));

  // one add form for all three kinds; fields: date, repeat or weekday depending on the kind
  const form = (kind) => {
    const text = el('input', { placeholder: KIND[kind] + ' name', maxLength: 200, required: true }), time = el('input', { type: 'time', required: true });
    const extra = kind === 'classes' ? el('select', {}, ...DAYS.map((d, i) => el('option', { value: i, textContent: d }))) : el('input', { type: 'date', value: day, required: true });
    const repeat = el('select', {}, el('option', { value: 'once', textContent: 'Once' }), el('option', { value: 'daily', textContent: 'Every day' }));
    return el('form', { onsubmit: (e) => { e.preventDefault(); call({ op: kind, text: text.value, time: time.value, date: extra.value, day: extra.value, repeat: repeat.value }); } },
      text, extra, time, ...(kind === 'reminders' ? [repeat] : []), el('button', { textContent: 'Add ' + KIND[kind].toLowerCase() }));
  };

  const views = {
    Today: () => {
      const now = new Date().toTimeString().slice(0, 5);
      const rows = items(data.today).map((x) => { const li = row(x); if (x[1].time < now) li.classList.add('past'); return li; });
      const at = items(data.today).filter((x) => x[1].time < now).length;
      if (rows.length) rows.splice(at, 0, el('li', { className: 'now', textContent: 'Now ' + now }));
      return [el('h3', { textContent: new Date().toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' }) }), list(rows, 'Nothing planned today. Add a reminder below.'), form('reminders')];
    },
    Calendar: () => {
      const y = month.getFullYear(), m = month.getMonth(), move = (n) => () => { month = new Date(y, m + n, 1); draw(); };
      const cells = DAYS.map((d) => el('b', { textContent: d.slice(0, 3) }));
      for (let i = 0; i < (new Date(y, m, 1).getDay() + 6) % 7; i++) cells.push(el('i'));
      for (let n = 1; n <= new Date(y, m + 1, 0).getDate(); n++) {
        const d = iso(new Date(y, m, n)), count = data.events.filter((e) => e.date === d).length;
        const c = btn(String(n), () => { day = d; draw(); }, [d === day && 'sel', d === data.today && 'today'].filter(Boolean).join(' '));
        if (count) c.append(el('em', { textContent: count + (count > 1 ? ' events' : ' event') }));
        cells.push(c);
      }
      return [el('div', { className: 'pl-month' }, btn('Previous', move(-1)), el('h3', { textContent: month.toLocaleDateString([], { month: 'long', year: 'numeric' }) }), btn('Next', move(1))),
        el('div', { className: 'pl-grid' }, ...cells), list(items(day).map((x) => row(x)), 'Nothing on this day.'), form('events')];
    },
    Reminders: () => [form('reminders'), list(data.reminders.map((r) => row(['reminders', r], r.repeat === 'daily' ? 'Every day' : r.date)), 'No reminders yet.')],
    Routine: () => {
      const cards = Object.entries(data.routines).map(([name, steps]) => {
        const done = data.log[name] || [];
        return el('section', {}, el('h3', { textContent: `${name} (${steps.filter((s) => done.includes(s)).length} of ${steps.length} done)` }),
          ...steps.map((s) => el('label', {}, el('input', { type: 'checkbox', checked: done.includes(s), onchange: () => call({ op: 'tick', name, text: s }) }), s)),
          btn('Delete routine', () => call({ op: 'unroutine', name })));
      });
      const name = el('input', { placeholder: 'Routine name, e.g. morning', required: true }), steps = el('input', { placeholder: 'Steps, separated by commas', required: true });
      return [el('div', { className: 'pl-cards' }, ...cards), el('form', { onsubmit: (e) => { e.preventDefault(); call({ op: 'routine', name: name.value, text: steps.value }); } }, name, steps, el('button', { textContent: 'Save routine' }))];
    },
    Timetable: () => [el('div', { className: 'pl-week' }, ...DAYS.map((d, i) => el('section', { className: i === weekday(data.today) ? 'today' : '' }, el('h3', { textContent: d.slice(0, 3) }),
      list(data.classes.filter((c) => c.day === i).sort((a, b) => a.time.localeCompare(b.time)).map((c) => row(['classes', c])), 'Free')))), form('classes')],
  };

  function draw() {
    for (const b of tabs.children) b.classList.toggle('on', b.textContent === tab);
    if (data) body.replaceChildren(...views[tab]());
  }
  return () => { box.hidden = false; draw(); call({ op: 'get' }); };
}
