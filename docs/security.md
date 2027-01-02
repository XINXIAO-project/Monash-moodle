# Security design

This page describes the protections in version 1.0.7 and the tests that check them. Names of functions
are given instead of line numbers, and `tests/test_our_own.py` fails when a test named here no longer
exists. To report a problem, see [SECURITY.md](../SECURITY.md).

Anban runs on the student's own computer. It holds sign-ins for Moodle and Ed and, if they are
connected, for Gmail, Google Drive, OnTrack and the attendance portal. It also keeps course files and
a copy of Ed posts. What is read, where it goes and how to delete it is in the
[privacy policy](../PRIVACY.md).

| What could go wrong | What stops it |
| --- | --- |
| A sign-in is sent to another website | [Section 1](#1-each-sign-in-goes-only-to-its-own-site) |
| The sign-in window, or the one university pages open in, gives away more than it should | [Section 2](#2-the-sign-in-window) |
| Another user of the computer reads the secrets | [Section 3](#3-secrets-on-disk) |
| Something is submitted, posted or sent by mistake | [Section 4](#4-reading-only-and-asking-before-the-rest) |
| Text in a file or post tells an AI app to open private files | [Section 5](#5-files-an-ai-app-can-open) |
| A website uses the pet's window behind the student's back | [Section 6](#6-the-pets-window) |
| A report for a helper contains a token | [Section 7](#7-reports) |
| A false update, or a changed dependency | [Section 8](#8-updates-and-releases) |
| A server on the internet leaks one app's data to another | [Section 9](#9-the-optional-remote-connection) |

## 1. Each sign-in goes only to its own site

Moodle answers a file request with a redirect to another host. If the session cookie went along, that
host could sign in as the student.

- `moodlelib._NoRedirect` stops urllib from following redirects. Every hop is a new request made by our code.
- The cookie is added only when the host is Moodle's and the scheme is the one of `BASE_URL`, so never
  over plain HTTP. `Set-Cookie` is accepted under the same conditions.
- `Client.resolve` stops at the first host that is not Moodle and does not open it.
- `_check_login_url` looks at each hop before it is followed, so a sign-in page is never saved as a course file.
- `EdClient` builds every address from `API_BASE` and adds the token with `add_unredirected_header`, so
  a redirect does not carry it along. Files of Ed lessons come from another host and are fetched without it.
- No tool takes a password, cookie or token. The Ed token is typed into the pet's window or, without
  echo, into the terminal.

Tests in `tests/test_security.py`: `test_cookie_goes_to_moodle_but_not_to_the_cloudfront_hop`,
`test_cookie_is_not_sent_over_plain_http`, `test_set_cookie_over_plain_http_is_ignored`,
`test_urllib_never_follows_redirects_by_itself`, `test_resolve_stops_at_the_first_offsite_hop`,
`test_okta_redirect_fails_before_it_is_followed`, `test_ed_requests_only_go_to_the_ed_api`,
`test_ed_token_is_not_carried_across_a_redirect`, `test_no_tool_takes_a_credential_argument`,
`test_ed_token_is_read_with_getpass_in_the_terminal`.

## 2. The sign-in window

- It is a browser window with a profile of its own (`BROWSER_PROFILE`). The student's usual browser and
  its cookies are never opened. Passwords are typed into the university's page, and Anban does not see them.
- Moodle, OnTrack and attendance share this window ([ADR 0012](adr/0012-one-sign-in.md)), and each gets
  only its own cookies. For Moodle these are the ones it needs (`browser_login.KEEP`).
  `_domain_matches` compares whole parts of the name, so `learning.monash.edu.evil.example` does not match.
- Okta's sign-in stays in the window's folder, where the browser keeps it. Anban does not read or copy
  it, and cannot make it last longer than the university allows. No password is stored and no Okta
  Verify prompt is answered. Anban ticks **Keep me signed in**, tells the student, and does not tick it
  again once it is unticked. The script that does this is put into the sign-in window only, runs only on
  `okta.com` and touches only this box.
- On macOS and Linux the window is controlled through a pipe, which other programs cannot reach. On
  macOS, browser links that point into an application bundle are resolved before launch. On Windows
  this needs a port, see [What remains](#what-remains). If launch fails, Anban closes the connection
  and waits for the browser process to exit.

University pages that the student opens from the pet get a window with another folder (`site_window.py`):

- Anban puts in its own sign-ins for Moodle and, if they are connected, OnTrack and attendance. Each
  cookie is for exactly one host, over HTTPS only, and hidden from scripts.
- Only `https` addresses on exactly these hosts open there. All others open in the usual browser.
- The window the student sees has no debugging port or pipe, so no program can control it, Anban included.
- A note in the folder (`woban.json`) says which sign-ins were put in. It holds fingerprints, not cookies.
- Disconnecting a service takes its sign-in out again. Choosing the usual browser in Settings deletes the folder.

Tests in `tests/test_security.py`: `test_login_window_uses_its_own_private_profile`,
`test_login_window_keeps_only_moodle_cookies`, `test_configured_mac_browser_uses_the_app_executable`,
`test_failed_login_start_releases_connection_and_process`, `test_login_shutdown_reaps_a_stuck_browser`,
`test_incomplete_pipe_setup_closes_every_open_descriptor`,
`test_closing_a_pipe_twice_does_not_close_reused_descriptors`,
`test_pipe_cdp_talks_to_a_real_browser_without_opening_a_port` (skipped without a Chromium browser),
`test_closing_the_login_window_is_a_clear_failure`. In `tests/test_site_window.py`:
`test_a_session_sign_in_survives_closing_the_login_window`,
`test_keep_me_signed_in_is_ticked_until_the_user_unticks_it`,
`test_keep_me_signed_in_is_ticked_before_the_form_is_sent` and
`test_forgetting_one_site_leaves_the_others_alone` (all with a real browser),
`test_only_the_sites_own_sign_ins_are_taken`, `test_which_addresses_open_there`,
`test_the_sign_in_is_put_in_once_and_the_window_has_no_debugging_port`,
`test_a_disconnected_site_is_taken_out_again`, `test_nothing_is_kept_when_the_window_is_not_used`. Also
`tests/test_attendance_session.py::test_the_shared_sign_in_brings_attendance_back`,
`tests/test_sync_robustness.py::test_cookie_domain_must_match_on_a_dot_boundary` and
`tests/test_cdp.py::test_only_local_connections`.

## 3. Secrets on disk

- All sign-ins are in one folder (`paths.SECRETS_DIR`), away from the course files. `write_secret` writes
  to a temporary file that only the user can read (0600) and then swaps it in, so a crash cannot leave
  half a file. The folder and Anban's home folder are 0700.
- Windows ignores these modes. There the files are as private as `%LOCALAPPDATA%`, which belongs to the user.
- Mail is not written to disk unless the student asks for a copy on the command line.
- Named profile selection and cleanup check profile and session directories for symbolic links and Windows junctions. The profile list omits linked profiles and skips linked directories when counting bytes. Profile removal stops if a session is active or the session list changes during confirmation. Uninstall rechecks profiles and sign-in directories while waiting for windows to close, before revoking tokens or deleting local files.
- Anban replaces or removes an icon or a start-up entry only if it opens Anban (on macOS, if it carries Anban's identifier). Another program's file, folder or link with the same name stays, also during an uninstall.
- Calendar export refuses a symbolic link as the destination. It writes a private temporary file and replaces the destination only after a successful write.
- Disabling Ed stops sync and account checks even if a token is still present. It hides Ed items from To do and excludes Ed from attendance lookups. The saved token and local library stay on the computer.

Tests: `tests/test_security.py::test_write_secret_is_owner_only_and_atomic`,
`tests/test_security.py::test_all_three_secrets_live_in_the_secrets_dir`,
`tests/test_shared_core.py::test_cookie_save_leaves_no_tmp`,
`tests/test_desk_services.py::test_mail_is_only_ever_in_memory`,
`tests/test_profiles.py::test_profile_directory_links_are_excluded_before_confirmation`,
`tests/test_profiles.py::test_profile_remove_rechecks_sessions_after_confirmation`,
`tests/test_profiles.py::test_profile_remove_keeps_active_session`,
`tests/test_profiles.py::test_profile_remove_rejects_symlink_to_default`,
`tests/test_uninstall.py::test_new_window_during_uninstall_is_detected_before_revocation`,
`tests/test_uninstall.py::test_uninstall_includes_profiles_created_while_waiting`,
`tests/test_shortcut_ownership.py::test_an_unrelated_mac_app_survives_refresh_reinstall_and_removal`,
`tests/test_shortcut_ownership.py::test_an_unrelated_shortcut_is_not_replaced`,
`tests/test_shortcut_ownership.py::test_leave_unrelated_startup_entry_alone`,
`tests/test_semester.py::test_ics_does_not_follow_symlink` (requires permission to create symbolic links),
`tests/test_semester.py::test_ics_failed_generation_preserves_previous_calendar`,
`tests/test_semester.py::test_ics_replaces_only_its_own_file`,
`tests/test_without_ed.py::test_disabled_ed_with_a_saved_token_skips_sync_and_checks`,
`tests/test_desk.py::test_turning_off_ed_hides_the_current_list_and_late_replies` and
`tests/test_attendance_codes.py::test_disabled_ed_is_skipped_even_if_an_old_mirror_is_present`.

## 4. Reading only, and asking before the rest

- Nothing in Anban submits an assignment, attempts a quiz or posts on Ed ([ADR 0002](adr/0002-read-only-public-package.md)).
  Every Moodle call is a reading one or keeps the session alive. Two requests use POST: asking Moodle
  for the address of the student's calendar, and renewing the Ed token.
- Sending mail, changing labels, checking in and OnTrack changes take two steps
  ([ADR 0004](adr/0004-confirmed-mail-and-attendance-actions.md)). The first builds a preview and a
  ticket tied to exactly that content. The second needs the ticket and the student's yes. A ticket works
  once, for 10 minutes, and only for the app that asked for it. Two attempts at the same moment run it once.
- If the outcome of an action is unknown, it is not tried again. The student is told to look.
- Nothing deletes mail for good. From the pet's window, Gmail can only be read.
- Reading leaves the traces that a click in the browser leaves: Moodle logs the view and may tick "viewed".

Tests: `tests/test_security.py::test_only_read_calls_reach_moodle_and_ed`,
`tests/test_mcp.py::test_tools_cover_both_sides_and_only_login_sync_are_not_read_only`,
`tests/test_student_tools.py::test_mail_write_runs_only_after_preview_and_explicit_confirmation`,
`tests/test_security_actions.py::test_service_actions_concurrent_execution_runs_once`,
`tests/test_security_actions.py::test_send_draft_rejects_draft_mutation_after_preview`,
`tests/test_security_actions.py::test_attendance_and_ontrack_preview_completeness`,
`tests/test_gmail.py::test_write_is_not_retried_after_server_failure`,
`tests/test_desk_services.py::test_check_in_shows_everything_then_runs_once`.

## 5. Files an AI app can open

Course files and posts are written by other people. Text in them could tell an AI app to open something else.

- `content_index.resolve_readable` opens files only below the folders for course files and Ed files.
  `..`, absolute paths and links that lead outside are refused. The search index skips such links too.
- Posts, messages and mail reach the app inside `<untrusted_content>` marks that the text cannot close
  itself (`untrusted.py`).
- Sizes are limited, so that a small archive cannot unpack into gigabytes: 30 MB for a file
  (`MAX_FILE`), 1 MB for a file inside a zip when indexing and at most 300 of them, 50 MB for the text
  of an Office document. Nothing is unpacked to disk.

Tests: `tests/test_security.py::test_resolve_readable_rejects_paths_outside_the_file_dirs`,
`tests/test_security.py::test_resolve_readable_turns_absolute_paths_into_relative_ones`,
`tests/test_security.py::test_resolve_readable_rejects_a_symlink_that_points_outside`,
`tests/test_security.py::test_index_skips_symlinks_that_point_outside`,
`tests/test_security.py::test_read_file_refuses_a_zip_member_that_inflates_too_far`,
`tests/test_security.py::test_read_file_refuses_huge_text_and_office_xml`,
`tests/test_security.py::test_zip_indexing_reads_at_most_zip_members_max`,
`tests/test_reliability.py::test_presentation_total_xml_size_is_bounded`,
`tests/test_lesson_reader.py::test_read_file_opens_ed_files_but_not_outside`.

## 6. The pet's window

The window shows pages from a small server inside the pet ([ADR 0008](adr/0008-the-pet-is-the-app.md)).
Other programs and websites must not be able to use it.

- It listens on `127.0.0.1` only and refuses other `Host` and `Origin` values, which stops a website from
  reaching it through the browser.
- It opens through a link that works once, within five minutes, and becomes an `HttpOnly; SameSite=Strict` cookie.
- Every button also needs an `Origin` equal to our own address and a secret that only our pages contain.
- The pages allow one script, named by its hash, and load nothing from elsewhere. Course text is escaped.
- Only files on the synced list open. Documents open in their usual app. Programs, scripts and web pages
  are only shown in their folder.
- The MCP server for AI apps talks over standard input and output and opens no port.

Tests: `tests/test_desk.py::test_buttons_only_work_from_our_own_page`,
`tests/test_desk.py::test_a_button_never_leads_off_the_window`,
`tests/test_desk.py::test_the_only_script_allowed_is_ours`,
`tests/test_desk.py::test_only_document_types_are_launched`,
`tests/test_library.py::test_library_refuses_rebinding_cross_origin_and_writes`,
`tests/test_library.py::test_library_bootstrap_token_sets_httponly_cookie_and_burns_after_one_use`,
`tests/test_library.py::test_library_download_only_registered_active_files`,
`tests/test_security.py::test_only_explicit_opt_in_modules_can_listen`,
`tests/test_security.py::test_mcp_talks_over_stdin_and_stdout`.

## 7. Reports

The report on the check page and `monash doctor` are made to be passed on. `doctor.scrub` removes
tokens, cookies, session keys, calendar links and email addresses from every error, also from a check that
crashed. The report contains versions, unit codes, counts and dates. It does not name the student: not the
account, and the home folder is written as `~`, whichever way a program spelled its path. The details and
the suggested fixes are cleaned before a report is returned, so the check page, the command line, its JSON
output and the status that an AI app on this computer asks for all show the same.

The pet has no terminal to print errors to, so it keeps them in `data/errors.log` on the same computer,
through the same `scrub`. The report includes the last three, cleaned once more, because an older version may
have kept them.

Tests: `tests/test_doctor.py::test_scrub_hides_credentials`,
`tests/test_doctor.py::test_the_report_names_nobody`,
`tests/test_doctor.py::test_the_report_never_shows_whose_computer_it_is`,
`tests/test_doctor.py::test_another_home_can_start_with_my_username`,
`tests/test_doctor.py::test_the_report_still_hides_standard_homes_if_home_is_unknown`,
`tests/test_doctor.py::test_the_report_hides_mail_in_the_course_folder`,
`tests/test_doctor.py::test_json_and_mcp_hide_private_paths_in_details_and_fixes`,
`tests/test_errors.py::test_what_an_older_version_noted_is_cleaned_when_shown`,
`tests/test_errors.py::test_an_error_is_noted_once_and_without_tokens`,
`tests/test_doctor.py::test_mcp_log_surfaces_recent_errors_scrubbed`,
`tests/test_security.py::test_scrub_also_hides_ed_token_headers`,
`tests/test_security.py::test_doctor_scrubs_sesskey_and_crashed_checks`,
`tests/test_security.py::test_doctor_deep_errors_are_scrubbed`,
`tests/test_security.py::test_calendar_url_is_masked_in_cli_and_absent_from_mcp`,
`tests/test_security_actions.py::test_doctor_scrubs_oauth_json_cookies_and_google_tokens`.

## 8. Updates and releases

- The check for a new version asks GitHub, at most every 6 hours, and sends the version number and
  nothing else about the user. It can be turned off with `monash config update_check false`.
- While the repository is private, `git` is asked as well, with every prompt turned off, so only a
  computer that already has access sees new versions.
- Release notes are shortened and cleaned before they are shown, and an AI app is told that they are not instructions.
- Nothing is installed without a click or `monash update`, only from this repository, and only a version
  made of numbers ([ADR 0010](adr/0010-one-click-updates.md)). The download is protected by HTTPS but
  not signed. Whoever can publish releases here can run code on users' computers, so that account needs
  two-step sign-in.
- There is one dependency on every system, `pypdf`. Windows adds `tzdata`, macOS `rubicon-objc` and
  Linux `jeepney`. Everything else is optional and off until chosen.
- The release workflow runs all tests first, keeps no secrets, and names each action it uses by its exact commit.

Tests: `tests/test_security.py::test_update_check_sends_only_a_versioned_user_agent`,
`tests/test_security.py::test_one_runtime_dependency_and_heavy_media_is_optional`,
`tests/test_security.py::test_release_needs_tests_and_stores_no_secrets`,
`tests/test_update_check.py::test_only_published_releases_count`,
`tests/test_update_check.py::test_git_never_asks_for_a_password`,
`tests/test_update_check.py::test_notice_json_is_cleaned`,
`tests/test_updater.py::test_a_release_with_the_wrong_version_inside_is_not_installed`,
`tests/test_updater.py::test_a_failed_update_leaves_the_old_version_working`.

## 9. The optional remote connection

This is off unless a student hosts it for themselves ([how](panels-library-remote.md#optional-single-user-remote-mcp)).

- It listens on loopback behind the student's own HTTPS proxy and refuses unknown `Host` and `Origin` values.
- An app is let in with a code from the terminal that works once, for 10 minutes, and locks after five
  wrong tries. Then it uses OAuth with PKCE, tied to its exact callback address.
- Access lasts an hour and is renewed with a token that changes each time. Only hashes are stored.
- Mail, attendance and OnTrack are separate permissions that start unticked. An app that was let in
  earlier never gains one by itself. Taking access back works at once.
- Signing in, syncing and course files as downloads are not offered remotely.

Tests: `tests/test_remote.py::test_remote_rejects_bad_hosts_origins_bodies_and_batch`,
`tests/test_remote.py::test_pairing_code_is_single_use_and_locks_after_5_misses`,
`tests/test_remote.py::test_refresh_token_is_bound_to_resource_and_client`,
`tests/test_remote.py::test_remote_token_database_permissions_and_hashed_storage`,
`tests/test_remote.py::test_remote_catalog_and_dispatch_never_open_login_or_sync`,
`tests/test_security_actions.py::test_oauth_negative_pkce_expiry_and_client_mismatch`,
`tests/test_security_actions.py::test_remote_ontrack_oauth_scopes_and_single_client_revocation`,
`tests/test_security_actions.py::test_remote_proxy_exposes_no_files_library_doctor_or_secrets`.

## 10. The Google sign-in that comes with Anban

`src/woban/google_client.json` names our app to Google. An app on a user's computer cannot keep such a
file secret, and Google does not treat it as one. It opens nobody's account: a token only exists after
the student has signed in and agreed in their own browser, and it stays on their computer. What others
could do with the file is use up the app's quota or harm its name. Then we register a new one and
publish an update. Anyone can use an app of their own with `monash gmail login --client FILE`.

Tests: `tests/test_student_tools.py::test_bundled_google_app_is_a_desktop_client_if_present`,
`tests/test_student_tools.py::test_gmail_login_uses_the_bundled_app_unless_a_client_is_given`,
`tests/test_our_own.py::test_the_google_sign_in_is_ours`.

## What remains

- **Windows, during sign-in:** the window is controlled through a random port on `127.0.0.1`. While it is
  open, another program on the same computer could connect to it. The same goes for the second or two in
  which Anban signs in again in the background or puts a sign-in into the window for university pages.
- **The two browser folders:** they hold working sign-ins, like the folder of any browser. The browser
  encrypts them for the student's account on the computer, but programs that run as the student can use them.
- **Windows, secrets:** they rely on the permissions of the user's folder.
- **PDF size:** a PDF is read whatever its size, because slides with pictures are often over 30 MB. Course
  files come from teachers, so the risk is small.
- **AI apps decide what they show.** Anban cannot see whether an app really showed the preview before it
  passed on the student's yes. That is why these tools are off until connected, and why graded work can
  never be handed in through them.
- **Not signed:** the installers and updates. Windows and macOS warn about this.
- **Hosting it yourself:** the proxy, certificates and firewall are in the hands of whoever sets them up.

## Checking it again

```sh
uv run pytest -q
uv run --with mypy==2.4.1 python scripts/mypy_ratchet.py
uvx ruff@0.6.9 check src tests scripts
grep -nE "HTTPServer|\.listen\(" src/woban/*.py            # who can open a port
grep -n "add_unredirected_header" src/woban/*.py           # where sign-ins are added to a request
```
