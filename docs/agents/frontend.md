# Admin UI

## Following a change

Start at `src/admin/pages.py` for the signed-out form and authenticated shell.
`src/admin/static/app.js` selects a page by URL hash and replaces the page and
toolbar on navigation. Keep requests on the authenticated paths in
`src/admin/static/api.js` and `src/admin/routes.py`.

- **Channels** uses `lineup.js` for browsing and `channels.js` for editing.
  `channel-selection.js` resolves direct links, remembered choices and the
  selection after creation, cancellation or deletion. Exercise both numbered
  Dashboard links and the embedded Setup editor, which keeps its own route.
- **Settings** uses `settings-edits.js` to order saves and reconcile shared
  limits with unsaved drafts across Storage, Programming and Downloads.
  Check both combined and individual sections. Channel overrides stay in
  `programming.js`.
- **Status** uses `readiness.js` for Channel labels and Setup progress.
  Publication lets Setup continue. Only Dashboard also checks broadcaster
  health before showing “On air”.

## From prototype to implementation

Before coding, record the decision on the GitHub implementation issue using
the [UI checklist](../../.github/ISSUE_TEMPLATE/ui-implementation.md).
For an existing issue, copy the checklist body into it. Follow
[issue tracking](issue-tracker.md) for repository and ticket handling.
Keep the throwaway branch as the visual reference. During review, compare
each acceptance criterion with the running admin UI and record the evidence.

## Browser checks

Run `nix develop -c make test-ui` for the browser suite. For a focused run,
pass one or more space-separated test names, for example
`nix develop -c make test-ui UI_TESTS="AdminUI.test_empty_guide AdminUI.test_offline_broadcaster"`.
`make check` and `make screenshots` always run the full browser suite.

The launcher starts Xvfb, isolates WebKitGTK from the desktop and uses a
temporary profile. Each case has a loopback HTTPS server, private certificate,
administrator and disposable data. The existing transfer fixture simulates
downloading and probing media. No household credentials or Docker are needed.

Run `nix develop -c make screenshots` to regenerate desktop and phone PNGs under
`.runtime/screenshots/`. Inspect both widths for clipped controls and incorrect
content. The suite checks viewport width and page overflow automatically.
Tables and the guide timeline may scroll within their own containers.

Add cases in `smoke/ui.py` and keep browser plumbing in `smoke/browser.py`.
For overlapping requests, use `Browser.hold_response` to pause one real
response. See `test_storage_keeps_edits_made_during_save` for an example.
Wait for the visible result of each asynchronous action. For a UI regression,
reproduce it against the affected revision before verifying the fix.
