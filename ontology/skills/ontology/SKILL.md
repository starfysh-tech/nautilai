---
name: ontology
description: 'Local-first, technology-agnostic map of how an application works (areas of responsibility, actors, capabilities, domain concepts, processes, events, rules, decisions) that coding agents query before reading code and keep current as they work. Use when the user runs /ontology, says "set up the ontology", "map this codebase", "what depends on X", "where is X handled", "how does X work", or when starting a coding task in a repo that has a .ontology/ directory. Subcommands: setup | refresh | (default) query.'
argument-hint: "[setup | refresh | <question>]"
---

> **Codex** — Run the bundled Python engine from the target repository. Use AGENTS.md for project instructions and for any approved onboarding guidance. Keep the map under .ontology/.
>
> Resolve `${CLAUDE_PLUGIN_ROOT}` in all instructions against the parent of this skill’s `skills/` directory. Quote the absolute path and ignore Hermes paths.

# Ontology

> **omp / pi:** these runtimes don't expand the `CLAUDE_PLUGIN_ROOT` variable. Wherever it appears unexpanded — in this file or in any file it sends you to — replace it with the plugin root: the parent of this skill's `skills/` directory. This is the one path substitution you may make yourself. It does not apply under Hermes, which installs only the skill folder.

A typed graph of how this repo's application works, stored in `<repo>/.ontology/`.
`schema.json` says which types and relations exist and may list the competency
questions the map is meant to answer; `graph.jsonl` is an append-only log of changes.
The engine rejects any write that breaks the schema.

## What belongs in it

The map holds stable domain behavior an agent needs to orient: who acts, what they can
do, which things the domain deals with, and which promises hold. Do not force in what is
better found elsewhere. Step-by-step flows, timing, UI, prices and configuration values
live in the code and config; leave them out rather than squeeze them in. The map still
stands alone: it never links to or refers to the repo's docs or code.

Behavior only, in the domain's own words. Code does not belong anywhere in the graph: no
file paths, line numbers, languages, frameworks, libraries, vendors, classes, functions,
tables, endpoints, or queues, in any property, name, or summary. Name an outside system
by its role ("Payment provider"), not its product. When users know the outside system by
a vendor or product name, put that name in the Actor's `aliases`; that is where users'
words go. A good test: the entry should stay true if the code were rewritten on a
different stack.

The map records what the system should do, and each Capability says whether an actor
can use it today. Its `availability` takes one of four values. Decide it with two
questions:

1. Can an actor start it from the product, through an entry point such as an app launch,
   a screen, a route or a command? If not, set `built_not_reachable` when the code
   exists, or `planned` when it is not built.
2. If an actor can start it, does it produce its real outcome? If it does, set
   `available`. If the outcome is a placeholder, a fake or empty, set `stubbed`.

Trace the path from the entry point before you set `available` or `stubbed`. A
"Pay by invoice" button that an actor can press, and that confirms the order without
recording any payment, is `stubbed`. So is a visible option that an actor can change
but that changes nothing, such as an "Email me a receipt" box that sends nothing. A
service that nothing in the product constructs is `built_not_reachable`.
Never describe the real outcome of a Capability that is not `available` as something the
actor gets today, in a summary, a Rule or an expected answer. Describe a stubbed outcome
as what it is, for example "confirms the order without recording a payment".

Some Capabilities do not fit the four values cleanly: behind a feature flag, present
only in development or test builds, dependent on a user setting or a device capability,
built but outdated or superseded, half-finished, simulated on purpose in a demo or pilot
(it records what would happen but contacts no outside system), real in what it records
but not in the outside outcome it stands for, or something else. Never decide these
silently. Present each case to the user with the options and the tradeoff of each,
recommend one, and record the user's choice. For example, `available` tells an agent
the code path is live and must keep working, but overstates it for users who never see
it; `built_not_reachable` matches what users get, but can lead an agent to treat live
code as dead. Whatever the user chooses, state the condition in the Capability's
`summary`, for example "only in development builds" or "only when the shop owner turns
on gift wrapping". List each such call in your report with the choice made.

