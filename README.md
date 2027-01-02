# Anban

**English** · [中文](README.zh-CN.md)

A pet that lives on your desktop and keeps an eye on your Monash Moodle and Ed: what is due, where your files are, and who replied to your posts. You install and use it with the mouse, and your files and posts stay on your own computer.

<table>
<tr>
<td width="38%" valign="top"><img src="docs/screenshots/pet-en.png" alt="A pixel wombat in a graduation cap on the desktop, with a card listing work due in the next 7 days and six buttons: To do, Files, Search, Ed, Grades and Settings"></td>
<td width="62%" valign="top"><img src="docs/screenshots/desk-todo-en.png" alt="The To do page: a strip of days with coloured bars, then work due by day, with new replies, news and recent files on the right"></td>
</tr>
</table>

<sub>The course data in these pictures is made up. The name is the pinyin of 安伴: 安 as in peace of mind, 伴 as in company. Up to version 1.0.5 it was called Woban, 窝伴.</sub>

## Installation

You need Chrome, Edge or Brave. You do not need administrator rights.

1. **Download** [Anban.zip](https://github.com/XINXIAO-project/Monash-moodle/releases/latest/download/Anban.zip) and unzip the whole folder (right-click, **Extract All**).
2. **Double-click the installer** in that folder. On Windows it is `Install-Windows`, on a Mac `Install-Mac`. On Linux, right-click `Install-Linux` and choose **Run as a Program**. The first time takes a few minutes. When it is done, your pet appears at the bottom right of your screen.
3. **Follow your pet.** Give it a name, then sign in to Moodle, connect Ed, check your units and sync once.

<img src="docs/screenshots/desk-setup-en.png" alt="The first-run guide: name your pet, then four steps: sign in to Moodle, connect Ed, check your units and the first sync">

> If Windows says it protected your PC, choose **More info**, then **Run anyway**. If a Mac refuses to open the file, go to System Settings → Privacy & Security and choose **Open Anyway** at the bottom. If it asks whether Terminal may use your Downloads folder, allow it. So far people have only used Anban on Windows. Installing, using and updating it on a Mac and on Linux is checked by an automatic test, so please tell us if something goes wrong there.

Signing in to Moodle opens a separate window where you sign in to Monash as usual (Okta and MFA). Your password is never seen or stored. **Keep me signed in** is ticked for you; untick it on a shared computer. This one sign-in also covers OnTrack and attendance, and while the university still remembers it, Anban signs in again by itself.

## Everyday use

Click your pet to see what is due in the next 7 days. The buttons under the list open the matching page. Double-clicking the Anban icon on your desktop opens it too.

| To | Choose |
| --- | --- |
| See what is due this week and what you may have missed | **To do** |
| Find a file | **Files**: one folder per unit. Inside are folders for assessments and for each week, and files of one assignment or lesson share a folder |
| Find where a topic was taught | **Search**: opens the PDF at the right page, and covers Ed posts too |
| See replies, news and new files | Click **New replies**, **News** or **New files** on the card. Each one opens the post or file. The numbers count what is new since you last looked, and a number at 0 shows what you have already seen. Files from the first sync do not count |
| See your marks | **Grades** lists the marks in each unit, and **View details** opens the feedback on Moodle. **View final results** opens the student portal, where the university publishes them |
| Go to Ed | **Ed** opens it in your browser |
| See unread mail, OnTrack tasks or classes to check in to | Connect them first, see [below](#university-mail-ontrack-and-attendance) |
| Get the newest files right now | Right-click your pet, **Sync files** (it also syncs by itself every hour) |
| Move it, resize it or keep it quiet today | Drag it, or right-click it |
| Change its look or choose what it does | Right-click it, **Looks and moves**, see [below](#looks-and-moves) |
| Get it out of the way | **–** on the card minimises it to an icon: in the hidden icons at the bottom right on Windows, in the menu bar on a Mac, in the panel on Linux. Click the icon to bring it back |
| Quit it | Right-click it or its icon, **Quit** |

<img src="docs/screenshots/desk-search-en.png" alt="Search results from file names, the text of course files with page numbers, and Ed posts">

It only reads. It **cannot** submit assignments, attempt quizzes or post on Ed; do those on the websites. The one thing it can do for you is check in to a class, and only after you confirm. Buttons and links marked ↗ open the original site. Moodle, OnTrack and attendance open in a window of Anban's own that is already signed in; the others open in your usual browser, where you may need to sign in once.

### When it speaks up

- **an assignment that is still a draft**: the files are on Moodle but nobody pressed **Submit assignment**. It tells you soon after it finds the draft, more and more often from 3 days before the due date, and for a week after it. **Go and submit** opens the assignment
- work due within 3 days, 1 day and 3 hours, and work that may not be handed in
- due dates that changed
- new replies to posts you wrote or watch
- an expired Moodle sign-in, with a button to sign in again
- a class today that you have not checked in to, and OnTrack tasks to resubmit or new messages from your tutor, once you have connected them
- a new version of Anban

Apart from drafts, it says each thing once. If nobody is at the computer at that moment, it says it again when you are back (Windows and macOS). It can only remind you while your computer is on and your pet is running. At night it only speaks when something is due within 3 hours or a draft has just passed its due date, and on Windows it hides while an app is full screen. While it is minimised, reminders come as Windows notifications.

### Looks and moves

Right-click your pet and choose **Looks and moves**. Pick a wombat, koala, little penguin, cockatoo, kangaroo, echidna or ginger cat, and the one on your desktop changes right away, together with its icons.

It has 17 moves in eight groups: study, sport, music, food and drink, play, rest, saying hello and walking. Click one to see it, and switch off the groups you do not like. It does one by itself every minute or two, and only studies with you when something is due within 24 hours. At night it sleeps, and it also keeps still when you choose **Do not disturb today**.

<img src="docs/screenshots/desk-pet-en.png" alt="The looks and moves page: seven characters in a row, then every move in groups with a switch next to each group">

### Settings

Choose **Settings** on the card to rename it, change its look, change the language or campus time, pick which units to follow, or adjust automatic syncing and the largest file size. Switch on **Start with the computer** there, so that it can remind you without being opened first.

### University mail, OnTrack and attendance

These are off until you choose **Connect** next to them in **Settings**, under **More**. Skip the ones you do not use.

| | What you get |
| --- | --- |
| **University mail** | Reads the newest 5 messages in your inbox and says what each is about, what it asks you to do and by when. It can only read, saves no mail on your computer, and opens mail in Gmail |
| **OnTrack** | Some IT units use this site to hand in tasks and get feedback. Tasks that are due, need resubmitting or have new messages show in your to-do list and open on OnTrack |
| **Attendance** | Malaysia campus only. Shows the classes you have not checked in to, and can look for their codes on Moodle, Ed and in your newest mail. Enter the code from class, tick that you went, look it over and confirm |

<img src="docs/screenshots/desk-ontrack-en.png" alt="The OnTrack page: tasks that need attention first, then one folder per unit">

Google says that it has not verified this app when you connect your mail. That is because Anban has not been through Google's review yet. The app name should be **安伴 Anban** or its earlier name, **窝伴 Woban**; stop if it is anything else. Until that review Google lets 100 people in total connect their mail. If it turns you away, everything else still works. Your mail comes straight from Google and is not saved on your computer. To go on, choose **Advanced**, then **Go to … (unsafe)** at the bottom. If you also use Anban in an AI app, that app can read what you connect here. To remove a sign-in and its data from your computer, choose **Manage**, then **Disconnect**.

## Use it with an AI app

In **Settings**, under AI apps, choose **Connect**. Then ask Claude, Codex, Cursor and others in plain language. Quit Claude completely before you connect it, then open it again.

| You want to know | Ask |
| --- | --- |
| What to do this week | What do I have due this week? |
| Where a topic was taught | Which week covered monads, and on which page? |
| Whether someone already asked | Has anyone in FIT2102 asked about using lodash in A1? |
| How well you know a week | Quiz me on FIT2109 week 3 |
| Your grades and feedback | What is my grade in FIT2109 so far? |

## Your data

- **Where it is:** files, posts and sign-ins stay in one folder on your computer. Choose **Open** in **Settings** to see your course files.
- **Who sees it:** the maintainers receive nothing. When you ask an AI app a question, the results go to that app, under its privacy policy.
- **Read-only:** nothing is submitted to or changed on Moodle or Ed.
- **Keep sign-ins private:** the `secrets` folder inside the data folder works like your login. Do not share it or put it in cloud storage.

See the [privacy policy](PRIVACY.md) and [security design](docs/security.md). To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Troubleshooting

Start with **Check** at the bottom of **Settings**. It tests each part and puts a button next to anything it can fix.

| Problem | Fix |
| --- | --- |
| The sign-in window closes immediately on a Mac | Update Anban. If you configured a browser path, check that it points to the executable inside the app, such as `Google Chrome.app/Contents/MacOS/Google Chrome`. A symbolic link to that file also works |
| Moodle sign-in expired | Click your pet and choose **Sign in to Moodle** |
| Okta Verify asks again | The university ends a sign-in after some hours, for example overnight. One sign-in in Anban's window is enough for Moodle, OnTrack and attendance; leave **Keep me signed in** ticked there. Pages in your usual browser need a sign-in of their own, so let them open in **Anban's window** (in **Settings**) |
| Ed token stopped working, or you want a new one | **Settings**, then **Change token** |
| The pet is gone | Double-click Anban on your desktop. With **Start with the computer** switched on in **Settings**, it is there every time you sign in to your computer |
| Smart App Control blocks the installer, without a **Run anyway** | Some new Windows 11 computers block installer files like ours when they come from the internet. Right-click the `Anban.zip` you downloaded, choose **Properties**, tick **Unblock**, and unzip it again. We have no such computer to try it on, so tell us if it still does not work |
| The installer says the program is in use | Quit Claude and other connected apps completely (on Windows, right-click the tray icon), then double-click the installer again |
| A file does not show up in search | Sync once. Scanned PDFs and files over 30 MB (except zips) cannot be searched by content. Text that is only on a Moodle or Ed page is not saved, so look for it there. Files over the size limit are not downloaded; raise the limit in **Settings** |

Still stuck? Open an [issue](https://github.com/XINXIAO-project/Monash-moodle/issues). At the bottom of the check page you can make a detailed report to copy. It hides sign-in tokens, but read it before you post it.

## Update and uninstall

When a new version is out, your pet tells you. Press **Update** on its card, in **Settings** or in the menu of its icon. It installs the new version in a minute or two and opens again by itself. Your data, sign-ins and your pet's name and look stay, and if something goes wrong the old version stays too. To look for one right away, choose **Settings**, **Check for updates**.

Updates come from the [releases](https://github.com/XINXIAO-project/Monash-moodle/releases) of this project. You can also update by hand: download [Anban.zip](https://github.com/XINXIAO-project/Monash-moodle/releases/latest/download/Anban.zip) again, unzip it and open the `Install` file for your system in it.

To uninstall, open `Uninstall-Windows`, `Uninstall-Mac` or `Uninstall-Linux` in the folder you downloaded. If it is gone, download it again. It first asks whether to delete your files and sign-ins as well. The small program uv that the installer uses stays, because other programs may need it.

## Command line

Everything above works without commands. If you like a terminal, or need one of the features below, the installer also gives you `monash`. It prints in Chinese:

| Command | What it does |
| --- | --- |
| `monash todo` | What is due |
| `monash grep "monad"` | Search the text of files and posts |
| `monash ed new`, `monash ed search FIT2102 lodash` | New Ed posts, or search them |
| `monash sync`, `monash status` | Sync, or show sign-ins and the last sync |
| `monash skipped` | List files that were too large to download; `monash skipped --get 1` downloads the first one |
| `monash export FIT2102` | Pack everything for one unit into a zip; add `--dir` for a folder |
| `monash semester` | Show this week; add `--ics name.ics` to export a calendar |
| `monash config` | Every setting, such as `monash config skip_types images,audio` to skip images and audio |
| `monash move D:\Anban` | Move all data to another drive (quit the pet and your AI apps first) |
| `monash keepalive install` | Stay signed in to Moodle while the pet is closed |
| `monash connect codex` | Connect an AI app: `codex`, `cursor`, `vscode`, `windsurf`, `gemini` or `hermes` |
| `monash doctor` | Health check |
| `monash help` | Everything it can do, with example questions |

`monash ed new FIT2102` remembers where you stopped for that unit. Run it again for the next page. The all-units list has its own progress. Use `--peek` to look without advancing or `--since 7d` to review the past week.

AI apps share a separate MCP reading position. `list_ed_updates` returns up to 100 new threads and 100 previously seen threads with new replies per page. If the previews are too long, `omitted_replies` tells you how many replies were left out. Pass the thread’s `ref` to `read_ed_thread` to read them.

If you no longer use Ed, run `monash config use_ed false`. This stops Ed sync and account checks and hides Ed items from To do after it refreshes. Your token and downloaded files stay on this computer. Run `monash config use_ed true` to resume.

To install by command you need [uv](https://docs.astral.sh/uv/getting-started/installation/) and [git](https://git-scm.com/downloads):

```bash
uv tool install "woban @ git+https://github.com/XINXIAO-project/Monash-moodle.git"
monash setup
```

Update with `monash update`. To uninstall:

```bash
monash uninstall
uv tool uninstall woban
```

> **Install from here only.** We do not publish a package on PyPI or offer Anban anywhere else.

### Units with more than one Ed course

Some units have one Ed course per campus, or a separate one for lessons (such as "FIT2109 - Textbook"). A unit code covers all of them. Add the campus or use the course ID to pick one:

```bash
monash ed threads "FIT2109 Malaysia"
```

`monash ed courses` lists the course IDs. When two of these courses have a post with the same number, lists show it with the course ID, like `50026#42`. Use it as shown to open the right post.

### Optional features

These are off until you add them.

**More with mail and attendance:** the pet only reads your mail. To let an AI app draft and send mail or change labels, tell it "connect my school email". Sending mail, changing labels and checking in always show you a preview first and run only after you confirm. For manual setup, see [Gmail and attendance setup](docs/google-and-attendance-setup.md) (in Chinese).

**OnTrack in the terminal:** task sheets, comments and more.

```bash
monash ontrack login
monash ontrack sync
```

**Google files linked from your units:** after you authorise it, linked Google Docs, Slides and Sheets are synced too. Access is read-only.

```bash
uv tool install --reinstall "woban[gmail] @ git+https://github.com/XINXIAO-project/Monash-moodle.git"
monash google login
```

**Recording transcripts:** turn recordings into text with timestamps, so you can search for the minute a topic was explained. Transcription runs on your computer and needs about 1 GB of extra components.

```bash
uv tool install --reinstall "woban[media] @ git+https://github.com/XINXIAO-project/Monash-moodle.git"
monash media
```

To have several components, list them together, for example `[gmail,attendance,media]`.

**From a phone or the web:** you can host a remote connection for yourself on your own server. It serves one person and needs your own domain with HTTPS. See [remote connection](docs/panels-library-remote.md#optional-single-user-remote-mcp).

## Development

```bash
uv sync
uv run pytest -q
uv run --with mypy==2.4.1 python scripts/mypy_ratchet.py
uvx ruff@0.6.9 check src tests
```

Tests use made-up data and never go online. When you try things out, point `WOBAN_HOME` at an empty folder so your real data is not touched. The rules are in [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md), the code layout is in [ARCHITECTURE.md](docs/ARCHITECTURE.md), and every release is described in [CHANGELOG.md](CHANGELOG.md).

The macOS cleanup tests in `tests/test_mac_lifecycle.py` run on all platforms with simulated system calls. The menu bar and window tests in `tests/test_tray_mac.py` need a Mac desktop. The launch configuration test runs wherever `plutil` is on the path. The profile tests exercise actual Windows directory junctions or POSIX symbolic links. They also check that profile removal stops when a window is still open or the session list changes during confirmation.

## License

Released under the [MIT license](LICENSE), which carries the copyright notices for all the code in here.

This is an independent student project, not affiliated with Monash University, Ed, OnTrack or Anthropic.
