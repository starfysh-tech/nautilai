# comment-hygiene

Analyze, report on, and clean up code comments in any repo, using the nine rules
from the Stack Overflow blog post "Best practices for writing code comments"
(December 2021). A bundled scanner finds candidates in every tracked file; the
model triages them; `clean` shows one comment-only diff and applies it only after
you say yes.

## Install

### Codex

[Add the marketplace](../docs/codex.md) once, then run `codex plugin add comment-hygiene@nautilai`.
Invoke `$comment-hygiene:comment-hygiene`.

Run the bundled scanner from the target checkout. Keep report output outside the repo and apply the clean patch only after the user's yes in chat.

### Claude Code

```text
/plugin marketplace add starfysh-tech/nautilai
/plugin install comment-hygiene@nautilai
```

## Usage

| Command | What it does |
|---|---|
| `/comment-hygiene` or `/comment-hygiene analyze [path]` | Scan, triage, and summarize findings in chat. |
| `/comment-hygiene report [path] [--out DIR]` | The same, plus `report.md` and `findings.json`. |
| `/comment-hygiene clean [path]` | Report, then build one diff of comment-only edits and apply it after your yes. |
| `--check-links` | Also check every link in a comment. The only option that uses the network. |

It also fires on requests like "clean up the comments in this repo" or "find
commented-out code and TODOs with no owner".

## How it works

- `scripts/comments.py scan` walks `git ls-files`, so untracked and ignored files
  are never read. A small per-language lexer finds comments and skips string
  literals, template literals, heredocs, char literals, and Rust lifetimes. It
  covers the C family, Go, Rust, Java, Kotlin, Swift, C#, Scala, Dart, JS/TS,
  PHP, Python, shell, Ruby, Perl, R, Elixir, YAML, TOML, Make, HCL, Nix, SQL, Lua,
  Haskell, PowerShell, HTML/XML/Vue/Svelte, CSS/SCSS/Less, and Dockerfiles.
  Unknown file types are listed in the report as not scanned.
- The scanner flags what a script can find reliably; the model judges the rest:

| Rule | Scanner finds | Default disposition |
|---|---|---|
| R1 Don't duplicate the code | end-of-block labels (`} // if`); comments made of the next line's own words | auto-fix (labels), ask-user |
| R2 Don't excuse unclear code | hint: a comment explaining a one- or two-letter name | ask-user |
| R3 Unclear comment, unclear code | hint: "don't touch", "magic", "no idea why" | ask-user |
| R4 Dispel confusion | model reads a sample of comments | ask-user |
| R5 Explain unidiomatic code | model reads a sample of comments | ask-user |
| R6 Link copied code's source | "copied from", "Stack Overflow" with no link | ask-user |
| R7 Link external references | every link inventoried; `http://` links; dead links with `--check-links` | ask-user |
| R8 Comment bug fixes | issue references inventoried | report |
| R9 Mark incomplete work | every TODO/FIXME/HACK/XXX counted; ones with no owner or issue flagged | ask-user |
| Commented-out code | runs of comment lines that parse like code | auto-fix |
| Stale comments | Python docstrings naming parameters the function doesn't have | ask-user |

- Never flagged, and counted in the report as skipped: license and copyright
  headers, shebangs, encoding lines, tool directives (`eslint-disable`, `noqa`,
  `type: ignore`, `@ts-expect-error`, `//go:build`, `rubocop:`, `nolint`, and
  more), generated files (`DO NOT EDIT`, `@generated`, `linguist-generated`),
  vendored and build directories, minified files, and lock files.
- Doc comments (`/** */`, `///`, docstrings) are scanned for TODOs, links, and
  stale parameters but are never edited.
- `scripts/comments.py diff` builds `clean.patch` and refuses any edit on a file
  with uncommitted changes, on a doc comment, on a comment that changed since the
  scan, or that would change code: it strips every comment from the file before
  and after the edit and requires the two to match. Auto-fix findings go in by
  default; ask-user findings go in only by the IDs you pick. The skill shows the
  whole patch and runs `git apply` only after your yes. It never stages or commits.
- Report files go to a temp directory unless you pass `--out`.

## Requirements

`python3` 3.9 or later (stdlib only) and `git`.

## Tests

```bash
python3 comment-hygiene/tests/test_comments.py
bash comment-hygiene/tests/eval/grade.sh
```

Both run offline in `bash .github/scripts/validate.sh`. The eval's ledger is
[`tests/eval/LEDGER.md`](tests/eval/LEDGER.md).

## Not yet

- Parsing with tree-sitter instead of the lexer, for exact comment boundaries in
  every language.
- A `--diff` mode for end users' pre-commit hooks that scans only changed lines.
- Checking links by default.
- Filing unowned TODOs as GitHub issues.
- Per-language idiom notes for R5.
- Stale-parameter checks for JSDoc, Javadoc, and Go doc comments.
