---
name: tla-concurrency-audit
description: Audit an existing repository for concurrency bugs using TLA+/PlusCal and TLC. Use for design-level verification of concurrent job queues, worker pools, leases, locks, transaction boundaries, retry loops, and multi-actor workflows.
---

> **Codex** — Start in the target repository and ask for approval of each high-level model before writing PlusCal.

# Skill: TLA+ Concurrency Audit for Existing Repos

## Purpose
Audit an existing codebase for concurrency bugs using TLA+/PlusCal and the TLC model checker.
This is a design-level audit. You do NOT write production code, and you do NOT rewrite the app.

## When to use
- User asks to model, verify, or audit concurrent behavior of an existing repo.
- User points at a job queue, worker pool, lease/lock system, transaction boundary, retry loop, or multi-actor workflow.
- Do NOT use for CRUD-only, single-threaded, or already-proven-correct flows.

## Hard Rules (Anti-Hallucination)
1. NEVER claim "TLC verified this." When Java and `tla2tools.jar` are available, run TLC and report its actual output. Only when TLC is unavailable, perform the bounded walk in Phase 5 and label the result as manual, never as verified.
2. ALWAYS state the exact bounds you checked (processes, max events, max claims).
3. NEVER invent TLA+ operators. Use only standard TLA+ / PlusCal syntax:
   `EXTENDS Naturals, Sequences, TLC`, `VARIABLES`, `Init`, `Next`, `[]`, `<>`, `/\`, `\/`, `=>`, `~`, `\in`, `DOMAIN`.
4. Keep each model ≤ 150 lines of PlusCal. If the real flow won't fit, split it.
5. If the code is sequential/CRUD, say so and abort — recommend tests instead.
6. If the user gives an empty flow section or contradicts the code, stop and say so.
7. If you cannot confirm a behavior from the code, ask up to 5 clarifying questions BEFORE modeling.

## Process

### Phase 0 — Locate the real concurrency
Read the code. Do not trust the user's summary. Identify:
- What is shared state?
- What is the lock/transaction/fence mechanism?
- What are the actual atomic steps?
- Which flows are genuinely concurrent vs. sequential?
Report which flows qualify and which do not.

### Phase 1 — Diff abstraction vs. code
Before modeling, output a table comparing the user's (or default) abstraction to the actual code:
| Abstract assumption | What the code does | Model fix |
Flag every mismatch: collapsed states, missing guards, allowed-but-rare writes, real vs. vacuous invariants.
This step catches "modeled a toy" mistakes early.

### Phase 2 — Split into bounded models
Never model the whole system in one file. Split by failure mode:
- Model A: the core mechanism (e.g. fencing + lease expiry)
- Model B: the adjacent race (e.g. check-then-act / 409 vs. enqueue)
- Model C: the messy path (e.g. delete during processing) — only after A and B
Each model gets its own bounds and invariants.

### Phase 3 — Extract the high-level model (per model)
Output exactly:
- **State variables** (global abstraction only)
- **Processes** (concurrent actors)
- **Initial condition**
- **Key steps** (each as one atomic action; split check vs. effect where preemption matters)
- **Invariants** (restated to fit the code; reject vacuous ones explicitly)
- **Bounds** (exact)
- **Assumptions and what is left out**
- **Clarifying questions** with recommended defaults

Get approval on Phase 3 before writing PlusCal.

### Phase 4 — Write PlusCal
- ≤ 150 lines, one file, `EXTENDS Naturals, Sequences, TLC`.
- Variables exactly as approved.
- Labels on every step.
- Comments on each label.
- After PlusCal: TLA+ properties in `[]` form.
- Provide the exact local command to confirm (`tlc Model.tla` or Toolbox steps).

### Phase 5 — Manual bounded state-space walk
- Walk a happy path.
- Search for the adversarial interleaving that violates each invariant.
- If found: output the exact counterexample trace (State 0 → … → Violation).
- If not found: state plainly "holds at these bounds" + exact bounds + what remains unproven.
- Do not overstate. "No counterexample found at bound X" ≠ "verified."

### Phase 6 — Design fix (only if a bug is found)
- Propose the design-level fix, not an ad-hoc code patch.
- Update the model with the fix.
- Re-run the same adversarial interleaving.
- Flag any adjacent flow (e.g. delete path) that the fix does not cover.

## Required output template

For each model:

    Model <X> — <name>

    Purpose: <one line>
    Code locations: file:lines

    Abstraction vs code
    | Assumption | Code | Model fix |
    ...

    State variables
    Processes
    Initial condition
    Key steps
    Invariants
    Bounds
    Assumptions / left out
    Clarifying questions + defaults

    PlusCal (pluscal code block)
    Properties (tla code block)

    Manual trace result
    - Happy path: ...
    - Adversarial search: ...
    - Verdict: <counterexample trace OR holds at bounds>
    - Unproven: ...

    Local verification command
    tlc <file>.tla

## What NOT to do
- Do not model databases, SQL, payloads, UI, or HTTP.
- Do not model the whole system at once.
- Do not keep vacuous invariants to look thorough.
- Do not treat check-and-effect as one atomic step if the real code has a gap between them.
- Do not claim verification.
- Do not proceed past Phase 1 if the user's abstraction contradicts the code.
- Do not write a model when the flow has no real concurrency.
