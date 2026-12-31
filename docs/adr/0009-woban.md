# A name of our own: Woban

Status: accepted for Woban 1.0.0. Since 1.0.6 people see another name, [Anban](0015-anban.md); the rest still applies.

The program needs a name that is its own: one that nobody else publishes under, so that people who
look it up or install it get this program.

Call it Woban, 窝伴 in Chinese. It means "burrow companion" and its pinyin sounds like wombat, so both
languages share one name. No package on PyPI or npm and no program we could find uses it. This was a
web search, not a legal trademark check.

- The package, the Python module (`woban`), the environment variables (`WOBAN_*`), the data folder,
  the icon and all texts use it, with no aliases for earlier names.
- **The `monash` command and the MCP server name stay.** They say what is being asked about, existing
  AI app settings point to them, and messages throughout the program mention the command. `woban`
  runs the same program.
- **Versions start at 1.0.0**, because this is a new product.
- **No other developer's name, address or account appears in the program or its documents**, and
  `tests/test_our_own.py` checks it. The one exception is `LICENSE`: the MIT licence requires the
  copyright notice of code we build on to stay with every copy.
- The name is for the program. The pet has none until its user gives it one.
- **The icon is the character the user picks for the pet**, and changes with it. Until 1.0.5 it was always
  the wombat, which looked wrong next to a cat. Each picture has its own file, and the file name changes
  whenever the drawing does: Windows remembers icons by file name and went on showing the old picture
  after the file had changed, even when told so. In existing shortcuts only the entry that names the
  picture is rewritten, so that renamed and pinned ones follow too. An icon that the user picked for a
  shortcut stays, and so do the shortcuts of another data folder.
