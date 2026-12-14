# Trigger-routing eval — ledger

Offline eval for whether each auto-firing skill's `description` wins the
routing decision for the prompts it should own, and loses the ones it
shouldn't. Grader: [`.github/scripts/trigger-evals.py`](../.github/scripts/trigger-evals.py).
Cases: `<plugin>/tests/eval/triggers.json`. Convention:
[skill-evals.md](conventions/skill-evals.md#trigger-routing-evals).

## What is tested

- 14 auto-firing skills: agent-board, autodev, cc-skill-audit,
  cc-validate-hooks, commitcraft, handoff (relay), ontology, phi-scan,
  rbac-audit-django, review-plan, sentry-hygiene, tech-due-diligence,
  wireframe, worktree-lanes.
- 50 positive prompts (each skill within its top 3) and 28 negative prompts
  (a named neighbor outranks the skill).
- Pairwise description collisions across all 14.
- Skills with `disable-model-invocation: true` are excluded: they only run when
  named, so they never compete for a prompt.

## Last run

Run on branch `test/add-trigger-routing-evals` off `main` at `a966b57`,
Python 3.13, after the description fixes below:

```
skills: 14 auto-firing; checks: 78 pass, 0 fail, 0 known gap
rank-1: 50/50 positive prompts (100.0%, floor 95%)
hard=1 soft=1.000
```

Highest description similarity: phi-scan and rbac-audit-django at 0.20, well
under the 0.50 warning line.

## Proving the grader fails

- `python3 .github/scripts/test_trigger_evals.py` builds throwaway catalogs and
  confirms a nonzero exit for: a positive outside its top_k, a negative whose
  owner loses, a missing case file, too few prompts, cases on a
  `disable-model-invocation` skill, two colliding descriptions, and a missed
  rank-1 floor. It also confirms a `known_gap` case does not fail. Runs in CI.
- On the real catalog, changing commitcraft's negative owner from `handoff` to
  `wireframe` produced `FAIL commitcraft - routes to wireframe ... hard=0`
  and exit 1; restoring it returned exit 0.

## Known gaps

None open.

Fixed when the eval was added: **"open a PR for this branch"** ranked
worktree-lanes first (0.26) and commitcraft second (0.17), because only
worktree-lanes' description mentioned branches and it said "spin up a worktree
for this PR". commitcraft now lists 'push this branch', and worktree-lanes now
says "check out a pull request in its own worktree". After both edits,
commitcraft wins 0.27 to 0.18. With only the commitcraft edit, commitcraft
won 0.25 to 0.24, too close to rely on. With only the worktree-lanes edit,
worktree-lanes still won.

## What this does not tell you

The ranker is a lexical proxy for the model's router. A pass means the
description carries the words a user would say. It does not prove the model
picks the skill, and a fail does not prove it won't. The cases were written
for this eval, so the rank-1 rate measures these prompts, not every way a user
might ask. A live check with `claude` in the loop is the follow-up.
