# Sync reliability and course changes

`monash status` and `get_monash_status` distinguish a complete sync from a
partial one. `last_sync` is the latest attempt;
`last_complete_sync` records when all reported failures were last resolved.
Individual service results include failure counts and retry identifiers.

```bash
monash sync --retry-failed
monash changes
monash changes --days 7 --json
monash changes --since '2026-11-01T00:00:00+08:00'
```

Retry mode re-reads failed Moodle activities, Ed threads/Lessons and index
entries. If only a service-level error was available, it retries that service.
It does not re-fetch successful services, or mark unrelated files removed.
It cannot be combined with course selection, dry-run or Google refresh.
A normal sync still discovers new material and retries missing material.

### How much a sync asks for

Reading every activity of four units takes several hundred requests, too many for every hour
([ADR 0014](adr/0014-a-light-hourly-sync.md)). So:

- `monash sync` and **Sync now** in the window ask about every activity.
- The hourly sync does that when the last time was 3 hours ago or more (`syncer.WHOLE_HOURS`). In between it
  reads the course outline, which is one request per unit, and then only asks about activities that are new,
  that failed last time, whose file is no longer on the computer, or that brought a new file in the last
  14 days. A file that a teacher replaces in an older activity therefore arrives up to 3 hours later.
- A change of the settings that decide what is downloaded makes the next sync a complete one.
- Requests are at least 0.4 seconds apart. An address of a file contains its revision, so a file that has not
  changed is recognised without opening it.

A file in which no text can be found, such as a scan, is kept and counted, but it does not make a sync
partial. It is tried again after a week, or when it changes.

Changes are local observations, not a complete upstream audit trail. The first
observation establishes a baseline. Later observations detect new or changed
Moodle/Ed files, assignment instructions, deadline times and teacher replies.
They include observation times and source links, with old/new times for deadline
changes. Deadline history updates when an existing due/todo query reads the
calendar; change tracking itself makes no additional school requests. Material
changes are observed during sync. `monash changes` defaults to the latest sync
window; choose `--days` or `--since` for older observations. The study todo MCP
response also includes a bounded change list. Nothing is implicitly marked read.
History stays in `data/changes.db`, with a 90-day / 5,000-event limit. Snapshot
fingerprints and source metadata remain local; course bodies are not duplicated.
Materials-only profiles omit personal deadlines and forum information.

Search results from a failed refresh of a previously indexed document carry
`stale`, `indexed_at`, `index_error` and a warning. Verify the source before using
these results as current assignment requirements. A successful reindex clears
the warning; new unreadable documents appear in index failure statistics.

The existing `read_file` MCP tool accepts `page_start` and `page_end` for PDFs.
Pages start at 1, are inclusive, and a call may select up to 100 pages. With only
`page_start`, it reads that page. Without a range, it reads the whole document. Character pagination applies within the selected pages.
The extraction cache is process-local, bounded, and invalidated by file version
or extraction-backend changes.

Moodle outages and rate limits are reported separately from authentication
failures. GETs and explicitly allowed read/session AJAX calls retry at most twice;
form submissions are never automatically replayed. A failed keepalive caused by
a temporary connection error retries after one minute. After a real session
expiry, background recovery tries the remembered dedicated browser profile
without opening a window. OnTrack and attendance use the same profile, so one
sign-in covers all three ([ADR 0012](adr/0012-one-sign-in.md)). Attempts have a
shared 15-minute cooldown; if MFA is needed, status shows `needs_login`. Run
`monash login`, or explicitly request the MCP login tool. Once someone has signed
in there, the others are tried again at once. Disable automatic recovery with:

```bash
monash config auto_relogin false
```

Keepalive and recovery run while an MCP server is running and the computer is
awake. `monash keepalive install` adds the same keepalive and recovery as a
system job, so they also run while no AI app is open: a launchd LaunchAgent on
macOS (`StartInterval`, `RunAtLoad`) and a Task Scheduler task on Windows
(no console window, runs on battery, `StartWhenAvailable`, ten minute limit). Each run is
one `monash keepalive run`: renew, or after a real expiry call the same
`session_recovery.recover_now` with its lock and 15-minute cooldown. The result
goes to `status.json` (`keepalive_service`) and a small log in the data folder.

Neither path runs while the computer is asleep or off, and neither can override
the school's login/session policies. Materials-only mode, named profiles and a
`WOBAN_HOME` override skip the system job.

Directory exports keep `.monash-export-manifest.json` and an advisory lock
inside the course directory. On re-export, obsolete generated files are removed
only when unchanged since the previous export. Edited obsolete files and user
notes are preserved; preserved edited paths are returned in export statistics.
A folder without this list keeps all its files. ZIP output is a snapshot of its own.

For Australian campuses, set an IANA timezone matching the Moodle account:

```bash
monash config timezone Australia/Melbourne
# Or Australia/Adelaide for its half-hour offset and daylight saving.
```

This controls page-time parsing and CLI date display. Leave `timezone` empty to
retain the existing numeric `tz_offset` parsing and the computer's display zone.
Restart the MCP client after changing settings. Windows installs include tzdata;
minimal Linux images may need their system timezone database or `pip install tzdata`.

## What counts as new

The card shows four numbers: new replies, new files, news and new mail. Each new item has a key.
Looking at it stores the key and the time in the pet's own state file, and the item counts again
only when its key changes. `pet_alerts.arrivals` makes the keys and `pet_alerts.unseen` counts.

| | Counts as new | Key changes when |
|---|---|---|
| Files | Appeared or changed in the last 7 days, after the first sync of the unit | The content changes |
| Replies | Unread on Ed, in your posts and those you watch, or from the last 7 days in other posts | Ed reports another unread reply |
| News | Posted in the last 7 days in an announcement forum or as an announcement on Ed | The title or address changes |
| Mail | Unread, among the newest 5 in the inbox | Never |

- `files.synced_at` is the day this content first appeared, not the last download. A folder that is
  fetched again after 7 days, a file the teacher saves again without changes, and a file deleted here and
  downloaded again all keep their date. `state` holds `first_sync:<unit>`: when the first sync ended and
  which activities it could not read, because those are not new either when they arrive later.
- Unchanged files of a folder are not written again, so notes a student made in them survive.
- Ed says that there is a new reply before its text is synced. `thread_news` keeps when that was first
  noticed, so the item does not count twice.
- Something is seen when it is on the screen in the to-do list, when its page or file is opened from
  Woban, or, for mail, when the mail page is opened. Posts and announcements read on Ed and mail read in
  Gmail stop counting as well. Moodle does not say which announcements were read there.
- An older letter that moves up into the newest 5 is not new mail.
- A page that Moodle refuses to show, such as a forum for another campus, is skipped on its own and the
  other units are still read. Files that are already on the computer count while Moodle is signed out.
