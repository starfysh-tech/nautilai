# comment-hygiene scanner eval — ledger

## What this eval covers

Offline eval for the **deterministic** scanner (`comment-hygiene/scripts/comments.py
scan`). The model's triage of the candidates (R2 to R5 judgment, keep or find) is
**out of scope**: no model is called. Pure `python3` + `bash` + `git` against local
fixtures; no network, no API, no secrets.

- Fixtures: `fixtures/pos_*` plant problems in seven languages (JS, Python, Go,
  shell, Rust, SQL, CSS). `fixtures/neg_*` are files that must produce **no**
  candidate: a license header with an `http://www.apache.org/licenses/` link, tool
  directives (`eslint-disable`, `@ts-expect-error`, `prettier-ignore`), a docstring
  that matches its function plus a why-comment, a generated Go file, comment
  markers inside string and template literals, and YAML with an apostrophe in a
  plain scalar. All content is synthetic (`example.net`, `localhost`).
  Each fixture carries a `.fixture` suffix so repo linters skip the deliberately
  bad code; `grade.sh` copies them under their real names before scanning.
- Gold: `gold.tsv`, one row per expected candidate (`fixture rule kind line`),
  **derived by running the scanner** and then checked by hand against what each
  fixture plants.
- Grader: `grade.sh` copies the fixtures into a throwaway git repo (the scanner
  walks `git ls-files`), runs the scan, and prints a PASS/FAIL line per fixture,
  recall, negative-fixture cleanliness, informational extras, `hard gate: 1|0`,
  and `soft: passed/total`. Exits nonzero when the hard gate is 0.

The hard gate needs every gold row found **and** every negative fixture clean. A
false positive on a negative fixture is gated, not informational, because `clean`
would offer to delete it.

The scanner's unit tests (`comment-hygiene/tests/test_comments.py`) cover the
lexer, each rule, the exemptions, the report, and the diff's safety checks
(uncommitted changes, a comment that changed since the scan, code-line edits,
docstrings, and the code-skeleton comparison).

Run:

```bash
bash comment-hygiene/tests/eval/grade.sh
```

## Grader can fail

Checked 2026-12-16: changing `pos_go.go R1 closing-label 9` to line 99 in
`gold.tsv` made the grader report a missed row, `hard gate: 0`, and exit 1.
Restored; it passes again.

## Last run (2026-12-16)

```
recall 23/23 (100%); negative fixtures clean 6/6; extras 0
hard gate: 1
soft: 13/13 fixtures pass
```

## Real-repo trial (2026-12-16, read-only)

Scanned two Starfysh repos without changing them: `linktrail` (54 files, 350
comments) and `AppletScriptorium` (73 files, 979 comments). Every
commented-out-code candidate (4 of 4) was prose or a documented formula, and one
copied-from candidate matched "lifted from" in prose. The scanner now rejects
lines with a sentence break or four plain words in a row, Title-case formula
assignments, a lone keyword line that continues a prose paragraph, and drops
"taken from" and "lifted from" from R6. Unit tests pin each case. After the fix
neither repo gets a commented-out-code candidate; the R1 restates-code
candidates on `AppletScriptorium` (`# Parse playlist` above `parse_playlist()`)
are the article's rule 1. A hand-written triage of those candidates produced an
8-line patch that applied to a copy and still compiled.

A third read-only scan, of `core4-dev-team-metrics` (81 TypeScript/TSX files,
131 comments), flagged `// Format: { THEME_NAME: CSS_SELECTOR }` as
commented-out code with an auto-fix disposition. The scanner now treats a
Title-case label followed by a colon as prose. After the fix it reports two R1
candidates there, both true rule-1 cases, and the counts on the first two repos
are unchanged.

## Known limitations

- The lexer is a heuristic, not a parser. A JS regex literal containing a quote
  can hide a trailing comment on the same line (strings stop at the end of the
  line, so the damage never spreads further). Ruby `=begin`/`=end` blocks and
  C++ raw strings are not recognized.
- Restating-code detection (R1) is word overlap between the comment and the next
  line. It finds the article's `i = i + 1 // add one to i` shape and misses
  paraphrases; the model's sample read covers the rest.
- The R2 hint fires on any trailing comment beside a one- or two-letter name, so
  triage drops most of them.
- Only Python docstrings get the stale-parameter check.
