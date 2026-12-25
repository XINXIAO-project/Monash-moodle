# Updates come from GitHub releases, with one click

Status: accepted for Woban 1.0.0. How a release is made is in [0003](0003-release-from-a-tag.md).

Without this, updating means downloading a ZIP again or typing a command, and on Windows quitting
every AI app first. Nobody would know that there is a new version.

- **Only a published release counts.** The check asks GitHub for the latest release, at most every
  6 hours, without an account. Without a network it asks again a minute later. Drafts, pre-releases and tags like `v1.1.0-beta` are left out.
- **The pet says it once, then waits.** One bubble or notification for each version, not at night.
  Until it is installed there is a line with an Update button on the card, in Settings and in the
  menu of its icon. Nothing is installed without that click.
- **Replace the program in place.** `uv tool install --force` deletes the whole environment first.
  With an AI app connected it then fails on the files in use and leaves nothing that works; we
  tried it. `updater.py` builds the release and uses `uv pip install --reinstall-package woban` in
  the existing environment. It moves a running `monash.exe` aside first, which Windows allows.
- **Everything that can fail comes before the change, and the old version is kept.** Download and
  build come first. The old files are copied, and put back if installing fails or the new version
  does not start. A release with another version inside than its tag is refused.
- **The pet restarts itself** into the new version, minimised if it was minimised, and says that it
  worked. AI apps keep the old version until they are opened again.
- **A private repository is not a special mode.** GitHub answers 404 without an account. Then `git`
  is asked, without ever showing a sign-in window, so the owner's computer can update while others
  see nothing. When the repository becomes public everyone gets releases with no change here.

Costs: a copy that runs from a source folder, or was installed without uv, is told about new versions
but cannot install them itself. Building needs `hatchling` from PyPI, so PyPI has to be reachable.
There is no signature beyond HTTPS: whoever can publish releases in the repository can ship code to
every user, so that GitHub account needs two-step sign-in.
