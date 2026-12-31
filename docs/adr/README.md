# Architecture decision records

Short notes on choices that shape the code, so the reason is still here later. Each one says what the situation was, what was decided, and what that costs.

| # | Decision | Status |
| --- | --- | --- |
| [0001](0001-one-shared-core.md) | One core package, server deployments install it | Accepted |
| [0002](0002-read-only-public-package.md) | The public package is read-only (Moodle and Ed; see 0004 for mail and attendance) | Accepted |
| [0003](0003-release-from-a-tag.md) | A release starts from a tag and is checked first | Accepted |
| [0004](0004-confirmed-mail-and-attendance-actions.md) | Mail and attendance actions are on after login and run only after confirmation | Accepted |
| [0005](0005-local-reliability-and-change-tracking.md) | Shared local state, partial syncs, safe retries and course change history | Accepted |
| [0006](0006-system-keepalive-job.md) | Keep Moodle signed in with a launchd / Task Scheduler job | Accepted |
| [0007](0007-desktop-pet.md) | A desktop pet for reminders, built on tkinter | Accepted |
| [0008](0008-the-pet-is-the-app.md) | The pet is the app: everything by mouse, in a local window | Accepted |
| [0009](0009-woban.md) | A name of our own: Woban | Accepted, the name replaced by 0015 |
| [0010](0010-one-click-updates.md) | Updates come from GitHub releases, with one click | Accepted |
| [0011](0011-mail-ontrack-and-attendance-in-the-window.md) | University mail, OnTrack and attendance in the window | Accepted |
| [0012](0012-one-sign-in.md) | One university sign-in, kept as long as the university allows | Accepted |
| [0013](0013-start-with-the-computer.md) | Starting with the computer, by the means of each system | Accepted |
| [0014](0014-a-light-hourly-sync.md) | The hourly sync asks only about what may have changed | Accepted |
| [0015](0015-anban.md) | The name that people see: Anban | Accepted |

0001 to 0014 were accepted for version 1.0.0, the first release, when the program was called Woban.

New record: copy the layout of an existing one, take the next number, and add it to this table.
