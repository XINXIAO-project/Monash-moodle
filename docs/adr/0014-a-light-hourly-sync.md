# The hourly sync asks only about what may have changed

Status: accepted for Woban 1.0.0. The rules in detail are in
[reliability](../reliability.md#how-much-a-sync-asks-for).

New files arrive every hour while the pet runs. Moodle does not say what changed: the course outline
names the activities but not the versions of their files, and the call that lists updates answers with
a database error at Monash. Looking at every activity of four units took about 680 requests and
7 minutes. Doing that every hour, in the student's name, is a burden for the university's servers and
fills their logs with visits that never happened.

- **Most hours ask little.** The outline is one request per unit. Beyond that only activities are
  opened that are new, that failed, whose file is missing on the computer, or that brought a file in
  the last 14 days. With nothing new, this is a few dozen requests and less than half a minute.
- **Every 3 hours everything is looked at**, because a teacher may replace a file in an old activity
  without any sign of it in the outline.
- **What the student asks for is complete.** **Sync now**, `monash sync` and the sync tool for AI
  apps look at everything each time.
- **Only a complete look can conclude that something is gone.** A light one never marks a file as
  removed.
- **A file that cannot be read is not a failed sync.** Scans have no text to index. They are kept, and
  tried again after a week, so that "partly synced" means that something is really missing.

Costs: a file replaced in an old activity arrives up to 3 hours later. The database keeps the list of
activities already seen, for each unit.
