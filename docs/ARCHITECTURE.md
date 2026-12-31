# Architecture

`woban` is a local-first Python package (`src/woban/`) that exposes one shared core through three surfaces: a terminal CLI, a local stdio MCP server, and an optional self-hosted remote HTTPS MCP server with OAuth.

## System overview

```text
  Terminal CLI (`monash ...`)                 ──▶ entry.py / cli*.py ──┐
  Local MCP client (Claude / Codex / Cursor)  ──▶ mcp_server.py ───────┼─▶ Core services & local store
  Self-hosted Remote MCP (OAuth + PKCE)       ──▶ remote.py ───────────┘    (WOBAN_HOME)
                                                                                  │
     ┌───────────────────────┬────────────────────────┬───────────────────────────┴──────────────────┐
     ▼                       ▼                        ▼                                              ▼
  Moodle (read-only)      Ed Discussion (read-only)  OnTrack / Doubtfire (opt-in)            Optional student services
  moodlelib.py            edlib.py                   ontrack.py                              gmail.py / gmail_tools.py
  syncer.py               edsync.py                  cli_ontrack.py                          attendance*.py
  moodle_content.py       edquery.py                 (isolated browser profile +             recordings.py / transcribe.py
  submissions.py          edexport.py                 confirmation-gated writes)             (two-step preview + confirm)
```

## Module map (`src/woban/`)

| Area | Key modules | Responsibility |
| --- | --- | --- |
| Entrypoints & CLI | `entry.py`, `cli.py`, `cli_manage.py`, `cli_moodle.py`, `cli_ed.py`, `cli_ontrack.py`, `cli_gmail.py`, `cli_google.py`, `cli_attendance.py`, `cli_profile.py`, `help_menu.py` | Command routing, interactive setup, diagnostics (`doctor.py`, `doctor_deep.py`), self-update checks (`update_check.py`) |
| MCP & UI panels | `mcp_server.py`, `mcp_catalog.py`, `remote.py`, `context_pack.py`, `untrusted.py`, `widgets.py`, `ui/panel.html`, `theme.py`, `claude_setup.py`, `clients.py` | Local stdio MCP tools, tool metadata catalog, budgeted Context Pack assembly, XML untrusted-content boundaries, optional remote OAuth/PKCE server with per-client feature grants, bilingual interactive UI panels, one set of unit colours and page styles (`theme.py`) shared by the panels, the library page and the remote approval page |
| Moodle & Ed core | `moodlelib.py`, `syncer.py`, `moodle_content.py`, `lessons.py`, `lesson_reader.py`, `submissions.py`, `edlib.py`, `edsync.py`, `edquery.py` | Strictly read-only upstream clients, selective download policies (`materials_policy.py`, `skipped.py`), shared sync locking, change tracking (`changes.py`) |
| Local library & index | `home.py`, `paths.py`, `units.py`, `local_state.py`, `library.py`, `local_server.py`, `content_index.py`, `textextract.py`, `htmlmd.py`, `mdhtml.py`, `export.py`, `pdfrender.py` | Local folder layout (`WOBAN_HOME`), unit codes and names, including units with two codes (`units.py`), full-text search over course materials/PDFs/Ed posts, Markdown/HTML/PDF export |
| OnTrack & optional modules | `ontrack.py`, `ontrack_http.py`, `ontrack_parser.py`, `ontrack_actions.py`, `gmail.py`, `gmail_tools.py`, `attendance.py`, `attendance_http.py`, `attendance_auto.py`, `attendance_evidence.py`, `recordings.py`, `transcribe.py` | Pure-Python OnTrack transport, schema parser, high-level action orchestration, and optional Gmail/attendance/media workflows |
| Desktop pet | `pet.py`, `pet_alerts.py`, `pet_art.py`, `pet_looks.py`, `pet_moves.py`, `desk.py`, `desk_pages.py`, `desk_services.py`, `desk_service_pages.py`, `site_window.py`, `shortcut.py`, `startup.py`, `errors.py`, `tray.py`, `tray_windows.py`, `tray_mac.py`, `tray_linux.py`, `x11_shape.py`, `mac_shape.py`, `updater.py` | tkinter window and background process (`pet.py`); what to say and when, with no window code (`pet_alerts.py`); the characters (`pet_looks.py`) and what they can do (`pet_moves.py`), drawn in code and turned into window images, page pictures and icons (`pet_art.py`); the icon it is minimised to (`tray.py` picks Win32 calls, the macOS menu bar through `rubicon-objc`, or a Linux panel icon over D-Bus through `jeepney`); the outline of its window on Linux and macOS (`x11_shape.py`, `mac_shape.py`); installing a new release in place (`updater.py`, found by `update_check.py`). The window it opens: actions and state (`desk.py`), HTML pages in two languages (`desk_pages.py`), and the same pair for mail, OnTrack and attendance (`desk_services.py`, `desk_service_pages.py`, [ADR 0011](adr/0011-mail-ontrack-and-attendance-in-the-window.md)), served by the loopback server in `library.py` ([ADR 0008](adr/0008-the-pet-is-the-app.md)). University pages it links to open already signed in, in a browser window of their own (`site_window.py`, [ADR 0012](adr/0012-one-sign-in.md)). What went wrong while no terminal was open (`errors.py`). Starting with the computer (`startup.py`, [ADR 0013](adr/0013-start-with-the-computer.md)). App icons (`shortcut.py`), used by `Install-Windows.cmd` (`scripts/install.ps1`) and by `Install-Mac.command` and `Install-Linux.sh` (`scripts/install.sh`). `scripts/desktop_check.py` walks through all of it on a real desktop, on three systems in `desktop.yml` |
| Confirmation & safety | `service_actions.py`, `service_setup.py`, `student_services.py`, `student_tools.py`, `browser_login.py`, `cdp.py`, `session_recovery.py`, `keepalive_service.py` | Two-step preview/confirm action tickets, the one sign-in window Moodle, OnTrack and attendance share (`browser_login.visit`), browser connection cleanup and macOS app path resolution, credential/session handling |

