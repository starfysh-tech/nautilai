# Setup wizard

Build this repo's ontology in one guided pass. `ontology.py` means
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ontology.py` throughout.

Stop after any step where the user wants to discuss. Nothing is written to the graph
before step 7's approval.

## 1. Preflight

1. Run `python3 --version`. Below 3.10, stop: say the engine needs Python 3.10+ and
   nothing else can stand in for it.
2. Run `ontology.py status`.
   - `exists: false` → go to step 2.
   - `exists: true` → ask with `AskUserQuestion`:
     - **Add to it (Recommended)**: run `upgrade-schema`. It lists every template type,
       property and relation the store lacks, including ones the user deleted on
       purpose, and writes nothing. If it lists additions, show them and ask which to
       skip. On the user's OK, run `upgrade-schema --apply --exclude <a,b>`, naming the
       types and relations to skip; it only adds to `schema.json`. If it added
       `availability` to Capability, set it on each existing Capability during the survey
       (step 6). If it added new `availability` values under `added.enum_values`, such as
       `stubbed`, re-check each existing Capability against the four values in step 6. Then run `summary` and skip to step 4. Keep the existing questions (`questions list`) unless the user changes them, and survey
       only behavior the map does not yet describe.
     - **Change sharing**: rewrite `.ontology/.gitignore` (see step 3 for both contents),
       report, and stop.
     - **Start over**: ask the step 2 questions first. `init --force` replaces
       `schema.json`, including its competency questions, so run `questions list` and
       keep the output, and copy `schema.json` to `schema.json.bak`. Rename
       `graph.jsonl` to `graph.jsonl.bak`, run `init --force` with the step 2 answers,
       then continue from step 4. Re-add any questions the user wants to keep with
       `questions add`. Say where both backups are.
     - **Cancel**.

## 2. Ask

Ask all three in one `AskUserQuestion` call:

1. **Storage**: Where should the ontology live?
   - **Local only (Recommended)**: `.ontology/` is git-ignored. Only your agents see it.
   - **Shared**: `.ontology/` can be committed so teammates' agents use the same map.
2. **Vocabulary**: Which types should the schema start with?
   - **Application (Recommended)**: how the application works, technology-agnostic: Area,
     Actor, Capability, Concept, Process, Event, Rule, Decision.
   - **Empty**: no types; you define them in `.ontology/schema.json`.
3. **Seed depth**: How much should I map now?
   - **Skeleton (Recommended)**: about 5–10 entries per area: areas, actors, the main
     capabilities, the core concepts, the business-level rules, and how the areas depend
     on each other. A large product is seeded in the areas the questions are about first.
     You can deepen one area at a time afterwards.
   - **None**: create an empty graph.

With **Empty**, seeding has no types to use, so treat it as **None** and say so.

## 3. Initialize

Run `ontology.py init --template <application|empty>` and add `--shared` for Shared.
The engine writes `.ontology/.gitignore`:

- Local: `*` (the whole directory is ignored, including the `.gitignore` itself)
- Shared: only `.lock` and `*.bak`

With seed depth **None**, go to step 9.

## 4. Competency questions

Decide what the map is for before surveying. Skim the README and the top-level structure,
then draft 5–10 questions the map must answer for an agent working in this repo. Write
them in the domain's words, for example:

- "Who can refund an order?"
- "What data never leaves the device?"
- "What states does an order pass through, and what moves it between them?"

The map holds stable domain behavior: who, what, which things, which promises. Leave out
questions that are really about step order, timing, UI, prices, or configuration values.
The code and config answer those better, and forcing them into the map makes it worse.

Show the list with `AskUserQuestion`: **Accept (Recommended)** or **Edit**. On Edit, take
the user's changes and ask again. Then record each question in the final list with
`ontology.py questions add --text "<question>"`. Leave `answered_by` and `expected`
empty for now. Never edit `competency_questions` in `schema.json` by hand.

Run `ontology.py validate`. It warns that each question has no answers yet; that is
expected until step 8.

These questions set the scope of the survey. Record only what helps answer them. The
survey may show a better question; step 6 says how to revise one.

## 5. Vocabulary

Agree the core names before anyone surveys. Parallel surveys that named things on their
own produced duplicates that had to be merged afterwards, so every survey starts from
one shared list.

Draft the core Concepts from the same skim, about 5–15 of them, each with:

- `name`: the word the domain uses, as users and the owner say it
- `aliases`: other names for the same thing that are fine to use
- `avoid`: banned synonyms, words that mean this Concept but should not be used. For
  example, a Concept named Customer avoids "client"
- `distinct_from`: words that sound related but mean something else, each as
  `"word: how it differs"`. For example, Customer has
  `"Account: the login a customer signs in with, not the customer"`

Put a word in `avoid` only when it means the same thing, and in `distinct_from` only when
it means something different. One word never names two Concepts. A format or file-type
name, such as CSV or PDF, is not an alias of a Concept. Leave it out, or name it in the
definition when users choose between formats. A vendor or protocol term the repo's own
glossary uses is a vocabulary exception; keep it only as the step 6 guidance below
allows, and note it for the report. An outside system's product name goes in the
`aliases` of the Actor named for its role, not on a Concept.

Self-check before you show the list: for each `avoid` word, confirm it means this same
Concept, and move any word that names something else (such as "password" on a
credential, or "merge" on a conflict resolution) to `distinct_from`.

When adding to an existing store, start from the Concepts already in it (`find --type
Concept`) and draft only the new ones.

Show the list with `AskUserQuestion`, in the same call as the competency questions or
right after them: **Accept (Recommended)** or **Edit**. On Edit, take the user's changes
and ask again. Nothing is written yet; the agreed list goes into the seed batch in
step 7.

## 6. Survey (read-only)

Read the code to learn how the application behaves, then describe that behavior in the
domain's own words. Base every candidate on code you actually read.
Skip vendored, generated, and build-output directories (`node_modules`, `vendor`,
`dist`, `build`, `.venv`, lockfiles, minified bundles).

**Leave out what is better found elsewhere.** The map holds stable domain behavior an
agent needs to orient: who acts, what they can do, which things the domain deals with,
and which promises hold. Step-by-step flows, timing, UI, prices and configuration values
are better found in the code and config. Leave them out rather than squeeze them into a
summary or a definition. The map still stands alone: it never links to or refers to the
repo's docs or code.

**Model behavior, never code.** Nothing about the code enters the graph: no file paths,
line numbers, languages, frameworks, libraries, vendors, classes, functions, tables,
endpoints, or queues, in any property, name, or summary. Name outside systems by role
("Email sender", not a product), and put the product name users say in that Actor's
`aliases`. The code is where you learn the behavior; it is not what you record. Ask of every candidate: would this still be true if the code were
rewritten on a different stack? If not, rewrite it or drop it.

**Account for every entry point.** List the product's entry points before you set any
`availability`. Check each kind:

- menus and their commands
- screens and their buttons
- settings switches and options
- command-line commands
- routes and endpoints
- work at launch, on a schedule, or on an empty state

Account for each entry point in the review. It maps to a Capability, with its
`availability`, or the report dismisses it with a reason. Several entry points can serve
one Capability. Keep a reachable command even when no question needs it, if an agent
could mistake it for something destructive or for another Capability. For example, a
"Rebuild index" admin command that an agent could take for deleting the catalog gets its
own Capability that says what it rebuilds. The list itself is for the review and the
report; record only the Capabilities, in domain terms.

**Set each Capability's `availability` from a traced path.** The map records what the
system should do, and each Capability says whether an actor can use it today. Decide
with two questions:

1. Can an actor start it from the product, through an entry point such as an app launch,
   a screen, a route or a command? Trace the path to the code that does it. If no path
   reaches it, set `built_not_reachable`, or `planned` when it is not built. A service
   that nothing in the product constructs is `built_not_reachable`.
2. If an actor can start it, does it produce its real outcome? If it does, set
   `available`. If the outcome is a placeholder, a fake or empty, set `stubbed`. A
   "Pay by invoice" button that an actor can press, and that confirms the order without
   recording any payment, is `stubbed`. So is a stock import an actor can start that
   records an empty run because no supplier feed is attached. So is a visible "Email me
   a receipt" option that an actor can turn on and off but that sends nothing: it is
   reachable, so it is not `built_not_reachable`.

When a Capability does not fit the four values cleanly, such as one behind a feature
flag or present only in development builds, ask the user as `SKILL.md` describes under
"What belongs in it", and state the chosen condition in its `summary`.

A recorded choice that the code never applies is not `available` either. Never describe
the real outcome of a Capability that is not `available` as something the actor gets
today. Describe a stubbed outcome as what it is. Never write a marker such as
`[stubbed]` into a Capability's `summary` text; the `summary` command adds it. Note each
path you traced, or the break in it, for the review.

**Look for behavior no one asks for.** Check what happens at launch, on a schedule,
and when a list or store is empty: restoring a starter catalog, releasing expired holds,
migrations, a nightly refresh. Such behavior can undo what an actor did. For example, a
shop that restores its starter catalog at every launch when the catalog is empty brings
deleted products back. Record each one as a Capability that an Actor of kind `time` (for a schedule) or
`system` (for start-up or empty-state work) uses, and set its `availability` with the
same two questions.

**Record what the code does, not what a document promises.** A README, a feature list or a
spec in the repo can promise more than the code keeps. Record what the code does. List
each promise the code does not keep as a candidate for the user to confirm in the report;
do not put it in the map.

**Rules and Decisions are business-level.** Record what the business or the owner would
state as a promise or policy: who is entitled to what, what data never leaves the
device, who pays and when, when the owner is owed something, what they never lose. "A
customer is never charged for an order that does not ship" belongs. Leave out how the app keeps the promise:
step order, retries, waits, timeouts, time windows, when a screen appears, when a charge
is settled, or how a ledger records it. Those are implementation, even when they sound
like behavior.

**A Rule is a promise the system can break.** If the code broke it, that would be a bug.
A Rule names a mistake that would still compile and pass type checks. If you cannot
describe a believable change to the system that breaks it, it is not a Rule: a fact
about a thing goes in its Concept's definition. A physical or outside constraint the
system cannot break, such as "the carrier does not deliver to post office boxes", also
goes in the definition of the Concept it limits. A limitation that exists only because a
Capability is not `available` is not a Rule either; it goes in that Capability's
`summary`, as `SKILL.md` describes.

**Scope every promise.** A Rule that does not hold everywhere says where it holds, for
example "at the same branch" or "for the same account". Claiming more than the code
delivers is an error. "A member borrows at most five books" was wrong because each
branch counted only its own loans; the true Rule says "at the same branch".

**Identity rules keep the "how".** A Rule about identity says how the thing is
recognised, in domain terms: "a patient is recognised by date of birth and insurance
number, even when their name changes". A Rule that says only "a patient is recognised"
answers nothing.

**Use the agreed vocabulary.** Name every Concept, and every mention of one in a summary
or statement, with the names agreed in step 5. Never use a word from a Concept's `avoid`.
If you need a Concept the list lacks, propose it with its `aliases`, `avoid` and
`distinct_from`, and list it as new for the review.

**Stay inside the skeleton.** Aim for about 5–10 entries per area, plus the Actors and
Concepts the areas share. Each one should help answer a competency question. If a
candidate answers none, leave it out. When the survey finds more areas than the
questions are about, record every Area with its `responsibility` and its seams (below),
but seed Capabilities, Concepts and Rules only in the areas the questions are about.
Leave each unseeded Area unreviewed, as below, and offer it in the report one area at a
time. The one
exception is a reachable command kept under the entry-point check above. `validate` may
warn that it serves no question; keep it, and give the reason in the report.

| Type | What to look for | Where the evidence usually is |
|---|---|---|
| Area | Groups of behavior that share one responsibility | README, top-level structure, how code is split by domain |
| Actor | Who triggers behavior or is acted on: roles, outside systems | Auth roles and permissions, inbound handlers, outbound clients |
| Capability | What an actor can do or get, as an outcome, and whether an actor can reach it today and get its real outcome; also what runs at launch, on a schedule or on an empty state | Entry points (app launch, routes, commands, UI screens), traced to the code that does the work. A README feature list says what is intended, not what is reachable |
| Concept | The things the domain deals with, what they mean, the states the code can enter | Models and schemas, status fields and the code that sets them, glossaries, recurring names |
| Rule | Business promises and policies that must always or never hold (see above) | Validations, guards, permission checks, constraints, tests named for a rule |

Processes, events, and decisions are not part of the skeleton. If a question seems to
need a step flow, rewrite the question or mark it out of scope in step 8; do not add
processes to answer it. The report in step 10 offers to add them one area at a time.

Give each seeded Area a `reviewed` date of today, in a git repo a `reviewed_commit`
of the current commit from `git rev-parse HEAD`, and a `reviewed_guidance` of the
`guidance_revision` that `ontology.py status` reports, since setup is its first review
(`"reviewed": "YYYY-MM-DD", "reviewed_commit": "<commit>", "reviewed_guidance": <revision>`).
Give an unseeded Area none of the three, so refresh treats it as unreviewed. If the working tree has uncommitted changes,
say so in the report: the commit does not include them.

**Modeling guidance:**

- Model the domain things themselves, not only information about them. If the app
  manages appointments, the appointment is a Concept with its lifecycle `states`, not
  just its time slot or its reminder.
- Record only the states the code can enter. Find where the code sets each state. A
  state that only seed or demo data puts a record in stays in `states`, and the
  Concept's definition says only seed or demo data holds it. A state that nothing
  enters, not even seed data, stays out of `states`; note it for the report.
- Prefer fewer, broader entries over a list of every screen or route: a capability is an
  outcome an actor cares about, and several entry points can serve one capability.
- A side effect or a policy is not a Capability. "A customer earns one loyalty point per
  order" is a Rule that constrains a capability.
- A Capability that removes, replaces or combines things says what is kept, what moves
  to another entry, and what is discarded. When one Capability's output loses
  information that another later deletes, say so in the Rule or summary that covers the
  deletion. For example, an export that leaves out order notes, followed by deleting the
  exported orders, loses those notes.
- Do not create a Capability and a Process with the same name.
- A screen or other UI element is not a Concept. Record the domain thing it shows.
- An actor is a role or an outside system that wants something or acts. A timer or
  poller is not an Actor; the passage of time is one Actor of kind `time`, however many
  timers the code runs. Neither is a network or other infrastructure the user only
  uses, unless it acts on the system.
- Keep a real-world thing and the system's record of it as separate Concepts when
  their lifecycles differ, for example a physical copy of a book and the library's
  catalog record for it. Link them with a typed relation. Never give one Concept states from both.
- A Concept's definition says what the thing is. It must not hide a rule, a price, or a
  matching procedure. Put a promise in a Rule, and leave prices and procedures out. A
  physical or outside limit on the thing does belong in its definition.
- A Concept whose value is derived, such as a balance or a total, says in its
  definition what it is derived from, in domain terms ("fines charged minus payments
  received"). Link it to those Concepts with `derived_from`. Leave out
  exact numbers and prices.
- When kinds of a thing are allowed different things, such as appointment types patients
  may book online and ones only staff may book, model the kind as a Concept with `states`
  or as an `is_a` hierarchy. Add one Rule for what each level permits. Leave the list of
  which item is of which kind in the code.
- Link concepts with a typed relation: `owns` (one concept holds or is responsible for
  another), `identified_by` (one concept is known by another), `derived_from` (one
  concept is computed from another), `is_a` (one concept is a kind of another). Use
  `relates_to` only when none of these fit, and say how with its `kind` and `note`
  props.
- `derived_from` is for computed things, such as a balance worked out from purchases. It
  is not for one thing becoming another. Record a lifecycle step as a `changes` link from
  the capability with `{"from_state": ..., "to_state": ...}`. Each value must be one
  of the target concept's `states`; either may be a list: `from_state` when several
  states lead to the same one, `to_state` when the outcome varies.
- One link holds one set of props, so a Capability records its overall change on a
  Concept: the states it starts from and the states it can end in. A second `changes`
  link to the same Concept replaces the first one's props. When the step-by-step
  mapping matters, split the Capability into one per outcome. Otherwise leave the step
  order to the code.
- Give each Capability a `part_of` link to its Area, and each Rule a `constrains` link
  to what it applies to. `validate` warns when either is missing.
- Record the seams. Link each Area with `depends_on` to every other Area and every
  outside-system Actor it cannot work without, for example a checkout area that depends
  on the inventory area and on the payment provider. Record a seam once, at the Area level,
  even when several of its Capabilities cross it. These links tell an agent what a
  change in one area can break elsewhere.
- If the repo's own glossary uses a vendor or protocol term and the user decides to keep
  it, treat that as a deliberate exception: keep a vendor term only in the `aliases` of
  the Actor named for its role, and keep a protocol term only as an alias on a Concept.
  Note every exception for the report in step 10.
- Write names, summaries and definitions in domain words. `validate` warns when free
  text looks like code: a file name with a code extension, a path, `::`, a call such as
  `foo()`, a camelCase identifier, or a URL. Reword it. When the flagged
  word is a vocabulary exception, such as a product name users say, propose adding it
  to `text_lint_allow` in `schema.json` instead, and note it for the report.

Decide whether to use subagents before the survey, from a quick count of candidate
areas: the top-level product features in the README and the code's main modules. This
count is an estimate; the survey settles the real Areas. When the count is more than
three and you have a subagent tool, give each candidate area to its own read-only
`Explore` subagent in parallel. Hand each one this section, the competency questions,
the agreed vocabulary from step 5, the per-area entry budget, the schema (run
`ontology.py types`), and the batch format from `SKILL.md`. Ask each for candidate ops as
JSONL, the code evidence for each candidate (for the review only), the path from an
entry point for each Capability, the area's entry points with each one's Capability or
dismissal reason, the other areas and outside systems the area cannot work without, and a list of anything it was unsure of. When the count is three or
fewer, or you have no subagent tool, survey the areas one at a time yourself. Say in the
report which of these applied.

**Revise a question when the code shows a better one.** The survey reads code the skim
in step 4 did not, and it can show a question that matters more, or an agreed question
that asks the wrong thing. Propose the change to the user with the code evidence. After
the user's OK, apply it with `ontology.py questions update --n <N> --text "<question>"`,
or with `questions add` or `questions remove`. Never edit `schema.json` by hand.

Use the ids the engine would generate (`<prefix>:<slug of name>`, prefixes in
`ontology.py types`) so links in the batch line up. The engine rejects an explicit id
without the type's prefix. A name with no ASCII letters or
digits needs an explicit `"id"`. Relate what you found with the relations
`ontology.py types` lists.

## 7. Review gate

1. If subagents surveyed separate areas, combine their batches and look for the same
   behavior recorded twice under different names. Cross-area behavior (a Rule that both
   a checkout area and a payments area see) is the usual case; identical ids are only the
   easy ones. For each pair, append a `merge` op to the batch,
   `{"op":"merge","from":"<duplicate>","into":"<clearer entry>"}`, instead of editing
   ids and links by hand. List each merge in the review so
   the user can drop the line to undo it.
2. Check every Rule yourself. Open the evidence for each one and confirm in the code
   that the promise holds as stated, and everywhere it claims to hold. A subagent's
   evidence alone is not enough. Before you keep a Rule, check it against each of these:
   - maintenance and admin commands, and the maintenance scripts the survey found;
   - seed or demo data and imports;
   - each input format or kind of request it covers, not just the first one you read;
   - two simultaneous requests;
   - exits other than a clean one: a crash, a killed process, a restart.

   Then tell the two kinds of break apart.
   - **A path built to bypass the check** (a reset command, a seed loader, an import, a
     repair script): scope the Rule to what does hold, and list the exception for the
     report. For example, "every change to an order leaves a history entry" becomes
   "every change to an order made in the product leaves a history entry" when a command
   that reloads demo orders writes no history.
   - **A defect in a check the code makes** (two simultaneous requests both pass it, a
     crash skips the cleanup, one input format slips past it): keep the Rule as the
     promise, because narrowing it would teach an agent to preserve the bug. Every
     expected answer the defect touches says what the code actually does, and the report
     lists the defect as a bug. A promise the code never checks at all is not a Rule;
     it is a known bug for the report.

   Record the checks per Rule for the report, one entry for each Rule: its id, then each
   of the five checks above with its result: holds, scoped (the bypass path), defect (the
   bug), or not applicable (why). One line that covers every Rule does not meet this;
   each Rule gets its own entry, however many Rules there are.

   Check each statement's wording. A Rule states the outcome the product promises, not the
   check that enforces it (see `SKILL.md`). A statement that says what the code checks on
   each request, such as "creating a link refuses an address already in use", narrows the
   Rule around any defect in that check. Reword it as the outcome ("no two links on the
   same domain share an address") and keep the defect as a bug.

   Narrow a Rule's scope to what the code supports,
   reword it, or move it to the uncertain list. Then name a believable change to the
   system that would break it and still compile; if you cannot, the Rule is a fact or
   a constraint of the world, so move it into its Concept's definition. When you
   shorten a Rule, keep its scope and, for an identity Rule, how the thing is
   recognised.

   Keep only Rules the code keeps today. When the user states an intent the code
   breaks, that is a known bug: list it in the report, not in the map. A promise from
   the repo's product docs that the code does not keep goes to the report's candidates.

   Check every Capability's `availability` yourself in the same way. Follow the traced
   path from an entry point to the behavior. Where the path breaks, set
   `built_not_reachable`. Where the path holds but the outcome is a placeholder, a fake
   or empty, or an option changes nothing, set `stubbed`. Reword any summary or Rule that
   describes a real outcome the actor does not get today, and remove any marker written
   into a `summary`.

   Check the entry-point list. Each entry point maps to a Capability or carries a
   reason it was dismissed.

   Check the seams. For each Capability, find every outside system it depends on and
   every other area whose records it changes. Confirm that its Area has a `depends_on`
   link to each one, and add any missing seam at the Area level.

   Check the vocabulary once more: each `avoid` word means its own Concept, and no
   format or file-type name sits in `aliases`.
3. Write the candidate batch to `.ontology/seed.jsonl`, including the Concepts agreed
   in step 5 with their `aliases`, `avoid` and `distinct_from`.
4. Run `ontology.py apply --file .ontology/seed.jsonl --dry-run`. Fix mechanical
   failures yourself: a wrong id in a link, a missing required property you can read
   from the code, a relation pointed the wrong way, a link prop the relation does not
   take, an implementation detail that has to come out. If a fix needs a guess about the
   code, take the candidate out and list it as uncertain.

   When a text prop has a value on both entries and the values differ, `merge` keeps
   the kept entry's text and lists the duplicate's under `overridden`. Read them: if the
   duplicate's text is the better one, put it on the kept entry with an `update` before
   the merge. A text prop only the duplicate has is not carried over. `merge` refuses
   on that, on other differing props, and on conflicting edges, such as a second
   `part_of` on a relation that allows one, and names each conflict. Resolve each one
   on purpose: copy what you want onto the kept entry with an `update` first, or drop
   the merge. `"force": true` drops whatever still conflicts, including the
   duplicate's conflicting edges, and lists it under `conflicting_edges`; add it only
   when the review lists what it drops.

   Read the dry run's `warnings` too. A write, dry run or real, returns only the
   warnings it introduces; run `validate` for the full list. Reword any text flagged as
   code-like, or that uses an `avoid` word or an Actor's alias, and fix any term
   reported as naming two Concepts or as one Concept's name and another's `avoid`. Edit `seed.jsonl` and
   dry-run again until the warnings left are ones you mean to keep.

   The dry run also warns that coverage is unchecked "(expected before questions are
   answered)", because `answered_by` is still empty. That warning is expected until
   step 8 fills `answered_by`. It is not a reason to change the seed.
5. Show the user a compact table per type: id, label, and where in the code you saw it.
   That evidence column is for this review only and is never written to the graph.
   Show each Capability's `availability`, with the entry point
   you traced it from or where the path breaks. List the dismissed entry points, each
   with its reason. After the tables, list the merges (with any text
   `overridden` and anything a forced merge drops), then the uncertain candidates, each
   with its reason.
6. Ask with `AskUserQuestion`:
   - **Apply all (Recommended)**
   - **Let me remove some first**: wait for their list, edit `seed.jsonl`, dry-run
     again, and ask again.
   - **Cancel**: leave `seed.jsonl` in place and stop.
7. On approval, run `ontology.py apply --file .ontology/seed.jsonl`, then delete
   `seed.jsonl`.

## 8. Answer the questions

Check that the map answers what it was built for.

1. For each competency question, find the entries that answer it, using the query
   recipes in `SKILL.md`. Run `questions list` for the question numbers.
2. Try to answer each question from the map alone, without the code. If the map's answer
   is wrong or incomplete, fix the entries. New or changed entries go through a dry-run
   and the user's OK, as in step 7.
3. When the map answers a question, draft that answer as `expected`: one to three
   sentences, in the domain's words, that the map should give every time.
4. Verify the draft as strictly as a Rule before you record it. Split it into clauses.
   First check that the map states each clause. Every clause must be stated in an entry
   listed in `answered_by`, in any of its properties: a definition, a summary, a Rule's
   statement, a Capability's `availability`, a Concept's `states`. When a clause is in no such entry, add it to the right entry, or add the
   entry that states it to `answered_by`. A clause no listed entry states is not the
   map's answer, and refresh cannot find it there. Then confirm each clause in the
   code. Note the `file:line` for each clause for the report; it never goes in the map. Where the question touches edge behavior, check
   it explicitly:
   - undo or revert: what exactly is restored, and whether the result can be invalid
   - cancellation or stop: which state the thing ends in
   - failure partway through: what is kept and what is reported
   - repeats and duplicates
   - empty input
   - deletion and persistence: whether behavior no one asks for, such as seeding at
     launch or on an empty list, brings data back

   If the code's behavior on an edge is a bug against the intent, write the actual
   behavior in `expected` and list the gap in the report. Do the same for every defect
   found in steps 6 and 7: find each question whose answer it touches, write what the
   code does into that `expected` answer and into an entry in its `answered_by`. A defect
   listed only in the report is not in the map. When the answer mentions a
   Capability that is not `available`, say so in the answer, and describe a stubbed
   outcome as what it is ("confirms the order without recording a payment"). Record it with
   `ontology.py questions update --n <N> --answered-by <id,id> --expected "<answer>"
   --status answered`. Refresh compares the map against this answer later.
5. If a question's answer is better found in the code or config (a step flow, a timing,
   a price, a setting), ask the user whether to mark it out of scope. On a yes, run
   `questions update --n <N> --status out_of_scope`. Do not add entries just to force
   an answer.
6. Run `ontology.py validate`. Fix any error (an `answered_by` id that does not exist).
   Give an `expected` answer to each answered question that lacks one. Keep the other
   warnings for the report: open questions, Capabilities with no `part_of`,
   Rules that constrain nothing, entries that serve no question, terms that name two
   entries or name one and are in a Concept's `avoid`, and free text that looks like
   code. Remove an entry that serves no question only with the user's OK.

## 9. Point agents at it

Coding agents load the skill when its description matches. A short pointer in the
agent memory file makes that dependable. Ask with `AskUserQuestion`:

- Local storage: offer **Add to `CLAUDE.local.md` (Recommended)** or **Skip**.
  `CLAUDE.local.md` should stay out of git. If `git check-ignore -q CLAUDE.local.md`
  fails, say so and offer to add it to `.git/info/exclude`.
- Shared storage: offer **Add to `CLAUDE.md` (Recommended)**, **Add to `AGENTS.md`**
  (only if that file exists), or **Skip**.

Append this block unchanged. If it is already present, leave the file alone.

```markdown
## Ontology

