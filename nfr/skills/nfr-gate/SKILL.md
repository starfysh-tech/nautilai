---
name: nfr-gate
description: Verify a PR against nfr.yaml and .nfr/plan.yaml using deterministic checks locally or in Linux CI.
disable-model-invocation: true
---

> **Codex** — Resolve `${CLAUDE_PLUGIN_ROOT}` against the parent of this skill’s `skills/` directory. Quote the absolute path.

> **omp / pi:** these runtimes don't expand the `CLAUDE_PLUGIN_ROOT` variable. Wherever it appears unexpanded — in this file or in any file it sends you to — replace it with the plugin root: the parent of this skill's `skills/` directory. This is the one path substitution you may make yourself. It does not apply under Hermes, which installs only the skill folder.

# nfr-gate

Read `${CLAUDE_PLUGIN_ROOT}/README.md` and the target repo policy. Inspect
the PR diff and plan. Use a clean isolated checkout with no secrets and
install the repo's locked tooling. Build fresh assets if budgets apply.
Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/nfr.py" --base BASE_SHA` at
the app root with the actual PR base. For CI installation use
`${CLAUDE_PLUGIN_ROOT}/templates/nfr-actions.yml` and
`${CLAUDE_PLUGIN_ROOT}/templates/nfr-warning.yml` with the README setup.

Report the base, scope, IDs, exit codes and missing evidence. Preserve the
script status. Report failures without changing the policy or plan. A missing
plan warns in the PR, docs/config-only changes skip. Never convert either
into a failure. Only deterministic results can block. Keep model opinions,
including observability suggestions, out of the status and only include
them in an optional advisory PR comment when authorized.
