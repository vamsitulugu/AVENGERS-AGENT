// Shared layout constant (used by command.js and anim.js so the keyboard and the hands always agree).
// GAP = extra distance in metres between each character and its keyboard stand / desk / glass screen.
// The characters step back by this much; the desk, keyboards and screens stay exactly where they were,
// so the arms reach out further instead of being bent against the console. Raise it for more room (0.6 = a lot), 0 = old layout.
export const GAP = 0.45;
// Extra step back (metres) for individual heroes, on top of GAP. The hero + his floor ring slide back; the keyboard, stand, desk and screen do not move.
export const BACK = { ironman: 0, captain: 0, spiderman: 0, hulk: 0.2, blackwidow: 0 };
