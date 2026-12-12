// Shared layout constants (metres, in the platform's frame).
// GAP = how far the whole team is pulled BACK (towards the middle of the platform) from the original radius of 6.6 m. Bigger = heroes further from the desk and screens.
export const GAP = 0.8;
export const BACK = { ironman: 0, captain: 0, spiderman: 0, hulk: 0.84, blackwidow: 0 };
// SCREEN_R = the fixed distance of every touch screen from the middle of the platform (the desk runs from 6.5 to 8.6). Bigger = screens further from the heroes.
// It does not depend on the characters at all. The hands reach towards it as far as the arms go.
export const SCREEN_R = 7.7;
// The round desk (must match command.js; its inner edge was moved in from 7.4 to 6.5 so the touch screens stand above it): the stand of a screen sits on the desk top when the screen is over the desk, otherwise on the platform floor.
export const DESK = { inner: 6.5, outer: 8.6, top: 1.4, floor: 0.37 };
