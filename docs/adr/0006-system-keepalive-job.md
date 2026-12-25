# Keep Moodle signed in with a system job

Status: accepted for Woban 1.0.0

Moodle ends a session after 4 hours with no requests. While the pet is running it renews the session,
and so does an AI app that is connected. Someone who closes both would have to sign in again every few
hours.

Add `monash keepalive install`, which registers a small system job that runs
`monash keepalive run` every `keepalive_minutes` (20): a launchd LaunchAgent on
macOS, a Task Scheduler task on Windows, defined in XML so it also runs on
battery and starts a missed run when the computer wakes, and a systemd user timer on Linux.
Systems without systemd get a line for cron instead. Each run renews the
session, or after a real expiry calls the same headless `session_recovery` used by
the MCP server, with the same lock and cooldown. It never opens a window.

Renewing through Moodle's mobile app token is not possible: Monash has the mobile
web service turned off (`enablemobilewebservice` is 0 in the public config). Reading
cookies from the user's own browser is out of scope for this package.

Costs: a scheduled job outside the app that has to be removed on uninstall
(`monash uninstall` does it), and a path to the installed program baked into the
job, which `monash setup` refreshes. It still can't run while the computer is
asleep or off, and Okta's own session length decides whether recovery works
without MFA ([0012](0012-one-sign-in.md)). Named profiles, materials-only mode and `WOBAN_HOME` overrides don't install it.
