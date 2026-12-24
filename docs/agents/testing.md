# Local checks

From the repository root on x86-64 or ARM64 Linux, use Nix with flakes enabled.
Run `nix develop` for an interactive shell or `nix develop -c make check` for
a single run. The first run may download tools. The shell includes both Python
versions and the standalone Compose client. It starts no Docker daemon.

- During development, run a focused case such as
  `python3 -B -m unittest -v test_population`.
- `make lint` runs Ruff, checks browser modules with Node and checks the working
  diff against HEAD for whitespace errors.
- `make compose` validates the base, VA-API and smoke configurations without
  loading the checkout's .env or starting services.
- `make test` runs offline discovery. The HTTPS tests require loopback sockets.
  The disposable broadcaster test is expected to skip.
- `make test-ui` runs [browser regressions](frontend.md) under Xvfb.
- `make check` runs lint, Compose validation, offline tests and browser tests. For compatibility changes, also run
  `make test PYTHON=python3.11`. The default interpreter in the shell is 3.13.

For changes to publication or stream quality, follow the
[isolated broadcaster test](../broadcaster-test.md). For first playback or
restart behaviour, follow the [Jellyfin smoke procedure](../../smoke/README.md).
These checks require a working Docker installation and disposable storage.
Keep household data and credentials out of both. Report which checks ran,
including any skipped live checks.

## Local Git checks

Run `nix develop -c make install-hooks` once per clone. This sets the local
`core.hooksPath` to `.githooks`. The installer stops if it finds another hooks
path or active hooks. To disable this setup, run
`git config --local --unset core.hooksPath` while it still points to `.githooks`.

The pre-commit hook checks staged whitespace and lints a temporary copy of
the index. The pre-push hook runs `nix develop -c make check` in a temporary
local clone for each distinct outgoing commit tip. Deletions need no check.
A failed check stops the operation. The hooks run on the developer's machine
and use no hosted runner minutes. They apply on branches containing the hook
files and can be bypassed locally. Only push revisions you trust to run locally.
