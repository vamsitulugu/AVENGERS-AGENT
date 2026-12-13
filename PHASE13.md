# Phase 13 - clean chat panel (answers first, work folded away)

The chat panel now shows only your message, the hero's answer, permission questions and errors.
Everything else (tool lines, "[OK]", "Actions: 1 done", "Exact output", "Heard: ...", "(ignored ...)", speech timings) is folded into one
**"Show work . N actions"** line under your message. Click it to open the details, click again to close. Opening it stays open while new lines arrive.
Results of commands that have no hero answer (for example /help or a list) stay fully visible.

Also fixed in this phase (found in your screenshots)
* WhatsApp and email can now be started ONLY by a clear sentence ("whatsapp amma hi"), never chosen by the model. The model had invented
  the number +1234567890 and a message on its own (the Approve box stopped it).
* "search MrBeast in YouTube", "in the browser, search for X in YouTube", "youtube search X" now open the YouTube results directly.

Install: close the Lab, `git apply --ignore-whitespace phase13.patch` (or extract phase13_chat.zip into C:\Users\vamsi\avengers, Replace), start the Lab,
and press Ctrl+F5 once so the browser window loads the new panel files.
Tests: `python -m unittest tests.test_phase12 -v` and `node tests/lab_js/chatfold.test.mjs`
