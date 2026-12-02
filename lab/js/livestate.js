// Pure helpers (no THREE, no DOM): turn the /api/state snapshot into what each part of the lab should show.
export const AGENT_META = {
  ironman: { label: 'IRON_MAN', name: 'IRON MAN', color: 0xf85149 },
  captain: { label: 'CAPTAIN', name: 'CAPTAIN AMERICA', color: 0x58a6ff },
  spiderman: { label: 'SPIDER_MAN', name: 'SPIDER-MAN', color: 0xff7bd5 },
  hulk: { label: 'HULK', name: 'HULK', color: 0x3fb950 },
  blackwidow: { label: 'BLACK_WIDOW', name: 'BLACK WIDOW', color: 0xe3b341 },
};
export const CORE_COLOR = 0x2fd6ff;
export const IDLE_COLOR = 0x2b5566;
export const IDS = Object.keys(AGENT_META);
const LEVEL = { idle: 0, picked: 1, thinking: 1, working: 2 };
export const EMPTY = { seq: 0, active: null, status: 'idle', detail: '', plan: null, agents: {}, log: [] };

// level: 0 idle, 1 chosen/thinking, 2 using a tool
export function stationView(state, id) {
  const m = AGENT_META[id], a = (state.agents || {})[m.label] || { status: 'idle', detail: '' };
  const level = LEVEL[a.status] ?? 0;
  const p = state.plan && state.plan.state === 'running' && state.active === m.label ? state.plan : null;
  return { name: m.name, status: level ? a.status.toUpperCase() : 'STANDBY', detail: level ? a.detail : '',
    step: p ? `STEP ${p.index}/${p.total}` : '', color: level ? m.color : IDLE_COLOR, level };
}
export function coreView(state, online) {
  if (!online) return { title: 'AVENGERS CORE', sub: 'LINK OFFLINE', color: 0x884444, level: 0, progress: null, planText: '' };
  const meta = Object.values(AGENT_META).find((x) => x.label === state.active);
  const level = LEVEL[state.status] ?? 0, p = state.plan;
  const progress = p && p.total ? Math.min(1, (p.state === 'done' ? p.total : Math.max(0, p.index - (state.status === 'idle' ? 0 : 1))) / p.total) : null;
  const planText = !p ? '' : p.state === 'done' ? `PLAN COMPLETE (${p.total} steps)` : p.state === 'failed' ? 'PLAN STOPPED: A STEP FAILED'
    : p.state === 'running' ? `STEP ${p.index}/${p.total}  ${p.task || ''}` : `PLAN: ${p.total} STEPS`;
  return { title: state.active ? (meta ? meta.name : 'CORE ROUTER') : 'AVENGERS CORE', sub: level ? `${state.status.toUpperCase()}${state.detail ? ' - ' + state.detail : ''}` : 'ALL SYSTEMS NOMINAL',
    color: level ? (meta ? meta.color : CORE_COLOR) : CORE_COLOR, level, progress, planText };
}
