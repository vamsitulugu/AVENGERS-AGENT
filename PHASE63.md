# Phase 63 - VOICE EDIT (dictation, select / replace / delete, read aloud, tabs, click by name)

Say it in any app. The keys go to the window you were just working in (never to AVENGERS itself, never to a terminal or admin tool).

| You say | What happens |
|---|---|
| `dictate hello comma how are you question mark` | types `Hello, how are you?` |
| `start dictation` ... `stop dictation` | everything you say is typed (only edit commands and "stop dictation" are understood meanwhile) |
| `scratch that` | removes exactly what was last dictated (repeat to go back further) |
| `select the last line` / `last 2 lines` / `first line` / `this line` / `select all` / `select the last 3 words` | selects, then **reads the selection back** to you |
| `delete that` | deletes only when something is selected |
| `delete the last 2 words` / `delete this line` | does it and says what was removed |
| `replace colour with color` | plain-text editors (Notepad, VS Code, Notepad++, Sublime...): whole document, whole words, case kept, **checked afterwards**. Other apps: only inside your selection |
| `undo` `redo` `copy that` `cut that` `paste` `save` `new line` `new paragraph` `make that bold` | the normal shortcuts |
| `go to the end of the document` / `go to the start of the line` / `move down 3 lines` / `move left 2 words` | caret movement |
| `next tab` `previous tab` `go to tab 3` `new tab` `reopen tab` `reload the page` `go back` `scroll down` | browser / tabbed apps |
| `click the Save button` / `what can I click` | finds the control by name with Windows UI Automation. Delete, pay, send, buy, install, format... ask your approval first |
| `read this document aloud` / `read the selection aloud` / `stop reading` | reads in short parts so "stop" works within a sentence |

Spoken punctuation: comma, full stop, question mark, exclamation mark, colon, semicolon, new line, new paragraph, open/close bracket, open/close quote, hyphen, at sign.
`literally comma` types the word. `capital sarah` types Sarah. ("period" and "dot" are normal words on purpose.)

## Safety rules
- If AVENGERS (mini hero / lab) is in front, the nearest normal window behind it is brought forward and **checked**; if Windows refuses, no key is sent.
- Selecting commands read the selection back through the clipboard and restore your clipboard (text only).
- Rich editors (Word, browsers): `replace` never guesses; select first.
- Turn off: `AVENGERS_VOICE_EDIT=0`. Dictation punctuation words off: `AVENGERS_DICTATE_PUNCT=0`. No clipboard reads: `AVENGERS_EDIT_CLIP=0`.

## Known limits (honest list)
- "Line" means the visual line when a program wraps long lines.
- Clipboard images are not preserved during a selection check (text is).
- Dictation does not yet handle apps that block simulated keys (some games, elevated windows).
- Not tested on your real screen yet: 39 tests use a fake editor. First real run: Notepad, then Word, then Chrome.

Tests: `python -m unittest tests.test_voice_edit -v`
