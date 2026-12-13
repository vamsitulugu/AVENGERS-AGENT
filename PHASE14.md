# Phase 14 - closing the Lab window closes everything

Before: closing the lab window only closed the screen. `avengers_lab.py` kept running in the background, so the microphone
kept listening and the heroes kept speaking and working.

Now the lab behaves like a normal app:
* The lab page sends a heartbeat every 3 s and a goodbye when its window closes.
* 8 s after the goodbye, if no lab window is on screen (a refresh comes straight back, a minimised window still counts) the app quits:
  microphone stopped, voice silenced (sounddevice, the PowerShell players, the Windows voice), computer service stopped, process ends.
* If the window crashes or is killed without a goodbye, the app notices after 150 s with no heartbeat and no lab window.
* If no window ever opens, the app quits after 120 s.
* Ctrl+C in the terminal does the same clean shutdown.
* Minimising the lab keeps the agent listening, as before. Only closing the window stops it.
* Ollama is left running (it may be used by other things and frees the GPU by itself after a few minutes idle).

Files: avengers_lab.py (Life watcher), lab/js/main.js (heartbeat + goodbye), lab_backend.py (stop() silences mic and voice),
avengers_voice.py (shutdown()).

Install: close the Lab, `git apply --ignore-whitespace phase14.patch`, start the Lab, press Ctrl+F5 once.
Tests: `python -m unittest tests.test_avengers_lab_lifecycle -v`
