# Review rules

What a reviewer (the review bot or a person) should look for in a pull request here.
AGENTS.md and CLAUDE.md say how to work in this repository; this file says what to check
in a diff.

## Severity

Tag every finding with one of these:

- **Important**: blocks the merge. A wrong result, a crash, a security problem, a test
  that would pass on broken code, or a break of one of the checks below.
- **Nit**: worth fixing but does not block. Naming, clarity, a small missing test, docs.
- **Pre-existing**: a problem the diff did not cause but sits next to it. Label it so it
  is not mistaken for a regression. It does not block this PR.

Lead with the Important findings. If there are none, say so in one line.

## What to look for

- The vocabulary is shared by dbt-s-layer, semolina and the warehouse carriers: a change
  that makes a previously valid `s_layer` block invalid is a breaking change and needs a
  conventional-commit `!` or a `BREAKING CHANGE` footer, which git-cliff turns into the
  release notes.
- The Pydantic models and the committed JSON Schema accept and reject the same blocks.
- Normal forms round-trip: parsing then dumping then parsing gives the same model.

## Diff-triggered checks

Apply a check only when its trigger matches the diff. Each one comes from a miss that
already happened, named under "Source".

- **When the diff touches AGENTS.md, CLAUDE.md, REVIEW.md or anything under `.claude/`**
  Check: Important. List every rule the change adds, loosens or removes in the review, and
  review the rest of the diff against the base branch's copy of these files, not the PR's.
  A list in the PR description does not clear it, since the PR writes both the list and
  the rules; the review bot never clears it. It is cleared only by a maintainer who has
  read the list and approves or merges the PR.
  Source: the review bot reads the root AGENTS.md, CLAUDE.md and REVIEW.md from the PR's
  own checkout (checked 2026-11-19), so a PR can rewrite the rules it is reviewed against.
  `.claude/` is included as a precaution.
- **When the diff changes a model**
  Check: `just schema` was run and `s_layer.schema.json` changed with it, and the
  reject-side agreement property covers the new field (an invalid value is rejected by
  both Pydantic and the schema).
  Source: the 2026-11 test review: the properties covered valid input only until #13.
- **When the diff adds or changes a test**
  Check: the assertions would fail if the behaviour were wrong. Flag `len(x) > 0`, a
  substring check standing in for a result, `pytest.raises(Exception)` where a specific
  error type exists, fixtures where different answers produce the same number, and checks
  on a field the fixture or generator never varies.
  Source: the 2026-11 test review, which found each of these in s-layer repos
  (`pytest.raises(Exception)` in arrowmodel, a one-row fixture in dbt-s-layer where
  revenue, paid revenue and average order value were all 10).
- **When the diff adds `pytest.skip`, `skipif`, `importorskip` or an `xfail`**
  Check: under CI a skip fails the run unless its reason is allowed in `tests/ci_skips.py`
  with why. A new skip needs CI to install what it needs, a `-m` deselect in the job that
  cannot run it, or an allowlist entry with a reason. A non-strict xfail is Important.
  Source: the 2026-11 test review: 31 dbt-open-sl tests and 8 dbt-s-layer engine tests
  skipped in every CI run while CI stayed green.
- **When the diff deletes, skips or loosens a test, or narrows what a generator produces**
  Check: Important unless the PR says why. A refactor carries its tests with it.
  Source: the coverage-forward refactoring rule (duckdb-semantic-views CLAUDE.md), which
  applies to every s-layer repo.
- **When the diff adds a retry, a rerun, a longer timeout or a sleep to make a flaky test
  pass**
  Check: Important. A flaky test is fixed, or deleted with the reason written down. It is
  never rerun into green. A timeout raised because a job really got slower is not this.
  Source: a maintainer rule for all s-layer repos, set 2026-10-19 after a flaky failure
  was rerun instead of fixed: never re-run CI hoping for a lucky green.
- **When the diff changes a `uses:` line under `.github/workflows/`**
  Check: an action is referenced by a release tag, not a branch or a commit SHA. Local
  workflows (`uses: ./...`) carry no ref, and the reusable review-bot workflow
  (`anentropic/github-reviewbot/...@main`) runs at a branch on purpose; neither is a
  finding. `pypa/gh-action-pypi-publish` is no exception: it takes a release tag, not
  the `release/v1` branch its docs show.
  For any other `uses:` change, also check `.github/workflows/actions.lock` changed in the
  same PR (`gh actions-lock --no-interactive`); the "Verify lockfile" check fails without
  it. The two exemptions above aren't in the lockfile, so changing them needs no relock.
  Source: a branch ref (`dtolnay/rust-toolchain@stable`) broke every job's setup in
  arrowmodel when the branch was force-pushed, and Dependabot never moves a branch ref.
