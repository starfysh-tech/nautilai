# ontology

A local-first, technology-agnostic map of how an application works, which coding agents
query before reading code. It covers areas of responsibility, actors, capabilities,
domain concepts, processes, events, rules, and decisions, described in the domain's own
words. An onboarding wizard seeds the map from the repo, and every write is checked
against a schema. The map holds behavior only, never code, and leaves out what is better
found in the code and config: step-by-step flows, timing, UI, prices, and configuration
values.

**Status: v0.** Early: the model and wizard are still being refined from real runs.
Expect the schema and the wizard's steps to change.

## Install

### Codex

[Add the marketplace](../docs/codex.md) once, then run `codex plugin add ontology@nautilai`.
Invoke `$ontology:ontology`.

Run the bundled Python engine from the target repository. Use AGENTS.md for project instructions and for any approved onboarding guidance. Keep the map under .ontology/.

### Claude Code

```text
/plugin install ontology@nautilai
```

## Usage

| Command | What it does |
|---|---|
| `/ontology setup` | Onboarding wizard: choose storage and vocabulary, agree the competency questions and the core Concept names, survey the repo for a skeleton map, account for every entry point, and set each capability's availability from a traced path, revise a question when the code shows a better one, approve the seed, check that the map answers each question and record the expected answer after confirming each clause in the code, optionally add a pointer to `CLAUDE.local.md` or `CLAUDE.md`, then report, listing each vocabulary exception for you to confirm |
| `/ontology refresh` | Review the map against the code: pick the areas whose behavior changed since each area's `reviewed_commit` or `reviewed` date (or as you name them) plus the gaps `validate` reports, run a guidance pass on each area checked under an older guidance revision even when its code is unchanged, compare, fix the map behind an approval, re-check each question against its expected answer, report a test for each Rule (or "no test found"), and mark each area reviewed |
| `/ontology <question>` | Answer from the map, e.g. "how does checkout work", "who can refund an order", "what depends on billing" |

The skill also loads on its own when a coding task starts in a repo that has a
`.ontology/` directory. It orients with `summary`, `find`, and `neighbors`, then records
behavior it confirms in code. Before it finishes a task, it runs `rules --id` on each
capability or concept it changed and says, per Rule, whether the change keeps
it, citing the code; if a Rule no longer holds, it stops and asks.

Natural-language triggers: "set up the ontology", "map this codebase", "what depends on
X", "where is X handled", "how does X work".

## How it works

- **What belongs in the map.** Stable domain behavior an agent needs to orient: who
  acts, what they can do, which things the domain deals with, and which promises hold.
  Step flows, timing, UI, prices, and configuration values are better found in the code
  and config, so the map leaves them out. It still stands alone: it never links to the
  repo's docs or code.
- **Reachability.** The map records what the system should do, and each Capability
  says whether an actor can use it today. Its `availability` comes from two questions.
  Can an actor start it from the product, through an entry point such as an app launch,
  a screen, a route, or a command? If not, it is `built_not_reachable` (the code exists)
  or `planned` (not built). If so, does it produce its real outcome? Then it is
  `available`; if the outcome is a placeholder, a fake, or empty, it is `stubbed`. A
  "Pay by invoice" button that confirms an order without recording a payment is
  `stubbed`, and so is a visible option that changes nothing; a service nothing constructs is `built_not_reachable`. The `summary` command marks each Capability that is not
  `available` with `[stubbed]`, `[built, not reachable]`, or `[planned]`; the marker is
  never written into a Capability's own `summary` text. The map never describes a real
  outcome an actor does not get today, and an expected answer names a stubbed outcome for
  what it is. Refresh re-checks availability in each area it reviews. A case that fits
  no value cleanly (behind a feature flag, only in development builds, dependent on a
  user setting, outdated, half-finished) is the user's call: the agent presents the
  options with their tradeoffs, recommends one, and states the condition in the
  Capability's `summary`. Behavior simulated on purpose in a demo or pilot, and a
  Capability that records something real while the outside outcome it stands for is
  not, are the same kind of call.
