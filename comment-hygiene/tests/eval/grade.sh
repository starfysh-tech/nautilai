#!/usr/bin/env bash
# Offline eval for the comment-hygiene DETERMINISTIC scanner (scripts/comments.py).
# Model triage of the candidates is out of scope: no model is called.
#
# Measures, against gold.tsv (derived by running the scanner and checking each
# row by hand):
#   RECALL (hard gate)   every planted problem in a pos_* fixture is found, with
#                        the expected rule, kind and line.
#   CLEAN NEGATIVES      no candidate at all in a neg_* fixture (license header,
#                        tool directives, a docstring that matches its def, a
#                        generated file, comment markers inside strings, YAML
#                        apostrophes). Also a hard gate: a false positive here
#                        would put real code at risk in `clean`.
#   EXTRAS (reported)    candidates in pos_* fixtures that gold doesn't list.
#
# Fixtures are copied into a throwaway git repo because the scanner walks
# `git ls-files`. No network, no API, no secrets.
#
# Exit: 0 when both gates pass, 1 otherwise.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
scanner="${here}/../../scripts/comments.py"
work=""
trap 'if [ -n "$work" ]; then rm -rf "$work"; fi' EXIT
work="$(mktemp -d "${TMPDIR:-/tmp}/ch-eval.XXXXXX")"
mkdir -p "$work/repo" "$work/out"
# Fixtures carry a .fixture suffix so repo linters skip them (they are bad code
# on purpose); the copy restores the real name the scanner keys on.
for fx in "$here"/fixtures/*.fixture; do
  name="$(basename "$fx")"
  cp "$fx" "$work/repo/${name%.fixture}"
done
git -C "$work/repo" init -q
git -C "$work/repo" add -A
git -C "$work/repo" -c user.email=eval@example.com -c user.name=eval commit -qm fixtures
python3 "$scanner" scan "$work/repo" --out "$work/out" >/dev/null

python3 - "$here/gold.tsv" "$work/out/scan.json" <<'PY'
import json
import sys

gold_path, scan_path = sys.argv[1], sys.argv[2]
gold = set()
for ln in open(gold_path):
    if ln.strip() and not ln.startswith("#"):
        f, rule, kind, line = ln.rstrip("\n").split("\t")
        gold.add((f, rule, kind, int(line)))
scan = json.load(open(scan_path))
got = {(c["file"], c["rule"], c["kind"], c["line"]) for c in scan["candidates"]}

missed = sorted(gold - got)
neg_hits = sorted(g for g in got if g[0].startswith("neg_"))
extras = sorted(g for g in got - gold if not g[0].startswith("neg_"))
recall = (len(gold) - len(missed)) / len(gold) if gold else 1.0

import os
fx_dir = os.path.join(os.path.dirname(gold_path), "fixtures")
fixtures = sorted(f[:-len(".fixture")] for f in os.listdir(fx_dir) if f.endswith(".fixture"))
passed = 0
for f in fixtures:
    miss = [m for m in missed if m[0] == f]
    bad = [n for n in neg_hits if n[0] == f]
    passed += not (miss or bad)
    print(f"{'FAIL' if miss or bad else 'PASS'}  {f}")
    for m in miss:
        print(f"        missed {m[1]} {m[2]} at line {m[3]}")
    for n in bad:
        print(f"        false positive {n[1]} {n[2]} at line {n[3]}")
negs = [f for f in fixtures if f.startswith("neg_")]
print(f"recall {len(gold) - len(missed)}/{len(gold)} ({recall:.0%}); "
      f"negative fixtures clean {len(negs) - len({n[0] for n in neg_hits})}/{len(negs)}; "
      f"extras {len(extras)}")
for e in extras:
    print(f"  extra (informational): {e[0]} {e[1]} {e[2]} line {e[3]}")
gate = int(not missed and not neg_hits)
print(f"hard gate: {gate}")
print(f"soft: {passed}/{len(fixtures)} fixtures pass")
sys.exit(0 if gate else 1)
PY
