# Changelog

Version numbers follow `__version__` in `src/woban/__init__.py`: patch for bug fixes, minor for new features.

## 1.0.7

- The [desktop pet](docs/adr/0008-the-pet-is-the-app.md) keeps going after an unexpected error. Before, one bad moment could stop it for good, for example when another program was using a small file the pet wanted to read: it stayed on the desktop, but it no longer moved, reminded you or reacted to its icon.
- A reminder nobody could see is said again: when another message replaced it right away, when a full-screen app hid it, or when nobody had touched the mouse or keyboard since before it appeared. Then the pet waits until you are back (Windows and macOS).
- The name and look of the pet, your settings, the OnTrack sign-in that renews itself and the record of the last sync no longer get lost when an antivirus, backup or cloud program is using the file at that moment, or when the power fails while it is being saved.
- With several monitors of different sizes, the pet no longer ends up in a corner that no monitor shows, and its card stays on one monitor.
- Anban starts a little faster and reads mail faster. The certificates of the system are now read when the first request needs them, and only once.
- Clicking **Sync** in the window and on the pet at the same moment starts it only once. Before your computer is online, the window no longer asks you to sign in.
- The detailed report on the check page, what `monash doctor` prints and what an AI app gets from it now leave out your user name however a path is written, and every email address.
- Anban checks which desktop icons and start-up entries belong to it before it replaces or removes them. Other apps, folders and shortcuts with the same name are left alone, also when you uninstall.
- The package lists only `LICENSE` as its license. Before, it listed `notice.json` too.

## 1.0.6

- **Woban is now called Anban**, 安伴 in Chinese ([ADR 0015](docs/adr/0015-anban.md)). Icons on the desktop, in the Start menu, in Applications on macOS and in the app list on Linux get the new name when the pet first starts, and so does the entry that starts it with the computer. Your data, sign-ins and settings stay as they are, and the `monash` and `woban` commands still work. An icon that you renamed yourself or pinned to the taskbar keeps its name.
- The download is now called `Anban.zip`. Links to `Woban.zip` still work.
- The icon now follows the character you choose for the [desktop pet](docs/adr/0008-the-pet-is-the-app.md). When you change it, the icons on your desktop and in the Start menu change too, also the ones you renamed or pinned to the taskbar, the app in Applications on macOS and the entry in the app list on Linux. Before, they always showed the wombat. An icon that you picked for a shortcut yourself stays ([ADR 0009](docs/adr/0009-woban.md)).
- Small icons show the whole animal. Near the clock, in lists and in browser tabs, they used to lose ears, hats and feet, and the icon on the Windows desktop filled only part of its square.
- Versions 1.0.1 to 1.0.5 were not released on their own, so what the [changelog](CHANGELOG.md) lists under them is new in this release too. Among other things, **Keep me signed in** is ticked in time on the university's sign-in page, OnTrack and attendance get a new sign-in before the old one ends, and turning Ed off stops everything that has to do with it.

## 1.0.5

- On macOS, Woban now launches Chrome from its application bundle when a browser setting points to a symbolic link. This prevents the browser from quitting just after the sign-in window or PDF renderer connects.
- If the [desktop pet](docs/adr/0008-the-pet-is-the-app.md) cannot open the sign-in window, Woban closes the connection and waits for the browser process to exit. Repeated cleanup leaves newly opened pipes alone.

## 1.0.4

- **Keep me signed in** is now ticked as soon as it appears on the university's sign-in page. Before, the page was usually sent without it: the browser had already filled in the email address, and Woban looked at the page only every 1.5 seconds. So the university never remembered the computer and asked for Okta Verify at every sign-in ([ADR 0012](docs/adr/0012-one-sign-in.md)).
- The [desktop pet](docs/adr/0008-the-pet-is-the-app.md) gets a new sign-in to OnTrack and attendance in the background before the old one ends, while Okta still remembers Woban's window. OnTrack ends a sign-in after 7 days even when it is in use, and attendance after about 8 hours.
- To do no longer asks you to sign in to attendance again when the website lists no classes, for example between semesters. It comes back by itself the next time you sign in to Moodle.
- After it was closed and opened again, the pet tells you once more when your Moodle sign-in has expired. Before, an earlier reminder could stay on record although you had signed in since, and the pet kept quiet.

## 1.0.3

- Profile selection and cleanup now recognize Windows directory junctions. Profile removal stops if a window is open or the session list changes during confirmation. Uninstall checks again for new profiles, sessions and linked sign-in data while waiting for windows to close.
- The [desktop pet](docs/adr/0008-the-pet-is-the-app.md) on macOS now drops its click handler when closed and removes an incomplete menu bar icon if setup fails.
- On macOS, the pet restores the window title after a failed update and releases the clipping path even when drawing fails.

