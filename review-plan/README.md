# Review Plan

Adversarially validate an implementation plan against the actual codebase **before** you build it — surface risks, breaking changes, missed edge cases, dependency impacts, and simpler alternatives, then revise the plan in place to the leanest correct version, reporting a clear verdict (CRITICAL | CAUTION | REASONABLE) in chat.

Distributed as a plugin via the [**nautilai**](../README.md) marketplace.

## Install

### Codex

[Add the marketplace](../docs/codex.md) once, then run `codex plugin add review-plan@nautilai`.
Invoke `$review-plan:review-plan`.

Use the supplied plan or current conversation and AGENTS.md. Skip Claude plan discovery and companion scripts. Revise a named plan in place or return the revision in chat. Label a solo challenge pass as self-review.

### Claude Code

```text
/plugin marketplace add starfysh-tech/nautilai
/plugin install review-plan@nautilai
```

## Use

1. Write a plan (plan mode), point at a plan file, or agree on a plan in chat. A plan that exists only in chat is written to a file first: a location named in your shoals or CLAUDE.md, else `docs/plans/`, else it asks once and remembers.
2. Run `/review-plan` (optionally `/review-plan path/to/plan.md`).
3. Review the plan, now revised in place to the leanest correct version, and the verdict reported in chat — then Build / Hand off / Create tickets / Abandon.

## What it does

It does two jobs, in this order: **make the plan smaller**, then **make it safe** — aiming for the smallest diff that's still correct at staff-engineer quality (never fewer lines at the cost of correctness).

1. **Extracts** the plan's goal, proposed changes, touched files, dependencies, and the **assumptions** it rests on.
2. **Investigates in parallel** — one read-only subagent per review aspect: **reuse, reduction & interface shape** (highest priority), dependencies & breaking changes, error handling & edge cases, tests, and soundness & assumptions — each grounded in `file:line`.
3. **Validates** — runs a **simplification pass first** (reuse / delete / configure / YAGNI / deep modules with small interfaces / smallest-diff), then risk/edge-case questions, reconciling the two so risks get the *cheapest correct* fix rather than piling on defensive code (`references/validation-questions.md`).
4. **Revises the plan in place** to the leanest correct version and adds one **"Assumptions to validate before implementing"** gate. It reports the verdict, a **LEAN / ACCEPTABLE / OVER-ENGINEERED** footprint, what changed, and the code you can avoid writing — **to you in chat**, not as a confusing changes-log in the plan file.
5. **Checks its own claims adversarially.** A fresh read-only subagent (`plan-skeptic`) gets only the plan path and the list of assumptions and plan-changing findings — not the review's reasoning — and tries to prove each one false. Each comes back `holds`, `fails`, `unverified`, or `needs you` with evidence. Failures are folded into the plan; anything that needs a write, a running system, or a person is handed to you as an exact command or question.

## Optional enhancements (graceful degradation)

The skill works out of the box using **built-in agents** (`Plan`, `code-reviewer`, `Explore`) and inline analysis. If you also have these installed, it automatically uses their specialists for deeper passes; if not, it falls back — it never hard-fails on a missing plugin:

- **feature-dev** plugin — `code-explorer` for deeper dependency tracing.
- **pr-review-toolkit** plugin — `silent-failure-hunter`, `type-design-analyzer`, `pr-test-analyzer`.
- **Codex** (`openai-codex/codex` plugin) — an independent GPT cross-model review. Read-only; located version-independently and skipped cleanly if absent.

None are required. Without any of them, `/review-plan` runs a complete Claude-only validation.

## Shoals (project corrections)

When you correct how this skill behaves, it records the lesson in
`.claude/shoals/review-plan.review-plan.md` in your project and reads it back on
the next run, so it won't repeat a mistake you already flagged. The file is
append-only and committed by default (teammates inherit it) — `.gitignore` it if
you'd rather keep it per-developer.

## Runtimes: Claude Code and Hermes Agent

### Shared behavior

The validation method is identical: reuse/reduction scan first, then simplification, then
risk — every finding cited to `file:line`, and the plan revised in place.

### Claude Code

```text
/plugin install review-plan@nautilai
/review-plan [plan-file]
```

### Hermes Agent

```bash
hermes skills install skills-sh/starfysh-tech/nautilai/review-plan
```

Then ask the agent to review a plan. No tap and no configuration —
`hermes skills tap add` does not index this repo (it registers the tap and indexes nothing on
v0.18.2); install by the identifier above.

### Runtime-specific limitations

| Capability | Claude Code | Hermes |
| --- | --- | --- |
| Parallel specialist subagents | yes (`Task`) | via `delegate_task` — no named-specialist types, so each aspect runs as a generic delegated subagent |
| Adversarial check | `review-plan:plan-skeptic` agent (Read, Grep, Glob, Bash) | generic delegated subagent given the same instructions file |
| Analysis | one subagent per aspect; prefers an installed matching specialist (`code-explorer`, `code-reviewer`, etc.) | fans out via delegation; falls back to inline Read/Grep if no delegation primitive is present |

Hermes has a subagent primitive (`delegate_task`), driven from the skill by stating fan-out
intent. It has no named specialist agent types, so each aspect runs as a generic delegated
subagent given the same focused prompt. Where delegation is unavailable, the skill's documented
inline Read/Grep fallback runs serially. No finding is skipped either way.

### Update behavior

- **Claude Code** — `/plugin update review-plan@nautilai`
- **Hermes** — `hermes skills check` then `hermes skills update`. Drift is detected by **content**,
  so upstream fixes arrive with no version bump needed.

## License

MIT
