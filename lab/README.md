# AVENGERS LAB (Phase 1 + live status)

Run: `start_avengers_lab.bat` or `python avengers_lab.py` (standard library only). Or press **3D Lab** in `avengers_gui.py`.

## What you see
Hall with ceiling truss, columns, wall displays, 5 workstations, 12 server racks and the central command platform.
No characters yet: the five pads on the platform and the anchors in `window.AvengersLab.anchors` are reserved for them.

## Live status (new)
`avengers_gui.py` forwards the same events it already uses for its agent cards (`lab_bridge.send`) to the lab server,
which exposes them at `GET /api/state`. The lab polls that every 0.6 s and shows:
* a status plate and glowing bar above each workstation (agent name, thinking / using a tool, plan step),
* a glowing pad and a core ring on the command platform in the active agent's colour, plus a tinted hologram,
* a small HUD (top right) with the plan progress and last events. Press **H** to hide it.

If the desktop window is not running the lab simply shows STANDBY / LINK OFFLINE. `avengers_core.py` is not modified.
Only the local desktop window can post events (loopback only, Host checked, requests with a browser `Origin` are refused).

## In-world live displays and extras (new)
* The centre back-wall screen is now the **AVENGERS CORE board** (all five agents, plan steps and progress, last events) and each workstation's curved monitor is that agent's **console**. Same `/api/state` data, redrawn only when it changes.
* Four **research / analysis consoles** with a computing cabinet and a holographic data panel fill the southern half of the hall.

## Controls
Drag = rotate, wheel = zoom, right-drag = pan, **W/A/S/D or arrows** = walk, **click a workstation or the platform** = fly there, **5-9** = the five workstations, **1-4** = shots, **R** = reset, **H** = HUD, **Q** = cycle quality.
The lab steps quality down automatically if the frame rate stays below 40 FPS; open `http://127.0.0.1:8765/?q=3` to force a level (0 best, 4 lowest).

## For later phases
`window.AvengersLab.live.onChange((state, online) => ...)` fires whenever the agent state changes, and `live.state` holds the latest snapshot
(`active`, `status`, `detail`, `plan`, `agents`, `log`). Characters can subscribe to this without touching the backend.

## Tests
`python -m unittest tests.test_avengers_lab_bridge`
