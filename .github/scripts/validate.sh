#!/usr/bin/env bash
# Run every plugin check: the local pre-commit hook and the `validate` CI job
# both call this one script, so they can't drift apart. Add new checks here,
# not to the workflow.
#
# Needs: claude, jq, python3, pipx, shellcheck, actionlint. On macOS:
#   brew install jq pipx shellcheck actionlint
# On macOS the worktree-lanes suite runs under /bin/bash (3.2), which is the
# bash that engine promises to support.
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
# A git hook exports GIT_INDEX_FILE, and suites that build their own temp
# repos then read this repo's index and fail. Clear it once we're at the root.
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE

missing=()
for tool in claude jq python3 pipx shellcheck actionlint; do
  command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if [ "${#missing[@]}" -gt 0 ]; then
  echo "validate.sh: missing ${missing[*]}" >&2
  echo "  macOS: brew install jq pipx shellcheck actionlint" >&2
  echo "  claude: npm install -g @anthropic-ai/claude-code" >&2
  exit 1
fi

step() {
  local name="$1"
  shift
  if [ -n "${GITHUB_ACTIONS:-}" ]; then
    echo "::group::$name"
  else
    echo "==> $name"
  fi
  "$@"
  if [ -n "${GITHUB_ACTIONS:-}" ]; then
    echo "::endgroup::"
  fi
}

# Catches plugin.json / marketplace.json drift (name, description, version,
# source) before it ships a marketplace listing that lies about what's installed.
step "marketplace sync" bash .github/scripts/check-marketplace-sync.sh

# omp and pi never expand CLAUDE_PLUGIN_ROOT in skill text; every skill
# using it must carry the adapter line (docs/conventions/dual-runtime.md, rule 9).
step "Codex marketplace and skills" python3 .github/scripts/check-codex.py

step "omp/pi plugin-root adapter line" bash .github/scripts/check-plugin-root-note.sh

# Each top-level dir with a plugin manifest is a plugin. Validate every one so
# a malformed manifest/skill can't ride a green build into an auto-release.
validate_plugins() {
  shopt -s nullglob
  local manifests=(*/.claude-plugin/plugin.json) manifest
  if [ "${#manifests[@]}" -eq 0 ]; then
    echo "No plugin manifests found" >&2
    return 1
  fi
  for manifest in "${manifests[@]}"; do
    claude plugin validate "./$(dirname "$(dirname "$manifest")")" --strict
  done
}
step "validate every plugin manifest" validate_plugins

# Hermes ships the skill dir only, so commitcraft's plugin-root scripts/ and
# templates/ are mirrored into it. This proves the mirror hasn't rotted.
step "Hermes resource mirror" bash hermes/sync-resources.sh --check

# Bundled-script suites are offline and self-contained (commitcraft stubs gh,
# relay stubs claude via a PATH shim): no network, no real CLI calls.
step "relay script tests" bash relay/tests/scripts.test.sh
step "autodev script tests" bash autodev/tests/scripts.test.sh
step "autodev TDD script tests" bash autodev/tests/tdd.test.sh
step "commitcraft script tests" bash commitcraft/tests/detect-rp.test.sh
step "commitcraft pr-template tests" bash commitcraft/tests/pr-template.test.sh
if [ "$(uname -s)" = Darwin ]; then
  step "worktree-lanes engine lifecycle tests (bash 3.2)" \
    env LANE_TEST_BASH=/bin/bash bash worktree-lanes/tests/lane.test.sh
else
  step "worktree-lanes engine lifecycle tests" bash worktree-lanes/tests/lane.test.sh
fi
step "phi-scan eval" bash phi-scan/tests/eval/recall-precision.sh
step "cc-validate-hooks eval" bash cc-validate-hooks/tests/eval/verdict-match.sh
step "rbac-django route-scan tests" python3 rbac-django/tests/test_route_scan.py
step "tech-due-diligence inventory tests" python3 tech-due-diligence/tests/test_inventory.py
step "tech-due-diligence config-secrets tests" python3 tech-due-diligence/tests/test_config_secrets.py
step "ontology engine tests" python3 ontology/tests/test_ontology.py
step "comment-hygiene scanner tests" python3 comment-hygiene/tests/test_comments.py
step "comment-hygiene eval" bash comment-hygiene/tests/eval/grade.sh

# Trigger-routing eval: ranks each <plugin>/tests/eval/triggers.json prompt
# against every auto-firing skill's description (stdlib TF-IDF, no model).
# The second step proves the grader itself can fail.
step "skill trigger-routing eval" python3 .github/scripts/trigger-evals.py --min-rank1 95
step "skill trigger-routing grader tests" python3 .github/scripts/test_trigger_evals.py

# Community-health config against GitHub's own schemas (vendored by
# check-jsonschema). Pinned so an upstream release can't red-light main.
check_forms() {
  local cj=(pipx run check-jsonschema==0.37.4 --builtin-schema)
  "${cj[@]}" vendor.github-issue-forms \
    .github/ISSUE_TEMPLATE/bug.yml .github/ISSUE_TEMPLATE/plugin-request.yml
  "${cj[@]}" vendor.github-issue-config .github/ISSUE_TEMPLATE/config.yml
  "${cj[@]}" vendor.github-discussion \
    .github/DISCUSSION_TEMPLATE/q-a.yml .github/DISCUSSION_TEMPLATE/ideas.yml
  "${cj[@]}" vendor.dependabot .github/dependabot.yml
}
step "issue & discussion forms" check_forms

# actionlint also shellchecks every run: block when shellcheck is on PATH.
step "workflow lint (actionlint)" actionlint -color

# Every tracked shell script (warning+), selected by shell-files.sh.
shellcheck_all() {
  bash .github/scripts/shell-files.sh | xargs -0 -r shellcheck -x -S warning
}
step "shellcheck shell scripts" shellcheck_all

# py_compile is the floor, not a linter: it catches only what stops a module
# loading (a DeepSource autofix once dedented a method out of its class).
py_compile_all() {
  git ls-files -z '*.py' | xargs -0 -r -n1 python3 -m py_compile
}
step "Python syntax check" py_compile_all

echo "validate.sh: all checks passed"
