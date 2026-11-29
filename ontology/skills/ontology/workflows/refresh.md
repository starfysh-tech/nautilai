# Refresh

Bring the ontology back in line with the code. `ontology.py` means
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/ontology.py` throughout. If `status` shows
no store, say that `/ontology setup` builds one, and stop.

## 1. Validate

Run `ontology.py validate`.

- Valid → step 2. Keep the `warnings` (open questions, answered questions with no
  `expected` answer, Capabilities with no `part_of`, Rules that constrain nothing,
  entries that serve no question, a term that names two Concepts or names one and is in
  another's `avoid`, free text that looks like code) for step 3.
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
adds; it never removes or changes an existing definition, the competency questions, or
`text_lint_allow`.

## 3. Choose what to review

The map holds no links to code, so you decide what to re-check by reading the code.

- If the user named an area or capability, review that.
- Otherwise use each Area's `reviewed` date as its drift anchor. For each area, read the
  commits since that date (`git log --since=<reviewed> --stat`) and work out whether
  they touched its behavior. Areas with no `reviewed` date are always candidates.
  Without git, ask the user what changed. Do not use the log's timestamps for this:
  they say when the map was written, not when an area was checked.
- Add the gaps `validate` and `summary` show: the areas an `[open]` question is about,
  a Capability with no `part_of`, a Rule that constrains nothing, or an entry whose text
  looks like code or whose name collides with another Concept's.

Propose the list and confirm it with the user before reviewing.

## 4. Review each area

For each area, run `ontology.py neighbors --id <area> --depth 2`, then read the code that
serves it and compare what the code does with what the map says.

| Finding | Do |
|---|---|
| Map matches the code | Nothing |
| Entity wrong in a detail | Collect an `update` |
| Behavior in code with no entity | Collect an `add` and its links, in domain terms |
| Entity whose behavior is gone | Ask the user before removing it |
| `Decision` or `Rule` the code contradicts | Show the text and the contradicting code; ask whether the code or the record is wrong |
| Entity with a wrong or unclear id | Collect a `rename`; it repoints every relation |
| Two entities of one type for the same behavior | Ask the user, then collect a `merge` into the clearer one. The kept entry's text wins; check the duplicate's values listed under `overridden` and move any better text across with an `update` first. A text prop only the duplicate has is not carried over and makes `merge` refuse, as do other differing props and conflicting edges; resolve each conflict it names. `"force": true` drops what still conflicts, including the duplicate's second parent on a relation that allows one, and lists it under `conflicting_edges`; use it only when you show the user what it drops |
| Entry that serves no question | Ask the user whether a question is missing or the entry should go |
| Rule that claims more than the code delivers | Show the Rule and the code; propose a narrower scope ("on this phone", "for the same account") and ask |
| Rule that states a physical or outside limit the system cannot break, or a fact no believable change to the system could break | Ask the user, then move it into the definition of the Concept it limits and remove the Rule |
| Rule with `basis: stated_by_owner` that the code now keeps | Collect an `update` that sets `basis` to `confirmed_in_code`, for the user's OK |
| Text that `validate` flags as code-like | Collect an `update` that rewords it in domain terms. If the word is a genuine domain term, such as a product name users say, ask the user whether to add it to `text_lint_allow` in `schema.json` |
| A term that names two Concepts, or names one and is in another's `avoid` | Ask the user which Concept keeps the word; collect `update`s that move it to the other's `avoid` or `distinct_from`, or a `merge` if both are the same thing |
| Question whose map answer no longer matches its `expected` answer | Decide in the code whether the map is wrong or the behavior changed (see step 5) |

A code change that leaves behavior alone needs no write. Never add code details while
updating, and leave out what is better found in the code: step flows, timing, UI,
prices and configuration values. Merges and removals always need the user's OK. Any
change to a Rule or Decision, including its `basis` and `reviewed`, also needs the user's
OK; batch those into one approval. An Area's `reviewed` date, and renames and updates of
other types, need no OK.

When you re-check a Rule against the code, collect an `update` that sets its `reviewed`
date to today, for that approval. When you finish an area, collect an `update` that sets the area's
`reviewed` date to today (`{"op":"update","id":"<area>","set":{"reviewed":"YYYY-MM-DD"}}`),
even if nothing else changed.

For each must-level Rule in the area, look for a test that would fail if the Rule broke.
Note it with `file:line` for the report, or note "no test found". A test that only
exercises a mock, or that would still pass with the Rule broken, does not count. This
goes in the report only, never in the map.

Apply the collected writes as one batch with `apply --file -`, after showing them to the
user. Read the `warnings` it returns.

## 5. Re-check the questions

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

Where the entries that answer a question moved, propose the new ids with
`questions update --n <N> --answered-by <id,id>`. For an `[open]` question, fill the gap
if the code supports it, or ask the user whether to mark it out of scope
(`questions update --n <N> --status out_of_scope`) when its answer is better found in the
code. Make every question change after the user's OK, and never edit `schema.json` by
hand. Run `validate` again.

## 6. Compact

If `status` reports more than five times as many `log_records` as entities plus
relations, run `ontology.py compact` and give the backup path. Compacting keeps
the original timestamps and the 5 newest backups.

## 7. Report

Report what was added, updated, renamed, merged, and removed, which questions' answers
no longer matched their `expected` answer and whether the map or the behavior had
changed, the test for each must-level Rule in the reviewed areas (with `file:line`, or
"no test found"), which areas were marked reviewed, which areas were left unreviewed, and the
questions and warnings still open.
Lead with the changes. Omit categories with nothing in them.
