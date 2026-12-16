# The nine rules, as triage guidance

Source: "Best practices for writing code comments", Stack Overflow blog,
December 2021. Each section says what the scanner looks for, what you look
for, and when to keep the comment.

## R1. Comments should not duplicate the code

- Scanner: end-of-block labels (`} // if`, `fi # if`) and comments whose words
  are mostly the identifiers and operators of the line they sit on or above
  (`i = i + 1; // add one to i`).
- Finding when the comment adds nothing a reader of the code doesn't already
  have. A label on a short block is noise; on a 200-line block it may help, so
  keep it and suggest splitting the block.
- Keep: a comment that restates the code but names a unit, a range, or a reason
  (`timeout = 30  # seconds`).

## R2. Good comments do not excuse unclear code

- Scanner hint: a trailing comment that explains a one- or two-letter name.
- Finding when a better name would make the comment unnecessary. Put the
  rename in `suggestion`; the comment edit, if any, waits for the rename.
- Keep: conventional short names (`i`, `x, y` coordinates, `db`, `ok`).

## R3. If you can't write a clear comment, there may be a problem with the code

- Scanner hint: warning comments ("don't touch", "magic", "no idea why").
- Usually `ask-user` with a `suggestion` to fix or explain the code. Don't
  delete the warning: it may be the only record of a real hazard.

## R4. Comments should dispel confusion, not cause it

- From the sample: cryptic notes, private shorthand, jokes that hide meaning,
  comments that ask a question nobody answered.
- Propose a `replace` with a clear one-line comment only when you can tell what
  the code does. Otherwise, suggest the author clarify it.

## R5. Explain unidiomatic code in comments

- From the sample and the code around comments: code that looks wrong or
  redundant but is deliberate (a manual loop where a library call exists, a
  null check that looks impossible) with no comment saying why.
- This is a suggestion to add a comment, never an edit you make.

## R6. Provide links to the original source of copied code

- Scanner: "copied from", "adapted from", "Stack Overflow" with no link on that
  line or the next.
- Finding: ask the user for the source link. Never invent a URL.

## R7. Include links to external references where they will be most helpful

- Scanner: every link in a comment goes in the inventory; `http://` links are
  candidates; `--check-links` adds links that failed.
- Propose `https://` only when you know the same page serves over HTTPS.
  Otherwise report it.

## R8. Add comments when fixing bugs

- Scanner: issue references (`#123`, `ABC-123`, issue URLs) go in the
  inventory. Report only.
- A bug-fix comment that names the issue is good. Never flag one.

## R9. Use comments to mark incomplete implementations

- Scanner: every TODO, FIXME, HACK and XXX is counted; ones with no owner
  (`TODO(name)`) and no issue reference are candidates.
- Finding: suggest adding an owner or issue. Delete only when the user says the
  work is done or dropped.

## Also checked

- Commented-out code: runs of comment lines that parse like code. Git keeps the
  history, so this is `auto-fix`, but keep blocks that are clearly examples or
  documentation (usage snippets in a module header).
- Stale comments: docstrings whose parameter names no longer match the
  function, and comments you can see contradicting the code next to them.
