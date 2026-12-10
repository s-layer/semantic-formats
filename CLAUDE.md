# s-layer-semantic-formats

The shared definition of the S-LAYER semantic format vocabulary (the `s_layer` block in dbt
`config.meta`). See AGENTS.md for the quality gates
and conventions.
After changing the models, regenerate the committed JSON Schema with `just schema`.

## GitHub Actions lockfile

`.github/workflows/actions.lock` pins every action the workflows use, including the actions those actions use, to an exact commit. After adding a workflow or changing any `uses:` line, run `gh actions-lock --no-interactive` and commit the lockfile with the workflow change, or the "Verify lockfile" check fails. Install the extension with `gh extension install github/gh-actions-lock --pin v0.4.1`. Never edit the lockfile by hand. Dependabot updates it in its own PRs.

The lockfile doesn't cover the reusable workflows claude-review and claude-fix call from another repository (`anentropic/github-reviewbot/...@main`): they run at whatever `main` points to, and changing that ref needs no lockfile update.

## Opening pull requests

When you open a pull request, ask the user whether it needs a review. If they say yes:

1. Mark the PR ready for review, since the review bot skips drafts.
2. Request a review from `anentropic-reviewbot`. Claude then posts inline comments and a summary on the PR.
3. Watch the PR and address the review comments and any CI failures as they come in, until CI is green and no blocking comments are left open.

To get another review after pushing fixes, request one from `anentropic-reviewbot` again.
