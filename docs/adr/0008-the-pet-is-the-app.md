# The pet is the app: everything by mouse, in a local window

Status: accepted for Woban 1.0.0

Every feature needed a terminal: installing, signing in, syncing, searching, settings.
Many students have never opened one. The pet from [0007](0007-desktop-pet.md) already sat on
the desktop, but it could only show deadlines and printed the rest as commands.

Put all everyday features behind the pet, from installing to uninstalling.

- **A window made of local pages, not a second toolkit.** The pet starts the loopback server of
  `library.py` inside its own process and opens it in Chrome, Edge or Brave as an app window
  (`--app=`), which has no tabs or address bar. Moodle sign-in needs one of these browsers
  anyway, so nothing new has to be installed, and lists, tables and PDFs are easier to read
  than in tkinter. Without them the default browser is used.
- **`desk.py` acts, `desk_pages.py` draws.** Pages work without JavaScript. One short inline
  script, allowed by its hash in the content security policy, keeps the scroll position, saves a
  drop-down as soon as it changes and shows that a click was noticed.
- **Buttons are guarded twice.** The window opens through a one-time link that becomes an
  `HttpOnly; SameSite=Strict` cookie, as on the library page. Every button also needs an `Origin`
  equal to our own address and a secret that only our pages contain. After an action the browser
  can only be sent back to a path in the window. `monash library` on its own still has no buttons.
- **No copies of pages that already exist.** Ed opens in the browser, and so do posts and unit pages.
  The window may run in Chrome while the student normally uses Edge or Safari, so its script hands links
  to `/do/out`, which opens them in the default browser. The university then asks for one sign-in, not two.
  Text on Moodle and Ed pages is not saved as files either (`save_pages` turns that on).
  An early version had its own Ed pages; they were removed. The window only has what those sites
  lack: everything due in one place, files by week, and one search over files and posts.
- **Marks first, details on Moodle.** The Moodle grades overview often has no totals, so marks take
  a click per unit there. The card lists the marks of every unit and links to the unit's own grades
  page for feedback and weights. Marks stay in memory for a few minutes and are never written down.
- **Files open from the synced list only.** PDFs open in the window at the right page. Documents
  open in their usual app. Anything that could run, such as programs, scripts and web pages, is only
  shown in its folder.
- **Sign-in and sync run in their own processes**, so a slow sync never freezes the pet and
  closing the window does not stop it. Progress comes from the lines the sync already prints.
- **Installing is a double-click.** `Install-Windows.cmd` starts `scripts/install.ps1`, which gets
  uv with its official installer when it is missing, installs from the folder it is in, adds an
  icon and starts the pet. It always uses Python from uv, because other Pythons may lack tkinter.
  `Install-Mac.command` and
  `Install-Linux.sh` do the same through `scripts/install.sh`. Updating is one click in the pet ([0010](0010-one-click-updates.md)); the same double-click in a newer
  folder still works.
- **It lives in the hidden icons, menu bar or panel too.** The pet can be minimised to an icon, keeps
  reminding from there with system notifications, and can always be quit from its menu. Windows uses
  plain Win32 calls. macOS uses `rubicon-objc` and Linux `jeepney`, installed only on those systems:
  both are small, pure Python and without dependencies, while PyObjC, Qt or GTK are large and GTK
  cannot be installed from PyPI alone. Linux has no single way to show an icon. We use the one that
  KDE, Xfce, Cinnamon and Ubuntu understand (StatusNotifierItem); on a desktop without it, the entry
  in the list of apps brings the pet back. The pet only hides while there is a way back, so it can
  never get lost. Following a link closes the card, because the card would cover the page.
- **The user names the pet.** It asks once, in the first-run guide. We do not pick a name for it.

Costs: the project folder has to be downloaded as a ZIP, and Windows and macOS warn about files
that are not signed. Mail, OnTrack and attendance joined the window later ([0011](0011-mail-ontrack-and-attendance-in-the-window.md)). The `desktop` workflow installs, uses and updates the pet on Windows, macOS and Linux (Xfce) and
takes pictures. Daily use has only been on Windows. On a Mac, notifications are sent through
`osascript`, so they carry the name Script Editor.
