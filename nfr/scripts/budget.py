"""Static budgets for built client assets and direct npm runtime dependencies."""
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("metric", choices=["bundle", "dependencies"])
parser.add_argument("path", type=Path)
parser.add_argument("limit", type=int)
args = parser.parse_args()
if args.metric == "bundle":
    assets = [p for p in args.path.rglob("*") if p.is_file()]
    if not assets:
        parser.error("no built assets")
    actual = sum(p.stat().st_size for p in assets)
else:
    deps = json.loads(args.path.read_text())["dependencies"]
    if not isinstance(deps, dict):
        parser.error("expected dependencies object")
    actual = len(deps)
print(f"{args.metric}: {actual} (maximum {args.limit})")
raise SystemExit(int(actual > args.limit))