## 1.0.2

- The [desktop pet](docs/adr/0008-the-pet-is-the-app.md), CLI and MCP now report when another sync is already running. A second attempt leaves the active progress log intact.
- Gmail sync now rejects zero and negative page counts before creating a local mail cache. A malformed cookie lifetime no longer stops other attendance session updates.
- Web note sync releases its database connection on failure. PDF export now handles repeated attempts to close its browser.
- Invalid MCP prompt arguments now return a parameter error. The command line and MCP server also support in-memory text streams.
- Cleared the mypy baseline. The regular type check now covers functions without annotations and detects errors reported with Windows drive letters.

## 1.0.1

- Turning Ed off now stops sync and account checks even when a token is saved. Cached Ed posts and lessons stay out of To do until you turn it back on. Disabling Ed in Settings also clears pending Ed reminders.
- Folder names containing `#` now work when installing Woban and reading course materials, updates or attendance information.
- The CLI, semester view and MCP keep local results when Moodle cannot list units. They say which information is missing.
- Ed updates remember progress separately for each course selection. A full page no longer clears the rest of the feed, and checking during sync no longer skips updates. Replies under deleted comments stay visible, and posts with the same number on two campuses have distinct references.
- Large MCP update lists keep a reference to every post on the page. Watched threads with unread replies keep their priority even when hundreds of newer posts exist.
- Fixed UTC timestamps in the CLI, announcements and reminders on Python 3.10. Fixed the order of replies with different time zones.
- Calendar exports replace the previous file only after the new one has been written successfully.
- Fractional time zones and file size limits keep their precision. Invalid numbers no longer prevent startup or silently remove download limits. You can fix an invalid time zone with `monash config`.
- Windows shortcuts and background tasks start correctly on installations with non-ASCII paths. The [desktop pet](docs/adr/0008-the-pet-is-the-app.md) releases old menus when reopened and cleans up Tk resources on the main thread.
- Development installs refresh their package metadata when the version changes.

## 1.0.0

First release of Woban, 窝伴 in Chinese: a desktop pet that keeps an eye on Moodle and Ed for Monash students ([ADR 0009](docs/adr/0009-woban.md)).

**Everything by mouse** ([ADR 0008](docs/adr/0008-the-pet-is-the-app.md))

- Install by opening `Install-Windows`, `Install-Mac` or `Install-Linux` in the downloaded folder. It adds an icon, starts the pet and opens a guide with four steps: sign in to Moodle, connect Ed, check your units, sync. The matching `Uninstall` file removes it, and your data as well if you say so. Nobody needs a terminal.
- You name the pet. It asks when it first appears, and uses the name when it says hello and reminds you. Rename it in Settings or by right-clicking.
- You choose who it is: a wombat, koala, little penguin, cockatoo, kangaroo, echidna or ginger cat, all drawn for Woban. Right-click it and choose Looks and moves; the one on your desktop changes right away.
- It has 17 moves in eight groups, such as reading, lifting weights, dancing, drinking coffee, blowing bubble gum, taking a nap and walking around. Click one to see it, and switch off the groups you do not like. It does one by itself every minute or two, and only studies with you when something is due within 24 hours. It keeps still at night and when you ask not to be disturbed today.
- It speaks up when work is due within 3 days, 1 day and 3 hours, when something may not be handed in, when a due date changes, when there are replies to posts you wrote or watch, and when Moodle needs a new sign-in. Each thing is said once. It is quiet from 23:00 to 07:00 unless work is due within 3 hours.
- It chases assignments that are still a draft on Moodle: files uploaded, but Submit assignment never pressed. It tells you soon after it finds the draft, then at 3 days, 1 day, 12, 6, 3, 2 and 1 hours and 30 minutes, and for a week after the due date. It looks at Moodle again just before it speaks, so it does not chase work you have just submitted. It never submits for you.
- Click it for the next 7 days, drag it anywhere, and right-click for size, looks and moves, and do not disturb.
- Minimise it to an icon in the hidden-icons area on Windows, in the menu bar on macOS or in the panel on Linux. Click the icon to bring it back, and quit from its menu. Reminders come as system notifications while it is minimised. On a Linux desktop without panel icons, open it again from the list of apps.

**Your units**

