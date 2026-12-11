// Shared layout constants.
// GAP = how far (metres) the whole team circle is pulled back from the desk, to make room for the touch screens. The desk and the glass panels stay where they were.
// BACK = optional extra step back for one hero (his touch screen moves with him).
// The distance between a hero and his touch screen is NOT set here: anim.js works it out from that model's own arm length (see REACH in anim.js).
export const GAP = 0.8;
export const BACK = { ironman: 0, captain: 0, spiderman: 0, hulk: 0, blackwidow: 0 };
