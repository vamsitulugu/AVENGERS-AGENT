// Chat folding (phase 13): the panel shows only the ANSWERS. Searches, tool lines, "[OK]" lines, "Heard: ..." and "(ignored ...)" lines are
// folded into one "Show work" block per request, closed by default (like Claude). Pure functions, no DOM, so they are unit-tested.
const MAIN_KINDS = new Set(['you', 'agent', 'perm', 'bad']);              // always visible
const isSays = (r) => /^\[[^\]]+ says\]/.test(r.text);                    // the spoken reply: "[Hulk says] Hello boss!"
const isHeard = (r) => r.kind === 'plain' && /^Heard:/.test(r.text.trim());
const NOISE = /^(Actions:|Heard:|Exact output|\(|.*\(you called)/;         // plain lines that are never an answer
export const isReply = (r) => r.kind === 'agent' || isSays(r);

// rows: [{id, kind, text}] in order  ->  [{head:[row], details:[row], body:[row]}], one entry per request
export function foldTurns(rows) {
  const turns = [];
  let cur = null;
  for (const r of rows) {
    const heardOnly = cur && cur.all.length > 0 && cur.all.every(isHeard);
    if (!cur || (r.kind === 'you' && !heardOnly) || isHeard(r)) { cur = { all: [] }; turns.push(cur); }
    cur.all.push(r);
  }
  return turns.map((t) => {
    const hasReply = t.all.some(isReply), head = [], details = [], body = [];
    for (const r of t.all) {
      if (r.kind === 'you') head.push(r);
      else if (MAIN_KINDS.has(r.kind) || isSays(r)) body.push(r);
      // no answer line at all (a /help or a list result): its plain lines ARE the answer, so they stay visible
      else if (r.kind === 'plain' && !hasReply && !NOISE.test(r.text.trim())) body.push(r);
      else details.push(r);
    }
    return { key: t.all[0].id, head, details, body };
  });
}

export function foldLabel(details) {
  const acts = details.filter((r) => r.kind === 'ok' || r.kind === 'bad').length;
  return acts ? `Show work · ${acts} action${acts > 1 ? 's' : ''}` : `Show details · ${details.length} line${details.length > 1 ? 's' : ''}`;
}
