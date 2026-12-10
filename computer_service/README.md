# AVENGERS Computer Service (Phase 2)

Local action service on `127.0.0.1:8766`. Start: `start_computer_service.bat` (or `python -m computer_service`).
The first start creates `~/avengers_data/service_token`; the agents read it from there. Nothing leaves your PC.

## One-time install (Windows)
    pip install playwright mss
    playwright install chromium

## Actions
| Action | Class | Rule |
|---|---|---|
| fs_list, fs_read, git_status, git_diff, system_status, screenshot, ui_list_windows, ui_inspect, browser_open/read/screenshot/close | read / browse | runs at once |
| fs_write, terminal_run, ui_click, browser_click, browser_type | write / exec / ui_input | waits for approve (backend-enforced) |
| dangerous shell patterns (rm -rf, Remove-Item -Recurse, format, shutdown, curl, force-push ...) | - | never runs |

Browser blocks file:, localhost and private-network addresses. Page text is returned as untrusted data.

## API (header `X-Avengers-Token`)
`POST /v1/action` · `GET /v1/approvals` · `POST /v1/approvals/{id}/approve|reject` · `POST /v1/stop` · `POST /v1/resume` ·
`GET /v1/events?since=N` · `WS /v1/stream` (first message `{"token": "..."}`) · `GET /v1/audit` · `GET /v1/health`

## In the agents
`avengers_core.py` adds these tools to the heroes (existing tools untouched). Set `AVENGERS_COMPUTER_TOOLS=0` to switch off.
Approval uses the same Yes/No dialog as before. Audit log: `~/avengers_data/service_audit.jsonl`.

Tests: `python -m unittest tests.test_computer_service -v`

## Phase 3 additions
- **Approvals panel** (right side of the desktop window): pending requests with Approve / Reject, running actions with Cancel,
  EMERGENCY STOP / RESUME, and an Audit button. A pop-up also appears for each new request.
- **Service starts with the window** (`computer_service/launcher.py`); no need to run `start_computer_service.bat` by hand.
- **run_powershell and write_file now execute inside the service** (never-list, approval, audit, emergency stop enforced by the backend).
  If the service is down they refuse. `AVENGERS_LEGACY_LOCAL=1` restores the old in-process versions.
- **Every other permission question** (close app, organise files, undo) also goes through the service gate: audited, visible in the panel,
  stopped by Emergency Stop. If the service is down they fall back to the old Yes/No dialog. `AVENGERS_GATE=0` turns the gate off.
- API: `GET /v1/state`, `GET /v1/actions/{id}/wait`, `POST /v1/actions/{id}/cancel`, `GET /v1/running`;
  approve/reject accept `?by=` (who decided, written to the audit log) and approve accepts `?wait=false`.
- Not covered by the service (still in-process, no approval needed): open_app, open_url/open_path, type_text (terminal windows already blocked), clipboard.

Tests: `python -m unittest tests.test_computer_service tests.test_computer_service_p3 -v`
