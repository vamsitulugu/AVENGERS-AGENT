# Phase 38: approve by voice or by tap, progress and reactions, instant hero switching (mini window)

**Approve / deny, two ways, same result**
- The mini card shows the oldest waiting question with **Approve** and **Deny** buttons. Tapping them does the same as the lab's Approvals card.
- By voice (Talk mode on):
  - low-risk request (click, key press, typing): say **"yes"** or **"no"**;
  - risky request (commands, overwrites, moves, deletes, anything with a warning): say **"approve"** / **"yes approve"**, or **"no"**.
    A bare "yes" is not enough for these; the hero tells you to say "approve".
- The hero reads the request aloud first, then "Say yes or no" / "Say approve, or no".
- One answer = one question (the oldest, the one on the card). More waiting? He says how many.
- `AVENGERS_VOICE_APPROVE_RISKY=0` puts risky requests back on the screen only. `AVENGERS_VOICE_APPROVE=0` turns all voice approval off.

**Progress and reactions**
- A multi-step plan shows `STEP 2/4  task` and a progress bar under the name; other work shows a moving bar.
- When a plan finishes or fails, or a job of 3 s or more ends without the hero speaking, he reacts for about 3 s (happy or sad face, head, one gesture) and the card flashes green or red.

**Instant switching**
- While nothing is happening, the mini window loads the hero most likely to speak next (already picked, pinned, the previous one, else Captain America). Three heroes stay in memory.

Tests: `python -m unittest tests.test_lab_voice_control tests.test_voice_approve tests.test_interrupt` and `node tests/lab_js/minilogic.test.mjs`.
