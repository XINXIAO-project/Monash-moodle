# A desktop pet for reminders, built on tkinter

Status: accepted

The to-do list only helps when somebody asks for it. Students miss work because
nothing on the screen says it is due. The keepalive job can send system
notifications, but those disappear and cannot be looked at again.

Add `monash pet`, a small character that stays on the desktop, speaks when
something matters and shows the next 7 days when clicked.

- **tkinter, not Qt, Electron or Tauri.** It comes with most Python installs, so the
  package keeps its small set of dependencies. The cost is transparency with hard
  edges only, which suits pixel art, and a window that some Linux and Homebrew
  Pythons lack (the command says what to install).
- **Our own characters, drawn in code.** No pictures from elsewhere, so nobody else's rights are
  in them, and one drawing gives every size.
- **Any character can do any move.** `pet_moves.py` says how the eyes, arms and feet go and what is
  held (a `Pose`), and `pet_looks.py` draws that pose for each character. A new character therefore
  gets every move, and a new move works for every character. Moves stop for anything that matters: a
  reminder, the card, a click. They are switched off in groups, on a page of the window from
  [0008](0008-the-pet-is-the-app.md), and none start at night or on a "do not disturb" day.
- **Rules apart from the window.** `pet_alerts.py` takes the `monash todo` result and
  the time and returns what to say, so it is tested without a screen.
- **Few interruptions.** Each reminder is said once. One that nobody could see is said again:
  another message replaced it, a full-screen app hid it, or nobody had touched the mouse or
  keyboard since before it appeared. Several at the same time become one bubble with a count. Nights and "do not disturb" let through only work due within
  3 hours. Replies count only for posts the student wrote or watches.
- **Read-only.** It uses the same read-only calls as `monash todo`, every 30 minutes, and
  never opens a sign-in window by itself. When the session has expired it makes the same
  background attempt as the MCP server (`session_recovery`), then waits for the student to
  click the sign-in button or a Moodle page.

Costs: another background process, which can start with the computer
([0013](0013-start-with-the-computer.md)). Materials-only mode and named profiles have no
pet, because they do not read deadlines.