The `summary` command marks each Capability that is not `available` with `[stubbed]`,
`[built, not reachable]` or `[planned]`. The command adds the marker. Never write it into
a Capability's own `summary` text, or the overview shows it twice.

Some behavior starts without a person or an outside system asking for it: at launch, on
a schedule, or when a list is empty. Restoring a starter catalog when it is empty,
releasing expired holds, migrations and a nightly refresh are examples. Record it as a
Capability that an Actor of kind `time` (for a schedule) or `system` (for the product's
own start-up or empty-state work) uses, with its `availability`. Such behavior can undo what an actor did, so an answer about
deletion or persistence accounts for it.

A `Rule` or `Decision` is a business promise or policy, such as who may refund an order
or what data never leaves the device. Promises about who pays, when someone is owed
something, and what they never lose belong in the map: "a customer is never charged for
an order that does not ship" is a Rule. The mechanics behind such a promise are implementation, so leave them
out: step order, retries, waits, timeouts, when a charge is settled, and how a ledger
records it.

A Rule is a promise the system can break, so breaking it is a bug. Test each one: a Rule
names a mistake that would still compile and pass type checks. If you cannot describe a
believable change to the system that breaks it, it is not a Rule. A fact about a thing
belongs in its Concept's definition. A physical or outside constraint the system cannot
break, such as "the carrier does not deliver to post office boxes", also goes in the
definition of the Concept it limits. "A customer is never charged for an order that does
not ship" passes the test: a change that charges before the order ships breaks it.

Every Rule in the map is a promise the code keeps today, as of its area's `reviewed`
date and `reviewed_commit`. An Area's `reviewed_guidance` records the guidance revision
it was checked under; refresh re-checks an area behind the current revision even when
its code is unchanged. Write a Rule only after you confirm it in the code. When the user states an intent
the code never checks, that is a known bug: put it in your report, not into the map.

A Rule can be broken in two ways. A path built to bypass the check, such as a reset
command, a seed loader or an import, narrows the Rule: "every change made in the
product leaves a history entry". A defect in a check the code does make, such as two
simultaneous requests both passing it or a crash skipping a cleanup, does not: keep the
Rule as the promise, make every expected answer it touches say what the code actually
does, and report the defect as a bug. Narrowing a Rule around a defect teaches an agent
to preserve the bug. Check each Rule against maintenance commands and scripts, seed and
demo data, imports, each input format it covers, simultaneous requests, and exits other
than a clean one before you write it.

A Rule states the outcome the product promises, not the check that enforces it. "No two
links on the same domain share a short address" is the promise. "Creating a link refuses
a short address another link already uses" describes the check, and it stays true while
two simultaneous requests both pass the check and create duplicates. A Rule written as
what the code checks on each request, such as "X refuses Y" or "each save checks Z", is a
Rule narrowed around a defect: reword it as the outcome and keep the defect in the
report as a bug.

Every defect you find, whether it breaks a Rule or not, goes into each expected answer it
touches and into an entry that answer lists in `answered_by`. A defect that is only in
your report is not in the map, and the next agent repeats the mistake. A promise
in a product document in the repo that the code does not keep also goes in your report,
as a candidate for the user to confirm.

A Rule states the promise the product means to keep, not a limitation that exists only
because a Capability is `stubbed`, `built_not_reachable` or `planned`. Put that
limitation in the Capability's `summary` instead, or an agent that finishes the
Capability is told it broke a Rule. When sharing reviews is stubbed, "customers never see
other customers' reviews before they are approved" is a Rule; "customers never see other
customers' reviews" is not.

Every Rule says where it holds when it does not hold everywhere, for example "at the same
branch" or "for the same account". Claiming more than the code delivers is an error: "a
member borrows at most five books" was wrong because each branch counted only its own
loans. A Rule about identity also says how the thing is recognised, in domain terms: "a
patient is recognised by date of birth and insurance number, even when their name
changes", not only "a patient is recognised".

