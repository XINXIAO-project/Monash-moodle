# Releasing

A release is a [GitHub release](https://github.com/XINXIAO-project/Monash-moodle/releases) of this repository. Installed copies look for the latest one every 6 hours, tell the user and install it with one click ([ADR 0010](adr/0010-one-click-updates.md)). Pushing to `main` alone reaches nobody. There is no PyPI package.

Two things have to stay as they are on GitHub: the repository is public, because installed copies look for releases without an account, and under **Settings → Advanced Security** private vulnerability reporting is on, because [SECURITY.md](../SECURITY.md) sends people there.

GitHub may warn that `src/woban/google_client.json` holds a secret. It does not need to stay one ([security notes, section 10](security.md)). Close the warning and do not reset it on Google: every installed copy would lose its mail connection.

## Every release

1. Raise `__version__` in `src/woban/__init__.py` and add a `## <version>` section to `CHANGELOG.md`.
2. Write what changed for users in `notice.json` in the repo root: `version`, a short `zh` and `en` (500 characters at most each, the pet shows the first 140) and `important` (`true` says "important update"). The note is only shown when its `version` is the released one. Without it the text of the GitHub release is used.
3. Get the change onto `main`.
4. If the pet, the installers or the update changed, choose **Actions → desktop → Run workflow** first. It unpacks the same `Anban.zip` that people download, installs, uses, updates and uninstalls the pet on four desktops: Windows, Windows on an ARM computer, a Mac and Linux. Look at its pictures.
5. On GitHub choose **Actions → release → Run workflow**. No terminal is needed. Pushing a tag does the same:

   ```bash
   git tag v1.1.0
   git push origin v1.1.0
   ```

   Push that one tag by name, never with `--tags`: an old or stray tag in your clone with a higher number would be offered to everyone as a newer version.

The workflow stops before publishing if the tag and `__version__` differ, the changelog has no section for the version, the commit is not on `main`, that version is already out, or a test, the package check or the clean-venv smoke test fails. Otherwise it creates the release with the changelog section as its text and attaches `Anban.zip`, which the download links in both READMEs open, and the same file as `Woban.zip`, for links from before the new name.

Publishing by hand under **Releases → Draft a new release** also works, with `v` and the version as the tag. Installed copies then see it at once, before the tests have run, so use the workflow when you can. The tag must equal `__version__`: a copy refuses to install a release that contains another version.

Tags with a suffix, such as `v1.1.0-beta`, and releases marked as pre-release are not offered to anyone.

## If something goes wrong

- **The workflow failed**: nothing was published. Fix it on `main` and run it again. If a tag was pushed, raise the version and use a new tag instead of moving the old one.
- **The published version is broken**: on GitHub, edit the release and tick **Set as a pre-release**, so nobody else gets it. Then release a higher version. A copy that cannot start the new version puts the old one back by itself.

## What the scripts check

| Script | Runs in | Checks |
| --- | --- | --- |
| `scripts/check_dist.py dist <version>` | every PR, release | One wheel and one sdist match the project name and version in both filenames and metadata. Both include and declare only `LICENSE` as a license file. The wheel includes every module, the `monash` entry point and README metadata. Only the sdist can include Python tests. Both exclude caches, databases, cookies, tokens and `.env` files. |
| `scripts/release_files.py zip <file>`, `notes <version>` | desktop, release | makes `Anban.zip` from the commit, with only the files that installing needs, and the text of the release |
| `scripts/smoke_test.py <monash> <version>` | every PR, release (built wheel) | `monash --version` and `monash help` work; `monash mcp` answers `initialize`, `tools/list` and `prompts/list`, every listed tool has a description and input schema, and notifications get no reply. It uses an empty temporary data folder, so it needs no login and no network. |
