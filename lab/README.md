# AVENGERS LAB (Phase 1 + live status)

Run: `start_avengers_lab.bat` or `python avengers_lab.py` (standard library only). Or press **3D Lab** in `avengers_gui.py`.

## What you see
Hall with ceiling truss, columns, wall displays, 12 server racks, research consoles and the central command platform.
The five characters stand in the middle of the platform in an equally spaced lineup, all facing the viewer, each with a live glass screen behind and above them.

## Live status (new)
`avengers_gui.py` forwards the same events it already uses for its agent cards (`lab_bridge.send`) to the lab server,
which exposes them at `GET /api/state`. The lab polls that every 0.6 s and shows:
* a live glass screen behind each character (name, status, current tool, plan step, own log),
* a glowing pad and a core ring on the command platform in the active agent's colour, plus a tinted hologram,
* a small HUD (top right) with the plan progress and last events. Press **H** to hide it.

If the desktop window is not running the lab simply shows STANDBY / LINK OFFLINE. `avengers_core.py` is not modified.
Only the local desktop window can post events (loopback only, Host checked, requests with a browser `Origin` are refused).

## In-world live displays and extras (new)
* The centre back-wall screen is now the **AVENGERS CORE board** (all five agents, plan steps and progress, last events) as in the screens behind each character. Same `/api/state` data, redrawn only when it changes.
* Four **research / analysis consoles** with a computing cabinet and a holographic data panel fill the southern half of the hall.

## Controls
Drag = rotate, wheel = zoom, right-drag = pan, **W/A/S/D or arrows** = walk, **click a character or the platform** = fly there, **5-9** = the five characters, **T** = whole team, **1-4** = shots, **R** = reset, **H** = HUD, **Q** = cycle quality.
The lab steps quality down automatically if the frame rate stays below 40 FPS; open `http://127.0.0.1:8765/?q=3` to force a level (0 best, 4 lowest).

## For later phases
`window.AvengersLab.live.onChange((state, online) => ...)` fires whenever the agent state changes, and `live.state` holds the latest snapshot
(`active`, `status`, `detail`, `plan`, `agents`, `log`). Characters can subscribe to this without touching the backend.

## Tests
`python -m unittest tests.test_avengers_lab_bridge`

## Character avatars (Phase 2)
Put the five `.glb` files in `5_characters-Avatars/` (repo root). `avengers_lab.py` serves that folder read-only at `/avatars/`; files are matched by name (iron, captain/america, spider, hulk, widow/natasha), so the exact file names do not matter.
Each model is scaled to a heroic height and stands at its slot in the lineup. Characters never walk: when a task goes to an agent the **camera flies to that character and stays on them** (no return to the wide shot) until the next task is assigned; their floor ring and a light beam show who is working. If the model has an idle/stand/breathing animation it plays; otherwise it breathes slightly. Click a character to fly to them.
Retune the formation (spacing, curve, screen height and size) in the `TEAM` block at the top of `lab/js/command.js`; camera distances are in `addCharacterViews` in `lab/js/interact.js`.
Laptop budget: textures are capped at 1024 px, only models under 150k triangles cast shadows, models are loaded one after another with a progress note, and the console prints each model's triangle count.
Tuning without code: `http://127.0.0.1:8765/?yaw=ironman:180,hulk:90` turns a model that faces the wrong way, `?h=hulk:2.8` sets a height in metres (ids: ironman, captain, spiderman, hulk, blackwidow). Defaults live in `CONFIG` in `lab/js/avatars.js`.
The models are third-party Marvel assets: keep them out of the public repo (`5_characters-Avatars/` is in `.gitignore`).
`window.AvengersLab.avatars.by.<id>` exposes `holder`, `root` and `mixer` for the later animation and speech phases.
