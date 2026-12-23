# Integrating parallel changes

1. Identify the agreed base branch and record its tip. Check `git status -sb`
   and `git worktree list`. A new worktree sees only committed files, so check
   that any glossary or ADR changes needed by the task are on the base.
2. For parallel work, give each ticket a separate branch and worktree from
   the integration tip. Before handoff, merge the latest integration tip into
   the ticket branch and rerun the affected checks.
3. After merging, test the combined behaviour in the integration worktree.
   When two changes touch route registration or navigation, exercise both
   features through the administrator interface. Run [local checks](testing.md)
   on the final combined commit and compare the diff with the agreed base.
4. Before removing a worktree, confirm its status is clean and its tip is an
   ancestor of the integration branch with `git merge-base --is-ancestor`.
   Use `git worktree remove` without force. Keep unrelated worktrees intact.
5. For a requested sync, fetch first. Use `git merge --ff-only` when advancing
   main to the reviewed tip. After pushing, compare the remote SHA from
   `git ls-remote --heads origin` with the tested commit.
