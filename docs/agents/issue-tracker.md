# GitHub Issues

Use `gh repo view --json nameWithOwner` to verify the target is
`AldogPlays/YouTV` before filing issues.

Publish issues and specs with `gh issue create`. Fetch tickets with
`gh issue view <number> --comments`. Use `gh issue list` to find open
work and `gh issue edit` to update labels.

Link subtasks with `--parent` and dependencies with `--blocked-by`
when creating issues. Work can start once all blockers are closed.
Comment with the resolution before closing an issue.

PRs as a request surface: no.