On macOS, `tray_mac.py` registers the click handler after the status item is ready and clears it when that item closes. `mac_shape.py` restores the Tk title after looking up the window and releases the temporary Core Graphics path after each drawing attempt.

`home.py` checks named profile and session directories before the CLI loads a profile or removes its data. It recognizes POSIX symbolic links and Windows directory junctions. Profile removal repeats the path checks after interactive confirmation and refuses to remove an active session. While waiting for windows to close, uninstall refreshes the profiles and session directories together. It uses the last checked profile list for token revocation.

## Type checks

The CLI and MCP share the sync results defined in `jobs.MoodleStats` and `edsync.SyncResult`. When the sync lock is held, `jobs.sync_all` returns `busy` to the caller and leaves the stored status and desktop progress log untouched.

The MCP tool catalog defines the parameter and handler types shared with optional services. The mypy check covers `src`, including functions without annotations and references to potentially unassigned variables. It targets Python 3.10 on Linux. The empty `mypy-baseline.json` means that any new type error fails the check.

## To do and Ed updates

The MCP update list caps each group at 100 threads. When the JSON exceeds the response limit, the server shortens reply previews and includes `omitted_replies` counts. If the titles alone exceed the limit, each thread still has a numeric reference accepted by `read_ed_thread`. This keeps the response valid JSON and preserves access to all threads covered by the cursor.

`todo.build` loads tracked units for the CLI, semester view, desktop pet and MCP. A failed course listing leaves the separate calendar query and local results available. The pet keeps the previous view and retries when it cannot verify deadlines.

`edquery.new_activity` keeps separate CLI and MCP cursors in `cursors.json`. Each unit selection has its own key based on sorted course IDs. The unfiltered list keeps its original key. Readers that advance the cursor hold a file lock across the read and atomic replacement. Explicit time ranges and previews leave it unchanged.

Each page reads threads and replies from one SQLite snapshot. Sync writes in batches, so an entry can have a `first_seen` timestamp before a check and only become visible later. The cursor records the last check for display and keeps a separate lower bound for the query. While more pages remain, it remembers the IDs already returned. After the last page it keeps only the IDs seen in the latest visible second, allowing later commits in that second to appear exactly once.

## Trust and privacy boundaries

How each of these is kept, and the tests that check it, is in [security.md](security.md).

1. **Local by default**: Credentials, cookies, OAuth tokens, synced materials, and indexes live under `WOBAN_HOME` on the user's machine. Sending queried tool output to a cloud AI client is documented explicitly in [`PRIVACY.md`](../PRIVACY.md).
2. **Read-only default vs opt-in confirmed actions**: Moodle and Ed remain strictly read-only ([ADR 0002](adr/0002-read-only-public-package.md)). Optional mail, attendance, and OnTrack write actions require explicit opt-in and two-step preview confirmation ([ADR 0004](adr/0004-confirmed-mail-and-attendance-actions.md)).
3. **Submission & materials-only isolation**: Personal submission caches stay outside the course library, search index, and exports.
4. **Remote MCP isolation**: Remote endpoints enforce OAuth + PKCE, redirect URI allowlists, host/origin checks, and per-client scope isolation ([`panels-library-remote.md`](panels-library-remote.md)).

## Architecture Decision Records

See [`docs/adr/README.md`](adr/README.md) for all of them.
