# 0003. A release starts from a tag and is checked first

Status: accepted for Woban 1.0.0

## Context

Copies on students' computers offer every published version as an update ([0010](0010-one-click-updates.md)).
A broken or half-finished release therefore reaches everyone within hours, and passing tests in the
source folder do not show that the built package works.

## Decision

- A release is a GitHub release with a `v<version>` tag. There is no package on PyPI.
- `release.yml` makes it, started by a button on GitHub or by pushing the tag. It stops before
  publishing when the tag, `__version__` and the changelog do not agree, when the commit is not on
  `main`, or when a test fails.
- The built package is checked as well: what is in it (`scripts/check_dist.py`) and whether it starts
  in an empty environment (`scripts/smoke_test.py`). Every pull request does the same.
- People download `Anban.zip`, which is attached to the release. `scripts/release_files.py` makes it
  from the commit, with only the files that installing needs, so the installer is easy to find. The
  same file is attached as `Woban.zip` too, for links from before the new name ([0015](0015-anban.md)).
- No secret is stored. The workflow uses the token that GitHub gives it for one run, and only its last
  job may write.

## Consequences

- Each version matches a tag and a section of the changelog.
- A module left out of the package fails the check instead of failing for users.
- A published version is never replaced. A broken one is followed by a higher number.
