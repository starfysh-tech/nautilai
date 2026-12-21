# NFR

Plan how to verify an app change before writing code. Run the same checks
on the resulting PR and locally. No model or model key participates in CI.

Install with `/plugin install nfr@nautilai` in Claude Code or
`codex plugin add nfr@nautilai` in [Codex](../docs/codex.md).
Invoke `/nfr:nfr-plan` or `$nfr:nfr-plan` with a request, then
`/nfr:nfr-gate` or `$nfr:nfr-gate` with the PR base.
Both skills are explicit. A human gets questions with recommended defaults.
An autonomous worker stops on unsupported requirements before writing code.

## Configure an app

1. Review [the mixed TypeScript/Python example](templates/nfr.yaml) and commit
   your own `nfr.yaml`. The numbers are examples only. Adopt targets from
   your codebase and owners. Remove unused commands. Each command is an
   argument list run from the repo root without shell expansion. Quote
   numeric arguments. Use wrappers that fail on missing evidence.
2. Copy [nfr.py](scripts/nfr.py) and [budget.py](scripts/budget.py) to
   `scripts/`. Install Python 3.10+, PyYAML 6 and Git. Include the
   [Make target](templates/Makefile) in your Makefile.
3. Pin tools and rules in the app. Install only the stacks you select.
   Use local Semgrep rules, Gitleaks 8 and OSV-Scanner 2 with npm and pinned
   pip inputs. Use Vitest with its coverage provider, pytest-cov, tsc and
   Pyright for tests, line coverage and types. Configure ESLint's TS parser,
   Ruff C901 and jscpd for complexity and duplication. For web apps copy
   [the axe test](templates/axe.spec.ts) into web/, install Playwright,
   Chromium and @axe-core/playwright and configure webServer and baseURL.
   Extend it to the affected routes. Build a clean dist/ before measuring
   total bytes. The dependency budget counts direct npm runtime dependencies.
   Timed benchmarks require explicit opt-in via a benchmarks checks mapping.
   Observability is advisory only. Cost is outside v1.
4. Copy [the Linux gate](templates/nfr-actions.yml) and
   [warning workflow](templates/nfr-warning.yml) to `.github/workflows/`. Add your pinned setup and build commands
   where marked. Require the gate job. Use isolated runners without secrets.
   Policy, scripts and app tools execute PR code. Protect changes to these
   files with required owner review. The warning workflow runs from the default
   branch after the gate completes, including for fork PRs. It needs permission
   to comment, reads only GitHub metadata and never checks out PR code.
   Keep the gate workflow and warning step names in sync. The gate also emits
   an annotation if comments are unavailable.

## Plan and evidence

For a policy with just a reliability check named typescript, a plan looks like

```yaml
change: Add pagination to the orders API
checks:
  reliability.typescript: src/orders.ts changes the response type. tsc --noEmit must pass under tsconfig.json.
```

Each enabled category requires all its checks on matching paths (default
all). Use `false` to disable a category or add another named mapping with
`checks` and optional `paths`. IDs use lowercase letters, digits, underscores
and hyphens, starting with a letter. Patterns are repo-relative, case-sensitive
Python fnmatch globs where * crosses directories. Global skip patterns apply
first. Include additional checks for indirect impacts. Plans cannot supply
commands, thresholds or pass claims.

Run `python3 scripts/nfr.py --plan src/orders.ts` to validate intended scope.
Run `make nfr NFR_BASE=origin/main` for the actual diff from the merge base,
including working changes and untracked files. Use a clean checkout for CI.
Both sides of renames count. A missing or unchanged plan on app changes
warns and succeeds. A malformed plan, omitted required ID, unknown check,
missing executable, timeout (15 minutes per command) or nonzero exit fails.
The run log is the evidence. Review semantic coverage during planning.
For optional lint integration add `lint: nfr` to Make. A local pre-commit
hook can use `entry: make nfr NFR_FLAGS=--staged`, `language: system` and
`pass_filenames: false`. Run with unstaged edits stashed since tools read
the working tree. Set NFR_BASE to the integration branch.

Run plugin tests with `python3 nfr/tests/test_nfr.py` from nautilai with PyYAML.