- **Rules are promises, checked on every path.** The wizard checks each Rule against
  maintenance commands and scripts, seed and demo data, imports, each input format it
  covers, simultaneous requests, and exits other than a clean one. A path built to
  bypass a check, such as a demo reset, narrows the Rule. A defect in a check the code
  makes, such as a race, does not: the Rule stays the promise, the expected answers say
  what the code actually does, and the report lists the bug, so an agent never learns
  to preserve it. The report lists what each Rule was checked against. A stub's limitation (no one can see a
  report yet, because there is no screen for it) is never a Rule; it goes in the
  Capability's `summary`. A Concept state that only seed or demo data holds is recorded
  and marked as such in its definition.
- **Every entry point is accounted for.** The survey lists the product's entry points:
  menus and their commands, screens and their buttons, settings switches, command-line
  commands, routes, and launch, scheduled and empty-state work. Each one maps to a
  Capability with its availability, or the report dismisses it with a reason. A
  reachable command stays in the map even when no question needs it, if an agent could
  mistake it for something destructive or for another capability, such as a "Rebuild
  index" admin command that could pass for deleting the catalog. With
  more than three candidate areas and a subagent tool, read-only subagents survey the
  areas in parallel; otherwise the wizard surveys them one at a time and says so in the
  report.
- **Behavior no one asks for.** The survey looks at what happens at launch, on a
  schedule, and on an empty state, such as restoring a starter catalog, releasing expired
  holds, migrations, or a nightly refresh. Each one is a Capability that an Actor of kind `time` or
  `system` uses, with its availability, and an expected answer about deletion or
  persistence accounts for it: a shop that restores its starter catalog whenever the
  catalog is empty does not delete those products for good.
- **Competency questions.** The wizard first drafts 5–10 questions the map must answer
  for an agent in this repo, such as "Who can refund an order?" or "What data never
  leaves the device?". Questions about step order, timing, UI, or settings are left out.
  You accept or edit them, and they are saved in `schema.json` as
  `competency_questions`, each with the `answered_by` ids that answer it, an `expected`
  answer of one to three sentences, and a `status` (`answered` or `out_of_scope`).
  Agents change them with `ontology.py questions list | add | update | remove`, not by
  editing `schema.json`. The survey reads code the first skim did not, so the wizard
  may revise a question when the code shows a better one: it proposes the change with
  the evidence and applies it on your OK. After the seed is applied, the wizard fills `answered_by`,
  tries to answer each question from the map alone, and writes down the answer it
  expects. Every clause of that answer must be stated in an entry listed in
  `answered_by`; when one is not, the wizard adds it to the right entry or adds the
  entry to `answered_by`, so refresh can find the whole answer in the map. It checks that answer as strictly as a Rule: it confirms each clause in the
  code, checks edge behavior the question touches (undo, cancellation, failure partway
  through, repeats, empty input), and lists `file:line` per clause in its report, never
  in the map. Where the code's edge behavior is a bug, the answer records what the code
  does and the report lists the gap. The wizard marks a question out of scope (with your OK) when the code answers it better.
  `summary` marks each question `[answered]`, `[open]`, or `[out of scope]` and shows its
  expected answer. `/ontology refresh` answers each question again and treats a
  mismatch with `expected` as a finding: either the map is wrong or the behavior changed.
- **Vocabulary first.** Before the survey, the wizard drafts the core Concept names with
  their `aliases`, `avoid` (banned synonyms, such as "client" for Customer) and
  `distinct_from` (words that sound related but mean something else, as `"word: how it
  differs"`). You agree the list, and every survey subagent names things from it, so
  parallel surveys do not invent duplicates. Before you see the list, and again at the
  seed review, the wizard checks that each `avoid` word means that same Concept and moves
  a word that names something else (such as "password" on a credential) to
  `distinct_from`. Format and file-type names, such as CSV or vCard, are not aliases.
  Each `find --text` hit says which property `matched`, so a hit on an alias or an
  `avoid` word is visible.
- **Warnings.** A write, whether a single command or `apply` (dry run or real), returns
  only the warnings it introduced; `validate` lists every warning in the graph.
  `validate` errors on an `answered_by` id that does not exist, and warns
  (exit 0) about open questions, answered questions with no `expected` answer,
  Capabilities with no area, Rules that constrain nothing, Concepts, Capabilities,
  or Rules that serve no question (an entry in an area that an answering Rule
  constrains counts as served, as `rules --id` walks areas), a term that names two entries (Concepts, or Actors
  through their `aliases`) or names one and is in a Concept's `avoid`, a word from a Concept's `avoid` used in any entry's text, an Actor's alias (a vendor or
  product name) used in other text, and free text that looks like code (a file name, a
  path, `::`, a call, a camelCase identifier, a URL), and a reviewed Area checked under an
  older guidance revision. Until the wizard fills `answered_by`, a dry
  run warns that coverage is unchecked "(expected before questions are answered)";
  that warning is expected. A genuine domain term, such as a product name
  kept as an approved vocabulary exception, can be listed in `text_lint_allow` in
  `schema.json` to silence that warning.
