# Admin UI

## Following a change

Start at `admin/pages.py` for the signed-out form and authenticated shell.
`admin/static/app.js` selects a page by URL hash and replaces the page and
toolbar on navigation. Keep requests on the authenticated paths in
`admin/static/api.js` and `admin/routes.py`.

- **Channels** uses `lineup.js` for browsing and `channels.js` for editing.
  Dashboard links open the editor by number. Setup embeds that same editor
  without changing routes. Exercise both entry points when changing selection.
- **Settings** renders sections together and individually. Check shared limits
  in Storage, Programming and Downloads when changing their forms.
- **Status** comes from different sources. Channel availability reports the
  last published guide. Dashboard also checks broadcaster health. A published
  Airing alone cannot confirm a viewer can tune in.

## From prototype to implementation

Before coding, record the decision on the GitHub implementation issue using
the [UI checklist](../../.github/ISSUE_TEMPLATE/ui-implementation.md).
For an existing issue, copy the checklist body into it. Follow
[issue tracking](issue-tracker.md) for repository and ticket handling.
Keep the throwaway branch as the visual reference. During review, compare
each acceptance criterion with the running admin UI and record the evidence.

## Browser checks

Run `nix develop -c make test-ui` for the browser suite or
`nix develop -c bash smoke/browser.sh AdminUI.test_empty_guide` for one case.
The launcher starts Xvfb, isolates WebKitGTK from the desktop and uses a
temporary profile. Each case has a loopback HTTPS server, private certificate,
administrator and disposable data. The existing transfer fixture simulates
downloading and probing media. No household credentials or Docker are needed.

Run `nix develop -c make screenshots` to regenerate desktop and phone PNGs under
`.runtime/screenshots/`. Inspect both widths for clipped controls and incorrect
content. The suite checks viewport width and page overflow automatically.
Tables and the guide timeline may scroll within their own containers.

Add cases in `smoke/ui.py` and keep browser plumbing in `smoke/browser.py`.
Wait for the visible result of each asynchronous action. For a UI regression,
reproduce it against the affected revision before verifying the fix.
