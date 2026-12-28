---
name: handoff
description: Write a transcript-grounded handoff document so a fresh session can pick up the work automatically. Use when the user runs /handoff, says 'hand this off', 'pass to next session', 'relay this', 'compact for the next agent', or 'I'm switching context'. Also use for /handoff recover after auto-compact, 'recover what compaction dropped', or 'rebuild lost context'. References existing artifacts by path rather than restating them.
argument-hint: 'What will the next session be used for?'
---

> **Codex** — Use step 5 alone to draft a manual handoff from visible conversation, git status and verified artifacts. Flag gaps. Return it in chat or save to a requested path. For recovery, read the supplied handoff and verify current state. Skip Claude transcripts, background helpers, markers and automatic pickup.
>
> Resolve `${CLAUDE_PLUGIN_ROOT}` in all instructions against the parent of this skill’s `skills/` directory. Quote the absolute path and ignore Hermes paths.

> **omp / pi:** these runtimes don't expand the `CLAUDE_PLUGIN_ROOT` variable. Wherever it appears unexpanded — in this file or in any file it sends you to — replace it with the plugin root: the parent of this skill's `skills/` directory. This is the one path substitution you may make yourself. It does not apply under Hermes, which installs only the skill folder.

Write a handoff document from the ground truth of this session's transcript — not
just your in-context memory — so a fresh agent can continue the work and pick it
up automatically on `/clear`.

## 1. Resolve the transcript

```bash
bash ${CLAUDE_PLUGIN_ROOT}/scripts/resolve-session.sh
```

Prints the current session's transcript JSONL path. A warning on stderr means it
had to guess by mtime — proceed, but treat the fact pack below as slightly less
certain. If it exits nonzero, say so and fall back to writing the handoff purely
from in-context knowledge — never abort the handoff over a missing transcript.

Immediately start step 3's `haiku-narrative.sh` in the background now, before
step 2 — it takes 20s–1.5min and should overlap the fact-pack read.

## 2. Extract the fact pack

```bash
bash ${CLAUDE_PLUGIN_ROOT}/scripts/extract-transcript.sh <transcript>
```

This prints a markdown fact pack: Files touched, Commands run, Failures, User
messages (verbatim, secret-scrubbed), and Provenance. Treat it as **ground
truth** — it's pulled from the transcript, not reconstructed from memory. Where
it disagrees with your in-window recollection, trust the fact pack and note the
discrepancy in the doc rather than silently picking one.

## 3. Extract the narrative pack

```bash
bash ${CLAUDE_PLUGIN_ROOT}/scripts/haiku-narrative.sh <transcript>
```

Prints a narrative pack — `## Decisions` / `## Dead ends` / `## Constraints` —
recovered from ASSISTANT turns (plus one line per tool call and per failed
result) via headless Haiku, which the fact pack
structurally can't see (it only reads tool_use/tool_result/user-text). This
call can take ~20s for one chunk and up to ~1.5min for a huge transcript
(chunked to at most 3 concurrent calls); it should already be running in the background
from step 1 by the time you reach this step. On exit 3 (degraded — `claude`
missing, the call failed/timed out,
output was empty, or the user set `RELAY_NARRATIVE=off`), proceed without it
and record the degrade reason from stderr in the doc's Provenance section;
never block the handoff on this step, and never re-prompt the user about a
deliberate `RELAY_NARRATIVE=off`.

If the narrative pack has not landed by the time you reach step 5, write the
doc without it — never poll for it, and never chain `sleep` to wait (use
`run_in_background` with an until-loop if you must wait at all). Note in
Provenance that it was outstanding. If it lands afterward, read it, cross-check
it against what you already wrote, and fold in anything material — silently.
The reader does not need to know when each extractor landed. Add a Provenance
line only if the late arrival left the doc with a gap you could not close.

## 4. Compute the destination

```bash
# The transcript records the session's own cwd; pwd may have drifted.
cwd=$(grep -m1 '"cwd":' <transcript> | jq -r '.cwd // empty')
dir=$(bash ${CLAUDE_PLUGIN_ROOT}/scripts/handoff-dir.sh "${cwd:-$(pwd)}")
mkdir -p "$dir"
doc="$dir/$(date +%Y%m%d-%H%M%S).md"
```

## 5. Write the doc

Nothing in the doc describes the doc's own production. No extractor status, no
"as noted above", no account of what this session tried before the extraction
worked. The reader wants the state of the work, not the state of the
extraction. The one exception is a **gap in coverage** the reader must account
for — that belongs in Provenance.

Structure it with these sections (omit any of the first twelve only if
genuinely empty; Provenance is conditional — see its entry):

