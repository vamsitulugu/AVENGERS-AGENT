# Phase 12 - screen eyes, WhatsApp / email, media, phone remote

## What you can now say
| Say | What happens |
|---|---|
| "read my screen" | OCR reads the text on screen (local, nothing saved) |
| "copy text from screen" | the screen text goes to the clipboard |
| "explain this error" / "summarize this page" / "on my screen, what is the total?" | OCR + your local model answer in a few sentences |
| "add contact amma 9876543210" / "show contacts" / "remove contact amma" | contacts in `~/avengers_data/contacts.json` |
| "whatsapp amma hi, I will be late" / "amma ki whatsapp lo hi ani pampu" | **Approve button** on the Lab, then WhatsApp opens with the text typed in; you press Enter |
| "email ravi@x.in subject stock saying send the bill" | **Approve button**, then your mail app opens ready (or sends directly if SMTP is set) |
| "play Butta Bomma" / "play Believer on spotify" | opens the first YouTube result (starts playing) / Spotify search |
| "set volume to 40" / "what is the volume" / "brightness 60" | exact volume (reads the real level if `pycaw` is installed) / laptop brightness |

Pause, next, previous, mute and volume up/down already worked and are unchanged.

## One-time installs (optional but recommended)
* Screen reading: `pip install rapidocr-onnxruntime` (best), or Tesseract + `pip install pytesseract`. With neither, the local screen vision model is used.
* Exact volume read-back: `pip install pycaw comtypes`

## Settings (environment variables)
`AVENGERS_SCREEN_EYES=0`, `AVENGERS_MEDIA=0`, `AVENGERS_MESSAGING=0` turn each module off.
`AVENGERS_COUNTRY_CODE=91` default for 10-digit numbers.
`AVENGERS_WA_AUTOSEND=1` lets the agent press Enter in WhatsApp, only if WhatsApp is the window in front (default: you press Enter).
`AVENGERS_SMTP_HOST`, `AVENGERS_SMTP_USER`, `AVENGERS_SMTP_PASS` (use an app password), `AVENGERS_SMTP_PORT=587` for direct email.

## Phone remote (off by default)
`$env:AVENGERS_PHONE="1"; .\start_avengers_lab.bat` prints `PHONE REMOTE http://192.168.x.x:8766/?t=...`. Open it on your phone (same Wi-Fi).
Type or use the keyboard's mic button. The phone only sends text; Approve / Deny stays on the laptop. Only home-network addresses are accepted,
a random token is required, 8 wrong tries lock that address for 5 minutes. The link is plain http on your Wi-Fi, so use it only on a network you trust.
Delete `~/avengers_data/phone_token.txt` to get a new secret.

## Safety rules kept
* WhatsApp and email are never sent without the Approve button (voice "yes" is not accepted for them).
* Screen text is treated as data: the model is told never to follow instructions found on the screen.

## Limits
Built and tested with fake screens, fake web pages and fake keyboards (21 new tests). **Not yet tried on your Windows laptop.**
Playing the first YouTube result depends on YouTube's page layout; if it changes, the search page opens instead.

## Install
Close the Lab, run stop_computer_service.bat, then either `git apply --ignore-whitespace phase12.patch`, or extract phase12_features.zip into
C:\Users\vamsi\avengers (Replace). Tests: `python -m unittest tests.test_phase12 -v` (or `python run_tests.py`).
