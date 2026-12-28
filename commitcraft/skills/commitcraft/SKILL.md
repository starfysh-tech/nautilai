---
name: commitcraft
description: "Generate conventional commits, validate linked issues, create PRs, and produce release notes for this project. Use when the user runs /commitcraft, says 'commit', 'commit my changes', 'open a PR', 'push this branch', 'mark the PR ready', 'enable auto-merge', 'cut a release', 'write release notes', or has staged changes ready to land. Always use commitcraft for commits — never raw `git commit`. Subcommands: commit | push | pr | ready | release | setup | check."
argument-hint: [commit|push|pr|ready|release|setup|check]
allowed-tools: [Bash, Read, Write, Edit, ToolSearch, AskUserQuestion]
---

> **Codex** — Pass the requested subcommand and arguments to the matching bundled workflow. Use local Git and authenticated gh when GitHub tools are absent. Keep staging scoped to the requested changes.
>
> In Codex, this path rule takes precedence over the unresolved-token stop below.
> Resolve `${CLAUDE_PLUGIN_ROOT}` in all instructions against the parent of this skill’s `skills/` directory. Quote the absolute path and ignore Hermes paths. Use the invocation text after the skill name as `$ARGUMENTS`. Skip ToolSearch and ask in chat at approval gates. Use the full plugin layout for all seven subcommands, including setup and check.

# CommitCraft

> **omp / pi:** these runtimes don't expand the `CLAUDE_PLUGIN_ROOT` variable. Wherever it appears unexpanded — in this file or in any file it sends you to — replace it with the plugin root: the parent of this skill's `skills/` directory. This is the one path substitution you may make yourself. It does not apply under Hermes, which installs only the skill folder.

**MANDATORY FIRST STEP — DO NOT SKIP** (runtimes with `ToolSearch`, i.e. Claude Code):
You MUST call `ToolSearch` with query `select:AskUserQuestion` RIGHT NOW before reading any workflow file or doing anything else. AskUserQuestion is a deferred tool that will not exist until you load it. If you skip this step, you will be unable to ask the user questions interactively and will have to fall back to plain text.

1. Call `ToolSearch` with query `select:AskUserQuestion` — wait for it to return before continuing
2. Confirm AskUserQuestion is now available (it will appear in the results)
3. Proceed with the workflow

On a runtime without `ToolSearch` (omp, pi), skip this step. Wherever a workflow says
`AskUserQuestion`, use that runtime's own question tool (omp: `ask`); if it has none, ask in
plain text and wait for the answer.

## Execution Policy

**Every git command runs in the foreground. One attempt per phase. No retries, no background tasks, no `--no-verify`.** Pre-commit hooks can take 60-90 seconds — wait for them.

Take the first whitespace-delimited token of `$ARGUMENTS` as the subcommand; any
remaining words are context to pass into the workflow, not part of the dispatch.

- If `$ARGUMENTS` is empty, read `${CLAUDE_PLUGIN_ROOT}/skills/commitcraft/workflows/commit.md`.
- If the first token is one of `commit|push|pr|ready|release|setup|check`, read
  `${CLAUDE_PLUGIN_ROOT}/skills/commitcraft/workflows/<token>.md` and follow its
  instructions exactly, using the remaining words as context. Do not skip steps.
- Otherwise, do not default to commit — tell the user the subcommand wasn't
  recognized and list the valid ones: `commit, push, pr, ready, release, setup, check`.

Run all commands from the repo root.

## Prose budget

Applies to every commit body, PR body, and release note you generate.

- Write only what changes what the reader does or approves.
- Cut counterfactuals — alternatives not taken, why a choice is safe, what you
  did not do. Keep one only when the reviewer must act on it.
- Reference, never restate. A plan doc, ADR, or runbook already in the diff gets
  a path link, not a copy.
- Never restate the diff. The reader has it.
- One idea per bullet, at most 2 lines per bullet.
- No table unless it has 2+ data rows and 2+ columns that vary.

Before presenting any generated body, re-read it and delete every sentence that
fails the first rule.

## Resource paths (runtime adapter)

On Claude Code and Hermes, exactly one of these two lines is resolved to an absolute path by
your runtime; the other stays literal `${...}` text. **Use the line that resolved. Ignore the
literal one.** On omp and pi neither resolves: use the Claude Code line, resolving the plugin
root as the note under the title says.

- **Claude Code** — workflows: `${CLAUDE_PLUGIN_ROOT}/skills/commitcraft/workflows/<token>.md`,
  scripts: `${CLAUDE_PLUGIN_ROOT}/scripts/<name>.sh`
- **Hermes** — workflows: `${HERMES_SKILL_DIR}/workflows/<token>.md`,
  scripts: `bash ${HERMES_SKILL_DIR}/scripts/<name>.sh`

**If you are in Hermes**, the workflow files you are about to read are written with
Claude Code paths. Translate as you go — everywhere a workflow says
`${CLAUDE_PLUGIN_ROOT}/scripts/<name>.sh`, run `bash ${HERMES_SKILL_DIR}/scripts/<name>.sh`
instead. The scripts are identical; only the location and the `bash` prefix differ
(Hermes strips the executable bit on install, so scripts must be run via `bash`).

Never substitute a token yourself and never fall back to a relative path. If neither
line resolved, stop and tell the user — except on omp and pi, where the note under the title
gives the one substitution you may make.

### In Hermes: `setup` and `check` are unavailable

`commit`, `push`, `pr`, `ready`, and `release` work normally. `setup` and `check` require Claude Code
or Codex — their script is not shipped to Hermes, so `${HERMES_SKILL_DIR}/scripts/` does not
contain it.

If the user asks for either in Hermes: **do not attempt the script, do not improvise an
equivalent, and do not install anything.** Say both require Claude Code or Codex and point them at
`https://github.com/starfysh-tech/nautilai/tree/main/commitcraft#hermes-repo-setup`.

## Shoals (project corrections)

At the start of a run, read `.claude/shoals/commitcraft.commitcraft.md` from the
project root if it exists, and honor every entry as a constraint.

When the user corrects your behavior — "don't do X / do Y instead" about how
CommitCraft commits, scopes, names branches, or writes messages — append a shoal
to that file (creating `.claude/shoals/` if needed) in this format:

```markdown
## <short title>
- **Trigger:** when this comes up
- **Wrong:** what you did that the user rejected
- **Correct:** what to do instead
- **Why:** the reason
```

Append-only — never edit or delete an entry; retire one with `- **Obsolete:**
<date> — <reason>`. Dedup on **Trigger** before appending. Capture explicit
behavioral corrections and standing instructions for this repo ("always open PRs
as drafts here"), not passing preferences. Mention the capture in one line;
don't narrate it.
