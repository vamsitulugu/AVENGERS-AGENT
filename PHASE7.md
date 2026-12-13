# Phase 7: hands, eyes, autonomy, a faster brain

## Install (Windows, once)
```
pip install pyautogui mss pillow uiautomation requests
.\install_brain.ps1          # pulls qwen3 4B-instruct + qwen2.5vl:3b, creates 'avengers-brain'
python bench_brain.py qwen-ufo avengers-brain     # compare the old and new brain on YOUR laptop
setx AVENGERS_MODEL avengers-brain                # only if the new one wins (back: setx AVENGERS_MODEL qwen-ufo)
```
Restart Ollama after the script (it sets flash attention + a q8 KV cache for the 6 GB card). Start the service with
`start_computer_service.bat`, then `start_avengers.bat` as usual.

## What you can now say
| Say | What happens |
|---|---|
| open WhatsApp / Spotify / visual studio code / any app | opens it from the Start menu (shells and admin tools are refused; two close matches = it asks which) |
| save this, copy that, paste, undo, new tab, close tab, refresh, switch window, show desktop | presses the key combination (asks first) |
| press control shift S | any normal key combination (Win-key shortcuts, Ctrl+Alt+Del, Ctrl+Shift+Esc are never sent) |
| scroll down / scroll up a lot / scroll to the bottom | scrolls the window in front |
| pause, resume, next song, previous song, stop the music, volume up/down, mute | media keys, no question asked |
| what's on my screen / look at my screen | local vision model describes it; nothing is saved or sent out |
| take over for 15 minutes / stop autonomy | autonomy session (below) |

Typing: Telugu and other non-English text is pasted through the clipboard (your clipboard is restored afterwards).

## Autonomy session
"Take over for 20 minutes" lets the agent press keys, type and click WITHOUT asking, for at most 60 minutes. It never covers
shell commands, file writes or moves, or anything on the never-list. Risky keys (delete, close tab/window) still ask. Typing and
keys are refused in PowerShell, cmd, Task Manager, Registry Editor, Windows Security, and so on. Emergency Stop ends it at once.
Every auto-approved action is in the audit log as `by: session:<id>`.

## Voice approval
In voice mode, a low-risk question (click a control, press a key, type text, turn on the camera) is asked out loud and answered
with "yes" or "no". Anything unclear is never a yes. Shell commands, file changes and anything with a warning still need the
keyboard. Turn off with `AVENGERS_VOICE_APPROVE=0`.

## Safety design
The model can NOT call keys, typing, scrolling, media or autonomy. Only strict voice rules written from your own words can, so
text on a web page or on the screen cannot trigger them. The screen model is told screen text is data, not instructions.

## Tests
`python -m unittest tests.test_hands_p7 tests.test_voice_approve tests.test_bench_brain tests.test_computer_service tests.test_computer_service_p3 -v`

## Brain mode (general agent)
A command that no strict rule understands now goes to ONE agent that can use many tools, one step at a time: it picks a tool,
reads the real result, picks the next step, tries another way if something fails, and answers. It starts with a small tool set
that fits the words you said and can load more (`more_tools`: files, organize, dev, apps, web, notes, system, study, life, camera).
It stops after 12 steps or 3 failures in a row and tells you honestly what went wrong. Keys, typing and autonomy are never given to it.
Switch off: `AVENGERS_BRAIN=0`. Use a different model only for this loop: `AVENGERS_BRAIN_MODEL=<ollama model>`.

Test 48 differently worded commands at once:  `python bench_brain.py --brain avengers-brain`  (misses are saved in brain_failures.txt)
