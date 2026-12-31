# One university sign-in, kept as long as the university allows

Status: accepted for Woban 1.0.0

Students were asked for Okta Verify far more often than the university requires. Three things caused it:

- Okta's sign-in is a cookie that lasts until the browser closes, and Chrome deletes such cookies at
  its next start. Anban's sign-in window closes after every sign-in, so signing in again in the
  background failed every time.
- Attendance had a browser folder of its own, so it needed a sign-in of its own.
- Links to Moodle opened in the student's usual browser. The sign-in there is separate, and it ends when
  that browser closes.

What happens now:

- **One window, one folder.** Moodle, OnTrack and attendance all sign in through `browser_login.visit`,
  with the same browser folder. Each site gives up only its own cookies.
- **The window goes on from last time.** It starts with `--restore-last-session`, so Okta's sign-in is
  still there. While Okta accepts it, an expired site is back in a few seconds without a window. Pages
  from last time come back as well, so they are closed at the start and an empty one is left at the end.
- **Keep me signed in is ticked.** The option is on the university's page and is off at first. Anban
  ticks it, says so, and leaves it alone once the student unticks it. It has to be ticked the moment it
  appears: the browser has already filled in the email address, and the student presses Next in less
  than a second. So a small script goes into the page before it loads (`browser_login.WATCH`). It runs
  only on `okta.com` and touches only this box. Up to 1.0.3 Anban looked at the page every 1.5 seconds
  instead, and the page was usually sent without the tick.
- **A sign-in ends the waiting.** After someone signs in, whatever stopped because of an expired sign-in
  is tried again at once (`okta_at` in `status.json`), without the usual cooldown.
- **New sign-ins come before the old ones end** (since 1.0.4). OnTrack and attendance end a sign-in some
  time after it was made, and using them does not help. So while Okta still remembers the window, the
  pet gets a new one in the background: for OnTrack at most once a day, for attendance in the last of
  Okta's six hours. Anban first takes the site's old cookies out of the window's folder, because with
  them the site opens without a new sign-in. If this fails, the old sign-in stays in use. When Okta asks
  for a person, that is noted (`okta_gone_at`) and Anban stops trying until the next sign-in.
- **Links open already signed in.** University pages open in a window of Anban's own (`site_window.py`).
  Anban puts its Moodle, OnTrack and attendance sign-ins into that window's folder while the browser
  runs in the background, then opens the page normally. If the Moodle sign-in has expired, Anban signs
  in first and opens the page afterwards. All other addresses open in the usual browser, and so does
  everything else when Settings says so or the window cannot be prepared.

What we do not do, although it would mean fewer prompts: store the password, answer Okta Verify, copy
Okta's cookie, or read the student's usual browser. How long a sign-in lasts is the university's
decision. This is what we saw in December 2026:

| | Ends | Can Anban keep it going? |
| --- | --- | --- |
| Okta | 6 hours after the password and Okta Verify, used or not | No, not even with Okta's own call for it |
| Moodle | after 4 hours without use | Yes, as long as the computer is on |
| OnTrack | 7 days after the sign-in, used or not | Only with a new sign-in, while Okta lasts |
| Attendance | 8 hours after the sign-in, the time Okta gives it | Only with a new sign-in, while Okta lasts |

So the first sign-in after a night with the computer off needs the student. Whether Keep me signed in
then skips Okta Verify depends on the university's rules.

Costs: the folder of the sign-in window now holds a working university sign-in for some hours, like any
browser that is still open. A window that is already open cannot be given a newer sign-in, so a second
one opens beside it; its folder is deleted once it is closed. Other university sites reached from there,
such as the library, still ask for a sign-in of their own.
