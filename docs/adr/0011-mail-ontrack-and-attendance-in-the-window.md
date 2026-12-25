# University mail, OnTrack and attendance in the window

Status: accepted for Woban 1.0.0

[0008](0008-the-pet-is-the-app.md) put everyday features behind the pet, but mail, OnTrack and
attendance still needed an AI app or a terminal. Most students need only one or two of them, and
some need none.

Settings gets a group **More** with one row for each. Until one is connected, nothing else shows.

- **Summary here, details there.** Unread mail, tasks and classes appear in the to-do list. Each
  one opens on the site it comes from. The mail page says what each message is about, what it asks
  for and by when, in sentences taken from the message; reading all of it and replying happen in
  Gmail. There is no page for handing in OnTrack tasks, for the same reason there are no Ed pages.
- **Mail is looked at, not kept.** Woban reads the newest 5 inbox messages, without promotions and
  social updates, straight from Gmail each time. They stay in the memory of the running pet and
  never reach the disk. The price is that there is no mail without a connection, and that older
  mail has to be searched in Gmail. Only `monash gmail sync --query` makes a copy on disk.
- **The summary is made by fixed rules on this computer**, so no mail is sent to an AI service. For
  a better answer the page can open the student's own AI app with a question filled in. The question
  holds no mail; the app reads the 5 messages through Woban if the student sends it.
- **Reading only, with the smallest access.** From the window, Gmail is connected with the
  read-only scope, and the settings that let AI apps prepare changes stay as they were. An AI app
  that is connected to Woban can read what is connected here; the page says so before signing in.
- **Checking in is the one thing that changes something.** It keeps the two steps of
  [0004](0004-confirmed-mail-and-attendance-actions.md). The student enters the code, ticks "I went
  to this class" and sees the class, time and code on a page of its own. Only then does a button
  check in, once, within 10 minutes. Woban may look for codes on Moodle, Ed and in the newest mail, and
  shows where it found them, but it never checks in by itself.
- **It says whether anything was sent.** If the portal cannot be read or the form looks different,
  it stops before pressing the button and says that nothing changed. If it fails after that, it
  says it does not know and sends the student to the portal, because trying again could be wrong.
- **Slow work runs in its own processes**, as sign-in and sync do. Mail is read about every
  half hour and when its page is opened, OnTrack every hour, and attendance in the morning and after each class that is
  still open. Nothing runs for a service that is not connected.
- **Disconnecting cleans up.** It removes the sign-in and what was saved on this computer and revokes
  the Gmail token. The revocation is skipped while Google Drive export is in use, because Google
  would end both.
- **Attendance is offered at the Malaysia campus only**, since that is the portal Woban can read.

Recording transcripts stay on the command line. They need about 1 GB of components and long
stretches of computing, too much for something that sits on the desktop.

Costs: the attendance portal has no public interface, so a redesign of its pages stops check-in
until Woban is updated. Google shows a warning that the app is not verified, and the page explains
it before the sign-in opens. Until Google has reviewed the app, only
[100 people](https://support.google.com/cloud/answer/7454865) can connect their mail. The review needs a
website on a domain of our own and a video. It should not need the paid security assessment, because that is for
[apps that can reach mail through a server](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification),
and here mail goes from Google straight to the student's computer.
