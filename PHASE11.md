# Phase 11 - talk to the agent while it works (interruptible Talk mode + voice approvals)

## What you can now say
| While... | Say | What happens |
|---|---|---|
| a hero is speaking | just start talking | he stops, your sentence is heard (needs the echo canceller to have learned the room, see below) |
| a job is running | "stop" / "cancel" / "wait" / "never mind" | speech stops, the job stops at its next step, the queue is emptied |
| a job is running | "no, I meant open notepad" | the current job is dropped and the new sentence runs at once |
| any time | "emergency stop" / "stop everything" | the computer service kill switch is engaged. **Resume is still a button on screen, on purpose.** |
| a permission popup is open | "yes" / "go ahead" / "approve" | approves it, **only if it is low-risk** (see below) |
| a permission popup is open | "no" / "deny" / "stop" | refuses it (works for ANY popup; "stop" also drops the job) |

"stop" and corrections follow the same rule as every command: say "Hey Avengers" / a hero's name first, or be inside the 60 s awake window.
"yes/no" to a waiting popup and "emergency stop" need no wake word.

## Voice approval policy (unchanged from phase 7, now also in the Lab window)
Only low-risk requests can be **approved** by voice: "Click control ...", "Press ... in ...", "Type N characters", "Turn the camera on",
with no warning text and no warning tags. Shell commands, file overwrites/moves, deletes, closing all windows and anything with a
warning must still be approved with the Approve button. If exactly one question is waiting, voice answers it; if several are
waiting, the hero says to use the screen. Every voice decision is written to `avengers.log` ("[voice approval] ...") and to the chat.
`AVENGERS_VOICE_APPROVE=0` turns voice approval off.

## How the "listen while speaking" part works
* `voice_engine.EchoCanceller` - a partitioned-block frequency-domain adaptive filter (the speakerphone technique). The exact audio
  a hero plays (`avengers_voice._play_direct`) is fed to it as the reference; it learns the speaker-to-mic path (up to ~480 ms) and
  subtracts it. Double-talk detection freezes learning while you speak so your voice is not learned as echo.
* Until it has learned your room (about 8 dB of reduction, roughly 1-2 s of hero speech after start) the mic stays muted while a hero
  speaks, exactly like phase 10. After that, a rise of the cleaned signal above the leftover-echo baseline for 0.32 s counts as you
  talking over him.
* Text guard (`team/interrupt.py: is_echo`): a phrase of 3+ words that matches something a hero said in the last 30 s is dropped.
* The Brain, specialist and plan loops check `team.interrupt.CANCEL` between steps.

## Settings (environment variables)
`AVENGERS_AEC=0` canceller off (back to phase 10 behaviour) | `AVENGERS_AEC_BARGE_LEVEL=0.02` raise it if heroes get cut off by
their own echo, lower it if talking over them is missed | `AVENGERS_BARGE_IN=1` old loudness-only barge-in (headphones).

## Limits (be aware)
* Built and tested with simulated rooms and fake devices (34 new tests). **Not yet tried on a real mic + speakers.**
* Only works for voices played through the direct Python player (the normal path). With the PowerShell or plain Windows voice
  fallback there is no reference, so the mic stays muted while that voice speaks (stop/yes/no still work after it finishes).
* "Stop" is cooperative: it is checked between steps. One long tool call (for example a big download) finishes first unless it is a
  computer-service command, which is cancelled directly.

## Install
Close the Lab, run stop_computer_service.bat, extract phase11_voice.zip into C:\Users\vamsi\avengers (Replace), start the Lab.
It does not touch brain_api.json. Tests: `python -m unittest tests.test_interrupt tests.test_echo_canceller tests.test_lab_voice_control -v`
