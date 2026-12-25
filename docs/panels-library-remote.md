# Study panels, local library and optional remote MCP

All of these work on the owner's own data. The default is a local stdio
server. Installing or updating the package does not start a web server, register
a remote endpoint, change client settings or install a system service.

## Three study panels

In an MCP Apps-capable host, `get_study_todo` can show a strip of days with the work
due on each, and tabs for unfinished Lessons, unread replies, announcements and new
files. `get_ed_lessons` can show module progress or quiz practice. Each unit has one
colour, the same in every panel and on the library page. Hosts without MCP Apps get the
same answer as text. There are no extra tools for the panels.

- Ask “What do I need to do this week?” for the todo panel.
- Ask “Show my FIT2109 Lesson progress” for progress grouped by module.
- Ask “Help me practice FIT2109's Week 3 quiz” for questions and choices. The AI can
  call `get_ed_lessons` with `course`, `quiz=true`, and optionally `module`. With
  `lesson` plus `quiz=true`, the original lesson text is retained and the attached
  panel selects the matching lesson's questions.

The quiz panel keeps choices in memory. Its explanation button sends your answers
back into the conversation; it does not mark a Lesson complete or submit an Ed
attempt. Ed does not provide student-visible answer keys, so the AI must read the
Lesson materials and explain uncertainty. Hosts control whether panels, messages
and external links are available. A successful protocol test is not a guarantee
that every client renders MCP Apps.

`search_moodle_activities` looks for sections and activities by name, like
`monash moodle find`. `search_content` searches the text of downloaded files.

## Browse synced files without an AI

```sh
monash library --open
# Or choose a free local port:
monash library --port 8766
```

Open the printed one-time link. It works once, within five minutes, and signs that
browser in to the page. The first screen has one folder per unit. Open it for its folders:
the sections that belong to no week, then one for each week, with a folder inside for each
assignment, activity or Ed chapter that has several files. You can also search by filename
or week. With a single unit the page opens on its folders. Moodle and Ed files for the same week are listed together. The page is in
Chinese when that is the browser's first language, otherwise in English.

The page reads existing Moodle file records and Ed Lesson file records; `monash sync`
remains a separate command. Click a file to download its original bytes. Empty data
gets a first-sync message. Listings are paginated at 200 files.

The server only binds on IPv4 loopback. It has no login, upload, sync or submission
route. Host/Origin checks reject DNS rebinding and cross-origin requests; course
text is HTML-escaped and downloaded files are attachments with `nosniff`.
Unregistered, removed, missing or out-of-root files are refused, including symlinks
escaping the allowed folders. It does not serve your secrets or browser profile.
The desktop pet opens the same page with more parts and with buttons. Those routes exist
only inside the pet, and every button also needs the pet window's cookie, an `Origin` equal to
its own address and a per-run secret ([ADR 0008](adr/0008-the-pet-is-the-app.md)).
Do not proxy this local library onto a public interface. Stop it with Ctrl-C.

## Optional single-user remote MCP

This mode is for owners who want to host **their own** data. It is not a shared
student hosting service, and there is no public server. Use a separate OS account and data directory for each owner.

1. Install and set up Woban under the intended account. Complete Moodle login
   and enter the Ed token on that machine's own terminal. Use `WOBAN_HOME` if
   you need a separate data home; use the same value for serving and pairing.
2. Provide a domain with HTTPS and a reverse proxy to the loopback port. Then run:

   ```sh
   monash remote serve --public-url https://study.example.org --port 8765
   ```

   `WOBAN_REMOTE_URL` is an alternative to `--public-url`. The server only
   binds to `127.0.0.1`; it does not configure nginx, DNS, certificates or services.
   Normal background sync/keepalive runs while this command runs. Add
   `--no-background` if another process already schedules those jobs.
3. In another terminal under the **same account/data home**, run:

   ```sh
   monash remote pair
   ```

   Enter that one-time code on the authorization page opened by your AI client.
   The code expires in ten minutes, permits one authorization and locks after
   five wrong attempts. Never paste Moodle Cookies or Ed tokens into a chat.
4. Configure a remote-capable client's endpoint as
   `https://study.example.org/mcp`, with OAuth. Supported default callbacks are
   the official Claude and ChatGPT HTTPS callbacks. Each client pairs separately.
   A different client's exact callback may be opted in with repeated
   `--redirect-uri` flags (HTTPS, or HTTP on localhost with an explicit port);
   wildcards and arbitrary port patterns are not accepted. Use the callback
   actually reported by that client, not an invented example.
5. Inspect or revoke authorization locally:

   ```sh
   monash remote clients
   monash remote revoke --client CLIENT_ID
   monash remote revoke --all
   ```

Discovery metadata lives at `/.well-known/oauth-protected-resource` and
`/.well-known/oauth-authorization-server`. OAuth routes are `/oauth/register`,
`/oauth/authorize` and `/oauth/token`. The base scope is `monash` (Moodle and Ed).
Optional Gmail and Attendance scopes are chosen per app on the pairing page; see
[gmail-foundation.md](gmail-foundation.md#what-the-local-and-remote-mcp-expose). Tokens are
bound to the MCP resource URL; access tokens last one hour and refresh tokens last
30 days and rotate on use. Only hashes are kept in the private
`secrets/remote-mcp.db` (0700 directory, 0600 file on Unix). Changing the public
origin changes the audience and requires fresh authorization. Windows users must
also restrict the account's data-home ACLs.

The base remote catalog contains 16 read-only query tools. Mail and attendance tools are
added only for apps that were granted them. It omits local browser login
and manual sync triggers, also under other names. It shares study
panel resources, tool text and prompts with stdio. There is no credential-setting,
assignment submission, quiz submission, posting or public file-download route.

### Reverse-proxy example (adapt before using)

This is a configuration example only; the package never installs or runs it. On
an existing HTTPS virtual host, forward only MCP/OAuth paths, preserve Host and
Authorization, cap bodies, and add your normal proxy rate/time limits:

```nginx
location ~ ^/(mcp|oauth/(register|authorize|token)|\.well-known/oauth-(protected-resource|authorization-server)(/mcp)?)$ {
    client_max_body_size 1m;
    proxy_pass http://127.0.0.1:8765;
    proxy_set_header Host $host;
    proxy_set_header Authorization $http_authorization;
    proxy_set_header X-Forwarded-Proto https;
}
```

Use the actual public authority in Host, including a non-default port if used.
Do not expose `monash library` or the Woban data directory through that proxy.

## Checking your own server

The automated tests cover the panels, the file checks, sign-in, renewal and revocation on made-up
data. They cannot see your domain, certificate or proxy. After setting it up, check that a request
without signing in gets 401, that the app lists the query tools, that a question about a unit is
answered, and that it still works after an hour, when access has been renewed once.
