"""Run from the app root. Plans select policy IDs, never executable commands."""
import argparse
import fnmatch
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import yaml

PLAN = Path(".nfr/plan.yaml")


class Loader(yaml.SafeLoader):
    """Load safe YAML while rejecting duplicate keys."""
    def construct_mapping(self, node, deep=False):
        """Build a mapping and reject keys that overwrite earlier entries."""
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("duplicate YAML key")
        return result


def require(condition, message):
    """Raise a value error if the condition is false."""
    if not condition:
        raise ValueError(message)


def load(path):
    """Read a YAML file and require a top-level mapping."""
    data = yaml.load(path.read_text(), Loader=Loader)  # skipcq: BAN-B506
    require(isinstance(data, dict), f"expected mapping in {path}")
    return data


def strings(value):
    """Return whether the value is a list of nonblank strings."""
    return isinstance(value, list) and all(isinstance(s, str) and s.strip() for s in value)


def matches(path, patterns):
    """Check whether the path matches any case-sensitive glob."""
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def changed(base, staged):
    """Collect paths changed since the merge base, including untracked files unless staged."""
    git_path = shutil.which("git")
    require(git_path, "git executable not found on PATH")

    def git(*args):
        """Return the output of a Git command as bytes."""
        return subprocess.check_output([git_path, *args])

    start = git("merge-base", base, "HEAD").decode().strip()
    flags = ["--cached"] if staged else []
    paths = git("diff", "--name-only", "--no-renames", "-z", *flags, start, "--")
    if not staged:
        paths += git("ls-files", "--others", "--exclude-standard", "-z")
    return {os.fsdecode(p) for p in paths.split(b"\0") if p}


def checks(policy, files):
    """Return available commands and the check IDs required for these files."""
    categories = policy.get("categories")
    require(isinstance(categories, dict), "expected categories mapping")
    available, required = {}, set()
    for name, spec in categories.items():
        require(isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9_-]*", name),
                f"invalid category {name}")
        if spec is False:
            continue
        if name == "observability":
            print("Advisory only: review logging, metrics and traces.")
            continue
        require(isinstance(spec, dict) and spec.keys() <= {"paths", "checks"},
                f"invalid category {name}")
        paths = spec.get("paths", ["*"])
        commands = spec.get("checks")
        require(strings(paths) and paths and isinstance(commands, dict) and commands,
                f"missing paths or checks for {name}")
        for key, argv in commands.items():
            ident = f"{name}.{key}"
            require(isinstance(key, str) and re.fullmatch(r"[a-z][a-z0-9_-]*", key)
                    and strings(argv) and argv, f"invalid command for {ident}")
            available[ident] = argv
            if any(matches(path, paths) for path in files):
                required.add(ident)
    return available, required


def output(key):
    """Set a boolean GitHub Actions output when an output file is configured."""
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a") as stream:
            print(f"{key}=true", file=stream)


def validate_plan(plan, available, required):
    """Validate the plan and return its mapping of check IDs to rationales."""
    items = plan.get("checks")
    require(set(plan) == {"change", "checks"} and strings([plan["change"]])
            and isinstance(items, dict) and items, "expected change and nonempty checks")
    for ident, reason in items.items():
        require(ident in available, f"unknown or disabled check {ident}")
        require(strings([reason]) and not re.search(r"\b(assumed|todo|tbd)\b", reason, re.I),
                f"provide verified rationale for {ident}")
    missing = required - items.keys()
    require(not missing, f"missing required checks: {sorted(missing)}")
    return items


def run_checks(items, available):
    """Run all selected checks in plan order and return 1 if any fail."""
    failed = False
    for ident in items:
        print(f"Running {ident}", flush=True)
        try:
            result = subprocess.run(available[ident], timeout=900, check=False)
            passed = result.returncode == 0
            print(f"{ident}: exit {result.returncode}")
        except (OSError, subprocess.TimeoutExpired) as error:
            print(f"{ident}: {error}", file=sys.stderr)
            passed = False
        failed |= not passed
    return int(failed)


def main():
    """Classify changes, validate the plan or run checks as requested."""
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--base", help="PR base commit or branch")
    mode.add_argument("--plan", nargs="+", metavar="PATH", help="validate intended paths only")
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--scope", action="store_true", help="classify before CI setup")
    args = parser.parse_args()
    if args.plan and (args.staged or args.scope):
        parser.error("--scope and --staged require --base")
    policy = load(Path("nfr.yaml"))
    skip = policy.get("skip", [])
    require(strings(skip) and policy.keys() <= {"skip", "categories"}, "invalid nfr.yaml")
    files = set(args.plan) if args.plan else changed(args.base, args.staged)
    app = {p for p in files if p != str(PLAN) and not matches(p, skip)}
    if not app:
        print("Skipped: no app changes")
        return 0
    if not args.plan and (str(PLAN) not in files or not PLAN.exists()):
        print("::warning::App changes without a new .nfr/plan.yaml. Run nfr-plan.")
        output("missing")
        return 0
    if args.scope:
        output("run")
        return 0

    available, required = checks(policy, app)
    items = validate_plan(load(PLAN), available, required)
    if args.plan:
        print("Plan validated:", *items)
        return 0
    return run_checks(items, available)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, TypeError, OSError, subprocess.CalledProcessError, yaml.YAMLError) as exc:
        sys.exit(f"NFR error: {exc}")
