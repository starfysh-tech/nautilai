#!/usr/bin/env python3
"""Self-contained tests for .github/scripts/trigger-evals.py.

Builds throwaway catalogs under a temp dir and proves the grader fails when it
should. No network, no third-party runner. Run directly:

    python3 .github/scripts/test_trigger_evals.py
"""
import contextlib
import importlib.util
import io
import json
import sys
import tempfile
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parent / "trigger-evals.py"
_spec = importlib.util.spec_from_file_location("trigger_evals", _SCRIPT)
assert _spec and _spec.loader, f"cannot load {_SCRIPT}"
te = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(te)

FAILURES = []

SKILLS = {
    "brew": "Brew coffee and espresso drinks, grind beans, dial in a grinder. Use when the user asks for a latte or a pour-over.",
    "garden": "Plan a vegetable garden, choose seeds, water tomatoes and prune roses. Use when the user mentions planting or soil.",
    "taxes": "Prepare income tax returns, track deductions and receipts. Use when the user mentions a tax return or filing deadline.",
}

GOOD_CASES = {
    "brew": {"positive": [{"prompt": "make me a latte"}, {"prompt": "dial in my grinder for espresso"}, {"prompt": "pour-over coffee ratio"}],
             "negative": [{"prompt": "water my tomatoes", "owner": "garden"}, {"prompt": "file my tax return", "owner": "taxes"}]},
    "garden": {"positive": [{"prompt": "plan a vegetable garden"}, {"prompt": "when should I prune roses"}, {"prompt": "which seeds for clay soil"}],
               "negative": [{"prompt": "grind beans for coffee", "owner": "brew"}, {"prompt": "track my deductions", "owner": "taxes"}]},
    "taxes": {"positive": [{"prompt": "prepare my income tax return"}, {"prompt": "what receipts count as deductions"}, {"prompt": "filing deadline this year"}],
              "negative": [{"prompt": "make an espresso", "owner": "brew"}, {"prompt": "plant tomatoes", "owner": "garden"}]},
}


def check(label, cond, detail=""):
    if cond:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label} {detail}")
        FAILURES.append(label)


def build(root, skills=SKILLS, cases=GOOD_CASES, extra_frontmatter=None, raw=None):
    for name, desc in skills.items():
        d = Path(root) / name / "skills" / name
        d.mkdir(parents=True, exist_ok=True)
        fm = (raw or {}).get(name) or f"name: {name}\ndescription: {json.dumps(desc)}\n"
        fm += (extra_frontmatter or {}).get(name, "")
        (d / "SKILL.md").write_text(f"---\n{fm}---\n\n# {name}\n")
    for name, block in cases.items():
        d = Path(root) / name / "tests" / "eval"
        d.mkdir(parents=True, exist_ok=True)
        (d / "triggers.json").write_text(json.dumps({"skills": {name: block}}))


def run(root, *extra):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = te.main(["--root", str(root), *extra])
    return code, out.getvalue()


def copy_cases():
    return json.loads(json.dumps(GOOD_CASES))


def main():
    print("parse_frontmatter")
    fm = te.parse_frontmatter("---\nname: x\ndescription: >-\n  first line\n  second line\ndisable-model-invocation: true\n---\nbody\n")
    check("folded description joins lines", fm.get("description") == "first line second line", repr(fm))
    check("key after folded block still read", fm.get("disable-model-invocation") == "true", repr(fm))
    fm = te.parse_frontmatter("---\nname: y\ndescription: 'it''s quoted'\n---\n")
    check("single-quoted description unescaped", fm.get("description") == "it's quoted", repr(fm))

    print("clean catalog passes")
    with tempfile.TemporaryDirectory() as root:
        build(root)
        code, out = run(root, "--min-rank1", "100")
        check("exit 0", code == 0, out)
        check("prints hard=1", "hard=1" in out, out)

    print("positive that ranks too low fails")
    with tempfile.TemporaryDirectory() as root:
        cases = copy_cases()
        cases["brew"]["positive"][0] = {"prompt": "water my tomatoes and prune roses", "top_k": 1}
        build(root, cases=cases)
        code, out = run(root)
        check("exit 1", code == 1, out)
        check("names the failing prompt", "FAIL brew +" in out, out)

    print("negative whose owner does not win fails")
    with tempfile.TemporaryDirectory() as root:
        cases = copy_cases()
        cases["brew"]["negative"][0] = {"prompt": "brew a latte", "owner": "garden"}
        build(root, cases=cases)
        code, out = run(root)
        check("exit 1", code == 1, out)

    print("known_gap reports without failing")
    with tempfile.TemporaryDirectory() as root:
        cases = copy_cases()
        cases["brew"]["negative"][0] = {"prompt": "brew a latte", "owner": "garden", "known_gap": True, "note": "test"}
        build(root, cases=cases)
        code, out = run(root)
        check("exit 0", code == 0, out)
        check("prints GAP line", "GAP  brew -" in out, out)

    print("auto-firing skill without cases fails")
    with tempfile.TemporaryDirectory() as root:
        cases = copy_cases()
        del cases["taxes"]
        build(root, cases=cases)
        code, out = run(root)
        check("exit 1", code == 1, out)
        check("names the skill", "no cases for auto-firing skill 'taxes'" in out, out)

    print("too few prompts fails")
    with tempfile.TemporaryDirectory() as root:
        cases = copy_cases()
        cases["garden"]["negative"] = cases["garden"]["negative"][:1]
        build(root, cases=cases)
        code, out = run(root)
        check("exit 1", code == 1, out)

    print("cases for a disable-model-invocation skill fail")
    with tempfile.TemporaryDirectory() as root:
        build(root, extra_frontmatter={"taxes": "disable-model-invocation: true\n"})
        code, out = run(root)
        check("exit 1", code == 1, out)
        check("explains why", "never auto-fires" in out, out)

    print("colliding descriptions fail")
    with tempfile.TemporaryDirectory() as root:
        skills = dict(SKILLS)
        skills["espresso"] = SKILLS["brew"]
        cases = copy_cases()
        cases["espresso"] = copy_cases()["brew"]
        build(root, skills=skills, cases=cases)
        code, out = run(root)
        check("exit 1", code == 1, out)
        check("names the pair", "FAIL collision brew <> espresso" in out, out)

    print("rank-1 floor fails when missed")
    with tempfile.TemporaryDirectory() as root:
        cases = copy_cases()
        cases["brew"]["positive"][0] = {"prompt": "water the garden then brew coffee", "top_k": 3}
        build(root, cases=cases)
        code, out = run(root, "--min-rank1", "100")
        check("exit 1", code == 1, out)
        check("names the floor", "below the 100% floor" in out, out)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} failure(s)")
        return 1
    print("all passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