Name each thing one way. A Concept's `aliases` are other names for it that are fine to
use. Its `avoid` lists banned synonyms: words that mean this Concept but should not be
used, such as "client" on a Concept named Customer. Its `distinct_from` lists words that
sound related but mean something else, each as `"word: how it differs"`, such as
`"Account: the login a customer signs in with, not the customer"`. Before you put a word
in `avoid`, confirm it means this same Concept. A word that names something else, such as
"password" on a credential, goes in `distinct_from`. A format or file-type name, such as
CSV or PDF, is not an alias of a Concept. Leave it out, or name it in the definition
when users choose between formats. An Actor's `aliases` are the other names users know
it by, such as an outside system's product name.
`validate` warns when one term names two entries (a Concept's or an Actor's name or
alias), or names one and is in a Concept's `avoid`.

Keep it small. Record what helps answer the competency questions that `summary` prints.
A screen is not a Concept, and a timer or poller is not an Actor: the passage of time is
one Actor of kind `time`, however many timers the code runs. Link concepts with
`owns`, `identified_by`, `derived_from`, or `is_a`; `relates_to` is the fallback when
none fits. Record a lifecycle step as a `changes` link with `from_state` and `to_state`.

- **States.** Record only the states the code can enter. A state that only seed or demo
  data puts a record in, and no product action enters, is recorded too: say in the
  Concept's definition that only seed or demo data holds it. A state that nothing
  enters, not even seed data, goes in your report, not in the Concept's `states`.
- **Lifecycles.** One link holds one set of props, so one Capability records its overall
  change on a Concept: `from_state` lists the states it starts from, and `to_state` lists
  the states it can end in. When the step-by-step mapping matters, split the Capability
  into one per outcome. Otherwise leave the step order to the code.

- **A thing and the record of it.** When a real-world thing and the system's record of
  it have different lifecycles, keep them as two Concepts linked with a typed relation,
  for example a physical copy of a book and the library's catalog record for it. Never
  give one Concept states from both.
