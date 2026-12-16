---
name: comment-hygiene
description: Analyze, report on, and clean up code comments in any repo, using Stack Overflow's nine rules for good comments. A bundled scanner reads every tracked file in 30+ languages, skips license headers, tool directives, generated and vendored files, and finds comments that repeat the code, end-of-block labels, commented-out code, TODO or FIXME with no owner, copied code with no source link, http links, warning comments, and docstrings that no longer match the function. The model triages each candidate; clean shows one comment-only diff and applies it only after the user says yes. Use when the user asks to audit, review, lint, tidy, or remove code comments, stale TODOs, or commented-out code.
argument-hint: "[analyze|report|clean] [path] [--check-links] [--out DIR]"
allowed-tools: [Read, Glob, Grep, Write, Bash(python3:*), Bash(git status:*), Bash(git apply:*), Bash(git diff:*), Bash(cat:*)]
---

> **Codex** — Run the bundled scanner from the target checkout. Keep report output outside the repo and apply the clean patch only after the user's yes in chat.
>
> Resolve `${CLAUDE_PLUGIN_ROOT}` in all instructions against the parent of this skill’s `skills/` directory. Quote the absolute path and ignore Hermes paths.

# Comment hygiene

> **omp / pi:** these runtimes don't expand the `CLAUDE_PLUGIN_ROOT` variable. Wherever it appears unexpanded — in this file or in any file it sends you to — replace it with the plugin root: the parent of this skill's `skills/` directory. This is the one path substitution you may make yourself. It does not apply under Hermes, which installs only the skill folder.

Find comments that hurt more than they help, explain each finding, and remove
or reword the ones the user approves. The scanner finds candidates; you judge
them; nothing in the repo changes until the user reads the diff and says yes.

Modes (first argument, default `analyze`):

- `analyze` — scan, triage, and summarize the findings in chat.
- `report` — `analyze`, then point the user to `report.md` and `findings.json`.
- `clean` — `report`, then build one comment-only diff and apply it after a yes.

## 1. Scan

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/comments.py scan <path> [--out DIR] [--check-links]
```

- `<path>` defaults to the current directory. The scanner walks `git ls-files`
  of the repo that holds it, so untracked and ignored files are never read.
- Output goes to a new temp dir unless the user gave `--out`. Never write the
  output inside the scanned repo unless the user asked for that path.
- `--check-links` is the only thing that uses the network. Pass it only when the
  user asks for dead links to be checked.
- The command prints a summary and writes `DIR/scan.json`: `candidates` (rule,
  kind, default disposition, `file:line`, comment text, context lines),
  `sample` (other comments for you to read), `inventory` (TODO total, links,
  issue references), `exempt` counts, and `files_not_scanned` with reasons.

## 2. Triage

Read [references/rules.md](references/rules.md) before triaging. It maps the
nine rules to what to look for and when to keep a comment.

1. Work through `candidates` file by file, in batches of about 40. The context
   lines are usually enough; open the file with Read when they aren't (a
   restating comment needs the code it sits above; a TODO may already have an
   owner on the next line).
2. Give each candidate a verdict: `finding` or `keep`. Keep anything the rules
   file says to keep, and anything you aren't sure about.
3. Read the `sample` comments for the rules the scanner can't see: R2 (a comment
   that excuses an unclear name), R4 (confusing), R5 (unidiomatic code with no
   why), and stale comments that contradict the code. Add a finding only when
   you can point at the line and say what is wrong.
4. For each finding, set a disposition (below) and, when the fix touches only
   the comment, an `edit`: `{"action": "delete"}` or
   `{"action": "replace", "text": "<one-line comment text, no markers>"}`.
   A fix that needs a code change (rename a variable, delete dead code) goes in
   `suggestion` as text. It is never an edit.
5. Write `DIR/triage.json`:

```json
{"verdicts": [
  {"id": "C0003", "verdict": "finding", "disposition": "auto-fix",
   "note": "`} // if` labels the brace it closes", "edit": {"action": "delete"}},
  {"id": "C0007", "verdict": "keep", "note": "explains a timeout, not the code"},
  {"id": "S0012", "verdict": "finding", "rule": "R4", "disposition": "ask-user",
   "note": "says 'fix later' with no hint of what is broken",
   "suggestion": "Name the bug or file an issue and link it."}
]}
```

Dispositions follow the repo's finding-dispositions convention:

| Finding | Disposition |
|---|---|
| End-of-block label (R1), commented-out code | `auto-fix` (still only through the diff and a yes) |
| Everything you judged: restating comments, R2 to R7, R9, stale | `ask-user` |
| TODO total, link and issue inventories, exempt counts, files not scanned | `report` |

Never resolve an `ask-user` finding yourself. Propose its edit; the user decides.

## 3. Report

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/comments.py report DIR
```

Writes `DIR/report.md` (counts by rule, the inventory, then findings by file
with `file:line`) and `DIR/findings.json`. In chat, give the counts by rule, the
TODO total, the five findings that matter most, and the report's path. For
`analyze`, stop there.

## 4. Clean (only in `clean` mode)

1. Build the patch. By default it holds the `auto-fix` findings. Add `ask-user`
   findings only by the IDs the user picks after seeing the report:

```bash
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/comments.py diff DIR [--ids C0003,S0012]
```

   The script refuses any edit on a file with uncommitted changes, on a doc
   comment or docstring, on a comment that changed since the scan, or that would
   change any code. Tell the user what it refused and why.
2. Show the whole patch (`cat DIR/clean.patch`) and the count of edits.
3. Ask: "Apply this patch to <repo>?" Apply only after a yes in reply to that
   question:

```bash
git -C <root> apply DIR/clean.patch && git -C <root> diff --stat
```

4. Report exactly what changed (files and edit count). Say that nothing was
   committed. Never commit, stage, or push.

## Hard rules

- The repo changes only through `git apply` of a patch the user has seen and
  approved in this conversation. Never edit source files any other way.
- Comment text only. Never change code, even when a finding suggests it.
- Doc comments (`/** */`, `///`, docstrings) are report-only.
- Exempt classes are never findings: license and copyright headers, shebangs,
  encoding lines, tool directives, generated files, vendored and build dirs,
  lock files. The scanner skips them; don't add them back.
- Network only with `--check-links`.
