# TLA+ Concurrency Audit

Can an expired lease let two workers finish the same job? Point the skill at the claim and completion paths in an existing repo. It compares the intended guarantees with the atomic steps in the code, then asks you to approve the actors, invariants and bounds before writing PlusCal.

## Claude Code

Install with `/plugin install tla-concurrency-audit@nautilai`. Try `/tla-concurrency-audit Can a worker finish a job after another worker reclaims it?`

## Codex

[Add the marketplace](../docs/codex.md), run `codex plugin add tla-concurrency-audit@nautilai`, then invoke `$tla-concurrency-audit:tla-concurrency-audit` with the flow to audit.

## Reading the results

Each model covers one failure mode. Check its assumptions, exact bounds and omitted behavior before relying on a trace. A manual walk can expose a race but cannot establish correctness. Running TLC locally requires Java and `tla2tools.jar`.

This design audit uses **report** for every finding. It proposes a design change and revisits the failing interleaving without editing production code. For sequential CRUD flows, use tests instead.
