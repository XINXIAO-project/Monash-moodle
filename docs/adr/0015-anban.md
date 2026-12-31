# The name that people see: Anban

Status: accepted for Anban 1.0.6. Replaces the name in [0009](0009-woban.md); the rest of that record still applies.

The owner of this project asked for a name that sounds nicer than Woban, 窝伴. Version 1.0.0 is already
on people's computers under that name, with its icons, its data and its update button.

Call it Anban, 安伴 in Chinese: 安 as in peace of mind, 伴 as in company. The English name is the pinyin
of the Chinese one, as before.

- **Everything that people see has the new name**: icons, window titles, messages, installers, documents
  and the download, `Anban.zip`.
- **The names inside stay**: the package and its commands (`woban`, `monash`), the `WOBAN_*` variables,
  the data folder, and the identifiers by which the systems know the app and its start-up entry. A
  copy of 1.0.0 looks for a package called `woban` when it updates, and the student's files and
  sign-ins are in that folder. Changing them would break updates to rename something that is hardly
  ever seen. The Login Items page of a Mac does show the program file, `woban`, and the window says so.
- **Icons that are already there get the new name** the first time the pet starts after the update.
  Only the name changes, so the icon stays where it is and opens the same thing. Icons that the user
  named, deleted or pinned to the Windows taskbar are left alone, and so are those of another data
  folder. A deleted one does not come back.
- **An entry that was switched off in Task Manager stays off.** Windows remembers that choice by file
  name, so it is copied to the new name before the entry is renamed.
- **Old links keep working.** Every release has the download under its earlier name too, `Woban.zip`.
- **Google shows the name that is registered there**, still 窝伴 Woban. The texts accept both names, so they
  stay right when it changes. It may only change after the release: 1.0.0 tells people to stop
  when the page shows any other name.

The new name is less rare than the old one. Nobody uses it on PyPI or npm, and no app in the Chinese,
Australian and Malaysian App Stores is called exactly that, but a few use it with another word added.
This was a search, not a trademark check.
