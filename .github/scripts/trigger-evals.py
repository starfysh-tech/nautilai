#!/usr/bin/env python3
"""Trigger-routing eval for every model-invocable skill in the catalog.

A skill fires on its own only when its `description` wins the agent's routing
decision. This grader approximates that decision offline: it ranks each test
prompt against every auto-firing skill's description with stemmed TF-IDF and
cosine similarity, then checks three things.

- Positive cases: the owning skill ranks in the prompt's top_k (default 3).
- Negative cases: the named `owner` skill outranks this skill, so the prompt
  routes away from it.
- Collisions: no two descriptions are so alike that routing between them is
  a coin toss (error at >= 0.75 similarity, warning at >= 0.50).

Cases live next to each plugin at <plugin>/tests/eval/triggers.json. The idea
(not the code) comes from addyosmani/agent-skills' Tier 2 trigger evals.

This is a lexical proxy, not the real router: a pass means the description
carries the words a user would say; it does not prove the model will pick the
skill. Stdlib only, no network, no model. Exit 0 when every check passes.

    python3 .github/scripts/trigger-evals.py [--root DIR] [--min-rank1 PCT]
"""
import argparse
import glob
import json
import math
import os
import re
import sys

COLLISION_ERROR = 0.75
COLLISION_WARN = 0.50
MIN_POSITIVE = 3
MIN_NEGATIVE = 2

STOPWORDS = set(
    """a an and are as at be but by can do does for from has have how i if in
    into is it its it's me my no not of on or our so than that the their them
    then there these this to up us use used uses using via was we what when
    where which while who why will with you your yours run runs""".split()
)


# ---------------------------------------------------------------- frontmatter

def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        inner = value[1:-1]
        return inner.replace("''", "'") if value[0] == "'" else inner
    return value


