# Refresh

Bring the ontology back in line with the code. `ontology.py` means
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ontology.py` throughout. If `status` shows
no store, say that `/ontology setup` builds one, and stop.

## 1. Validate

Run `ontology.py validate`.

- Valid → step 2. Keep the `warnings` (open questions, answered questions with no
  `expected` answer, Capabilities with no `part_of`, Rules that constrain nothing,
  entries that serve no question, a term that names two entries or names one and is in
  a Concept's `avoid`, free text that looks like code, uses an `avoid` word or uses an
  Actor's alias) for step 3.
- An `answered_by` id that does not exist comes from a hand edit, or from a crash
  between the graph write and the schema write, since `rename`, `merge` and `remove`
  keep questions in step. Point the question at the right
  id with `questions update --n <N> --answered-by <id,id>`, and say so in the report.
- `schema:` errors mean `schema.json` itself is malformed. Report them and stop. The
  schema is the user's to fix.
- Entity or relation errors usually follow a schema edit. Show them and ask the user
  whether to fix each entity to match the schema or to change the schema back. Never
  pick one yourself.

## 2. Upgrade the schema

Run `ontology.py upgrade-schema`. It writes nothing; it lists every type, property and
relation the plugin's template has that this store's `schema.json` lacks, including ones
the user deleted on purpose. If `added` is empty, go on. Otherwise show the additions to
the user and ask which to skip; a schema edit is theirs to approve. On their OK, run
`ontology.py upgrade-schema --apply --exclude <a,b>`, naming the types and relations to
skip, and check that it reports the store valid. It only
adds: it can extend an existing enum with new template values, reported under
`added.enum_values`, but it never removes or changes an existing definition, and it never
touches the competency questions or `text_lint_allow`. If it added `availability` to
Capability, or added new `availability` values such as `stubbed`, add every area to the
review list in step 3, so each Capability gets its `availability` set or re-checked. If
it added `reviewed_commit` to Area, add every area to the review list too, so each one
gets a commit to anchor the next refresh. If it added `reviewed_guidance` to Area, every
reviewed area is behind the current guidance revision; step 3 picks them up from
`status`. Without `reviewed_guidance` in the schema, an area cannot record its guidance
revision, so the next refresh runs the guidance pass on it again.

## 3. Choose what to review

The map holds no links to code, so you decide what to re-check by reading the code.

- If the user named an area or capability, review that.
- Otherwise anchor each area on its last review. When the Area has a `reviewed_commit`,
  read `git log --stat <reviewed_commit>..HEAD` and work out whether those commits
  touched its behavior.
- When that commit is missing from the history (a shallow clone, a rewritten branch), or
  the Area has no `reviewed_commit`, fall back to its date:
  `git log --since="<reviewed> 00:00" --stat`. Say in the report which areas were
  anchored on a date.
- Areas with no `reviewed` date are always candidates. When most areas' code changed,
  review every area. Without git, ask the user what changed.
- Do not use the timestamps in `graph.jsonl` for this: they say when the map was
  written, not when an area was checked.
- Add the gaps `validate` and `summary` show: the areas an `[open]` question is about,
  a Capability with no `part_of`, a Rule that constrains nothing, or an entry whose text
  looks like code or whose name collides with another Concept's.
- Then check the guidance revision. Run `ontology.py status` and read
  `guidance_revision` and `areas_behind_guidance`. Each listed area was last checked
  under an older guidance revision (`validate` warns about it, and `summary` marks it
  `[guidance 2 < 3]`). An area on the review list gets the full review in step 5, which
  checks it against all current guidance. Each other listed area gets the guidance pass
  in step 4, even though its code is unchanged.

Propose both lists, the areas to review and the areas for a guidance pass only, and
confirm them with the user before reviewing.

## 4. Run the guidance pass

The guidance on what a correct map contains improves over time, and refresh otherwise
follows only code changes. An area checked under an older guidance revision keeps the
mistakes that guidance allowed, such as a missing seed-only state, until a guidance pass
re-checks it.

For each area in the guidance pass list, read its revision from `areas_behind_guidance`
and find the rows below with a higher revision. Run
`ontology.py neighbors --id <area> --depth 2` and `ontology.py rules --id <area>`. Then
read the code and re-check what those rows added:

- the area's Rules,
- the `states` and definitions of the Concepts its Capabilities change or read,
- its Capabilities and their `availability`,
- the expected answers that each defect in the area touches.

Use the matching rows of the finding table in step 5, with the same approvals: any
change to a Rule needs the user's OK. Do not re-check what the rows do not cover; the
area's code is unchanged, so the rest of its review still holds.

### Guidance revisions

| Revision | What it added |
|---|---|
| 1 | Every map checked before revision 2. An area with `reviewed` but no `reviewed_guidance` was checked under revision 1 |
| 2 | Each Rule is checked against side paths: maintenance and admin commands, seed and demo data, imports, and two simultaneous requests. A limitation that exists only because a Capability is not `available` is never a Rule; it goes in the Capability's `summary`. A Concept state that only seed or demo data holds is recorded in `states` and marked so in the definition. Behavior simulated on purpose, and a real record whose outside outcome is fake, are judgment calls for the user, presented with tradeoffs |
| 3 | A defect in a check the code makes (a race, a crash skipping a cleanup, an input format that slips past) no longer narrows a Rule: the Rule stays the promise, each expected answer it touches says what the code does, and the report lists the bug. Only a path built to bypass the check narrows a Rule. Each Rule is checked against each input format it covers and against exits other than a clean one, and every new or changed Rule is checked against the side paths the map already records |
| 4 | A Rule states the outcome the product promises, not the check that enforces it: a statement that says what the code checks on each request ("creating a link refuses an address already in use") is a Rule narrowed around a defect, so it is reworded as the outcome and the defect stays a bug. Every defect found, whether it breaks a Rule or not, goes into each expected answer it touches and into an entry in that answer's `answered_by`, not only into the report. Setup's report lists the side-path checks for each Rule separately |

When you finish an area's guidance pass, collect the same `update` that step 5 collects
at the end of a review: `reviewed`, `reviewed_commit` and `reviewed_guidance`. Apply the
pass's writes with the review's writes, after showing them to the user.

## 5. Review each area

For each area, run `ontology.py neighbors --id <area> --depth 2`, then read the code that
serves it and compare what the code does with what the map says. Re-check the
`availability` of each Capability in the area with the two questions in `SKILL.md`: can
an actor start it from an entry point, and does it then produce its real outcome? Look
for behavior no one asks for, such as work at launch, on a schedule or on an empty
state, as setup step 6 describes. A visible option that an actor can change but that
changes nothing is `stubbed`. When a Capability does not fit the four values cleanly,
such as one behind a feature flag, ask the user as `SKILL.md` describes under "What
belongs in it".

Check the area's seams: each `depends_on` link from the area still matches another area
or outside system the area cannot work without, and no such dependency is missing.

List the area's entry points, as setup step 6's entry-point check does: menus and their
commands, screens and their buttons, settings switches and options, command-line
commands, routes and endpoints, and work at launch, on a schedule or on an empty state.
Account for each one. It maps to a Capability, with its `availability`, or the report
dismisses it with a reason. Keep a reachable command even when no question needs it, if
an agent could mistake it for something destructive or for another Capability.

| Finding | Do |
|---|---|
| Map matches the code | Nothing |
| Entity wrong in a detail | Collect an `update` |
| Capability whose `availability` changed between any of `available`, `stubbed`, `built_not_reachable` and `planned`: an actor can now reach it, nothing reaches it any more, or a stubbed outcome became real (`available`) | Trace it from an entry point (an app launch, a screen, a route, a command) and collect an `update` to the new value. Reword any summary, Rule or `expected` answer that describes a real outcome the actor does not get today, or that still calls a now-real outcome a placeholder |
| Capability that does not fit the four `availability` values cleanly: behind a feature flag, only in development or test builds, dependent on a user setting or a device capability, outdated or superseded, half-finished, or another case `SKILL.md` lists | Present the options and the tradeoff of each, recommend one, and collect an `update` with the user's choice. State the condition in its `summary`, and list the call in the report |
| Capability that removes, replaces or combines things without saying what is kept, what moves to another entry, and what is discarded | Collect an `update` that says so. When another Capability's output loses information that this one later deletes, say so in the Rule or summary that covers the deletion |
| Capability `summary` text that carries a marker such as `[stubbed]` | Collect an `update` that removes it; the `summary` command adds the marker |
| Behavior at launch, on a schedule or on an empty state with no entity | Collect an `add` of a Capability that an Actor of kind `time` or `system` uses, with its `availability` and links |
| Concept state that nothing enters any more, or ever did, not even seed or demo data | Collect an `update` that drops it from `states`, and list it in the report |
| Concept state that only seed or demo data puts a record in | Keep it in `states`. Collect an `update` that says in the Concept's definition that only seed or demo data holds it, if it does not say so |
| Behavior in code with no entity | Collect an `add` and its links, in domain terms |
| Area that now depends on another area or outside system, or no longer does | Collect a `link` or an `unlink` of `depends_on` from the Area |
| Capability-level `depends_on` that duplicates or replaces an Area-level seam | Collect a `link` of `depends_on` at the Area, if it is missing, and an `unlink` at the Capability |
| Area with no `reviewed` date and no Capabilities, left unseeded by setup | Survey it with setup step 6's rules and its per-area budget, after the user's OK |
| Entry point that maps to no Capability | Collect an `add` of the Capability it serves, or dismiss it with a reason for the report |
| Entity whose behavior is gone | Ask the user before removing it |
| `Decision` or `Rule` the code contradicts | Show the text and the contradicting code; ask whether the code or the record is wrong. If the record is wrong, collect an `update` or a removal. If the code is wrong, keep the Rule (it is still the promise) and list the regression in the report as a bug to fix |
| Entity with a wrong or unclear id | Collect a `rename`; it repoints every relation |
| Two entities of one type for the same behavior | Ask the user, then collect a `merge` into the clearer one. Move any better text from the duplicate across with an `update` first; if `merge` refuses, resolve each conflict it names. Use `"force": true` only after showing the user what it would drop |
| Entry that serves no question | Ask the user whether a question is missing or the entry should go |
| Rule that claims more than the code delivers | Show the Rule and the code; propose a narrower scope ("at the same branch", "for the same account") and ask |
| Rule that a maintenance or admin command, seed or demo data, an import, or two simultaneous requests breaks | Check each Rule in the area against the checklist in setup step 7. A path built to bypass the check: show the Rule and the path, propose a scope that holds ("every action in the product") and ask, and list the exception in the report. A defect in a check the code makes: keep the Rule, make each expected answer it touches say what the code does, and list the defect as a bug |
| Rule whose statement says what the code checks on each request ("X refuses Y", "each save checks Z") instead of the outcome it promises | Show the Rule and propose the outcome ("no two links on the same domain share an address"); on the user's OK, collect an `update`. If a defect breaks the check, keep it in the report as a bug and in the expected answers it touches |
| Defect found in this refresh, whether it breaks a Rule or not | Find each question whose `expected` answer it touches (`questions list`). Write what the code does into that answer and into an entry in its `answered_by` (step 6). A defect listed only in the report is not in the map |
| Rule written or changed in this refresh that a side path already recorded in the map breaks | Before applying any batch, check each new or changed Rule against every side path the map already records, such as a reset or import described in a Capability's `summary`. A new Rule that contradicts the map's own text is a finding |
| Rule that states a limitation that exists only because a Capability is `stubbed`, `built_not_reachable` or `planned` | Ask the user, then move the limitation into the Capability's `summary` and narrow the Rule to the promise the product means to keep, or remove it, as `SKILL.md` describes |
| Rule that states a physical or outside limit the system cannot break, or a fact no believable change to the system could break | Ask the user, then move it into the definition of the Concept it limits and remove the Rule |
| Promise in the repo's product docs that the code does not keep | List it in the report as a candidate for the user to confirm; do not add it to the map |
| Outside system named by its product | Collect a `rename` and an `update` that name the Actor by its role and move the product name to its `aliases`; list it with the vocabulary exceptions in the report |
| Text that `validate` flags as code-like | Collect an `update` that rewords it in domain terms. If the word is a genuine domain term, such as a product name users say, ask the user whether to add it to `text_lint_allow` in `schema.json` |
| Free text that uses a word from a Concept's `avoid` | Collect an `update` that rewords it with the Concept's name. If the word is a genuine term here, ask the user whether to add it to `text_lint_allow` |
| A vendor or product name, kept in an Actor's `aliases`, that appears in another entry's text or in the Actor's own name or summary | Collect an `update` that refers to the Actor by its role and keeps the name only in its `aliases`. If the name is a genuine domain term, ask the user whether to add it to `text_lint_allow` |
| A term that names two Concepts, or names one and is in another's `avoid` | Ask the user which Concept keeps the word; collect `update`s that move it to the other's `avoid` or `distinct_from`, or a `merge` if both are the same thing |
| Question whose map answer no longer matches its `expected` answer | Decide in the code whether the map is wrong or the behavior changed (see step 6) |

A code change that leaves behavior alone needs no write. Never add code details while
updating, and leave out what is better found in the code: step flows, timing, UI,
prices and configuration values. Merges and removals always need the user's OK. Any
change to a Rule or Decision also needs the user's OK; batch those into one approval.
An Area's `reviewed`, `reviewed_commit` and `reviewed_guidance`, and renames and updates
of other types, need no OK.

When you finish an area, collect an `update` that sets the area's `reviewed` date to
today, its `reviewed_commit` to the current commit from `git rev-parse HEAD`, and its
`reviewed_guidance` to the `guidance_revision` from `status`, even if nothing else changed
(`{"op":"update","id":"<area>","set":{"reviewed":"YYYY-MM-DD","reviewed_commit":"<commit>","reviewed_guidance":<revision>}}`).
Without git, set `reviewed` and `reviewed_guidance` only. If the working tree has uncommitted changes in the
area's code, say so in the report: the commit does not include them. The review also dates every Rule in the area: each one
held then.

For each Rule in the area, look for a test that would fail if the Rule broke.
Note it with `file:line` for the report, or note "no test found". A test that only
exercises a mock, or that would still pass with the Rule broken, does not count. This
goes in the report only, never in the map.

Apply the collected writes as one batch with `apply --file -`, after showing them to the
user. Read the `warnings` it returns: only the ones the batch introduced. Run `validate`
for the full list.

## 6. Re-check the questions

Run `ontology.py questions list`. Answer each answered question again from the map
alone, without the code, and compare your answer with its `expected` answer.

- They match → nothing to do.
- They differ → read the code. If the code still behaves as `expected` says, the map
  is wrong: collect the fixes to its entries. If the behavior changed, confirm the change
  in the code and show it to the user; on their OK, fix the entries and record the new
  answer with `questions update --n <N> --expected "<answer>"`. Either way, list it as a
  finding in the report.
- An answered question with no `expected` answer → write one from the map and record it
  with `questions update`.

Check that every clause of each `expected` answer is stated in an entry listed in its
`answered_by`, in any of its properties: a definition, a summary, a Rule's statement, a
Capability's `availability`, a Concept's `states`. When
a clause is in no such entry, collect an `update` that adds it to the right entry, or
add the entry that states it to `answered_by`. An answer the map does not state is not
the map's answer.

Verify every new or changed `expected` answer as setup step 8 does: confirm each clause
in the code, check the edge behavior the question touches (undo or revert, cancellation
or stop, failure partway through, repeats and duplicates, empty input), and list the
`file:line` per clause in the report. An answer about deletion or persistence accounts
for behavior no one asks for, such as a starter catalog restored at launch. If the code's edge behavior is a
bug against the intent, write the actual behavior and list the gap in the report.

Then take each defect this refresh found, in step 4, step 5 or here. For each question
whose answer it touches, write what the code does into the `expected` answer and into an
entry in its `answered_by`, as above. A defect only in the report is not in the map.

Where the entries that answer a question moved, propose the new ids with
`questions update --n <N> --answered-by <id,id>`. For an `[open]` question, fill the gap
if the code supports it, or ask the user whether to mark it out of scope
(`questions update --n <N> --status out_of_scope`) when its answer is better found in the
code. When the code you reviewed shows a better question, propose the change with the
evidence, as setup step 6 does, and apply it after the user's OK. Make every other
question change after the user's OK too, and never edit
`schema.json` by hand. Run `validate` again.

## 7. Compact

If `status` reports more than five times as many `records` as entities plus
relations, run `ontology.py compact` and give the backup path. Compacting keeps
the original timestamps and the 5 newest backups.

## 8. Report

Report what was added, updated, renamed, merged, and removed, which Capabilities changed
`availability` and each `availability` call the user made with the choice, which questions' answers no longer matched their `expected` answer and
whether the map or the behavior had changed, the `file:line` per clause of each new or
changed `expected` answer and any edge-behavior gap, the clauses added to entries or
`answered_by` so the map states each answer, the entry points dismissed with their
reasons, the questions revised with their evidence, the product-doc promises and
never-entered states left for the user to confirm, the side paths that Rules were scoped
around, each defect found with the questions whose expected answers now state it (or "no
question touches it"), each Rule reworded from a check to the outcome it promises, each area that got a guidance pass with the guidance revision it moved from and
what the pass changed (or that it changed nothing), the test for each Rule in the reviewed areas (with `file:line`, or
"no test found"), which areas were marked reviewed, which areas were anchored on a date instead of a
commit, which areas were left unreviewed, and the
questions and warnings still open.
Lead with the changes. Omit categories with nothing in them.