- **Rules are scoped promises.** A Rule is a business promise the system can break, such
  as "a customer is never charged for an order that does not ship"; how and when a charge is settled stays in
  the code. A Rule names a mistake that would still compile and pass type checks: if no
  believable change to the system could break it, it is a fact or a physical limit and
  goes in a Concept's definition instead. A Rule says where it holds when that is not
  everywhere ("at the same branch"), and an identity Rule says how the thing is recognised.
  Every Rule in the map is a promise the code keeps today, as of its area's `reviewed`
  date and `reviewed_commit`. An intent you state that the code breaks is a known bug: the report lists it,
  and the map leaves it out. `rules --id X` lists the Rules on X, on the concepts X
  changes or reads, on X's area and its ancestors, on X's `is_a` ancestors, and, when X
  is a Concept, on the Capabilities that change or read it and on those Capabilities' areas, each with its id, statement
  and the path it came through (`via`). A promise in the repo's product
  docs that the code does not keep goes in the report as a candidate for you to
  confirm, and the map leaves it out.
- **Rules point at tests.** Refresh, and setup's offer to deepen an area, report a test
  that would fail if each Rule broke, with `file:line`, or "no test found". A
  mock-only test does not count. The list is in the report only, never in the map.
- **Concept modeling.** A real-world thing and the system's record of it are separate
  Concepts when their lifecycles differ. A derived value, such as a balance, says in its
  definition what it is derived from and links with `derived_from`. Kinds with different
  permissions are a Concept with states or an `is_a` hierarchy plus one Rule per level;
  the catalog of members stays in the code. A Concept lists only the states the code
  can enter; a state the code declares but never enters goes in the report. One link
  holds one set of props, so a Capability records its overall change on a Concept;
  when the step-by-step mapping matters, the wizard splits the Capability by outcome.
- **Skeleton first.** The default seed is about 5–10 entries per area: areas, actors,
  the main capabilities, the core concepts, the business-level rules, and the seams,
  each Area's `depends_on` links to the other areas and outside systems it cannot work
  without. In a large product, every Area and its seams go in, but only the areas the
  questions are about are seeded; the rest stay unreviewed for refresh to pick up. The wizard checks every
  Rule against the code itself before you review the seed. Afterwards it offers to
  deepen one area at a time.
- **Overlap report.** After the map is written, the wizard lists where it repeats the
  repo's existing glossary or rules documents, by document and section. The report is
  for you only: the map never links to or imports those documents and stands alone.
- **Store.** `<repo>/.ontology/` holds `schema.json` (the allowed types and relations)
  and `graph.jsonl` (an append-only log of changes, replayed on read). A batch is
  stored as one synced line, so a crash leaves it wholly applied or wholly absent; a
  truncated last line is skipped with a warning.
  Override the location with `ONTOLOGY_DIR`.
- **Local first.** By default `.ontology/.gitignore` ignores the whole directory, so the
  map stays on your machine. Choose **Shared** in the wizard to commit it for teammates'
  agents.
- **Behavior only.** The `application` template defines Area, Actor, Capability, Concept,
  Process, Event, Rule, and Decision, plus relations such as `part_of`, `uses`,
  `realized_by`, `triggers`, `emits`, `changes`, `constrains`, and `governs`. Concepts
  link with `owns`, `identified_by`, `derived_from`, or `is_a`, and `relates_to` is the
  fallback when none fits. A `changes` link can carry `from_state` and `to_state` (each one state or
  a list) to record a lifecycle step. Link props are closed per relation, and
  `neighbors` shows them. An outside system is an Actor named by its role, and the
  product name users know it by goes in the Actor's `aliases`; the report lists each
  one with the vocabulary exceptions. Processes carry no step list; step flows stay in the code. An Area carries a
  `reviewed` date, a `reviewed_commit`, the code revision it was checked against, and a
  `reviewed_guidance`, the guidance revision it was checked under. Nothing in
  the graph points at code: no file paths, languages, frameworks, vendors, tables, or
  endpoints. Each type rejects properties it does not define, and the engine refuses a
  `sources` field. The `empty` template starts with no types. Either way, `schema.json`
  belongs to the repo and can be edited; `validate` re-checks the graph after an edit.
  Older stores: `upgrade-schema` adds new template fields (`--apply` writes them, with
  your OK), such as a Capability's `availability`, and new values of an existing enum,
  such as `stubbed`, reported under `added.enum_values`; nothing is removed. It proposes every template type and relation the store
  lacks, including ones you deleted on purpose; `--exclude` skips those.
