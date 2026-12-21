---
name: nfr-plan
description: Map a feature request to verified non-functional requirements and write .nfr/plan.yaml before coding.
disable-model-invocation: true
---

> **Codex** — Resolve `${CLAUDE_PLUGIN_ROOT}` against the parent of this skill’s `skills/` directory. Quote the absolute path.

> **omp / pi:** these runtimes don't expand the `CLAUDE_PLUGIN_ROOT` variable. Wherever it appears unexpanded — in this file or in any file it sends you to — replace it with the plugin root: the parent of this skill's `skills/` directory. This is the one path substitution you may make yourself. It does not apply under Hermes, which installs only the skill folder.

# nfr-plan

Work from the target repo root before writing app code. Read the request,
`nfr.yaml`, affected source and callers, manifests, lockfiles, build/test
configuration and CI. Trace the expected paths, data boundaries, UI routes,
dependencies and output artifacts. Use `${CLAUDE_PLUGIN_ROOT}/README.md`
for the contract and examples.

1. Review every configured category and the core list in the README. Map
   each impact to a check ID, the source/config that proves relevance, and
   the exact pass criterion from policy. Record exclusions and why in your
   planning summary. Flag disabled or absent controls that leave a real gap.
   Inspect referenced scripts and configs to verify the command actually
   tests the affected surface and exits nonzero on a violation.
2. With a human, ask focused questions about uncertain scope, missing policy
   or targets. Give a recommended default and its basis for **each** question.
   Prefer existing CI limits. If none exist, recommend deferring that decision
   until a baseline is measured. Wait for answers before adopting changes.
3. As an autonomous agent, never infer a target, copy example limits, guess
   exclusions or write assumed items. If policy, evidence or coverage is
   missing, stop before coding and report the exact unresolved requirement
   and decision needed. Never weaken policy to complete a plan.
4. Replace the previous change's `.nfr/plan.yaml` with a change summary and
   a checks mapping as shown in the README. Include all path-required checks
   and any additional impacts. Cite concrete files and pass criteria in each
   rationale. Keep observability in an advisory note outside the checks.
5. Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/nfr.py" --plan PATH ...`
   with actual intended app paths. Resolve errors and review completeness
   independently of path matching. Finish only after both validations pass.
   Commit the plan with the change and revisit it when scope expands.