def parse_frontmatter(text):
    """Return the top-level scalar keys of a SKILL.md frontmatter block.

    Handles plain, single-quoted, double-quoted, and block (> >- | |-) values,
    which is every form the catalog uses. Nested mappings are skipped.
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out = {}
    i = 1
    while i < len(lines):
        line = lines[i]
        if line.strip() == "---":
            break
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not m:
            i += 1
            continue
        key, raw = m.group(1), m.group(2)
        if raw.strip() in (">", ">-", ">+", "|", "|-", "|+"):
            block = []
            i += 1
            while i < len(lines) and (lines[i].startswith((" ", "\t")) or not lines[i].strip()):
                if lines[i].strip() == "---":
                    break
                block.append(lines[i].strip())
                i += 1
            joiner = "\n" if raw.strip().startswith("|") else " "
            out[key] = joiner.join(b for b in block if b).strip()
            continue
        out[key] = _unquote(raw)
        i += 1
    return out


def discover_skills(root):
    """Map skill name -> {plugin, path, description, auto} for every plugin skill."""
    skills = {}
    for path in sorted(glob.glob(os.path.join(root, "*", "skills", "*", "SKILL.md"))):
        with open(path, encoding="utf-8") as fh:
            fm = parse_frontmatter(fh.read())
        plugin = os.path.relpath(path, root).split(os.sep)[0]
        name = fm.get("name") or os.path.basename(os.path.dirname(path))
        dmi = str(fm.get("disable-model-invocation", "")).strip().lower() == "true"
        skills[name] = {
            "plugin": plugin,
            "path": os.path.relpath(path, root),
            "description": fm.get("description", ""),
            "auto": not dmi,
        }
    return skills


# ---------------------------------------------------------------- ranking

def stem(word):
    """Strip common English suffixes so 'auditing' and 'audits' meet 'audit'."""
    for suffix in ("ations", "ation", "ments", "ment", "ings", "ing", "ies",
                   "ers", "er", "ed", "es", "ly", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            if suffix == "ies":
                word += "y"
            break
    return word


def tokens(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [stem(w) for w in words if w not in STOPWORDS and len(w) > 1]


class Ranker:
    def __init__(self, docs):
        """docs: name -> description text."""
        self.names = sorted(docs)
        self.tf = {n: self._counts(tokens(docs[n])) for n in self.names}
        df = {}
        for counts in self.tf.values():
            for term in counts:
                df[term] = df.get(term, 0) + 1
        total = len(self.names)
        self.idf = {t: math.log((total + 1) / (d + 1)) + 1.0 for t, d in df.items()}
        self.vec = {n: self._weigh(self.tf[n]) for n in self.names}

    @staticmethod
    def _counts(toks):
        counts = {}
        for t in toks:
            counts[t] = counts.get(t, 0) + 1
        return counts

    def _weigh(self, counts):
        vec = {t: (1 + math.log(c)) * self.idf[t] for t, c in counts.items() if t in self.idf}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    @staticmethod
    def cosine(a, b):
        if len(a) > len(b):
            a, b = b, a
        return sum(v * b.get(t, 0.0) for t, v in a.items())

    def rank(self, prompt):
        """Return [(name, score)] best first; ties break by name for stability."""
        q = self._weigh(self._counts(tokens(prompt)))
        scored = [(n, self.cosine(q, self.vec[n])) for n in self.names]
        return sorted(scored, key=lambda s: (-s[1], s[0]))


# ---------------------------------------------------------------- grading

def load_cases(root, skills, problems):
    cases = {}
    for path in sorted(glob.glob(os.path.join(root, "*", "tests", "eval", "triggers.json"))):
        rel = os.path.relpath(path, root)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as exc:
            problems.append(f"{rel}: cannot read ({exc})")
            continue
        for name, block in data.get("skills", {}).items():
            if name not in skills:
                problems.append(f"{rel}: '{name}' is not a skill in this catalog")
            elif not skills[name]["auto"]:
                problems.append(f"{rel}: '{name}' has disable-model-invocation: true, so it never auto-fires; drop its cases")
            elif name in cases:
                problems.append(f"{rel}: '{name}' has cases in more than one file")
            else:
                cases[name] = (rel, block)
    return cases


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
    ap.add_argument("--min-rank1", type=float, default=float(os.environ.get("MIN_RANK1", "0")),
                    help="fail if fewer than this %% of positive prompts rank their skill first")
    ap.add_argument("--verbose", action="store_true", help="print the top 3 for every prompt")
    args = ap.parse_args(argv)

    skills = discover_skills(args.root)
    auto = {n: s for n, s in skills.items() if s["auto"]}
    if not auto:
        print("FAIL no model-invocable skills found under", args.root)
        return 1
    ranker = Ranker({n: s["description"] for n, s in auto.items()})

    problems = []  # structural failures: count as failed checks
    passed = failed = gaps = 0
    rank1 = positives = 0

    def report(ok, label, detail=""):
        nonlocal passed, failed
        if ok:
            passed += 1
            print(f"PASS {label}")
        else:
            failed += 1
            print(f"FAIL {label}{(' — ' + detail) if detail else ''}")

    # Collisions between descriptions.
    names = ranker.names
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            sim = ranker.cosine(ranker.vec[a], ranker.vec[b])
            if sim >= COLLISION_ERROR:
                report(False, f"collision {a} <> {b}", f"similarity {sim:.2f} >= {COLLISION_ERROR}")
            elif sim >= COLLISION_WARN:
                print(f"WARN collision {a} <> {b} — similarity {sim:.2f} >= {COLLISION_WARN}")

    cases = load_cases(args.root, skills, problems)
    for name in sorted(auto):
        if name not in cases:
            problems.append(f"{auto[name]['plugin']}/tests/eval/triggers.json: no cases for auto-firing skill '{name}'")

    for name, (rel, block) in sorted(cases.items()):
        pos = block.get("positive", [])
        neg = block.get("negative", [])
        if len(pos) < MIN_POSITIVE or len(neg) < MIN_NEGATIVE:
            problems.append(f"{rel}: '{name}' needs >= {MIN_POSITIVE} positive and >= {MIN_NEGATIVE} negative prompts (has {len(pos)}/{len(neg)})")
        for case in pos:
            prompt = case.get("prompt", "")
            k = int(case.get("top_k", 3))
            ranked = ranker.rank(prompt)
            order = [n for n, _ in ranked]
            pos_of = order.index(name) + 1
            positives += 1
            rank1 += pos_of == 1
            ok = pos_of <= k
            label = f"{name} +  rank {pos_of}/{len(order)} (top {k}): {prompt}"
            if args.verbose:
                label += "  [" + ", ".join(f"{n} {s:.2f}" for n, s in ranked[:3]) + "]"
            if not ok and case.get("known_gap"):
                gaps += 1
                print(f"GAP  {label} — {case.get('note', 'known gap')}")
                continue
            report(ok, label, f"top 3: {', '.join(order[:3])}")
        for case in neg:
            prompt = case.get("prompt", "")
            owner = case.get("owner", "")
            if owner not in auto:
                problems.append(f"{rel}: negative owner '{owner}' for '{name}' is not an auto-firing skill")
                continue
            ranked = ranker.rank(prompt)
            order = [n for n, _ in ranked]
            ok = order.index(owner) < order.index(name)
            label = f"{name} -  routes to {owner}: {prompt}"
            if args.verbose:
                label += "  [" + ", ".join(f"{n} {s:.2f}" for n, s in ranked[:3]) + "]"
            if not ok and case.get("known_gap"):
                gaps += 1
                print(f"GAP  {label} — {case.get('note', 'known gap')}")
                continue
            report(ok, label, f"{name} rank {order.index(name) + 1}, {owner} rank {order.index(owner) + 1}")

    for p in problems:
        report(False, "cases", p)

    total = passed + failed + gaps
    soft = passed / total if total else 0.0
    rank1_pct = 100.0 * rank1 / positives if positives else 0.0
    floor_ok = rank1_pct >= args.min_rank1
    hard = 1 if failed == 0 and floor_ok else 0
    print()
    print(f"skills: {len(auto)} auto-firing; checks: {passed} pass, {failed} fail, {gaps} known gap")
    print(f"rank-1: {rank1}/{positives} positive prompts ({rank1_pct:.1f}%, floor {args.min_rank1:g}%)")
    if not floor_ok:
        print(f"FAIL rank-1 rate {rank1_pct:.1f}% is below the {args.min_rank1:g}% floor")
    print(f"hard={hard} soft={soft:.3f}")
    return 0 if hard else 1


if __name__ == "__main__":
    sys.exit(main())
