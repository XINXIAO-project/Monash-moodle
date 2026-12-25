# Security policy

## Reporting a problem

Please report security problems privately through GitHub: open the **Security** tab of this repository and choose **Report a vulnerability**. Don't open a public issue, and don't paste cookies, tokens, calendar links or screenshots of your Moodle pages into the report.

Woban is maintained by students in their own time. Confirmed problems are fixed in the next release.

## Supported versions

Only the latest version on the `main` branch of [this repository](https://github.com/XINXIAO-project/Monash-moodle) gets fixes. Your pet tells you when there is a new one; press **Update**.

## What counts

Anything that could leak or misuse what the tool stores or reads, for example:

- a sign-in (Moodle, Ed, Google, OnTrack or attendance) or the calendar link being sent anywhere other than its own site, written somewhere other users can read, or printed in output (`monash doctor` output included);
- a tool reading files outside its two course-file folders;
- a way to change anything on Moodle or Ed, which are only meant to be read;
- sending mail, checking in or changing OnTrack without the student's confirmation;
- a website or another program using the buttons in the pet's window.

How the tool protects these, with the code and tests behind each point, is in [docs/security.md](docs/security.md).