- **Goal** — what the work is trying to achieve.
- **Current state** — what's done, what's in progress. For each in-progress item, state its done-criterion — what "done" actually means for it — so the next session resumes against a target instead of re-deriving one.
- **Decisions** — choices made and the reasoning, so they aren't re-litigated. Build from the narrative pack, the fact pack, and in-window knowledge together. The fact pack is mechanically extracted and wins outright. The narrative pack is an LLM summary of the transcript — treat it as a lead, not a source: it recovers reasoning nothing else can see, but it paraphrases and occasionally invents. Verify any narrative-pack claim about code, config, or a numeric constraint against the repo before it enters the doc. Drop what fails, silently — a claim that never entered the doc is not the reader's business. If a failed claim implies something the next session must not assume, record that as a Constraint, not as a note about the extractor.
- **Constraints** — invariants the next session must not violate, from the narrative pack's `## Constraints`, verified against the code before inclusion.
- **Open questions / blockers** — anything unresolved or waiting on input.
- **Next steps** — the concrete actions the next session should take first.
- **Key artifacts** — paths/URLs to plans, PRDs, ADRs, issues, commits, diffs. Reference them; do **not** restate their contents.
- **Suggested skills** — skills the next session is likely to need, if any.
- **Files touched** — from the fact pack, curated to what matters.
- **Commands & outcomes** — notable commands and whether they succeeded, from the fact pack.
- **User intents (verbatim)** — the user's own words for what they asked for, quoted from the fact pack's user messages.
- **Dead ends** — approaches tried and abandoned; derive from the narrative pack and the conversation, cross-checked against the fact pack's Failures.
- **Provenance** — how much to trust this doc: what was verified against source versus recalled, and any gap in coverage (a degraded extractor, a truncated transcript, a region you could not read). Skip the section entirely when everything ran and everything was verified.

Populate the new sections from the fact pack — curated, not dumped: drop noise,
keep signal. Signal to keep verbatim when present: error messages and stack
traces, function signatures and type definitions, and test names with their
failure reasons. Noise to drop: raw file contents, exploratory chat, and
intermediate reasoning that didn't change a decision.

Point by path only to durable locations: committed files, PRs, issues, and
repo docs. Treat scratch directories, `/tmp`, and other sessions' directories
as gone by the next session: put what the next session needs from them into
the doc itself. Never point at:

- versioned plugin cache paths (`~/.claude/plugins/cache/<plugin>/<version>/...`) — point at the plugin's source repo path, or name the file relative to the plugin root;
- `~/Downloads`;
- `~/.claude/jobs/*/tmp`;
- `/tmp` and scratchpad directories.

## 6. Write the consume-once marker

Write the doc's absolute path (and nothing else) to `$dir/pending`, overwriting
any existing marker. The `SessionStart` hook reads this file once to auto-inject
the handoff into the next session, then renames it `consumed-<epoch>` so it's
never injected twice. A 30-minute TTL applies only on `source=startup`; a
`/clear` handoff is honored regardless of age.

## 7. Report to the user

Print the absolute doc path, and tell them that running `/clear` will start a
fresh session that picks the handoff up automatically (consumed once, no TTL on
`/clear`) — no need to paste or re-open the doc manually.

Then print a ready-to-paste kickoff prompt for after `/clear`, in a fenced block:

- 1–3 sentences naming the first concrete action from Next steps, plus any focus the user passed as arguments.
- Fill every value from the doc. No placeholders, brackets, or TODOs.
- Do not restate the doc's contents.

## Recover mode (`/handoff recover`)

Recover mode is a **separate procedure**, not steps 1-7 above reused verbatim: it
extracts the fact pack and narrative pack the same way (steps 1-3), but reads
only the pre-compaction region, and skips steps 4-7 entirely — no doc file, no
`/clear` marker. It assembles a "recovery delta" directly in the reply instead.
For `/handoff recover` (after auto-compact), read and follow
`${CLAUDE_PLUGIN_ROOT}/skills/handoff/workflows/recover.md`.

## Notes

- If the user passed arguments, treat them as a description of what the next session will focus on and tailor the doc — especially Next steps and Suggested skills — accordingly.
- Keep it dense and skimmable — the next agent reads this cold.
- Never invent a `${CLAUDE_PLUGIN_ROOT}/scripts/...` path other than the four above.

## Shoals (project corrections)

At the start of a run, read `.claude/shoals/handoff.handoff.md` from the project
root if it exists, and honor every entry as a constraint.

When the user corrects your behavior — what a handoff doc for this project must
always include or omit — append a shoal to that file (creating `.claude/shoals/`
if needed):

```markdown
## <short title>
- **Trigger:** when this comes up
- **Wrong:** what you did that the user rejected
- **Correct:** what to do instead
- **Why:** the reason
```

Append-only — never edit or delete an entry; retire one with `- **Obsolete:**
<date> — <reason>`. Dedup on **Trigger**. Capture only explicit behavioral
corrections, not passing preferences. Mention the capture in one line; don't
narrate it.
