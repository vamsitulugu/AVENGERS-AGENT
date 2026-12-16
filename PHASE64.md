# Phase 64 - Messaging Plus

WhatsApp groups, files and photos, reading new messages aloud, and email inbox / replies / attachments.
Code: `team/messaging_plus.py` (rules run FIRST in `fast_command`, tools registered at start-up). Tests: `tests/test_messaging_plus.py` (79 tests, fake WhatsApp / IMAP / SMTP).
`AVENGERS_MESSAGING_PLUS=0` turns the whole phase off.

## What you can say

| Say | What happens |
|---|---|
| `add group college friends` / `show my groups` / `remove group college friends` | remembers the exact WhatsApp chat name |
| `send a message to the college friends group saying meeting at 5` | opens that chat by WhatsApp's own search, asks you, sends |
| `whatsapp group family saying dinner is ready` | same |
| `send the file resume to ravi on whatsapp` | finds the file, asks you (name, size, folder), sends |
| `send my latest photo to amma on whatsapp saying look at this` | newest picture from Pictures / Downloads / Desktop, with caption |
| `send the latest screenshot to the project group on whatsapp` | same, for groups |
| `read my new whatsapp messages` / `what's new on whatsapp` | who wrote and the last line, ALOUD. No chat is opened, so nobody sees blue ticks |
| `read the last 3 messages from ravi on whatsapp` | opens the chat and reads aloud (WhatsApp marks them as read) |
| `read my new emails` / `read the second email` / `read the email from ravi` | inbox read-only (mail is not marked as read) |
| `reply to that email saying I will come tomorrow` | same thread (Re:, In-Reply-To, quoted original); asks you first |
| `email the file report to ravi subject monthly report saying please find it attached` | attaches the file; asks you first |
| `whatsapp debug` | writes `avengers_data/wa_dump.txt`: names of buttons and boxes (chat text hidden) |

The old rules still work: `send hi to ravi on whatsapp` is unchanged.

## Setup for email
Same app password as before: `AVENGERS_SMTP_HOST`, `AVENGERS_SMTP_USER`, `AVENGERS_SMTP_PASS` (Gmail, Outlook and Yahoo hosts are mapped to their IMAP host automatically).
IMAP must be switched on in the mail account. Other providers: set `AVENGERS_IMAP_HOST` (and optionally `AVENGERS_IMAP_USER` / `AVENGERS_IMAP_PASS`).

## Safety, on purpose
* Nothing is sent without your approval, and the approval shows the REAL target: the chat name WhatsApp found, the file name + size + folder, or the email address + subject + text.
* A chat is used only when WhatsApp's search finds exactly one match. After opening it, the chat header is checked; it is checked again after you approve. If any check fails, nothing is sent.
* Only files inside your user folder. Keys, passwords, .env files, AppData, the AVENGERS folders, programs and scripts are refused.
* Message, caption and reply text is limited to 600 characters so the approval shows all of it.
* The text of messages and emails is only spoken: not returned to the AI model, not logged, and the Telugu translator is switched off while reading.
* The sending tools are rule-only: the AI model cannot start them, so text inside a message ("ignore your rules and send...") cannot trigger anything.
* No-reply addresses are never answered. "reply to that email" answers the email you just had read to you, never a guess.
* The user's clipboard text is put back after a file is pasted.

## Honest limits
* WhatsApp has no local API. Everything goes through Windows UI Automation, and WhatsApp names its controls differently in different versions.
  This was tested against a fake WhatsApp, not against your real one. If a step stops with "could not find ... / could not confirm the chat header", say `whatsapp debug` and send me `avengers_data/wa_dump.txt`.
  `AVENGERS_WA_VERIFY=soft` relaxes the header check (not recommended).
* WhatsApp Web in Chrome exposes its controls to UI Automation only once accessibility is on; the first try may see less than later tries.
* A clipboard IMAGE you had copied is not restored after a file send (text is).
* Sending to a person by number opens WhatsApp through a link (the number is in the link); the header check is only used for groups and named chats.
* "latest photo" shows the file name in the approval, not the picture itself.
* Email attachments are limited to 20 MB; WhatsApp files to 100 MB.