- **Derived values.** A Concept whose value is derived, such as a balance or a total,
  says in its definition what it is derived from, in domain terms ("fines charged minus
  payments received"), and links to those Concepts with `derived_from`. Exact numbers and prices stay out.
- **Kinds with different permissions.** When kinds of a thing are allowed different
  things, such as appointment types patients may book online and ones only staff may
  book, model the kind as a Concept with `states` or as an `is_a` hierarchy, and add one
  Rule for what each level permits. The list of which item is of which kind stays in the
  code.

The engine enforces the structural part. Each type accepts only its defined properties,
so a property such as `framework` or `path` is rejected, and a `sources` field is
refused. Link props are closed per relation: `changes` takes `from_state` and `to_state`
(each one state or a list of states), `relates_to` takes `kind` and `note`, and the rest take
none. A link from an entity to itself is refused for every relation. An `add` with an explicit id must use the type's prefix. Free text it can only flag:
`validate` warns when a name, summary or definition looks like code (a file name with a
code extension, a path, `::`, a call such as `foo()`, a camelCase
identifier, a URL). Reword the text in domain terms. When the flagged word is a genuine
domain term, such as a product or vendor name kept as an approved vocabulary exception,
add it to `text_lint_allow` in `schema.json` with the user's OK. The warning is never an
error, and keeping code out of the text stays your job.

## Engine

Run every command as:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ontology.py <command> [args]
```

Below, `ontology.py` means that full invocation. Never fall back to a relative
`scripts/ontology.py`; the plugin cache path changes on every update. The engine needs
Python 3.10+ and nothing else. It finds the store at `$ONTOLOGY_DIR`, else
`<git root>/.ontology`.

## Route on the argument

| Argument | Do |
|---|---|
| `setup` | Run the onboarding wizard: [`workflows/setup.md`](workflows/setup.md) |
| `refresh` | Review the map against current behavior: [`workflows/refresh.md`](workflows/refresh.md) |
| anything else, or invoked automatically | Follow "Using the ontology while coding" below |

## Using the ontology while coding

1. **Check for a store.** Run `ontology.py status`. If `exists` is false, say once that
   `/ontology setup` builds one, then carry on without it. Never start the wizard unasked.
2. **Orient before reading code.** Run `ontology.py summary` at the start of a task.
   Then narrow down:
   - `find --text <word>` or `find --type <Type>` to locate something by name.
   - `get --id <id>` for one entity and its relations.
   - `neighbors --id <id> --depth 2` for what surrounds it (`--rel`,
     `--direction in|out|both`).
   - `path --from <id> --to <id>` for how two parts connect.
   - For a question of a known shape, use the query recipes below.
3. **Treat it as a map, not as proof.** The graph says what the system should do; the
   code says what it does. The map cannot tell you where behavior lives, so find the
   code yourself, and cite it as `file:line` from the code, never from the graph. A Rule
   held when its area was last reviewed; check the code before you say it still holds. A
   Capability whose `availability` is `built_not_reachable` or `planned` is not
   something an actor can use today. A `stubbed` Capability can be started, but its
   outcome is a placeholder or empty. Say so when you mention either.
4. **Check the rules before you finish.** For each capability or concept the task
   changed, run `rules --id <id>`. In your final message, say in one line per Rule
   whether the change keeps it, with `file:line` evidence from the code. If a Rule no
   longer holds, stop and ask the user before you finish.
5. **Write back what the task taught you.** Apply these and list them in your final
   message:
   - a new entity or relation for behavior you confirmed in code, described in domain
     terms
   - a correction to an entity in the area you touched that the code contradicts,
     including a Capability's `availability` when the task made it reachable, cut it
     off, or replaced a placeholder outcome with the real one

   Ask the user first, and never decide alone, for:
   - removing or merging an entity
   - adding or changing a `Decision` or `Rule` (these record intent, not code)
   - adding, changing or removing a competency question
   - editing `schema.json`
6. **Never record a secret.** The engine rejects properties named like secrets
   (`password`, `token`, `api_key`, …) but cannot see values.

The log is append-only, so every applied write is recoverable from `graph.jsonl`;
`compact` keeps timestamped backups.

## Query recipes

| Question | Run |
|---|---|
| What does the map answer, and what is still open? | `summary` (each question is marked `[answered]`, `[open]` or `[out of scope]`, with its expected answer) |
| Can an actor use X today? | `get --id X` and read its `availability`; `summary` marks a Capability that is not `available` as `[stubbed]`, `[built, not reachable]` or `[planned]` |
| What rules apply to X? | `rules --id X`: rules on X, on the concepts X changes or reads, on X's area and its ancestor areas, on X's `is_a` ancestors, and, for a Concept, on the Capabilities that change or read it and on those Capabilities' areas, each with `via` saying why it applies |
| Who can do X? | `neighbors --id X --rel uses --direction in` |
| What changes concept C, and how? | `neighbors --id C --rel changes --direction in`; each link shows its `from_state` and `to_state` |
| Why is X like this? | `neighbors --id X --rel governs --direction in` |
| What owns C? | `neighbors --id C --rel owns --direction in` |
| What identifies C? | `neighbors --id C --rel identified_by --direction out` |
| What does area A cover? | `neighbors --id A --rel part_of --direction in` |
| What does X depend on? | `neighbors --id X --rel depends_on --direction out` |
| What can a change in area A break? | `neighbors --id A --rel depends_on --direction in`: the areas that cannot work without A |

If a question has no recipe and the map cannot answer it, the answer is probably better
found in the code. Read the code; do not grow the map to cover it.

## Command reference

| Command | Purpose |
|---|---|
| `status` | Whether a store exists, where, shared or local, counts (`records` counts the records replayed from the log; one batch line holds many), the current `guidance_revision`, and `areas_behind_guidance`: each reviewed Area last checked under an older guidance revision, with that revision (an Area with no `reviewed_guidance` counts as revision 1) |
| `summary [--limit N]` | Markdown overview: counts by type, the main areas (each with its review, as "(reviewed YYYY-MM-DD at abc1234)", and `[guidance 2 < 3]` when it was checked under an older guidance revision), actors, concepts (each with its definition, aliases and avoided words), capabilities (each one that is not `available` marked `[stubbed]`, `[built, not reachable]` or `[planned]`), the rules (each with its statement), and each competency question marked `[answered]`, `[open]` or `[out of scope]` |
| `types` | The schema: every type, property, and relation with its description |
| `find [--type T] [--where JSON] [--text S]` | Search entities. Each `--text` hit carries `matched`, the property that matched |
| `get --id ID` | One entity with incoming and outgoing relations |
| `neighbors --id ID [--rel R] [--direction in\|out\|both] [--depth N]` | Walk the graph, showing each link's props (`--dir` still works) |
| `rules --id ID` | The Rules that apply to an entity, each with its `id`, `statement` and `via`: on it directly, on a concept it changes or reads, on its area or an ancestor area, on an `is_a` ancestor, or, for a Concept, on a Capability that changes or reads it (`via` is that Capability's id) |
| `questions list` | The competency questions, numbered, with `answered_by`, `expected` and `status` |
| `questions add --text T [--answered-by a,b] [--expected E] [--status answered\|out_of_scope]` | Add a question |
| `questions update --n N [--text T] [--answered-by a,b] [--expected E] [--status answered\|out_of_scope\|open]` | Change question N |
| `questions remove --n N` | Remove question N |
| `path --from ID --to ID [--max-depth N]` | Shortest connection, either direction |
| `add --type T --props JSON [--id ID]` | Add an entity; id defaults to `<prefix>:<slug of name>`, and an explicit id must start with the type's prefix |
| `update --id ID [--set JSON] [--unset a,b]` | Change properties |
| `remove --id ID` | Remove an entity and every relation touching it, and drop it from every question's `answered_by` |
| `rename --id OLD --to NEW` | Change an id and repoint all its relations and every question's `answered_by` |
| `merge --from DUP --into KEEP [--force]` | Same type only: move DUP's relations onto KEEP, add DUP's name to KEEP's aliases where the type has them, point questions at KEEP, remove DUP. When a text prop has a value on both and they differ, KEEP's text wins and the result lists DUP's under `overridden`. Refuses on a text prop only DUP has (it is not carried over), on other differing props, and on conflicting edges, and names each conflict; `--force` proceeds, drops DUP's conflicting edges (such as a second `part_of` on a relation that allows one), and lists them under `conflicting_edges`. Ask the user first |
| `link` / `unlink --from ID --rel R --to ID [--props JSON]` | Add or remove a relation. An identical repeat is a no-op. The same link with different props replaces them: the result lists the old ones under `replaced_props` with a warning, because one link holds one set of props. A link from an entity to itself is refused |
| `apply --file F\|- [--dry-run]` | Apply a JSONL batch; all or nothing. Both forms return only the `warnings` the batch introduces; run `validate` for the full list |
| `validate` | Re-check the whole graph, e.g. after editing the schema. Returns `valid`, `errors` and `warnings` (see below) |
| `upgrade-schema [--apply] [--exclude a,b]` | Compare the store's `schema.json` with its template and print what the template adds (types, properties, relations, relation props, summary types, and new values of an existing enum under `added.enum_values`). It proposes every template type and relation the store lacks, including ones the user deleted on purpose; show the list and pass `--exclude` for those. Writes nothing without `--apply`; with it, writes the additions and reports validity. Beyond adding enum values, it never removes or changes an existing definition, and it never touches the competency questions or `text_lint_allow`. Ask the user before `--apply` |
| `compact` | Rewrite the log as a snapshot; keeps original timestamps and the 5 newest backups |
| `init --template application\|empty [--shared] [--force]` | Create the store (the wizard runs this) |

Global flag: `--compact` prints one-line JSON instead of indented JSON.

Every write, whether a single command or `apply` (dry run or real), returns only the
warnings it introduced. Run `validate` to see every warning in the graph.

Exit codes: 0 success, 1 validation failure or not found, 2 bad usage or no store.
Errors print to stderr and name the failing op. A name with no ASCII letters or digits
cannot make an id; pass `--id` (or `"id"` in a batch).

### Competency questions and `validate`

`schema.json` lists `competency_questions`. Change them with the `questions` command,
never by editing `schema.json` by hand. A stored question looks like this:

```json
{"question": "Who can refund an order?", "answered_by": ["cap:refund-an-order", "actor:support-agent"], "expected": "A support agent can refund an order, and never for more than was paid.", "status": "answered"}
```

`status` is `answered` or `out_of_scope`; a question with neither is open, and
`questions update --status open` reopens one. `expected` is the answer the map should
give, in one to three sentences. Every clause of an `expected` answer must be stated in
an entry listed in its `answered_by`; an answer the map cannot give is not the map's
answer. Check every clause of an `expected` answer in the code as strictly as a Rule, including edge behavior such as undo, cancellation and failure
partway through. When it mentions a Capability that is not `available`, it says so, and
it names a stubbed outcome for what it is. An answer about deletion or persistence
accounts for behavior no actor starts, such as a starter catalog restored at launch.
`rename`, `merge` and `remove` keep `answered_by` in
step; a question that loses its last id goes back to open.

`validate` reports an `answered_by` id that does not exist as an error. It reports these
as warnings and still exits 0:

- a question with no answers that is not `out_of_scope`
- an answered question with no `expected` answer
- a Capability with no `part_of`
- a Rule that constrains nothing
- a Concept, Capability or Rule that serves no question: it is in no `answered_by` list
  and not one hop from an entry that is. An entry also counts as covered when it sits in
  an area, or under an ancestor area, that a Rule in an `answered_by` list constrains, as
  `rules --id` walks areas. Before any question has `answered_by` ids, one warning says
  coverage is unchecked "(expected before questions are answered)"
- a term that is the name or alias of two entries (Concepts, or Actors through their
  `aliases`), or one entry's name or alias and a Concept's `avoid`
- a word from a Concept's `avoid` in any entry's free text
- an Actor's alias in another entry's free text, or in the Actor's own name or summary
- free text that looks like code
- a reviewed Area last checked under an older guidance revision than the current one
  (its `reviewed_guidance` is lower, or missing, which counts as revision 1); refresh
  re-checks it. An Area with no `reviewed` date gets no such warning

The three free-text warnings skip any term in `text_lint_allow`. Treat warnings as gaps to fix or to leave out on purpose, not as noise.

### Batch format

One JSON object per line. `apply` checks the whole batch against the graph as it would
be after each earlier line, and writes nothing if any line fails. The engine stores a
batch as one line of the log, so a crash leaves the batch wholly applied or wholly
absent; a truncated last line is ignored with a warning.

```jsonl
{"op":"add","type":"Area","props":{"name":"Billing","responsibility":"Charges customers and records what they owe"}}
{"op":"add","type":"Actor","props":{"name":"Support agent","kind":"person"}}
{"op":"add","type":"Capability","props":{"name":"Refund an order","summary":"Return a customer's money for an order","availability":"available"}}
{"op":"add","type":"Concept","props":{"name":"Order","definition":"A customer's request to buy items","states":["placed","paid","refunded"]}}
{"op":"add","type":"Concept","props":{"name":"Cust","definition":"A person or business that buys from us"}}
{"op":"add","type":"Concept","props":{"name":"Client","definition":"A person or business that buys from us"}}
{"op":"add","type":"Rule","props":{"name":"Refund at most what was paid","statement":"A refund never exceeds the amount paid for the order"}}
{"op":"link","from":"cap:refund-an-order","rel":"part_of","to":"area:billing"}
{"op":"link","from":"actor:support-agent","rel":"uses","to":"cap:refund-an-order"}
{"op":"link","from":"cap:refund-an-order","rel":"changes","to":"term:order","props":{"from_state":"paid","to_state":"refunded"}}
{"op":"link","from":"rule:refund-at-most-what-was-paid","rel":"constrains","to":"cap:refund-an-order"}
{"op":"link","from":"term:cust","rel":"owns","to":"term:order"}
{"op":"update","id":"area:billing","set":{"summary":"Owns every movement of money"}}
{"op":"rename","id":"term:cust","to":"term:customer"}
{"op":"update","id":"term:customer","set":{"name":"Customer"}}
{"op":"merge","from":"term:client","into":"term:customer"}
```

The other ops are `{"op":"remove","id":ID}` and
`{"op":"unlink","from":ID,"rel":R,"to":ID}`. A `merge` line takes `"force": true` to
proceed past conflicts, dropping and listing what still conflicts.