This repo has a typed, technology-agnostic map of how the application works in
`.ontology/`. Before reading code for a task, run `/ontology` (or the `ontology`
skill's `summary` and `find`) to orient, and record behavior you confirm in code. The
map holds behavior only; never add code details to it.
```

## 10. Report

Run `ontology.py summary` and `ontology.py validate`. Tell the user:

- entity counts by type, and the relation count
- where the store is, and whether it is local or shared
- each competency question as `summary` marks it: answered, open, or out of scope, with
  the expected answer for each answered one and the `file:line` that confirms each of
  its clauses
- each gap where the code's edge behavior is a bug against the intent, with the actual
  behavior the expected answer records
- each Capability that is not `available`, marked `stubbed`, `built_not_reachable` or
  `planned`, with where the path from an entry point breaks or what placeholder outcome
  it gives
- each Capability whose `availability` was the user's call because it did not fit the
  four values cleanly, with the choice made
- each Capability an Actor of kind `time` or `system` uses, with when it runs
- the seams: each area's `depends_on` links, and each Area left unseeded, offered one
  area at a time
- each entry point dismissed in the survey, with its reason, and each Capability kept
  only because an agent could mistake it for something destructive or for another
  Capability
- whether subagents surveyed the areas, or you surveyed them one at a time because there
  were three or fewer or no subagent tool was available
- each question revised after the survey, with the old text, the new text and the code
  evidence
- the promises in the repo's product docs that the code does not keep, as candidates
  for the user to confirm, and the states that nothing enters, not even seed data
- each Rule scoped in step 7 because a side path breaks it, with that side path
- each Rule kept despite a defect that breaks it, with the defect as a bug
- each defect, with the questions whose expected answers now state it, or "no question
  touches it"
- the per-Rule checks from step 7: one entry for each Rule, with the result of each of
  the five checks. One line that covers every Rule does not meet this
- the `validate` warnings left after step 8, and what you did about each
- each intent the user stated that the code breaks, as a known bug
- the merges made (with anything a forced merge dropped) and the uncertain candidates
  left out in step 7
- every deliberate exception to the vocabulary rule, one per line: the term, where it
  is kept (a Concept's name, an alias, an Actor's `aliases`, a definition), and why
  (users say it, or it is kept only as an alias). List each vendor or product name kept
  in an Actor's `aliases`. List each `text_lint_allow` entry here as well. Ask the user
  to confirm each one
- that `/ontology refresh` reviews the map against the code after behavior changes

**Overlap with existing docs.** List where the map repeats the repo's existing glossary,
domain, or rules documents, by document and section (for example, "`docs/glossary.md`,
Orders: 6 concepts"). This is information for the user only. The map never links to
or imports those documents and must stand alone; change nothing in the graph or in the
documents because of it.

**Deepen one area.** Offer to add decisions for one area the user names, and processes
or events only where a competency question needs them and the code alone does not make
the behavior clear. On a yes, survey that area only with step 6's rules, then run step 7's
review gate on the new batch. Then, for each Rule in that area, name a test
that would fail if the Rule broke, with `file:line`, or say "no test found". A test that
only exercises a mock, or that would still pass with the Rule broken, does not count.
This list goes in your report only, never in the map. Repeat for another area only when
asked.

Then stop.
