# 0001. One core package, server deployments install it

Status: accepted

## Context

The same code can run on a student's computer or on a server they host themselves, with a remote MCP server in front. Separate copies for the two drift apart: a feature lands in one, a fix in the other, and every bug has to be found and fixed more than once.

## Decision

`woban` is the only copy of the shared code. A server installs it as a dependency with a fixed version and adds only what a server needs, such as timers or a website.

Server-only behaviour is a setting, not a fork:

- paths: `WOBAN_DATA`, `WOBAN_SECRETS`, `WOBAN_ED_DATA`, `WOBAN_ED_TOKEN`;
- choices: `name_limit`, `pdf_extractor`, `download_videos`, `max_file_mb`, `skip_types`, each also settable as `WOBAN_<NAME>`.

Defaults stay what a student on a laptop needs.

## Consequences

- A fix lands once and reaches both servers and desktops.
- A server can't change shared code directly. It needs a release of this package first, then a version bump on its side.
- Settings read at import time (paths) must be set before `woban` is imported, in one small module that every entry point of the server imports first.