- **Checked writes.** `scripts/ontology.py` rejects a write that names an unknown type or
  relation, misses a required property, breaks an enum, connects the wrong types, exceeds
  a relation's cardinality, closes a cycle in an acyclic relation, links to a missing
  entity, uses a property named like a secret, puts a prop on a link that its relation
  does not take, or sets a `from_state` or `to_state` that is not one of the target
  concept's `states`, or links an entity to itself. An explicit id must use its type's
  prefix. `apply` runs a batch all or nothing. Re-linking with different props replaces
  the link's props, lists the old ones under `replaced_props`, and warns that one link
  holds one set of props; an identical repeat is a no-op.
- **Corrections.** `rename --id OLD --to NEW` changes an id and repoints all its
  relations. `merge --from DUP --into KEEP` joins two entities of the same type: it
  moves DUP's relations onto KEEP, adds DUP's name to KEEP's aliases where the type has
  them, and removes DUP, in one atomic write. When only text props differ, KEEP's text
  wins where both have a value, and the result lists DUP's values under `overridden`.
  A text prop only DUP has is not carried over: `merge` refuses on it, on other
  differing props, and on conflicting edges, and names each conflict. `--force`
  proceeds, drops DUP's conflicting edges (such as a second parent on a relation that
  allows one), and lists them under `conflicting_edges`. Both also work as batch ops. `rename`, `merge`, and `remove` keep each
  question's `answered_by` in step; a question that loses its last id goes back to
  open. The wizard uses `merge` for duplicates found across parallel surveys.
- **No drift detection.** Because the map has no links to code, the engine cannot tell
  when code changes. `/ontology refresh` has the agent read the commits since each
  area's `reviewed_commit` (or, without one, since its `reviewed` date), decide which areas' behavior they touched, and review those
  areas against the code.
- **Guidance revisions.** The guidance on what a correct map contains improves, and a map
  checked under older guidance keeps the mistakes that guidance allowed. The engine holds
  a guidance revision, a whole number. `status` reports it with `areas_behind_guidance`,
  the reviewed Areas whose `reviewed_guidance` is lower or missing (missing counts as 1).
  `validate` warns about each one, and `summary` marks it `[guidance 2 < 3]`. Refresh runs
  a guidance pass on each: it re-checks the area's Rules, its Concepts' states and
  definitions, and its Capabilities against what the newer revisions added, even when the
  code is unchanged. Refresh's "Guidance revisions" table lists what each revision added.
- **What the agent may change.** It adds behavior it confirmed in code and corrects
  entities the code contradicts in the area it touched, then lists those writes. It asks
  before removing or merging an entity, changing a Decision or Rule, or editing the
  schema.

## Requirements

Python 3.10 or later. The engine uses only the standard library. Git is optional: with
git the engine stores the map at the repo root; without it, in the current directory.

## Conventions

- **Finding dispositions:** not a review skill. Its writes follow the same split:
  confirmed additions and corrections are applied and reported; removals, merges, and
  intent records (Decision, Rule, schema) are ask-user.
- **Runtimes:** Claude Code and Codex (plus omp/pi via the adapter line). It is not yet
  mirrored for Hermes. A port needs `scripts/` and `templates/` mirrored into the skill
  directory and a "Resource paths" section, per
  [`docs/conventions/dual-runtime.md`](../docs/conventions/dual-runtime.md).

## Tests

```bash
python3 ontology/tests/test_ontology.py
```

The suite builds throwaway repos (git and plain) in a temp directory and drives the CLI
as a subprocess. It is offline.

When guidance changes what a correct map contains, bump `GUIDANCE_REVISION` in
`scripts/ontology.py` and add a row to the "Guidance revisions" table in
`skills/ontology/workflows/refresh.md`. A test fails when the two disagree.
