// Shared layout constants (metres, in the platform's frame).
// GAP = how far the whole team circle is pulled back from its ORIGINAL radius of 6.6 m. 0 = every hero stands exactly where he always stood.
export const GAP = 0;
export const BACK = { ironman: 0, captain: 0, spiderman: 0, hulk: 0, blackwidow: 0 };
// REACH = how far each touch screen stands from its hero, as a share of his arm length (0.90 = elbows clearly bent, 0.97 = nearly straight).
export const REACH = 0.95;
// The touch screens never stand further out than this radius (the glass panels on the desk stand at 8.5), so they do not run into the panels.
export const MAX_SCREEN_R = 8.15;
// The round desk (must match command.js): the stand of a screen sits on the desk top when the screen is over the desk, otherwise on the platform floor.
export const DESK = { inner: 7.4, outer: 8.6, top: 1.4, floor: 0.37 };
