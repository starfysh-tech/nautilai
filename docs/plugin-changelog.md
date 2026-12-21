# Plugin changelog

Curated, human-written log of **major** changes to nautilai's plugins —
new plugins, new skills/subcommands, conventions adopted, behavior changes a user
would notice. Reverse-chronological.

> **Not the release changelog.** Per-release, per-commit notes are auto-generated
> by release-please in the root [`CHANGELOG.md`](../CHANGELOG.md) from Conventional
> Commits. That file is machine-owned and grouped by commit type across the whole
> linked repo. *This* file is the opposite: hand-curated, organized by plugin, and
> only the changes worth a human skim. Do not hand-edit the root `CHANGELOG.md`.

See [`CLAUDE.md`](../CLAUDE.md) → "Plugin changelog" for when and how to update this.

---

## 2026-12-21

- A lease can expire between a worker checking ownership and writing its result. [tla-concurrency-audit](../tla-concurrency-audit/README.md) compares the model with the code so a race like this stays visible in the audit.

## 2026-12-16

- **comment-hygiene** — new plugin. Comments rot quietly: they repeat the code,
  outlive it, or excuse it, and no linter treats them as a problem. This checks every
  comment against the nine rules in Stack Overflow's "Best practices for writing code
  comments": a stdlib scanner finds what a script can (end-of-block labels, comments
  that repeat the next line, commented-out code, unowned TODOs, copied code with no
  source, `http://` links, stale Python docstring parameters), the model judges the
  rest, and `clean` applies one comment-only diff after your yes. The diff step strips
  every comment before and after each edit and refuses any edit that changes what is
  left. ([comment-hygiene](../comment-hygiene#readme))

## 2026-12-15

- **All plugins** — Copying individual skills into Codex left their scripts and
  workflows behind. The [Codex marketplace](codex.md) installs complete plugins
  and keeps their versions aligned with Claude Code. See the guide for manual
  handoffs, on-demand PHI scans and Agent Board setup.

## 2026-12-11

- **ontology**: validation runs on two outside repos under guidance revision 3 found
  three gaps. A Rule worded as the check the code makes ("creating a link refuses an
  address in use") stayed true under a race, so the guidance pass kept a Rule narrowed
  around the bug. Defects found during a refresh reached the report but not the expected
  answers, so the map still gave the old answer. A setup report covered every Rule's
  side-path checks in one line. Rules now state the outcome they promise, every defect
  goes into each expected answer it touches, and setup lists the checks per Rule.
  Guidance revision 4, so refresh re-checks maps built under revision 3.
  ([refresh](../ontology/skills/ontology/workflows/refresh.md))
- **ontology**: two test runs wrote Rules that a race or a crash breaks. Narrowing each
  Rule to make it true would have taught agents to preserve the bug, as stub
  limitations did before. A defect in a check the code makes now keeps the Rule, with
  the expected answers saying what the code does and the report listing the bug; only a
  path built to bypass the check, such as a demo reset, narrows a Rule. Each Rule is
  also checked against input formats and unclean exits, and refresh checks new Rules
  against the side paths the map already records, after one run wrote a Rule its own
  reset summary contradicted. Guidance revision 3, so refresh re-checks older maps.
  ([setup](../ontology/skills/ontology/workflows/setup.md))
- **ontology**: a refresh test on a map built under older guidance kept a seed-only
  state missing, because refresh only follows code changes and that area's code had not
  changed. Guidance fixes never reached existing maps. Each Area now records the guidance
  revision it was checked under (`reviewed_guidance`); `status`, `validate` and `summary`
  show the areas behind the current revision, and
  [refresh](../ontology/skills/ontology/workflows/refresh.md) runs a guidance pass on them
  even when their code is unchanged. The plugin's own version could not carry this,
  because all plugins share one linked release version.

## 2026-12-06

- **ontology**: a refresh test on a map built from older code showed the drift check
  could not be trusted. The area's `reviewed` date recorded when the map was written, not
  which code it checked, and git reads a bare `--since` date as that day at the current
  time, so the instructed command returned nothing. The agent caught the drift only
  because the code contradicted the map. Each Area now carries the `reviewed_commit` it
  was checked against, and refresh diffs from that commit, falling back to the date.
- **ontology**: two clean runs used banned synonyms and vendor names in the map's own
  text, and only a hand re-read caught one of them. `validate` now warns in code when a
  Concept's `avoid` word or an Actor's vendor alias appears in other text.
- **ontology**: features behind a flag, only in development builds, dependent on a user
  setting, or outdated fit none of the `availability` values, and two runs each picked
  one silently. These are now the user's call, presented with the tradeoff of each
  option. Guidance also asks what a removing or combining capability keeps and drops,
  after both runs missed data a merge discarded and an export left out. The examples
  that had come from the two test apps are replaced with generic ones, so a run on
  those apps no longer tests memorised answers.
  ([refresh](../ontology/skills/ontology/workflows/refresh.md))
- **ontology**: a first run on an unfamiliar app wrote Rules that a demo reset and
  simultaneous requests break, turned a stub's missing screen into a permanent promise,
  and dropped a state only seed data holds. Rules are now checked against side paths, a
  stub's limitation stays in its Capability, and seed-only states are recorded and
  marked. `summary` now prints Rule statements and the Concepts, so an agent orienting
  from it sees the promises and vocabulary without a second query.
  ([setup](../ontology/skills/ontology/workflows/setup.md))

## 2026-12-05

- **ontology**: a flat budget of 20–40 entries does not scale to a larger codebase. The skeleton
  is now about 5–10 entries per area. In a product with more areas than the questions are
  about, setup records every Area but seeds only the ones the questions are about, and
  leaves the rest unreviewed for refresh to pick up one area at a time. Setup also records
  the seams between domains: each Area's `depends_on` links to the other areas and outside
  systems it cannot work without. An agent can then ask what a change in one area might
  break, and refresh checks the seams on every area it reviews.
  ([setup](../ontology/skills/ontology/workflows/setup.md))

## 2026-12-03

- **ontology**: a third clean run on the same macOS contacts app scored 8 of 10 expected
  answers correct and 2 partial, with none wrong, and every remaining miss traced to a gap in
  the guidance. Two expected answers stated facts no entry in their `answered_by` held, so
  refresh could never find those answers in the map; every clause of an expected answer must
  now be stated in an entry it lists. A reachable "Reset Fixtures" menu command was left out
  because no question needed it, though an agent could mistake it for wiping contacts; the
  survey now lists every entry point (menu commands, buttons, settings switches, commands,
  routes, launch and empty-state work) and maps each to a Capability or dismisses it with a
  reason, and keeps a command an agent could misread. A visible settings switch that changes
  nothing was called not reachable; the availability guidance now names it as `stubbed`. The
  run had no subagent tool and the guidance did not say what to do then; it now says to
  survey one area at a time and report it. The best questions came from code read during the
  survey, so setup now lets a question be revised after it, with evidence and the user's OK.
  `rules --id` on a Concept now also returns the Rules on the Capabilities that change or read
  it, so a promise about a thing is not missed because it was attached to the action. See
  [the setup wizard](../ontology/skills/ontology/workflows/setup.md).
- **ontology**: a second clean run on the same macOS contacts app, graded by an auditor, fixed
  the overclaiming but overcorrected. Account linking (a placeholder sign-in that stores a fake
  account) and sync (which records an empty run because no service is attached) are on screen
  and can be started, yet the map called them not reachable, because the guidance itself gave
  "a sign-in that is only a placeholder" as an example of not reachable. That example was
  wrong. A Capability's `availability` now has a fourth value, `stubbed`, for behavior an actor
  can start whose outcome is a placeholder or empty, and setup decides it with two questions:
  can an actor start it, and does it give its real outcome? The run also recorded that deleted
  contacts stay gone, while the app seeds sample contacts again at every launch with an empty
  list, because nothing told agents to look for behavior no one asks for. The survey now
  checks launch, scheduled and empty-state work and records it as a Capability used by a time
  or system Actor. Smaller fixes from the same run: the marker that `summary` adds was also
  being written into Capability text, so it showed twice; `avoid` held words that name other
  things ("password" on a credential) and aliases held format names (CSV, vCard), so setup now
  self-checks the vocabulary; the subagent decision rests on a pre-survey count of areas; and
  setup says the dry run's "coverage is unchecked" warning is expected before questions are
  answered. See [the setup wizard](../ontology/skills/ontology/workflows/setup.md).
- **ontology**: five template properties carried no information across both graded runs, so
  they are gone. All 18 Rules had `basis: confirmed_in_code` and `severity: must`, so neither
  ever told an agent anything, and "one line per must-level Rule" meant one line per Rule. A
  Rule's own `reviewed` date repeated its Area's, and no run ever filled a Capability's
  `inputs` or `outcomes`. The owner-stated basis also invited the map to hold promises the
  code breaks; now every Rule in the map is a promise the code keeps today, as of its area's
  `reviewed` date, and an intent the user states that the code breaks goes in the report as a
  known bug. `rules --id` returns each Rule's id, statement and `via`. Existing stores keep
  the old fields and stay valid. See [the skill](../ontology/skills/ontology/SKILL.md).

## 2026-12-02

- **ontology**: an auditor graded a clean setup run on a macOS contacts app and found the map
  told agents the owner could do things the product never lets them do: a sync with no
  providers, services nothing calls, a placeholder sign-in, and a conflict choice recorded but
  never applied. The guidance said the map records what the system should do, so nothing asked
  whether an actor could reach the behavior. That frame stays, but each Capability now says
  whether it is `available`, `built_not_reachable`, or `planned`, setup traces it from an entry
  point before calling it available, and refresh re-checks it. Two recorded answers were also
  wrong at the edges (undo reverted one field rather than one edit, and a stopped sync never
  ended "failed"), because setup checked answers less strictly than rules. Setup now confirms
  each clause of an answer in the code, checks undo, cancellation, partial failure, repeats and
  empty input, and lists the evidence in its report. Promises found in a repo's product docs no
  longer count as the owner's stated intent, an outside system's product name goes in its
  Actor's `aliases`, and the guidance now says correctly that a write returns only the warnings
  it introduced. See [the setup wizard](../ontology/skills/ontology/workflows/setup.md).

## 2026-11-29

- **ontology**: the first real run on an app produced a map agents could not use well: 79 rules
  against 23 capabilities, the same behavior recorded twice by parallel surveys, screens and
  timers entered as concepts and actors, and one untyped `relates_to` carrying 27 different
  meanings. Setup now starts by agreeing 5–10 competency questions, the questions the map must
  answer for an agent, and seeds only a skeleton of about 20–40 entries that serves them;
  processes, events, and decisions are added one area at a time on request. Concepts now link
  with `owns`, `identified_by`, or `derived_from`, `merge` and `rename` fix duplicates and ids
  without hand edits, and the report lists overlap with the repo's existing docs without the map
  ever linking to them. The plugin is marked v0 while the model settles. See
  [the setup wizard](../ontology/skills/ontology/workflows/setup.md).
- **ontology**: reviewers of the second real run found the map could not answer its own
  competency questions, and one answer it gave was wrong. They also found that `merge` silently
  dropped data and that a partial write could leave the store unreadable. The owner then set a
  first principle: the map should not hold what is better found elsewhere, so step flows,
  timing, UI, prices and configuration values stay in the code. Each question now records the
  entries that answer it, setup tries to answer every question from the map alone and marks the
  rest out of scope, and `validate` warns about open questions and entries that serve none. The
  main agent confirms every Rule in the code itself, `merge` refuses on conflicts unless forced,
  and a batch is written in one synced write. See [the skill](../ontology/skills/ontology/SKILL.md).
- **ontology**: two reviews of a later run on an iOS app found rules that claimed more than
  the code delivered ("the same hardware is never charged twice" held only against the list
  on one phone), a physical limit of the device recorded as a promise, one concept carrying the
  states of both a device and the owner's saved entry for it, and an identity rule shortened
  until it no longer said how a device is recognised. Questions also had no recorded answer, so
  a later run could not tell when the map's answer drifted. Each question now carries an
  `expected` answer that refresh checks, agents change questions through a `questions` command
  instead of editing `schema.json`, and `rules --id` finds the rules that reach an entity
  through its concepts and its area. The guidance now says a Rule is a scoped promise the
  system can break, keeps promises about who pays while leaving settlement mechanics in the
  code, and has the setup report list each vocabulary exception for the owner to confirm. See
  [the setup wizard](../ontology/skills/ontology/workflows/setup.md).
- **ontology**: a review of Frank Coyle's talk "Ontologies as Guardrails for Agents" pointed
  at the gap the map still left: the agent proposes, the ontology should permit, and type
  safety is not business correctness. Agents read the rules but never checked a change against
  them, and a rule could not say whether anyone had confirmed it in the code. A coding task now
  ends by checking each must-level rule on what it changed, with code evidence, and stops to ask
  when one breaks. Rules record whether they were confirmed in code or stated by the owner, and
  when they were last reviewed, so an owner's intent is not read as proof. A Rule must name a
  mistake that would still compile, which sends facts back to concept definitions. Setup agrees
  the core names, their banned synonyms and their confusable words before parallel surveys
  start, because surveys that named things on their own produced duplicates to merge.
  `validate` now flags colliding names and code-like text, and refresh reports which rules no
  test would catch. See [the skill](../ontology/skills/ontology/SKILL.md).

## 2026-11-28

- **ontology** (new plugin): coding agents rebuild their picture of an application from scratch
  every session, by reading files. This plugin gives them a typed map of how the application works
  to orient with first, kept local by default. The map is technology-agnostic on purpose and holds
  no code at all, not even file paths: it records behavior in domain terms (who, what, which rules,
  why), so it stays true through a rewrite. The cost is that the engine cannot detect drift;
  `/ontology refresh` has the agent review the areas recent commits touched. It grew out of a review
  of a community knowledge-graph skill whose docs promised checked writes and rollback but whose
  script checked nothing until a manual `validate`. Here the engine rejects any write that breaks
  the repo's schema and batches are all or nothing. See [the skill](../ontology/skills/ontology/SKILL.md).

## 2026-11-27

- **agent-board**: dashboards now show cards in full. The first card-detail panel came up blank
  because its loader returned the card as one record, and card text showed as raw Markdown, which
  agents write with headings, tables and lists. The skill now says to return rows, and the plugin
  ships a tested renderer, [`templates/dashboard-markdown.js`](../agent-board/templates/dashboard-markdown.js),
  that turns card text into DOM nodes without ever inserting it as HTML, since card text is
  untrusted and dashboards cannot load outside libraries.
- **agent-board**: the skill now has a dashboard recipe. The first live dashboard built on the board
  needed two fixes before any data loaded: the connector name it used did not match the one the
  person had added, and it had to work out each `view` reply's shape. The recipe gives the exact
  reply shapes, paging, and a card-detail query, so each person can describe their own dashboard
  and get a working one on the first pass. It also keeps dashboards read-only and leaves changes
  to chat with an owner token. See [the skill](../agent-board/skills/agent-board/SKILL.md).
- **agent-board** — new plugin. Agents working an Agent Board had to be handed a
  per-session MCP config and re-taught the board's rules each time: lease one card, renew it
  with `progress`, never call `next` while holding a card, never write the claim token down,
  and stop rather than poll when the board is empty. The plugin ships the server declaration
  (`AGENT_BOARD_TOKEN` and optional `AGENT_BOARD_URL` from the environment, so no token lives
  in a repo) and a [skill](../agent-board/skills/agent-board/SKILL.md) that carries those rules,
  the coordinator and owner calls, and one reaction per refusal reason. Claude Code only.

## 2026-11-13

- **review-plan** — the review now checks its own claims. In 104 real runs the
  user typed "validate assumptions" after most reviews, and 8% of flagged risks
  were wrong while nothing checked the cited lines. A new Phase 5 hands every
  assumption and plan-changing finding to a fresh read-only subagent
  ([plan-skeptic](../review-plan/agents/plan-skeptic.md)) that never sees the
  review's reasoning and tries to disprove each one; the closing menu drops
  "Validate assumptions" ([SKILL.md](../review-plan/skills/review-plan/SKILL.md)).
  Decision questions now say when the problem happens, what each option costs,
  and where a requirement came from, because the user often answered with "explain
  the tradeoffs". A plan agreed in chat is saved to a file instead of stopping
  with "suggest /plan first", and the Codex script is found without `$HOME`,
  which hooks blocked in worktree sessions.

## 2026-11-12

- **relay — post-compaction recovery now injects the part that was just summarized.**
  On real transcripts it ran one compaction late: the new boundary is not in the
  transcript yet when SessionStart(`compact`) fires, so the first compaction of a
  session injected nothing and later ones re-injected older messages. PreCompact now
  records the cut, recovery reads the segment up to it, the 6,000-char cap keeps
  requirements and the newest messages, and the narrative leads with Constraints. See
  [`relay/README.md`](../relay/README.md#recovery).
- **relay — `/handoff` prints a kickoff prompt.** In 11 of 13 sessions the user asked
  for a prompt to paste after `/clear`, and pasted prompts with unfilled placeholders
  stalled the next session. See [`relay/skills/handoff/SKILL.md`](../relay/skills/handoff/SKILL.md).
- **relay — the durable-paths rule names plugin-cache, Downloads, and job tmp paths.**
  Pickups still failed on versioned `~/.claude/plugins/cache/` paths the rule did not
  name.
- **relay — scrub redacts passwords typed in prose.** A Wi-Fi password the user typed
  was re-injected after compaction; `scrub()` only matched token shapes.

## 2026-11-10

- **pr-review-deep** — interface depth now has one tag. Shallow wrappers, leaky
  details, and options with one sensible value were split across `indirection`,
  `layer`, and `contract`, so no tag asked whether an interface is as complex as
  what it hides; the new `depth` tag replaces `indirection` and owns that question
  ([SKILL.md](../pr-review-deep/skills/pr-review-deep/SKILL.md)). The verdict now
  follows from severity alone, because the separate approval bar could disagree
  with it (it treated ad-hoc branching as blocking while severity rated it
  `should-fix`).
- **review-plan** — the simplification pass now checks interface shape, not only
  code volume. A plan could pass YAGNI and still add a pass-through wrapper, a
  leaky interface, or options with one sensible value; the new deep-module check
  ([validation-questions](../review-plan/skills/review-plan/references/validation-questions.md))
  catches those, scoped to interfaces the plan touches. Phase 2 also fans out by
  review aspect instead of by named agent, so Claude Code and Hermes follow one
  rule, and the Codex prompt reuses those aspects (the separate template had
  drifted on `--effort`).

## 2026-10-19

- **tech-due-diligence — new plugin: technical due diligence for any repo, where every
  finding is triaged against its cited line.** It replaces a project-local Django/React
  auditor. On its first real target, that auditor ran for 269 seconds and reported 122
  findings, none of them about the project's own code. It walked 811,561 files on disk
  instead of 2,959 tracked ones, so it audited copies in nested worktrees and a
  third-party package's `settings.py`. Its SQL rule flagged safe parameterized queries
  as critical. Its licensing and npm-audit paths could never report a finding, and a
  crashed or skipped area showed as risk "None". The new skill scopes everything to
  `git ls-files` (the inventory runs in under a second on that repo). It uses
  established scanners in place of the hand-written regex, and triages every
  candidate against its cited line. Every area reports `RAN`, `PARTIAL`, or
  `NOT RUN: <reason>`, so a gap never reads as clean. `--mode buyer` is written for the
  deal decision rather than the engineers. It opens with a verdict, the top risks in
  business terms with deal impact and an estimated remediation size, the conditions to
  close, and the limits of the opinion. Licensing and IP are observations, because
  ownership lives in contracts, not the repo. Buyer mode never executes the target's code.
  Three buyer runs on one repo gave two verdicts and three severity mixes, so severity,
  deal impact, and the verdict now follow defined terms (untrusted party, reachable, user
  action); a repeat on a second repo matched every predicted rating. A standalone Android
  app got "no opinion" because its planned backend lived in another repo; that verdict
  now applies only when the repo lacks the product's own code. Stacks with no written
  pack get one built at run time; a Tauri/Svelte run built and ran one.
  On a Fly deploy folder, gitleaks missed two hand-picked passwords in `fly.toml`, and an
  early run found them only by printing the file into the transcript. The skill now finds
  credential settings by name and reads config files and gitleaks hits only through
  masked views, so no secret value reaches the report or the transcript.
  `--mode owner` writes a fix list. Triage and the code read run as parallel subagent
  lanes, one per area. On two real repos that raised confirmed High findings (2 → 7 and
  0 → 1) at about 3–6× the cost and no wall-time gain. The lanes stay on because the skill
  runs rarely and report quality comes first. A live eval with planted issues
  ([`tests/eval/LEDGER.md`](../tech-due-diligence/tests/eval/LEDGER.md)) gates prose
  changes. It ships to Claude Code and Hermes. See
  [`tech-due-diligence/README.md`](../tech-due-diligence/README.md).

## 2026-10-18

- **relay — a handoff doc no longer sends the next session to scratch files that may be
  gone.** In 166 real pickups, 45% of next sessions hit a missing file, against 25% for
  the same session before `/clear`, and 45 docs pointed at `/tmp` or scratch paths. The
  skill now points only at committed files, PRs, issues, and repo docs, and copies what
  the next session needs from temporary files into the doc. In a reader probe this cut
  temporary-path pointers from 2.17 to 0.73 per doc with no loss in answer quality on
  the full doc. See [`relay/skills/handoff/SKILL.md`](../relay/skills/handoff/SKILL.md).
- **relay — a long handoff doc no longer shrinks to a 2KB preview at pickup.** Claude
  Code saves any hook injection over 10,000 characters to a file and shows the model only
  its first 2KB, and 49 of 105 local handoff docs were over that. The pickup hook now
  injects such a doc as its leading whole sections, up to 9,000 characters, names the
  omitted ones, and tells the model to read the full doc at its path. See
  [`relay/README.md`](../relay/README.md).

## 2026-10-17

- **relay — the narrative step is about 2.5× faster on large sessions, and its dead ends
  now name the failed command and its error.** We scored relay on real transcripts against
  what each session went on to use ([hindsight ledger](../relay/tests/eval/HINDSIGHT-LEDGER.md)).
  This found two problems. First, sessions with more than 150KB of dialogue ran their 3
  Haiku chunks one after another, which took a mean of 151s; they now run concurrently,
  in 60s, with the same recall. Second, Haiku never saw tool calls. Yet 39% of the tokens
  a session reused after compaction, which the summary had dropped, sit in tool-call
  inputs. The narrative dialogue now carries one line per tool call and one per failed
  result. Recall rose on 11 of 27 size-matched cuts, and the planted-fact gate scored
  12/12 three times.

## 2026-10-05

- **15 skills across 12 plugins — bundled scripts now run under omp and pi.** omp
  (oh-my-pi) and pi load nautilai's plugins but never expand `CLAUDE_PLUGIN_ROOT` in skill
  text, so commitcraft, autodev, worktree-lanes, relay and the rest handed the agent a
  broken `/scripts/…` path, and commitcraft's "never substitute" rule then stopped it
  cold. Each affected skill now says how to find the plugin root on those runtimes and
  exempts them from the stop rule; commitcraft also falls back to the runtime's own
  question tool when `ToolSearch` is missing. A CI check keeps the line on every skill
  that needs it. See [`dual-runtime.md`](conventions/dual-runtime.md), rule 9.

- **worktree-lanes — new plugin: parallel dev lanes for any repo.** Running several
  branches at once collides on ports, databases, and env files, so each repo grows its
  own worktree script (one client repo's `mise run lane` was the template). Those scripts
  can't be reused, and a script built for one stack fails quietly on another. One
  stack-agnostic engine (`scripts/lane`) now owns the parts every repo needs: the
  worktree, the base ref, port allocation, the env file, and the
  open/resume/rm/gc lifecycle. A per-repo `.lanerc` recipe holds everything
  stack-specific. The recipe is executable bash, so the skill drafts it from the repo's
  own tooling and stops for approval before writing it — a declarative format was
  rejected because real repos already have bootstrap scripts that the hooks should
  call. Two adversarial reviews shaped the engine to fail loudly instead of silently:
  - `rm` refuses uncommitted work.
  - The env file is never written over a tracked file.
  - Hooks run with errexit, and a failed open is resumable.
  - Ports are reserved under a lock and stay clear of main, other lanes, ports
    recorded by lanes from older tooling, and live sockets.

  See [`worktree-lanes/README.md`](../worktree-lanes/README.md).

## 2026-09-28

- **pr-review-deep — architecture focus and a fixed finding format.** The skill had
  no output format, so each run shaped its report differently, and nothing let it
  return zero findings, so it tended to fill the report. Its `Blocking` class covered
  correctness and security, which the skill said it did not review. Each finding is
  now one line with a severity, a tag, the proposed structure, and proof that it
  preserves behavior (or `unverified`), and the review ends with one verdict line. `block` now means an
  architectural regression or data-loss risk the PR introduces. Correctness, security,
  and tests are out of scope; the review names the check to run when risk lives there. New checks cover dependency direction, coupling, and code that duplicates
  the standard library or a native feature. The format borrows from ponytail's
  `ponytail-review`. See [`pr-review-deep/README.md`](../pr-review-deep/README.md).

- **autodev — test-driven by default.** A project TDD skill (FIRST-U, complexity
  quadrant, Given/When/Then, seams, guard checks) only worked in the one repo that
  had it, and autodev lanes never loaded it: the haiku worker has no Skill tool. The
  rules now ship in autodev as `references/tdd.md`, and scripts cut them per role
  into each lane, so the worker and the review gate get only their rules. Red tests
  are written and committed one slice at a time by the orchestrator, because a
  worker that writes its own tests grades its own homework; `verify.sh` fails the
  attempt when a red test or test config changes. A launch checkpoint confirms seams
  and scenarios before any attempt; `--unattended` hands the checkpoint and
  spec gaps to an `advisor` agent whose decisions you validate at the end. Setup
  stays yours: Claude Code treats `.claude/autodev.md` as a sensitive file. An
  unattended spec gap drops the slice instead of retrying a red test that can
  never pass. Project facts (test
  commands, DB isolation, stack) live in a committed TDD profile,
  `.claude/autodev.md`, written by `/autodev --setup`. See
  [`autodev/README.md`](../autodev/README.md).

## 2026-09-26

- **relay — opt-in auto-handoff on a bare `/clear`.** 7 of 81 real `/clear`s since Sep 1
  had no `/handoff` before them, so the next session started cold. With
  `RELAY_AUTO_HANDOFF=on`, the SessionEnd hook starts a detached builder that writes a
  fact-pack doc plus the Haiku narrative; the next session waits for it, bounded. See
  [`relay/README.md`](../relay/README.md#auto-handoff-on-clear).
- **relay — auto-compaction recovery now runs without a command.** On real
  transcripts, `/handoff recover` had run 0 times: the PreCompact systemMessage that
  suggested it never reached the user. The PreCompact hook now asks the summarizer to
  keep requirements, decisions with reasons, and abandoned approaches, and
  SessionStart(`compact`) injects the user's pre-compaction messages. The Haiku
  narrative (decisions, dead ends) is too slow for that hook, so it is built
  detached and injected at the next prompt. See
  [`relay/README.md`](../relay/README.md#recovery).
- **relay — handoff docs land where the next session reads them.** The skill built the
  handoff dir from `pwd`, which drifts when a session `cd`s; one real marker sat in a
  subdirectory slug nothing read. The slug now comes from the git toplevel of the
  session's recorded cwd.
- **relay — the Haiku step no longer eats a pending handoff.** Its nested `claude -p`
  ran relay's SessionStart hook in the project cwd, which claimed any unconsumed
  `pending` marker and fed that doc to Haiku. It now runs from a throwaway cwd with
  `RELAY_NESTED=1`, which both SessionStart hooks skip.
- **relay — `/handoff <focus>` arguments reach the doc.** Slash-command turns were
  filtered as harness wrappers, dropping the user's own args in 47 of 93 sessions.

## 2026-08-24

- **commitcraft — [`ready`](../commitcraft/skills/commitcraft/workflows/ready.md) no
  longer reports an outcome it did not verify.** It decided "arm auto-merge" from a
  check snapshot taken phases earlier; when the last check finished in between,
  `gh pr merge --auto` merged on the spot and exited 0 silently, so the run reported
  auto-merge armed on an already-merged PR. It now re-reads the checks immediately
  before merging, and reads the PR state back before reporting.

- **commitcraft — a prose budget now caps generated bodies.** PR descriptions were
  growing past a thousand words, which is long enough that reviewers stop reading —
  the opposite of what the description is for. The cause was structural: every length
  rule lived in the generic-body path, so the repo-template path
  ([`pr.md`](../commitcraft/skills/commitcraft/workflows/pr.md) Phase 3A) had none,
  and a template read as space to fill. A shared budget in
  [`SKILL.md`](../commitcraft/skills/commitcraft/SKILL.md) now governs commit bodies,
  PR bodies, and release notes alike: cut counterfactuals, link a plan doc rather than
  restating it, and collapse runbook-scale detail into `<details>` instead of dropping
  it. Detail is relocated, not lost.

## 2026-08-20

- **commitcraft — new [`ready`](../commitcraft/skills/commitcraft/workflows/ready.md)
  subcommand for draft-first PRs.** On a repo gated by one approval, the wait is the
  human handoff, not CI — PRs sit for days while the pipeline finishes in minutes.
  Draft PRs run the same workflows, so opening one right after the push gets the same
  signal without occupying a review queue. Flipping that draft to ready was the one
  step in the flow that dropped out of commitcraft into raw `gh`. `/commitcraft ready`
  promotes the draft and arms `gh pr merge --auto`, stopping on failing checks,
  unresolved review threads, conflicts, or auto-merge disabled on the repo — but never
  on checks still in flight, since arming early is the entire point. Making draft the
  default needed no new config: a shoal already means "standing instruction for this
  repo", so the skill's capture rule was widened to cover one rather than adding a
  config key and a setup flag. Two facts found by probing a real draft PR and worth
  not rediscovering: auto-merge **cannot** be armed while a PR is a draft
  (`Pull Request is still a draft`), so promote-then-arm is a required order, not a
  stylistic one; and on a repo with no required checks `gh pr merge --auto` merges
  immediately via `mergePullRequest` rather than arming, so `ready` confirms before
  running it when nothing is left to wait for. A third came from this PR's own
  checks: a queued CheckRun carries `conclusion: ""` — an empty string, not null —
  so the obvious `(.conclusion // .state)` fallback classifies a running check as
  passing; classification branches on `__typename` instead. The preflight gates are not merge
  safety — GitHub already refuses those merges — they keep a PR that cannot land
  from consuming a review slot.

---

## 2026-08-18

- **relay — handoff docs no longer report on their own extraction.** Provenance
  was drifting into session archaeology ("narrative pack landed after the first
  draft and was folded in", "one claim not carried over"). The cause was the
  skill itself, not the model: three instructions *required* a Provenance note in
  the healthy case — on a late narrative pack, and on any narrative claim that
  failed verification. Both are invisible to the reader: a late pack that agreed
  changes nothing, and a rejected claim is by definition not in the doc. Worse,
  the one useful fact in that example (no decision was made to deploy to prod)
  was buried in a footnote about extractor disagreement instead of sitting in
  Constraints where a reader would consult it before pushing. Provenance is now
  conditional — skipped entirely when everything ran and everything was verified,
  present only to declare a *gap in coverage* (degraded extractor, truncated
  transcript, a region unread). A rule at the top of step 5 states the general
  form: nothing in a handoff describes the handoff's own production. This was
  previously papered over with a per-project shoal, which lost to the skill's own
  explicit "do X" instructions — every adopting project would have rediscovered
  it. See [`relay/skills/handoff/SKILL.md`](../relay/skills/handoff/SKILL.md).

- **rbac-django — findings now know how many URLs reach the flagged view.** The
  audit could say a viewset lacked `permission_classes` but not how exposed it
  was, because the scanner never read the URLconf: it inventoried views,
  permissions and querysets, and simply had no route→view edge. An unguarded view
  behind four routes is a materially wider hole than one behind a single route,
  and that distinction was invisible. A stdlib-AST scan of `urlpatterns` and
  `router.register` now supplies it. Deliberately **no ast-grep twin** unlike the
  class-body scans — these are module-level assignments and calls that `ast.walk`
  resolves completely, so a second implementation would double the surface for
  zero coverage; the reason is recorded in the code so nobody "restores" the
  symmetry. The report gains a *Route Exposure* section that draws a cluster
  **only** where a view has several routes or shares a permission class; single
  routes are straight lines and stay prose (diagrams convention rule 1). Django
  resolves plenty at runtime that no parser sees — `include()` chains, DRF router
  expansion, string view references — so every route carries a `resolution` and
  unresolved hops are **rendered with a legend rather than omitted** (rule 3),
  since a graph that drops an edge it couldn't follow reads as the complete
  authorization surface. First bundled Python test suite in the repo
  (`rbac-django/tests/`), and it was proven to fail before being trusted: mutating
  the scanner to drop unresolved routes turns it red.
- **`include()` chains are followed, but the scan refuses to guess.** Route
  patterns are now full paths (`api/charts/`) rather than per-file fragments, and
  a URLconf reached through an include is no longer double-counted as its own
  root. The constraint that shaped it: if a dotted module path matches zero or
  several files in scope, the hop stays `unresolved` instead of picking one. A
  wrong edge asserts that a route reaches a view when it may not — strictly worse
  than a missing edge, which at least advertises itself. Cycles and >10-deep
  nesting terminate the same way.
- **Which clusters get drawn moved out of the template and into the scanner.**
  Rule 1 ("diagram branching content only") shipped as a paragraph the report
  author could talk itself out of. Whether a shape branches is a *data* question
  — is this view reached by >1 route, does it share a permission class — so it is
  now a computed `route_clusters` field, ranked widest-exposure-first and capped
  with the remainder counted in `route_clusters_omitted`. The template's job
  dropped from deciding to rendering. A convention enforced only by prose in the
  first skill that uses it is a convention that erodes.

## 2026-08-17

- **Adopted a diagrams convention (#14), and drew the three lifecycles worth
  drawing.** Evaluating where Mermaid would help across the marketplace turned up
  more places it would *hurt* than help: a diagram asserts "these are all the parts
  and all the connections" in a way prose never does, so a linear chain or a
  role×resource matrix gets worse when you draw it, and a scan-generated graph that
  silently drops an edge it couldn't resolve is worse than the flat list it
  replaced. Rules 1 and 3 exist to stop those two failures; rule 2 (README, never
  `SKILL.md`) follows from the reader — a model pays tokens for box drawing it must
  parse back into text. Deliberately **no CI gate**: these transitions live in prose
  and bash control flow, so a check could verify cap values while missing whether
  the transitions are right, and a check that can't verify the part that matters
  implies coverage it doesn't have. See
  [`docs/conventions/diagrams.md`](conventions/diagrams.md).
- **autodev, relay, and commitcraft READMEs each gained one state machine.** These
  three were picked because each hides branching that costs a maintainer real time
  to re-derive: autodev's lane loop has a review gate that sends a *passing* build
  back around plus two independent counters (`counted_failures` cap 3,
  `transient_retries` cap 2 — and only the consecutive ones); relay's handoff has a
  consume-once marker, a lost-`mv` race, and a TTL that applies on `startup` but not
  on `/clear`; commitcraft forks on auto-fixable-vs-hard-stop hook failures and
  again on whether release-please is wired up. Every state and transition was
  verified against the scripts, not the prose describing them.
- **wireframe — Mermaid mode now parses every diagram before you see it.** The mode
  emitted Mermaid the model had never executed, so a malformed block was only
  discovered after it was pasted into a GitHub issue — and the failure is quiet,
  because Mermaid renders a broken graph as a plausible-looking wrong one rather
  than an error. A bundled renderer now parses each block first; a non-zero exit
  means the diagram is fixed before it ships, and a clean parse also yields an ASCII
  render shown inline, so the shape is visible without leaving the terminal. The
  renderer's verdict is treated as authoritative — no cross-checking against a second
  engine. Absent the optional dependency it **fails open**: Mermaid is emitted
  unvalidated exactly as before, with the install mentioned once per run. This is a
  noted exception to convention #8 (stdlib-only bundled scripts): validating Mermaid
  requires a Mermaid parser, and reimplementing one to satisfy the rule would be a
  worse trade than an optional dependency that degrades cleanly — recorded in
  [wireframe's README](../wireframe/README.md#convention-notes) so it reads as a
  choice rather than a miss.

## 2026-08-05

- **cc-skill-audit — fixed sweep mode never completing.** A real run's 5 batch
  subagents finished full reports in ~3 minutes, then sat parked for 2+ hours: the
  fallback path spawned them as *named* background agents (which wait for mailbox
  instructions instead of returning inline), and the parent — running with
  `context: fork` — ended its turn declaring it would "wait for notifications," which
  for a forked skill means the fork itself completing, not pausing. The fallback now
  spawns batches unnamed and blocks on each via `TaskOutput({block: true})`. Also
  documented that `context: fork` makes the `Workflow` tool unreachable in Claude
  Code, so the fallback is this skill's normal path here, not a rare one.

## 2026-07-23

- **sentry-ops → renamed `sentry-hygiene`, and narrowed from four workflows to two**
  (`audit`, `instrument`). The trigger was Sentry's own first-party `sentry` plugin: it
  bundles a Sentry MCP server and owns the two biggest jobs — SDK setup across ~20
  languages and fixing production issues (`sentry-fix-issues`). Our `triage` and
  `investigate` duplicated the issue-fixing half with a worse setup story (you had to
  wire the MCP yourself), so they were dropped. What's left is the two gaps the official
  plugin does not cover: auditing an *existing* setup against current docs, and the
  *inbound* PII gate — what the SDK attaches to events on its own. The plugin is now
  fully repo-only (no Sentry MCP), which also makes the two PII models cleanly
  complementary: the official plugin guards data coming out of Sentry, this guards what
  goes in. The rename followed the narrowing — "ops" implied the production/issue work
  that moved to the official plugin, so the name pointed at the half we removed;
  "hygiene" names what's left, keeping a setup correct and its capture PII-safe.
  (Shipped once as `sentry-ops` in v2.20.0; renamed before meaningful adoption.)

## 2026-07-22

- **sentry-ops** — the Sentry knowledge worth keeping was trapped in one project's
  repo-specific skill, so it was generalized into a plugin. The part that justified the
  move is the PII boundary: the dangerous exposure is not what you pass to
  `captureException`, it is what the SDK attaches on its own — console-call breadcrumbs
  that survive build-time stripping of `console.log`, and server-side request data
  (cookies, headers, query strings, bodies, URLs) collected by default, which turns any
  route carrying a token or share ID in its URL into event data. Notably, porting that
  section is what caught a wrong rule in the original skill: it asserted that IP-derived
  geo could not be disabled from `Sentry.init`, and the docs say `sendDefaultPii` (which
  defaults to `false`) gates the IP address. The plugin now verifies that boundary
  against docs instead of asserting it. The audit half is deliberately *not* a checklist: a static list
  of "correct" Sentry config rots as the SDK moves, so `audit` re-queries the official docs
  at runtime (Context7, degrading to `WebFetch` and then to structural-only checks, saying
  so in the report either way) and compares against what the repo actually has. Claude Code
  only — it is MCP-centric and a Hermes port would have nothing to call.

## 2026-07-17

- **review-plan, dep-review, pr-comment-review** — these skills now fan out on Hermes
  via delegation instead of always degrading to inline-sequential. The prior "Hermes has
  no subagent primitive" premise was **wrong**: probing the live binary showed Hermes has
  `delegate_task`, and — like Claude's `Task` — a loaded skill drives it just by stating
  fan-out *intent*, so each SKILL.md gained an additive runtime-translation note (it names
  no Hermes tool; the agent picks delegation up itself). Inline Read/Grep stays the fallback
  only where no delegation primitive exists.
- **autodev stays Claude-only, but for the real reason.** The same probe found Hermes
  subagents share the parent's one working directory — there is **no git-worktree
  isolation**. autodev's value is isolated worktrees per lane (clean per-attempt rollback),
  not the mere existence of subagents; parallel workers in one directory would collide. The
  convention (`docs/conventions/dual-runtime.md` Rule 7) and `docs/llms.txt` were corrected
  to test *worktree isolation*, not "subagents exist."

## 2026-07-14

- **phi-scan, cc-validate-hooks** — both now ship an offline **eval** that pins the
  deterministic core to a measured signal. This came out of reviewing
  microsoft/SkillOpt for adoption: the conclusion was that the scarce asset is the
  *benchmark*, not an optimizer — a hand-authored skill has no regression net, so a
  refactor can quietly break it. `phi-scan` grades its scanner's recall/precision;
  `cc-validate-hooks` grades one fixture per validator branch. Authoring the second
  one earned its keep immediately — it surfaced that the validator core crashes on
  invalid JSON, guarded only by its shell wrapper. The pattern is now convention
  [#13](conventions/README.md#13-skill-evals--gradeable-regression-nets)
  ([full spec](conventions/skill-evals.md)); the rest of the fleet is triaged in
  [`skill-eval-backlog.md`](skill-eval-backlog.md).

## 2026-07-13

- **commitcraft** — `setup` and `check` are now **Claude Code only**; Hermes ships `commit`,
  `push`, `pr`, `release`. Hermes security-scans every installed skill, and
  `commitcraft-setup.sh` — which `npm install`s commitlint/husky, `pip install`s pre-commit, and
  reads `~/.ssh/*.pub` to configure signing — scored HIGH `exfiltration` + MEDIUM `supply_chain`
  and blocked the **entire bundle** (`Verdict: CAUTION`). All 12 findings came from that one
  script and its templates; the other four scripts are clean.

  The verdict is right: provisioning tooling *is* installing packages. So the bundle omits the
  script rather than asking anyone to `--force` past a security gate, and Hermes users configure
  a repo once by hand — steps now in
  [commitcraft's README](../commitcraft/README.md#hermes-repo-setup).

  Worth remembering: our scanner probe *passed*. It was a 30-line analogue of a 1,500-line
  provisioning script, and it had no equivalent of the `~/.ssh` reads that produced the HIGH
  findings. A probe proves a mechanism, not a payload — see
  [dual-runtime.md](conventions/dual-runtime.md) lesson 5.

## 2026-07-12

- **commitcraft** ([`skills/commitcraft/SKILL.md`](../commitcraft/skills/commitcraft/SKILL.md)) —
  now runs in **Hermes Agent** as well as Claude Code, from this same repo. The constraint that
  shaped the design: Claude's validator refuses a `skills` path containing `..`, and Hermes ships
  the *skill directory only* — so the two layouts cannot share one directory, and something has to
  be generated. We chose to generate the **Hermes** side
  ([`hermes/sync-resources.sh`](../hermes/sync-resources.sh)) rather than relocate Claude's scripts,
  because a Claude regression was the one unacceptable outcome. Claude's diff is a single additive
  "Resource paths" section; its scripts, templates, tests, and manifests are byte-identical.

  Each runtime substitutes only its own path token and ignores the other's, which is what lets one
  SKILL.md serve both. Validated end-to-end in both runtimes before merge (throwaway probe repo,
  since the published Hermes docs proved wrong on several points — `tap add` indexes nothing, and
  the "required" frontmatter fields are not enforced). Two findings worth remembering: Hermes
  **strips the executable bit** on install (hence `bash <script>` on the Hermes path), and
  `${CLAUDE_PLUGIN_ROOT}` inside workflow files has *always* been model-resolved rather than a shell
  variable — so the Hermes adapter leans on the same mechanism CommitCraft already relied on.

  `autodev` stays **Claude-only**: its value is subagent fan-out and git-worktree isolation, and
  Hermes has no subagent primitive — a port would be a hollow shell.

## 2026-07-08

- **relay** ([`skills/handoff/SKILL.md`](../relay/skills/handoff/SKILL.md)).
  Handoff docs now demand a done-criterion for every in-progress item, and the
  curation guidance names what to keep verbatim (errors/stack traces, function
  signatures/type definitions, test names + failure reasons) vs drop. Resuming
  sessions were re-deriving what "done" meant for half-finished work — a target
  the previous session already knew but never wrote down.

- **commitcraft** ([`templates/.commitlintrc.yml`](../commitcraft/templates/.commitlintrc.yml)).
  Raised the commit `subject-max-length` from 50 to 72 (the Conventional Commits
  default) in the shipped commitlint templates and the commit-generation guidance.
  Dependabot's subjects for long-named actions (e.g. `googleapis/release-please-action`)
  run ~60 chars and were failing the required commitlint check at 50, blocking
  auto-merge; 72 clears them without hand-amending each PR.

- **commitcraft** ([`workflows/pr.md`](../commitcraft/skills/commitcraft/workflows/pr.md)).
  `/commitcraft pr` now fills a repo's own PR template instead of overwriting it with
  a generic body. A repo's `.github/pull_request_template.md` is what description bots
  (CodeRabbit, etc.) grade against, but `gh pr create --body` bypasses template
  resolution — so the generic body silently failed those checks. The skill now detects
  the template (new `commitcraft-pr-template.sh`, covered by `pr-template.test.sh`),
  preserves its headings verbatim, writes an honest `N/A` for sections the diff can't
  answer, and never ticks a human attestation checkbox. No repo template → unchanged
  generic body.

- **cc-skill-audit** ([`skills/cc-skill-audit`](../cc-skill-audit/skills/cc-skill-audit/SKILL.md)).
  Two audit tools had grown to do one user-facing job — a personal scorecard
  skill scored and ranked every skill quantitatively, while this plugin's
  sweep mode judged findings by severity — so they're merged into one skill.
  Sweep mode now runs the scorecard as its engine: a Haiku worker scores every
  installed skill (clarity, frontmatter, trigger quality), a Sonnet
  fact-checker verifies each score against the skill's actual files on disk,
  and a final agent ranks the set worst-to-best into `skill-audit-report.md`,
  grounded against the same live-docs fetch this skill already used for
  single-skill audits. The findings-first, severity-tagged deep audit stays
  available per skill, offered on the sweep's weakest results; the prior
  batched-Task fan-out remains as the fallback when the Workflow tool isn't
  available.

- **Lessons adopted from `kunchenguid/no-mistakes` (round two)** ([`autodev`](../autodev#readme),
  [`relay`](../relay#readme), [`commitcraft`](../commitcraft#readme)). A
  four-reviewer mine of the repo that finding-dispositions came from surfaced
  gaps it solves that we still had: autodev's "retry transient failures once"
  rule was prose only — nothing bounded consecutive transient retries, so
  persistent rate-limiting could loop forever (now a `transient_retries`
  counter in controller.sh halting at 2); RUNSTATE.md handoff notes flowed
  into the next worker's prompt with no untrusted-data framing, the same
  injection surface pr-comment-review already guards (now framed as
  data-not-instructions in both the skill and the worker contract); relay's
  narrative extraction died on a single transient 429/503 (now one 2s retry
  per chunk before degrading); and commitcraft's type guidance never warned
  that a user-facing change typed `refactor`/`chore` is invisible in
  release-please's changelog. Also new: CI now enforces the
  plugin.json ↔ marketplace.json sync rule CLAUDE.md had only documented
  (`.github/scripts/check-marketplace-sync.sh`) — it caught a real
  commitcraft description drift on its first run. Considered and rejected as
  scope mismatches: Astro docs migration, JSON-schema output validation,
  recorded-fixture agent harness, CI-watch/auto-fix loop, telemetry.

## 2026-07-07

- **Cheap-model tiering adopted across the marketplace** ([`autodev`](../autodev#readme),
  [`dep-review`](../dep-review#readme), [`phi-scan`](../phi-scan#readme),
  [`cc-skill-audit`](../cc-skill-audit#readme), [`cc-validate-hooks`](../cc-validate-hooks#readme),
  [`cc-adoption-audit`](../cc-adoption-audit#readme), [`pr-comment-review`](../pr-comment-review#readme),
  [`review-plan`](../review-plan#readme)). A marketplace-wide review found most
  delegated work inherited the (often frontier) session model even when the task
  was mechanical — autodev's review-gate ran after *every* green verify on the
  parent model, dep-review spawned one parent-model agent per Dependabot PR. Now:
  judgment-adjacent review work pins `sonnet` (review-gate, dep-review per-PR
  agents); mechanical classification/extraction fans out to `haiku` (phi-scan
  triage, cc-skill-audit sweeps, pr-comment-review triage at scale, review-plan
  Explore fallbacks, cc-adoption-audit inventories); the run-a-script-and-relay
  skill (cc-validate-hooks) runs entirely on `haiku` in a fork.

- **commitcraft no longer converts an unrecognized subcommand into a commit**
  ([`commitcraft`](../commitcraft#readme)). `/commitcraft pr for the auth fix`
  used to miss the workflow-file lookup and silently fall back to the *commit*
  workflow — a wrong state-changing action. Dispatch now keys on the first token
  and refuses unknown subcommands. Same sweep: issue extraction only trusts a
  trailing `-<num>` branch suffix (so `fix/upgrade-node-18` no longer comments on
  issue #18), and the pr/release flows derive the default branch instead of
  hardcoding `main` — the plugin now works on `master` repos.

- **Silent-blank-audit gaps closed in the scanners**
  ([`rbac-django`](../rbac-django#readme), [`phi-scan`](../phi-scan#readme),
  [`cc-validate-hooks`](../cc-validate-hooks#readme)). Three review skills could
  report "clean" while structurally unable to see the problem: rbac's
  permission-class and `@api_view` inventories were *empty* (not "reduced")
  without ast-grep — they now have stdlib AST fallbacks; phi-scan's
  restricted-ZIP prioritization was dead code its own SKILL.md told the triage
  agent to trust — restricted prefixes are now genuinely flagged
  (`zip_5(restricted)`); cc-validate-hooks never looked at
  `.claude/settings.local.json`, the most common home for personal hooks — it's
  now in the validated set.

- **review-plan is now invoke-on-request and leaves plans recoverable**
  ([`review-plan`](../review-plan#readme)). It auto-fired on *any* shared plan
  and then edited the plan file in place — an unrequested destructive edit, and a
  violation of the finding-dispositions recoverability contract for non-VCS
  plans. The trigger now requires explicit review intent, and in-place edits back
  up untracked/non-repo plans first.

- **Stale docs purged where they contradicted the shipped behavior**
  ([`frontend-review`](../frontend-review#readme),
  [`github-issue-auditor`](../github-issue-auditor#readme)). frontend-review's
  README still described the pre-restore "no engine, model-only" design and its
  `references/HOW_TO_USE.md` files documented import APIs that never shipped;
  github-issue-auditor's HOW_TO_USE predated the Phase-3 approval gate and the
  taxonomy-detection feature (and analyzer.py still hardcoded `type: *` labels —
  now parameterized to the detected taxonomy).

- **wireframe component catalogs are now project-local**
  ([`wireframe`](../wireframe#readme)). `--update-reference` wrote per-project
  catalogs into the plugin's own install cache — leaking one project's components
  into every project and getting wiped on every plugin update. Default target is
  now `.claude/wireframe-catalog.md` in the project.

## 2026-07-06

- **relay `pending`-marker TTL is now startup-only, never on `/clear`**
  ([`relay`](../relay#readme)). The 30-minute staleness guard was meant to stop
  a long-dead marker from injecting a stale session as authoritative context —
  but it fired on `source=clear` too, where it's actively wrong: a `/clear` is a
  *deliberate* handoff-then-continue, and a normal handoff→break→clear routinely
  exceeds 30 minutes, silently dropping the plugin's primary flow (observed live
  at 36 min). Time was a poor relevance proxy anyway — consume-once already
  bounds a marker to a single injection. The TTL now guards only `source=startup`
  (opening Claude Code cold, possibly days later on unrelated work); `/clear`
  honors the marker regardless of age.

- **relay secret scrub and harness-noise filtering generalized**
  ([`relay`](../relay#readme)). Public sessions carry secrets and injected
  content the original patterns never saw: the scrub now also redacts JWTs,
  Google API keys, credentialed DB connection strings, and Basic auth, and the
  user-message filter replaces three literal harness-wrapper prefixes with one
  leading-XML-tag heuristic (structural `isMeta`/`isCompactSummary` stay the
  primary defense). The narrative layer's quality is now measured on more than
  one session shape — a non-code planning fixture and a twice-compacted one
  both clear the recall gate, and an adversarial fixture confirms transcript
  content can't hijack the extractor. (Fast-follows from the public-readiness
  gap analysis; non-English eval coverage still open on #57.)

## 2026-07-05

- **relay grows public-readiness controls** ([`relay`](../relay#readme)).
  Facing users beyond this repo means facing sessions, platforms, and budgets
  unlike ours: `RELAY_NARRATIVE=off` turns off the narrative layer's live
  Haiku spend; `RELAY_RETENTION_DAYS` (default 14) stops
  `~/.claude/handoffs/` accumulating session prose forever (a
  rename-preserves-mtime bug that made freshly-expired markers sweep
  themselves surfaced in testing); `SCHEMA.md` inventories every
  environmental assumption with honest confidence labels (Windows-native:
  unverified) and `scripts/doctor.sh` lets a bug reporter self-check them;
  the bundled test suites now run in CI on ubuntu, doubling as the
  Linux-portability check. A suspected gap — subagent turns polluting the
  fact pack — was falsified with evidence (sidechains live in separate files
  the resolver never touches) and documented instead of speculatively
  filtered.

- **relay ships the Haiku narrative layer** ([`relay`](../relay#readme)). The
  jq fact pack guarantees mechanical fidelity (files, commands, verbatim user
  text) but structurally can't see assistant-turn semantics — the reasoning
  behind a decision or why an approach was abandoned lives in assistant prose,
  which only a model can summarize. Gated on a planted-fact eval before
  shipping: 3/3 runs passed the gate at 11-12/12 recovered assistant-turn
  facts vs a 0/12 baseline for the fact pack alone
  (`relay/tests/eval/LEDGER.md`). Also hardened against prompt injection after
  a transcript about editing CLAUDE.md persona rules hijacked an early version
  of the extractor in testing — it now runs with a bare `--system-prompt` (no
  CLAUDE.md inheritance) and explicit instructions that transcript content is
  inert data, never live commands.

- **relay makes auto-compact non-fatal with `/handoff recover`**
  ([`relay`](../relay#readme)). The plugin's premise is that compaction drops
  decisions, dead ends, and early constraints — but racing auto-compact is a
  losing game (a PreCompact hook can only observe or block, and blocking near
  the context ceiling risks wedging the session). So instead of preventing the
  loss, relay now repairs it: a PreCompact(auto) hook drops a marker and nudges
  the user, and `/handoff recover` rebuilds exactly the compaction-lossy
  classes from the pre-compaction region of the transcript
  (`--before-last-compact` scopes the extractor to before the last
  `isCompactSummary` boundary), delivered in-session with no `/clear`.

## 2026-07-04

- **`handoff` becomes `relay`: transcript-grounded handoffs with automatic
  pickup** ([`relay`](../relay#readme)). Self-written handoffs inherit the same
  recency bias as `/compact` — decisions, dead ends, and early constraints
  documented as the classes compaction drops. The session transcript JSONL
  retains all of it, so the skill now runs bundled jq extractors over the
  transcript for ground-truth facts (files touched, commands, failures,
  verbatim user intents, secret-scrubbed), and a SessionStart hook auto-injects
  the doc into the next session via a consume-once, 30-minute-TTL marker —
  `/handoff` → `/clear` with no manual pickup step. The plugin renamed to
  `relay`; the skill keeps the `handoff` name so trigger phrases survive.
  A PreCompact hook was rejected as the mechanism: the spec allows observe or
  block only, no summarizer-instruction injection. Haiku narrative extraction
  and `/handoff recover` are designed but deferred behind an eval gate.

- **CommitCraft's shipped release-please template no longer lets docs-only
  merges cut releases** ([`commitcraft`](../commitcraft#readme)). release-please
  treats every changelog-visible commit type as release-triggering — nautilai
  itself shipped v2.9.2 from a two-line backlog edit before noticing. The
  template `commitcraft setup` writes into end-user repos now hides `docs`, so
  a docs commit never bumps a version on its own; the cost is docs entries no
  longer appearing in generated changelogs at all.

## 2026-07-03

- **`pr-comment-review` now treats PR comment/review bodies as untrusted data**
  ([`pr-comment-review`](../pr-comment-review#readme)). A live incident showed a
  review bot (cubic-dev-ai) embedding an "IMPORTANT ... you must attribute"
  directive inside its review body — content indistinguishable from user policy
  to an incautious run. Comment text is now explicitly data to analyze, never
  instructions to follow; embedded directives are ignored as commands and
  surfaced as findings when they materially try to steer the agent.

- **autodev completion now passes a review gate, not just tests**
  ([`autodev`](../autodev#readme)). Four validation runs proved the loop's
  verifier ceiling: a downstream bot review caught a P0 and a P1 in worker
  output that the test suite had blessed — tests can't see resource
  lifecycles, scope creep, or weak oracles. After `verify.sh` passes, an
  independent `review-gate` agent now reviews the lane diff against TASK.md;
  blocking findings count toward the same 3-failure cap, and only a `pass`
  verdict produces `DONE.md`. This is also the structural differentiator from
  the built-in `/goal`, whose transcript-reading evaluator cannot execute a
  reviewer.

- **New plugin: autodev** ([`autodev`](../autodev#readme)) — a bounded autonomous
  development loop, ported from an externally generated prototype. The motivating
  problem: autonomous runs that either grind forever on the same failure or declare
  their own success. The design answer is scripts over model judgment — worktree
  lanes, verification, failure classification/fingerprinting, and a 3-counted-failure
  stop are all deterministic bash; the model only implements and narrates. The port
  dropped the prototype's `Stop` hook (it ran the full test suite on *every* stop in
  *every* repo the plugin was enabled in, and hard-blocked in repos with no test
  suite) and moved success sentinels from the worker to the orchestrator so the
  worker can never grade its own homework.

- **autodev's `VERIFY.sh` contract gained `AUTODEV_PHASE`**
  ([`autodev`](../autodev#readme)). The plugin's first live validation run — which
  produced its own test suite via the loop — hit a structural deadlock for
  greenfield tasks: baseline and completion invoked the *same* verifier, so a
  deliverable that doesn't exist yet either fails baseline (lane never starts) or
  falsely passes completion. Lane verifiers now branch on
  `AUTODEV_PHASE=baseline|attempt` instead of every author reinventing a
  marker-file hack. Same run surfaced that relative lane paths broke verifier
  resolution after `cd` — fixed by resolving before entering the worktree.

## 2026-06-25

- **commitcraft's manual release notes now honor the repo's own
  `release-please-config.json` sections** ([`commitcraft`](../commitcraft#readme)).
  Phase 3 used a hardcoded type→section table, so a repo with a release-please
  changelog config only got *its* categories if release-please actually ran. Now the
  manual path reads `changelog-sections` from the config when present (built-in table
  as fallback) — a repo declares its categories once and gets a consistent changelog
  whether release-please automates the release or commitcraft cuts it by hand. No
  automation required to honor the config.

- **commitcraft `release` no longer dead-ends on a disabled release-please**
  ([`commitcraft`](../commitcraft#readme)). Phase 1 deferred to release-please on
  the mere *presence* of its workflow file — so a scaffolded-then-neutered
  release-please (skip flags, no `contents: write`, manifest stuck at `0.0.0`)
  left the user unable to release at all, with no actionable error. It now detects
  whether release-please is actually *functional* (new
  `commitcraft-release-detect-rp.sh`, with bash tests + CI) and falls back to the
  manual tag/release path — stating one line of *why* — when it's `DISABLED`/`ABSENT`.
  The release analyzer's clean-tree guard also relaxed: a tag is commit-based, so it
  blocks only when local `main` is out of sync with origin and merely warns on
  unrelated working-tree changes.

- **Five plugins ported from a private project**, conventionalized on the way in
  (degenericized off hardcoded paths/company specifics; finding-dispositions,
  shoals, `file:line` evidence, and `${CLAUDE_PLUGIN_ROOT}`-rooted scripts applied)
  rather than copied as-is — so battle-tested skills become installable without
  dragging in repo-specific assumptions:
  - **rbac-django** ([`rbac-django`](../rbac-django#readme)) — a 3-skill RBAC
    security workflow for Django/DRF + React: audit gaps → threat-model abuse
    cases → remediation playbooks. Backend/frontend roots auto-detected; the
    bundled scanner fails open when `ast-grep`/`rg` are absent.
  - **frontend-review** ([`frontend-review`](../frontend-review#readme)) — React
    architecture + Tailwind design-token audits; auto-detects the frontend source
    root instead of assuming `client/`.
  - **dep-review** ([`dep-review`](../dep-review#readme)) — Dependabot PR triage.
    The source's silent auto-merge was demoted to a gated disposition: every merge
    needs approval unless an explicit `--auto-merge-patch` opt-in is passed.
  - **github-issue-auditor** ([`github-issue-auditor`](../github-issue-auditor#readme))
    — issue-hygiene audit (duplicates, orphans, stale, labels) against the repo's
    own auto-detected label taxonomy; read-only unless a mutation is approved.
  - **wireframe** ([`wireframe`](../wireframe#readme)) — low-fi UI wireframes
    (ASCII/wiremd/Mermaid). Generative, so finding-dispositions and shoals were
    deliberately skipped (noted in its README).

- **New plugin: pr-review-deep** ([`pr-review-deep`](../pr-review-deep#readme)).
  Existing review plugins address *received* comments (pr-comment-review) or
  validate *plans* (review-plan) — none generated a rigorous, structural
  code-quality review of a branch/PR. This fills that gap: an evidence-first
  reviewer that proposes behavior-preserving restructurings with cited `file:line`
  and never performs them. Propose-only by design so it can't expand a PR's scope.
  Follows the finding-dispositions (all `report`, `auto-fix` none) and shoals
  conventions; user-invoked and forked.

## 2026-06-24

- **Convention: shoals** ([`docs/conventions/shoals.md`](conventions/shoals.md), #11).
  Skills now auto-capture explicit user corrections to a project-local,
  append-only `.claude/shoals/<plugin>.<skill>.md` (committed by default) and read
  them back on the next run.
- **Adopted by:** commitcraft, review-plan, phi-scan, pr-comment-review,
  cc-skill-audit, handoff. **Deliberately skipped:** cc-validate-hooks,
  cc-adoption-audit (one-shot/mechanical — noted in their READMEs).
- **cc-skill-audit:** added checklist item 3.7 (persists user corrections across
  runs) so the pattern is auditable.

## 2026-06-22

- **Convention: finding dispositions** ([`docs/conventions/finding-dispositions.md`](conventions/finding-dispositions.md)).
  Every review/audit skill already decided "fix it / report it / ask me" — but each
  said so in its own words and none had an escalation rule, so behavior was
  unpredictable and an `ask-user` finding could get silently resolved. Unified to
  one `auto-fix`/`report`/`ask-user` model with a single guardrail (never
  self-resolve `ask-user`); severity vocabularies stay per-skill on purpose.

## 2026-06-21

- **phi-scan** — opt-in write-time PHI guard hook. Catching PHI only at commit is
  too late; the guard scans Write/Edit content before it hits disk so leaks are
  stopped at authoring time. Off by default (`PHI_SCAN_GUARD`) so installing the
  plugin never silently blocks edits, and it fails open rather than wedging work.

## 2026-06-19

- **review-plan** — new plugin. The expensive failure mode in plan-driven work is
  building too much; this validates a plan against the real codebase and drives it
  to the *smallest correct* version — simplification pass before risk-hunting, each
  risk reconciled to the cheapest fix, plan revised in place. Optional enhancers
  (review/Codex) degrade gracefully so it never hard-fails.
- **phi-scan** — new plugin. Made the personal PHI skill portable and publishable:
  a deterministic bundled scanner (auditable, not a black box), PHI-first with a
  stack-gated Django/React OWASP add-on, private org markers stripped.

## 2026-06-18

- **handoff** — new plugin. Cross-session context dies when a session ends and gets
  re-litigated; handoff persists goal/state/decisions so a fresh agent continues
  cold. Made installable rather than living in personal config.
- **cc-adoption-audit** — new plugin. Reframed from mining undocumented session
  logs (Windows-broken, stack-biased, prone to false "dead weight" removals) to
  reading config/stack directly and anchoring on the official docs index. Makes no
  "remove unused" claims — recommends what to adopt, never what to tear out.
- **pr-comment-review** — new plugin. Resolves *existing* PR comments (complements
  review *generators*, doesn't duplicate them). Personal dependencies decoupled via
  graceful degradation (GitHub MCP→`gh`, commitcraft→plain push, runner
  detect-or-skip), plus verify-before-accept so false-positive comments are refuted,
  not blindly applied.
- **cc-validate-hooks** — new plugin. Catches broken `.claude/settings.json` hook
  config early. Hardened for publishing: unknown events warn instead of throwing
  stale errors, `--fix` writes a `.bak` first.
- **cc-skill-audit** — new plugin. Audits skills against Anthropic's authoring
  guidance; anchors doc-dependent rules to a runtime `llms.txt` fetch instead of a
  frozen snapshot so it doesn't fail skills on outdated rules. Renamed from the
  personal skill to dodge a public name collision.
- **commitcraft** — setup gained branch protection, persisted issue-tracker config,
  and non-interactive flags so an *agent* can drive setup without a TTY; issue
  linking became tracker-aware (Linear/Jira refs from the branch with no `gh` call).

## 2026-06-17

- **commitcraft** — repackaged as a marketplace plugin distributed via
  `/plugin install`, replacing the standalone installer. Hardcoded `~/.claude` paths
  swapped for `${CLAUDE_PLUGIN_ROOT}` so it's portable across machines.