- To do: everything due in one place, with replies, announcements, lessons and new files.
- Drafts are at the top of the to-do list in red, and work you have submitted is marked as submitted and no longer announced.
- The numbers on the card (new replies, new files, news, new mail) can be clicked. They count what is new since you last looked, and go back to 0 once you have seen the list. In the to-do list, what you have seen moves to a fold of its own, and clicking a number at 0 opens that fold. Posts, news and mail you have read on Ed or in Gmail stop counting within seconds of opening the card or the list again, without waiting for the next sync.
- What counts as new is strict ([details](docs/reliability.md#what-counts-as-new)). Files from the first sync of a unit do not count, nor does a file that was saved or uploaded again without changes. An older message that moves up after you delete one is not new mail. New replies from months ago to posts of others are kept apart.
- Marks: the card lists the marks in each unit first, and View details opens that unit's grades on Moodle. Marks are read when you ask and are not saved. View final results opens the student portal, where the university publishes the results of the semester.
- Course files are put away in folders: one for each unit, inside it one for each section and week, and inside those one for each assignment, activity or Ed chapter that has several files.
- Search covers file names, the text of course files and Ed posts, and opens a PDF at the right page.
- Units are shown with their names, not only their codes. A unit taught under two codes shows both, counts as one unit and can be found by either code.
- One university sign-in for everything ([ADR 0012](docs/adr/0012-one-sign-in.md)). Moodle, OnTrack and attendance share one sign-in window. While Okta still remembers it, whatever has expired signs in again in the background, without a window and without Okta Verify. Keep me signed in is ticked for you, and stays off once you untick it.
- Announcements, posts and unit pages open on the original sites. Moodle, OnTrack and attendance pages open in a window of Woban's own that is already signed in. If the Moodle sign-in has expired, Woban signs in first and then opens the page you clicked. Settings can send them to your usual browser instead, where Ed, Gmail and everything else opens. The card closes when you follow a link from it.
- New files and posts arrive by themselves every hour while the pet is running. This takes seconds, because it only asks Moodle about what may have changed and looks at everything every 3 hours ([details](docs/reliability.md#how-much-a-sync-asks-for)).
- Only files your teachers uploaded are saved. Text on Moodle and Ed pages, web notes and lists of links are no longer copied into `.md` files; read them on the site. `monash config save_pages true` brings the copies back, for searching or exporting that text.

**University mail, OnTrack and attendance** ([ADR 0011](docs/adr/0011-mail-ontrack-and-attendance-in-the-window.md))

- Connect them in Settings, under More, if you need them. Until then they stay out of the way.
- Mail: a page for the newest 5 messages in your inbox says what each one is about, what it asks you to do and by when. New ones show in the to-do list, and everything opens in Gmail. The window can only read mail and saves none of it on your computer. If you have connected Claude, a button there opens it with a question about these messages.
- OnTrack: tasks show in the to-do list a week before they are due. Those to resubmit, to discuss or with new messages from your tutor come first. Each opens on OnTrack.
- Attendance (Malaysia campus): see which classes you have not checked in to, and check in with the code from class. You look over the class, time and code first and confirm it yourself. It can look for the codes of each class on the Moodle unit pages, in announcements, files, Ed posts and your newest mail, and says where it found them. When it cannot read a code, it links to where one may be written. It never checks in by itself.
- The pet also speaks up when a class you had today is not checked in, when an OnTrack task needs resubmitting and when a tutor writes to you.
- Disconnecting removes the sign-in and the copies on your computer.

**Settings and updates**

- Settings covers accounts, units, automatic sync, file size limit, recordings, language, campus time, starting with the computer and connecting AI apps. A check page tests each part in plain words, with a button next to what it can fix. When something goes wrong in the background, a record of it stays on your computer and is part of the detailed report. If the pet cannot open at all, a message says so.
- Start with the computer is one switch: at the end of the guide, in Settings and in the right-click menu ([ADR 0013](docs/adr/0013-start-with-the-computer.md)). It is off until you switch it on. When you switch it off in Task Manager or in the settings of your Mac or Linux desktop, Woban shows it as off too. While the network is still coming up, the pet tries again within seconds, and the hourly sync makes way for your other programs.
- One-click updates ([ADR 0010](docs/adr/0010-one-click-updates.md)). The pet looks for a new release on GitHub every few hours, tells you once, and installs it when you press Update. It then opens again by itself. Your data stays, and the old version is put back if anything goes wrong.
- For AI apps there is a local MCP server, and for the terminal the `monash` command (`woban` runs the same one). Moodle and Ed are only ever read ([ADR 0002](docs/adr/0002-read-only-public-package.md)).

**Names and releases**

- The package and Python module are `woban`, the data folder is `woban`, and environment variables start with `WOBAN_`.
- Mail and Google files are read through Woban's own Google sign-in, which shows the name 窝伴 Woban.
- Nothing is uploaded to PyPI. Releases are GitHub releases only.
