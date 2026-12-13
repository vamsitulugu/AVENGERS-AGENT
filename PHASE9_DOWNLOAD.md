# Phase 9 fix: downloads are checked

- download_file now checks the first bytes against the file type (PK = zip, MZ = exe, %PDF = pdf ...). A web page saved as .zip is a FAILURE and nothing is kept.
- If a download page points at the real file with a "your download will start" redirect, it follows that (up to twice).
- File name comes from Content-Disposition, then the final URL, then the segment before a bare "/download", then the file's own bytes.
- A zip is opened once after download to make sure it is complete.
- The Brain's result text says "checked: it is a real zip file"; the prompt tells it to try another source (GitHub release asset) if the check fails.
- Made-up tool names like repo_browser.list_dir map to the real list_dir.
