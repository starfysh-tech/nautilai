# Nautilai for Codex

Install plugins individually. Each package includes its skills and any bundled
workflows, scripts and templates. No separate skill copies are needed.

```sh
codex plugin marketplace add starfysh-tech/nautilai
codex plugin add review-plan@nautilai
codex plugin list --marketplace nautilai
```

Start a new conversation and select the skill from the `$` menu. For example,
ask `$review-plan:review-plan plans/search.md` to review and revise a plan.
For another plugin, replace `review-plan` in the install command with its
[catalog name](../README.md#plugins). Each plugin README lists the exact skill
names. For example, Relay exposes `$relay:handoff`.

To test a checkout, use `codex plugin marketplace add "$PWD"` at the repository
root in place of the GitHub command. Check the available packages with
`codex plugin list --marketplace nautilai --available --json`.

## Scope and differences

- **Relay** drafts a handoff from visible context and repository evidence.
  Save it to a chosen path and name that file in the next conversation.
  Claude transcript parsing, automatic pickup and compaction hooks stay in Claude.
- **PHI Scan** runs on demand. Installing it in Codex provides no write-time guard.
- **AutoDev** needs authorized workers that can operate in separate scripted
  worktrees. Without them, the skill stops after planning.
- **Agent Board** needs a separate Codex MCP connection (below).
- **cc-adoption-audit**, **cc-validate-hooks** and **cc-skill-audit** examine
  Claude Code resources from Codex. Their checks target Claude conventions.
- **Dependency Review** requires explicit merge authorization in Codex.
  A verdict alone does not authorize a change on GitHub.

Other workflows use the same project artifacts as Claude Code, including
`.claude/shoals/` for project corrections where applicable. Claude tool names,
model selections and permissions do not configure Codex. Use the tools available
in the session and respect its sandbox and approval settings.

## Agent Board connection

Configure the trusted board endpoint in your Codex configuration
(`~/.codex/config.toml` for a user-level connection). Replace the example URL
with your board's endpoint. Supply its token through the environment of the
Codex process and restart the client. Keep the token out of chat and Git.

```toml
[mcp_servers.agent-board]
url = "https://board.example.org/mcp"
bearer_token_env_var = "AGENT_BOARD_TOKEN"
```

Check that the expected role's tools are available before requesting a lease.

## Maintaining a plugin

Add a portable root `plugin.json` beside the plugin's `.claude-plugin/` directory.
Register its relative directory in `.agents/plugins/marketplace.json` and its
version in `release-please-config.json`. Codex loads the existing `skills/` tree.
Keep runtime instructions in the skill and mark explicit-only skills in
`agents/openai.yaml` with `policy.allow_implicit_invocation: false`.
Update both install sections and run `python3 .github/scripts/check-codex.py`.

With the Codex CLI installed, run `python3 .github/scripts/smoke-codex.py`
to test every local install in a disposable Codex profile.

See OpenAI's [plugin authoring guide](https://developers.openai.com/codex/plugins/build),
[skill configuration](https://developers.openai.com/codex/skills) and
[MCP configuration](https://developers.openai.com/codex/mcp).
