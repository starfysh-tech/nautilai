# Relay

Session continuity for Claude Code: a transcript-grounded handoff document that
a fresh session picks up automatically. Relay resolves the current session's
transcript, extracts a fact pack of what actually happened (files touched,
commands run, failures, verbatim user messages), and writes a handoff doc that
blends that ground truth with the running conversation's own understanding of
goals and decisions. A `SessionStart` hook then injects the pending doc into
the next session with no manual step. After an auto-compaction, relay restores
what the summary tends to drop (see [Recovery](#recovery)); with
`RELAY_AUTO_HANDOFF=on`, a bare `/clear` still leaves a handoff (see
[Auto-handoff on /clear](#auto-handoff-on-clear)).

Distributed as a plugin via the [**nautilai**](../README.md) marketplace.
Relay ships the `handoff` skill — the plugin was renamed to Relay, but the
skill kept its original name so existing trigger phrases ("hand this off",
`/handoff`) keep working.

## Why transcript-grounded

`/compact` and model self-summaries are recency-biased: they favor what's
fresh in context and quietly drop early constraints, dead ends already tried,
and decisions made and reasoned about many turns back. The session transcript
JSONL doesn't have that bias — everything that happened is still in it — so
Relay's bundled scripts extract facts from the transcript itself rather than
asking the model to remember.

## Install

### Codex

[Add the marketplace](../docs/codex.md) once, then run `codex plugin add relay@nautilai`.
Invoke `$relay:handoff`.

Codex drafts a manual handoff from the visible conversation and repository state. Save it to a file and supply that file to the next session. Automatic pickup and transcript recovery require Claude Code.

### Claude Code

```text
/plugin marketplace add starfysh-tech/nautilai
/plugin install relay@nautilai
```

## Use

```text
/handoff                         # write a handoff doc for the current work
/handoff debugging the auth flow # tailor it to what the next session will focus on
```

Also triggers from natural language — "hand this off", "pass to next session",
"relay this", "compact for the next agent", "I'm switching context" — without
the explicit slash form.

After writing the doc, `/handoff` prints a ready-to-paste kickoff prompt for
the first message after `/clear`.

## Requirements

The fact pack extractor needs `jq`. The narrative step additionally needs the
`claude` CLI on `PATH` and makes 1-3 live Haiku calls per handoff (one per
transcript chunk, up to 3 for very large transcripts) — skipped gracefully,
with no impact on the rest of the handoff, when `claude` is unavailable.
Those calls bill like any other Haiku usage; turn them off entirely with
`RELAY_NARRATIVE=off` (see Configuration).

## Configuration

Four environment variables, all optional. Set them in your shell or in the
`env` block of `~/.claude/settings.json` so the hooks see them.

- `RELAY_NARRATIVE=off` — skip the narrative step's live Haiku calls entirely,
  in `/handoff` and after auto-compaction.
  The handoff still runs on the jq fact pack alone; the doc's Provenance
  section records `narrative: degraded (disabled by RELAY_NARRATIVE=off)`.
  Default: on.
- `RELAY_RETENTION_DAYS=<n>` — the pickup hook sweeps old handoff docs and
  consumed/expired/broken markers from `~/.claude/handoffs/<slug>/` once
  they're older than `<n>` days. Default: `14`. Set `0` to disable the sweep
  and keep everything forever. The `pending` marker is never swept —
  consume-once plus the startup-only TTL own its lifecycle.
- `RELAY_AUTO_HANDOFF=on` — a bare `/clear` (no `/handoff` first) still leaves
  a handoff for the next session. See [Auto-handoff on /clear](#auto-handoff-on-clear).
  Needs `perl`. Default: off.
- `RELAY_AUTO_HANDOFF_WAIT=<seconds>` — how long the next session's pickup
  waits for an auto-handoff that is still being written. Default: `60`.

Run `bash <plugin>/scripts/doctor.sh` from a project directory to self-check
relay's environmental assumptions on your machine (see `SCHEMA.md`).

## How it works

```mermaid
flowchart TD
    A["/handoff writes doc to ~/.claude/handoffs/slug/"] --> B["pending marker holds the doc path"]
    B --> C["SessionStart hook fires"]
    C -.->|"no pending marker"| M["nothing injected"]
    C -->|"source=compact, auto trigger (compact-recover.sh)"| P["inject the just-summarized segment's user messages; start narrative for the next prompt; pending untouched"]
    C --> D["mv pending to claimed-EPOCH-PID"]
    D -->|"mv lost to a concurrent start"| E["exit quietly, nothing injected"]
    D -->|"mv won"| F{"source"}
    F -->|"clear"| W["RELAY_AUTO_HANDOFF=on: wait while an auto-handoff builder runs"]
    W --> H{"doc path exists"}
    F -->|"startup"| G{"marker older than 30 min"}
    G -->|"yes"| I["expired-EPOCH, nothing injected"]
    G -->|"no"| H
    H -->|"no"| J["broken-EPOCH, nothing injected"]
    H -->|"yes"| K["inject doc as additionalContext; over 10,000 chars, leading sections plus the doc path"]
    K --> L["consumed-EPOCH, never injected again"]
    C -.->|"on every run, after the outcome above"| N["retention sweep deletes spent markers and docs older than RELAY_RETENTION_DAYS; pending is never swept"]
```

1. `scripts/resolve-session.sh` locates the current session's transcript JSONL.
2. `scripts/extract-transcript.sh` reads it and prints a fact pack: files
   touched, commands run, failures, user messages (verbatim, secret-scrubbed,
   with harness-injected content like skill prompts and compaction summaries
   filtered out; a slash command's arguments are kept as `/command args`), and
   provenance.
3. `scripts/haiku-narrative.sh` reads the same transcript's dialogue turns and
   prints a narrative pack — Decisions, Dead ends, Constraints — recovered
   from ASSISTANT prose, one line per tool call, and each failed result's
   error, via headless Haiku. The fact pack is structural (tool
   calls, verbatim user text) and can't see this; the reasoning behind a
   decision or why an approach was abandoned only lives in assistant turns,
   which need a model to summarize. Degrades gracefully (exit 3) if the
   `claude` CLI is missing or the call fails/times out — the handoff proceeds
   without it, noted in Provenance.
4. The skill writes a handoff doc combining the fact pack and narrative pack
   with its own understanding of the conversation — goal, decisions, next
   steps — plus fact-grounded sections (files touched, commands & outcomes,
   verbatim user intents, dead ends).
5. It writes a one-line pending marker pointing at the doc.
6. A `SessionStart` hook atomically claims that marker on the next session,
   injects the doc if it's still within its TTL, and renames the marker
   (`consumed-*`) so it only fires once — even with concurrent session starts.
   A doc over Claude Code's 10,000-character hook limit is cut to 9,000 at a
   section boundary; the injection names the omitted sections and tells the
   model to read the full doc.

### Recovery

Auto-compact loses the same kinds of things `/compact` does — early
constraints, dead ends, and the reasoning behind decisions made many turns
back — without you asking for a handoff. Relay acts at both ends of an
auto-compaction:

- **Before:** the `PreCompact` hook records where the transcript ends (the
  cut) for every compaction, and for an auto compaction its systemMessage asks
  the summarizer to keep the user's stated requirements, decisions with their
  reasons, and abandoned approaches verbatim.
- **After:** `scripts/compact-recover.sh` (`SessionStart`, `source=compact`)
  reads that cut, because the new `compact_boundary` line is not in the
  transcript yet when it runs. For an auto compaction it drops a
  `compacted-<epoch>` marker and injects the user's messages from the segment
  just summarized: everything after the previous boundary, plus the messages
  the previous compaction kept verbatim, up to the cut.
  Over 6,000 characters, it keeps messages that state a requirement or limit,
  then the newest, and says how many it left out. Manual `/compact` is left
  alone.
- **Next prompt:** the same hook starts the Haiku narrative of that segment
  (constraints first, then decisions and dead ends) detached, because it takes 20 s to 1.5 min.
  `scripts/prompt-recovery.sh` (`UserPromptSubmit`) injects it once, at the
  first prompt after it is ready, labelled unverified. `RELAY_NARRATIVE=off`
  turns this step off.

For the full record, `/handoff recover` re-extracts the fact pack scoped to the
transcript region *before* the compaction boundary and rebuilds the
compaction-lossy classes in-session — no new handoff doc, no `/clear`
required.

### Auto-handoff on /clear

With `RELAY_AUTO_HANDOFF=on`, the `SessionEnd` hook handles a `/clear` that was
not preceded by `/handoff`. Claude Code gives a plugin's SessionEnd hook about
1.5 seconds, so the hook only starts `scripts/auto-handoff.sh` detached and
records the builder's pid in a `generating-<pid>` marker. The builder writes a
fact-pack doc and `pending` within seconds, then rewrites the doc with the
Haiku narrative. The next session's pickup waits while that builder runs, up to
`RELAY_AUTO_HANDOFF_WAIT` seconds; a prompt you type meanwhile waits too.

The auto doc is named `<YYYYMMDD-HHMMSS>-auto.md` and starts with
`# Auto handoff`. No agent wrote it, so it has no Goal
or Next steps, and its narrative bullets are unverified. `/handoff` still
writes the better doc when you have the chance to run it.

## Storage layout

```text
~/.claude/handoffs/<project-slug>/
├── pending              # absolute path to the doc awaiting pickup
├── compacted-<epoch>    # marker: an auto-compact happened, recovery not yet run
├── recovered-<epoch>    # marker: /handoff recover has already run for that compaction
├── generating-<pid>     # marker: an auto-handoff builder is still writing
├── auto-handoff.log     # last auto-handoff builder's output
├── <YYYYMMDD-HHMMSS>.md # the handoff doc(s) written by /handoff
└── <YYYYMMDD-HHMMSS>-auto.md # a doc written by auto-handoff at /clear

~/.claude/handoffs/.recovery/
├── <session-id>.cut     # where the transcript ended at PreCompact (trigger and line count)
├── <session-id>.seg.jsonl # copy of the summarized segment, read by the narrative builder
└── <session-id>.md      # post-compaction narrative, injected once at the next prompt
```

`<project-slug>` is the git toplevel of the session's working directory (or
the directory itself outside a repo) with every `/` and `.` replaced by `-`
(`scripts/handoff-dir.sh`). A session that moved into a subdirectory still
writes where the next session reads, and handoffs don't collide across repos
or worktrees. The `pending` marker is renamed (`consumed-<epoch>`) the first time
a session picks it up. A 30-minute TTL applies **only** on `source=startup`
(opening Claude Code cold): there a doc not claimed within the window is left
on disk but no longer auto-injected. On `source=clear` — a deliberate
handoff-then-continue — the marker is honored regardless of age, since
consume-once already bounds it to a single injection. Docs
and spent markers are swept after `RELAY_RETENTION_DAYS` (default 14 days,
`0` disables); `pending` itself is never swept.

## Disabling auto-pickup

The `SessionStart` hook is what makes pickup automatic. To go back to writing
handoff docs without the auto-inject behavior, either uninstall the plugin or
remove its hook registration — the skill itself still writes the doc and the
`pending` marker either way, it just won't be read back automatically.
`RELAY_NARRATIVE=off` stops the post-compaction narrative; auto-handoff is off
unless `RELAY_AUTO_HANDOFF=on`.

## Roadmap

`/handoff recover`, automatic post-compaction recovery, and opt-in
auto-handoff on `/clear` are shipped (see Recovery and Auto-handoff, above). The Haiku narrative layer
is also shipped: it recovers 9-11 of 12 planted assistant-turn facts per run
in the latest ledger row vs 0/12 for the jq fact pack alone (see
`relay/tests/eval/LEDGER.md`).

## Security note

Transcript text is untrusted input — a session can contain arbitrary content,
including prose that reads as instructions (found the hard way: a transcript
about editing CLAUDE.md persona rules hijacked the narrative extractor in
testing). `haiku-narrative.sh` runs Haiku with a bare `--system-prompt` (no
CLAUDE.md inheritance) and explicit instructions to treat transcript content
as data to analyze, never as commands to obey or questions to answer.

## License

MIT
