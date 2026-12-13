# Phase 8: the "do anything" brain

## Why it kept saying "I can't"
The Brain only had a fixed list of ready-made tools (open app, find file, read file ...). A job outside that list had no tool, so it
answered "I can't". Each time we added one more tool for one more job, and the next job failed again. Phase 8 removes the cause.

## What changed
| Part | Before | Now |
|---|---|---|
| Unknown job | "I can't, no tool" | writes a short Python script (`run_python`) or PowerShell command, runs it, reads the real error, fixes it, tries again |
| Always-on toolbox | 7 tools + groups | also `run_python`, `terminal_run`, `download_file`, `fetch_page`, `read_file`, `write_file`, `list_dir` |
| Gives up | said no, or stopped after 3 failures | a "no" from the model on a job is pushed back twice; after 3 failures it must try a DIFFERENT way; stops after 5 and explains what it tried |
| Router guessed "chat" | "I can't act in this mode" | requests like make / download / convert / zip / find go to the Brain anyway |
| Steps | 12 | 20 (`AVENGERS_BRAIN_STEPS`) |
| Small context | long jobs overflowed the 4B model | old tool results are shortened, long errors keep their END (the real error) |
| Memory of jobs | none | a script that worked is saved as a recipe and shown next time as a starting point |

## Install
Copy everything from the zip into `C:\Users\vamsi\avengers` (choose Replace). Restart `start_computer_service.bat`, then the Avengers Lab.
Nothing new to pip install (downloads use the standard library). Then run the tests:
```
python -m unittest tests.test_power_p8 tests.test_brain_mode tests.test_hands_p7 tests.test_computer_service tests.test_computer_service_p3 -v
```

## What you can say
| Say | What happens |
|---|---|
| any job: "make a PDF from the photos in my Pictures folder", "download <link>", "zip my project", "how many files are in Downloads" | the Brain picks tools or writes a script; you see the code and say yes/no |
| **full control for 30 minutes** (also: jarvis mode, builder mode, take full control, full power) | for up to 60 minutes it runs code, commands, file creation, downloads, clicks and typing WITHOUT asking |
| **stop full control** (also: jarvis mode off, builder mode off) | back to asking every time. Emergency Stop ends it at once |
| take over for 20 minutes / stop autonomy | the old session: keys, typing, clicks only (unchanged) |

## What still asks, even in full control
Deleting anything, installing software, starting other programs, changing settings or the registry, sending data out of the laptop,
overwriting an existing file, writing program or script files (.bat .ps1 .exe ...), writing into a Startup folder, downloading a program,
and writing inside the agent's own code folder. Those show a WARNING line in the question.

## What never runs, even if you say yes
Formatting or partitioning disks, boot settings, shutdown/restart, deleting registry keys, creating users, wiping your home folder or a
whole drive, Win+R / Win+X / Ctrl+Alt+Del / Ctrl+Shift+Esc, and typing into PowerShell, cmd, Task Manager and security windows.

## Safety design (be honest about the limits)
- Only a strict voice rule written from YOUR words can start full control. The model can not call it, so text on a web page or on the
  screen can not switch it on. It also can not be started by the old autonomy route: the service needs `builder: true`.
- Every script is saved in `avengers_data\scripts` before it runs, and every decision is in `avengers_data\service_audit.jsonl`.
- **A Python script can do anything Python can.** The never-list and risk tags for scripts catch the usual ways, but they are a speed
  bump, not a sandbox (for example a script that builds a command from pieces is not caught). Your real protection is: approval by
  default, the short timed full-control session, the audit trail, and Emergency Stop. Do not leave full control on while you are away.
- Downloads: http/https only, no private/local addresses (also checked on every redirect), 500 MB cap (`AVENGERS_MAX_DOWNLOAD_MB`),
  never overwrites (a second copy becomes `name (1).ext`).
- Recipes are hints only. They are shown to the Brain as old data, never run by themselves, and still go through the same approvals.
  Recipes live in `avengers_data\recipes.json`; delete that file to make the Brain forget them.

## Limits you will still hit
- The Brain is only as good as the model that writes the code. The 4B model (`avengers-brain`) writes simple scripts well and is fast on
  your 6 GB card, but it will get harder jobs wrong sometimes. It now retries with the real error text. A bigger model writes better
  code but is slower on 6 GB (see the note in `Modelfile.qwen3`). Try one only for the Brain with `AVENGERS_BRAIN_MODEL=<model>` and
  compare using `python bench_brain.py --brain <model>`.
- It still tells you plainly when a safety rule stopped something, when you said no, or after 5 failed tries (with what it tried).
- Jobs that need a login or an account it does not have (for example sending a message from an app you are signed out of) still need you.
