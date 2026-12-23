# Manage channel configuration through YouTV

[ADR 0007](0007-first-watchable-channel.md) deferred web administration while we established reliable playback. With multiple channels and shared storage in use, a household administrator should be able to manage YouTV and diagnose download failures without editing files or using the terminal.

The password-protected Web UI will manage channel configuration in SQLite, importing existing channels.toml settings on first use. Keeping the file independently editable would create conflicting sources of truth, so subsequent file transfers will be explicit imports and exports.
