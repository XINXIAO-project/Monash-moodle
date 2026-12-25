# Starting with the computer, by the means of each system

Status: accepted for Woban 1.0.0

The pet can only remind while it runs, and after a restart nobody thinks of opening it. So it has to
be able to start by itself, on three systems that each do this their own way.

- **One switch, off at first.** It is at the end of the guide, in Settings and in the right-click menu.
  Nothing is added to a computer's start-up without that click, and uninstalling removes it.
- **Windows: a shortcut in the Startup folder.** A command in the `Run` registry key may have
  [260 characters at most](https://learn.microsoft.com/en-us/windows/win32/setupapi/run-and-runonce-registry-keys).
  Ours is longer: it goes through the `pythonw.exe` of Python itself, because the one in the
  environment that uv makes opens a black window.
- **macOS: a LaunchAgent that runs the `woban` program.** For programs without a developer signature,
  System Settings
  [shows the name of the file](https://developer.apple.com/documentation/servicemanagement/updating-helper-executables-from-earlier-versions-of-macos).
  `woban` tells people more than `python3.13`. Naming our app in the file instead
  (`AssociatedBundleIdentifiers`) needs both to be signed by the same team.
- **Linux: an entry in `~/.config/autostart`**, which GNOME, KDE, Xfce and the others all read. Their
  sessions start programs in the home folder, where Python would take a student's `random.py` for its
  own. `-I` prevents that, and also ignores `PYTHONHOME` and `PYTHONPATH` set for another Python.
- **The system's own switch counts.** Someone may switch it off in Task Manager, in the login items of
  macOS or in the settings of a Linux desktop. Woban then shows it as off. Switching it on in Woban
  clears that, except on macOS, which leaves it to the user, so the right page of System Settings opens.
- **Paths are kept up to date.** The entry contains where Python and the data folder are. The pet
  compares this at every start and writes its entry and its icons again when something has moved.
- **A start should not be noticed.** The network is often not up yet, so a failed check is repeated
  after 20 seconds, then at growing intervals up to 5 minutes. The hourly sync runs with a lower
  priority. A pet that was minimised stays minimised, and a second start does nothing.

Costs: something outside the data folder that has to be removed again. Windows lists the entry under
the name Python, because that is the program that runs. A copy with its own `WOBAN_HOME` gets an entry of its own, which carries that folder.
