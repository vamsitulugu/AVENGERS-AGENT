# Phase 10: every action is checked, not trusted

After an action runs, the service looks at the outcome (computer_service/verify.py):
- fs_write: reads the file back and compares every byte.
- fs_move: new place exists AND the old one is gone.
- fs_copy: the copy exists and has the same file count and size as the original.
- download_file: file is on disk, size matches, and the bytes match the type (zip/exe/pdf ...).
- app_open (Windows): waits up to 8 s for a window with the app's name. If none appears the result says NOT CONFIRMED (a warning, not a failure, so the app is not opened twice).

A failed check turns the action into FAILED ("it ran, but the check failed: ..."), so the Brain tries another way.
Passing checks add proof to the result, e.g. "[checked: file is on disk and its 5 bytes match]".
The Brain prompt now says: only call a job done if the result shows a "checked:" proof.
A broken checker never breaks an action.
