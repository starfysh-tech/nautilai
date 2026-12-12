#!/usr/bin/env python3
"""ontology.py: a local-first typed graph of an application, for coding agents.

The graph lives in <repo>/.ontology/ (override with --dir or ONTOLOGY_DIR):
  schema.json   types, properties and relations this repo allows
  graph.jsonl   append-only log of operations, replayed on every read

Every write is validated against the schema before anything is appended.
Every write is all-or-nothing: its records go on one `batch` line, appended
with one write and an fsync, and a torn final line left by a crash is ignored
on read, so a crash keeps none of that write. Edits a write makes to the
competency questions in schema.json are written atomically (temp file and
rename). The graph records behavior only: no entity carries a file path or
any other pointer into the code.

Standard library only. Python 3.10+.

Exit codes: 0 ok, 1 validation failure or not found, 2 usage or missing store.
"""

from __future__ import annotations

import argparse
import copy
import functools
import json
import os
import re
import shutil
import subprocess
import sys
from collections import deque
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

try:
    import fcntl  # POSIX only; writes are unlocked where it is missing.
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

SCRIPT_DIR = Path(__file__).resolve().parent
TEMPLATE_DIRS = [SCRIPT_DIR.parent / "templates", SCRIPT_DIR / "templates"]
CARDINALITIES = {"many_to_many", "many_to_one", "one_to_many", "one_to_one"}
TYPE_CHECKS = {
    "string": lambda v: isinstance(v, str),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "array": lambda v: isinstance(v, list),
    "object": lambda v: isinstance(v, dict),
}
# The guidance revision: which version of the skill's guidance on what a correct map
# contains an Area was last checked under (its `reviewed_guidance`). Revision 1 is every
# map checked before revision 2 added side-path checks for Rules, stub limitations kept out
# of Rules, seed-only states and simulated-by-design behavior. Revision 3 keeps a Rule a
# defect breaks, narrowing only for paths built to bypass the check.
# Maintainers: bump GUIDANCE_REVISION and add a row to the "Guidance revisions" table in
# skills/ontology/workflows/refresh.md whenever guidance changes what a correct map
# contains, so refresh re-checks areas reviewed under the older guidance.
GUIDANCE_REVISION = 4
# An Area reviewed with no `reviewed_guidance` was checked under the first revision.
FIRST_GUIDANCE_REVISION = 1
# Never store secrets in a file agents read. Schemas may add to this list.
DEFAULT_FORBIDDEN = ["password", "secret", "token", "api_key", "private_key", "credential"]
# Link properties for schemas written before relations declared their own. Used only
# when a relation has no `properties` key at all; any other relation is closed.
LEGACY_LINK_PROPS: dict[str, dict] = {
    "involves": {"step": {"type": "number"}},
    "changes": {"from_state": {}, "to_state": {}},
    "relates_to": {"kind": {"type": "string"}, "note": {"type": "string"}},
}
OPS = ("add", "update", "remove", "link", "unlink", "rename", "merge")
STRING_FIELDS = {"add": ["type"], "update": ["id"], "remove": ["id"], "link": ["from", "rel", "to"],
                 "unlink": ["from", "rel", "to"], "rename": ["id", "to"], "merge": ["from", "into"]}
OBJECT_FIELDS = {"add": ["props"], "update": ["set"], "link": ["props"]}
# A merge keeps these from KEEP and folds DUP's into KEEP's aliases; any other
# property DUP holds that KEEP does not hold identically is a conflict.
IDENTITY_PROPS = {"name", "title", "aliases"}
CQ_STATUSES = ("answered", "out_of_scope")
# Relations `rules` follows from an entity to the concepts it touches.
RULE_CONCEPT_RELS = ("changes", "reads")
# Link properties checked by check_state whatever type a schema declares for them: older
# schemas declare `"type": "string"`, but a transition may name a list of states.
STATE_PROPS = ("from_state", "to_state")
# Properties whose values name an entity, for the vocabulary check in validate.
NAME_PROPS = ("name", "aliases")
# The naming properties an id is derived from (and a label read from), first set wins,
# when a type declares no `id_from`. A list: an error message prints its repr.
DEFAULT_NAME_KEYS = ["name", "title", "statement"]
# Ops that rewrite competency questions' answered_by: op -> (field naming the old id,
# field naming the id that replaces it, or None to drop it).
RETARGET_FIELDS: dict[str, tuple[str, str | None]] = {"remove": ("id", None), "rename": ("id", "to"),
                                                      "merge": ("from", "into")}
BACKUPS_KEPT = 5
BACKUP_RE = re.compile(r"^graph\.jsonl\.(\d{8}T\d{6})(?:-(\d+))?\.bak$")


class OntologyError(Exception):
    """A validation failure or missing entity. Exit code 1."""


class UsageError(Exception):
    """A bad invocation or missing store. Exit code 2."""


# ---------------------------------------------------------------- utilities

def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def git(args: list[str], cwd: Path, stdin: str | None = None) -> str | None:
    try:
        out = subprocess.run(["git", *args], cwd=cwd, input=stdin, capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return out.stdout.strip()


def slug(text: str) -> str:
    # No length cap: ids must be predictable from the name alone, because agents
    # write links to entities in the same batch before the engine has seen them.
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def json_type(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    names: dict[type, str] = {str: "string", list: "array", dict: "object"}
    return names.get(type(value), type(value).__name__)


def _text_values(v) -> list[str]:
    """The strings a property value holds (for text search, states, names): itself, or a list's strings."""
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return [x for x in v if isinstance(x, str)]
    return []


def parse_json(text: str, what: str) -> dict:
    try:
        value = json.loads(text)
    except json.JSONDecodeError as e:
        raise UsageError(f"{what} is not valid JSON: {e}") from None
    if not isinstance(value, dict):
        raise UsageError(f"{what} must be a JSON object")
    return value


def emit(value, one_line: bool = False) -> None:
    if one_line:
        print(json.dumps(value, separators=(",", ":")))
    else:
        print(json.dumps(value, indent=2, sort_keys=False))


def fsync_dir(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:  # pragma: no cover - not every platform opens directories
        return
    try:
        os.fsync(fd)
    except OSError:  # pragma: no cover
        pass
    finally:
        os.close(fd)


# ---------------------------------------------------------------- store

class Store:
    def __init__(self, directory: Path):
        self.dir = directory
        self.schema_path = directory / "schema.json"
        self.graph_path = directory / "graph.jsonl"
        self.lock_path = directory / ".lock"
        # Byte offset of an unreadable final record found by the last load, or None.
        self.bad_tail: int | None = None
        # Records the last load replayed, with batch lines expanded.
        self.log_records = 0
        top = git(["rev-parse", "--show-toplevel"], directory.parent if directory.parent.exists() else Path.cwd())
        self.repo_root = Path(top) if top else directory.parent

    @staticmethod
    def locate(explicit: str | None) -> "Store":
        if explicit:
            return Store(Path(explicit).resolve())
        env = os.environ.get("ONTOLOGY_DIR")
        if env:
            return Store(Path(env).resolve())
        top = git(["rev-parse", "--show-toplevel"], Path.cwd())
        return Store((Path(top) if top else Path.cwd()) / ".ontology")

    def exists(self) -> bool:
        return self.schema_path.exists()

    def require(self) -> None:
        if not self.exists():
            raise UsageError(f"no ontology at {self.dir}; run the setup wizard (`/ontology setup`) or `init`")

    def raw_schema(self) -> dict:
        """schema.json exactly as stored, for edits that write it back."""
        self.require()
        schema = parse_json(self.schema_path.read_text(encoding="utf-8"), str(self.schema_path))
        for key in ("types", "relations"):
            if not isinstance(schema.get(key, {}), dict):
                raise UsageError(f"schema.json: '{key}' must be an object, got {json_type(schema[key])}")
        for r, rdef in schema.get("relations", {}).items():
            if not isinstance(rdef, dict):
                raise UsageError(f"schema.json: relation '{r}' must be an object, got {json_type(rdef)}")
        return schema

    def schema(self) -> dict:
        schema = self.raw_schema()
        schema.setdefault("types", {})
        schema.setdefault("relations", {})
        return schema

    def write_schema(self, schema: dict) -> None:
        """Replace schema.json atomically: write a temp file, fsync, rename over."""
        tmp = self.schema_path.with_name(self.schema_path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(schema, indent=2, ensure_ascii=False) + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.schema_path)
        fsync_dir(self.dir)

    def load(self) -> "Graph":
        """Replay the log. A torn final line (no trailing newline, or not decodable JSON:
        a write cut short by a crash) is ignored with a warning and dropped on the next
        write. Any other unreadable line, including a complete final line that decodes but
        cannot be replayed, is an error: it is never skipped or truncated."""
        graph = Graph()
        self.bad_tail = None
        self.log_records = 0
        if not self.graph_path.exists():
            return graph
        data = self.graph_path.read_bytes()
        entries, offset = [], 0
        for n, raw in enumerate(data.split(b"\n"), 1):
            if raw.strip():
                # A line is complete when a newline follows it.
                entries.append((n, offset, raw, offset + len(raw) < len(data)))
            offset += len(raw) + 1
        last = len(entries) - 1
        for i, (n, start, raw, complete) in enumerate(entries):
            try:
                self.log_records += replay_line(graph, raw)
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                torn = not complete or not decodes(raw)
                if i == last and torn:
                    warn(f"{self.graph_path}:{n}: ignoring unreadable final record ({e}); "
                         "it is dropped on the next write")
                    self.bad_tail = start
                    # A batch can fail part-way through; rebuild so none of it survives.
                    graph = Graph()
                    self.log_records = 0
                    for _, _, earlier, _ in entries[:i]:
                        self.log_records += replay_line(graph, earlier)
                    break
                raise UsageError(f"{self.graph_path}:{n}: unreadable record ({e}); "
                                 "fix or remove that line (a .bak may hold a good copy)") from None
        return graph

    def append(self, records: list[dict]) -> None:
        """Append a write durably: every record on one `batch` line, one write(), then fsync.
        A crash part-way leaves a torn final line, which load() ignores whole."""
        if not records:
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        line = {"op": "batch", "ts": now(), "records": records}
        payload = (json.dumps(line, sort_keys=True) + "\n").encode("utf-8")
        fd = os.open(self.graph_path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
        try:
            if self.bad_tail is not None:
                # Drop the torn record so it does not end up in the middle of the log.
                os.ftruncate(fd, self.bad_tail)
                warn(f"{self.graph_path}: dropped the unreadable final record before appending")
                self.bad_tail = None
            else:
                size = os.fstat(fd).st_size
                if size:
                    os.lseek(fd, size - 1, os.SEEK_SET)
                    if os.read(fd, 1) != b"\n":
                        payload = b"\n" + payload
            written = os.write(fd, payload)
            if written != len(payload):
                raise OntologyError(f"{self.graph_path}: short write ({written} of {len(payload)} bytes); "
                                    "the partial record is ignored on read")
            os.fsync(fd)
        finally:
            os.close(fd)

    def lock(self):
        return _Lock(self.lock_path)


class _Lock:
    def __init__(self, path: Path):
        self.path = path
        self.fh = None

    def __enter__(self):
        if fcntl is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.fh = open(self.path, "w", encoding="utf-8")
            fcntl.flock(self.fh, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        if self.fh:
            fcntl.flock(self.fh, fcntl.LOCK_UN)
            self.fh.close()


# ---------------------------------------------------------------- graph

Key = tuple[str, str, str]


def edge_key(edge: dict) -> Key:
    return (edge["from"], edge["rel"], edge["to"])


def decodes(raw: bytes) -> bool:
    try:
        json.loads(raw.decode("utf-8"))
    except ValueError:  # UnicodeDecodeError is a ValueError
        return False
    return True


def replay_line(graph: "Graph", raw: bytes) -> int:
    """Replay one log line; returns how many records it held (a batch line holds several)."""
    record = json.loads(raw.decode("utf-8"))
    if not isinstance(record, dict):
        raise ValueError(f"expected an object, got {json_type(record)}")
    graph.replay(record)
    return len(record["records"]) if record.get("op") == "batch" else 1


class Graph:
    """Entities by id, edges by (from, rel, to), plus adjacency indexes on both ends."""

    def __init__(self):
        self.entities: dict[str, dict] = {}
        self.edges: dict[Key, dict] = {}
        self._out: dict[str, dict[Key, dict]] = {}
        self._in: dict[str, dict[Key, dict]] = {}

    def copy(self) -> "Graph":
        g = Graph()
        g.entities = copy.deepcopy(self.entities)
        for edge in self.edges.values():
            g.set_edge({**edge, "props": copy.deepcopy(edge["props"])})
        return g

    def set_edge(self, edge: dict) -> None:
        key = edge_key(edge)
        self.edges[key] = edge
        self._out.setdefault(key[0], {})[key] = edge
        self._in.setdefault(key[2], {})[key] = edge

    def pop_edge(self, key: Key) -> dict | None:
        edge = self.edges.pop(key, None)
        if edge is not None:
            self._out.get(key[0], {}).pop(key, None)
            self._in.get(key[2], {}).pop(key, None)
        return edge

    def touching(self, eid: str) -> list[Key]:
        keys = list(self._out.get(eid, {}))
        keys += [k for k in self._in.get(eid, {}) if k[0] != eid]
        return keys

    def _replay_batch(self, r: dict) -> None:
        # One write's records. Logs written before batch lines hold them one per line.
        records = r["records"]
        if not isinstance(records, list):
            raise ValueError("batch record has no records array")
        for sub in records:
            if not isinstance(sub, dict) or sub.get("op") == "batch":
                raise ValueError("a batch holds only single records")
            self.replay(sub)

    def _replay_add(self, r: dict) -> None:
        # Logs written before code links were removed may carry these; drop them.
        e = {k: v for k, v in r["entity"].items() if k not in ("sources", "verified")}
        if not isinstance(e.get("props"), dict) or not isinstance(e["id"], str):
            raise ValueError("add record has no id or props")
        self.entities[e["id"]] = e

    def _replay_update(self, r: dict) -> None:
        target = self.entities.get(r["id"])
        if target is None:
            return
        target["props"].update(r.get("set", {}))
        for k in r.get("unset", []):
            target["props"].pop(k, None)
        target["updated"] = r.get("ts", target.get("updated"))

    def _replay_remove(self, r: dict) -> None:
        self.entities.pop(r["id"], None)
        for key in self.touching(r["id"]):
            self.pop_edge(key)

    def _replay_link(self, r: dict) -> None:
        # Older engines could write "props": null; read it as no props.
        props = r.get("props")
        edge = {"from": r["from"], "rel": r["rel"], "to": r["to"], "props": {} if props is None else props}
        if not isinstance(edge["props"], dict):
            raise ValueError("link record props is not an object")
        if r.get("ts"):
            edge["ts"] = r["ts"]
        self.set_edge(edge)

    def _replay_unlink(self, r: dict) -> None:
        self.pop_edge((r["from"], r["rel"], r["to"]))

    def _replay_rename(self, r: dict) -> None:
        old, new = r["id"], r["to"]
        e = self.entities.pop(old, None)
        if e is None:
            return
        e["id"] = new
        e["updated"] = r.get("ts", e.get("updated"))
        self.entities[new] = e
        keys = self.touching(old)
        moved = [self.edges[key] for key in keys]
        for key in keys:
            self.pop_edge(key)
        for edge in moved:
            self.set_edge({**edge, "from": new if edge["from"] == old else edge["from"],
                           "to": new if edge["to"] == old else edge["to"]})

    _REPLAY = {"batch": _replay_batch, "add": _replay_add, "update": _replay_update, "remove": _replay_remove,
               "link": _replay_link, "unlink": _replay_unlink, "rename": _replay_rename}

    def replay(self, r: dict) -> None:
        op = r["op"]
        # A non-string op (a list, say) is unknown too, and must not reach the dict lookup.
        handler = Graph._REPLAY.get(op) if isinstance(op, str) else None
        if handler is None:
            raise ValueError(f"unknown op {op!r}")
        handler(self, r)

    def out_edges(self, eid: str, rel: str | None = None) -> list[dict]:
        return [e for e in self._out.get(eid, {}).values() if rel is None or e["rel"] == rel]

    def in_edges(self, eid: str, rel: str | None = None) -> list[dict]:
        return [e for e in self._in.get(eid, {}).values() if rel is None or e["rel"] == rel]

    def reaches(self, start: str, goal: str, rel: str) -> bool:
        seen, stack = set(), [start]
        while stack:
            cur = stack.pop()
            if cur == goal:
                return True
            if cur in seen:
                continue
            seen.add(cur)
            stack.extend(e["to"] for e in self.out_edges(cur, rel))
        return False


def edge_label(src: str, rel: str, dst: str) -> str:
    return f"{src} -{rel}-> {dst}"


# ---------------------------------------------------------------- validation

def forbidden_for(schema: dict, tdef: dict) -> set[str]:
    return {f.lower() for f in schema.get("forbidden_properties", DEFAULT_FORBIDDEN)} | \
        {f.lower() for f in tdef.get("forbidden", [])}


def check_values(pdefs: dict, props: dict, where: str) -> list[str]:
    """Enum and type checks for declared properties."""
    errors = []
    for name, value in props.items():
        pdef = pdefs.get(name)
        if not isinstance(pdef, dict):
            continue
        if "enum" in pdef and value not in pdef["enum"]:
            errors.append(f"{where}: '{name}' must be one of {pdef['enum']}, got {value!r}")
        t = pdef.get("type")
        if t in TYPE_CHECKS and not TYPE_CHECKS[t](value):
            errors.append(f"{where}: '{name}' must be a {t}, got {json_type(value)}")
    return errors


def _type_def(schema: dict, etype: str) -> dict:
    """A type's definition, or {} when it is missing or not an object (validate reports that)."""
    tdef = schema["types"].get(etype)
    return tdef if isinstance(tdef, dict) else {}


def _type_pdefs(schema: dict, etype: str) -> dict:
    """A type's property definitions, or {} when there are none usable."""
    pdefs = _type_def(schema, etype).get("properties", {})
    return pdefs if isinstance(pdefs, dict) else {}


def check_props(schema: dict, etype: str, props: dict, eid: str) -> list[str]:
    errors = []
    tdef = schema["types"].get(etype)
    if tdef is None:
        if schema.get("strict", True):
            known = ", ".join(sorted(schema["types"])) or "none"
            return [f"{eid}: unknown type '{etype}' (schema allows: {known})"]
        tdef = {}
    if not isinstance(tdef, dict):
        tdef = {}  # validate reports the malformed definition itself
    for p in tdef.get("required", []):
        if props.get(p) in (None, ""):
            errors.append(f"{eid}: missing required property '{p}' for {etype}")
    bad = forbidden_for(schema, tdef) & {k.lower() for k in props}
    for p in sorted(bad):
        errors.append(f"{eid}: property '{p}' is forbidden (store a reference, never the secret)")
    pdefs = _type_pdefs(schema, etype)
    if tdef.get("additional_properties") is False:
        for name in props:
            if name not in pdefs and name.lower() not in bad:
                errors.append(f"{eid}: property '{name}' is not defined for {etype} "
                              f"(allowed: {', '.join(sorted(pdefs)) or 'none'}); "
                              "the ontology records behavior, not implementation")
    errors.extend(check_values(pdefs, props, eid))
    return errors


def relation_props(rel: str, rdef: dict) -> dict:
    """The link properties a relation declares. Closed by default."""
    if "properties" in rdef:
        props = rdef.get("properties")
        return props if isinstance(props, dict) else {}
    return LEGACY_LINK_PROPS.get(rel, {})


def _typed_link_props(pdefs: dict) -> dict:
    """The link property definitions to check values against. check_state owns
    from_state/to_state: a declared type must not refuse a list of states."""
    typed = {}
    for k, v in pdefs.items():
        if k in STATE_PROPS and isinstance(v, dict):
            v = {kk: vv for kk, vv in v.items() if kk != "type"}
        typed[k] = v
    return typed


def _undeclared_link_props(rel: str, rdef: dict, pdefs: dict, props: dict, bad: set[str],
                           label: str) -> list[str]:
    if rdef.get("additional_properties") is True:
        return []
    errors = []
    for name in props:
        if name not in pdefs and name.lower() not in bad:
            errors.append(f"{label}: link property '{name}' is not declared on '{rel}' "
                          f"(allowed: {', '.join(sorted(pdefs)) or 'none'})")
    return errors


def check_link_props(schema: dict, rel: str, rdef: dict | None, props: dict, label: str) -> list[str]:
    errors = []
    bad = forbidden_for(schema, rdef or {}) & {k.lower() for k in props}
    for p in sorted(bad):
        errors.append(f"{label}: link property '{p}' is forbidden (store a reference, never the secret)")
    if rdef is None:
        return errors
    pdefs = relation_props(rel, rdef)
    typed = _typed_link_props(pdefs)
    for p in rdef.get("required", []):
        if props.get(p) in (None, ""):
            errors.append(f"{label}: missing required link property '{p}' for '{rel}'")
    errors.extend(_undeclared_link_props(rel, rdef, pdefs, props, bad, label))
    errors.extend(check_values(typed, props, label))
    return errors


def _link_endpoint_errors(g: Graph, src: str, rel: str, dst: str, rdef: dict, label: str) -> list[str]:
    errors = []
    stype, dtype = g.entities[src]["type"], g.entities[dst]["type"]
    allowed_from, allowed_to = rdef.get("from", ["*"]), rdef.get("to", ["*"])
    if "*" not in allowed_from and stype not in allowed_from:
        errors.append(f"{label}: '{rel}' cannot start at a {stype} (allowed: {allowed_from})")
    if "*" not in allowed_to and dtype not in allowed_to:
        errors.append(f"{label}: '{rel}' cannot end at a {dtype} (allowed: {allowed_to})")
    return errors


def cardinality_blockers(g: Graph, src: str, rel: str, dst: str, card: str) -> tuple[dict | None, dict | None]:
    """The first edge leaving src, and the first entering dst, that a single-valued `card`
    leaves no room beside src -rel-> dst (None for each side with room). Filtering on the
    other end excludes this very edge, so an existing edge never blocks itself."""
    out = in_ = None
    if card in ("many_to_one", "one_to_one"):
        out = next((e for e in g.out_edges(src, rel) if e["to"] != dst), None)
    if card in ("one_to_many", "one_to_one"):
        in_ = next((e for e in g.in_edges(dst, rel) if e["from"] != src), None)
    return out, in_


def _link_cardinality_errors(g: Graph, src: str, rel: str, dst: str, rdef: dict, label: str) -> list[str]:
    errors = []
    card = rdef.get("cardinality", "many_to_many")
    out, in_ = cardinality_blockers(g, src, rel, dst, card)
    if out is not None:
        errors.append(f"{label}: {src} already has a '{rel}' ({out['to']}); {card} allows one")
    if in_ is not None:
        errors.append(f"{label}: {dst} already has an incoming '{rel}' ({in_['from']}); {card} allows one")
    return errors


def check_link(schema: dict, g: Graph, src: str, rel: str, dst: str, new: bool,
               props: dict | None = None, cycles: bool = True) -> list[str]:
    label = edge_label(src, rel, dst)
    props = props or {}
    errors = []
    for eid in (src, dst):
        if eid not in g.entities:
            errors.append(f"{label}: entity '{eid}' does not exist")
    if errors:
        return errors
    if src == dst:
        return [f"{label}: an entity cannot link to itself"]
    rdef = schema["relations"].get(rel)
    if rdef is None:
        if schema.get("strict", True):
            known = ", ".join(sorted(schema["relations"])) or "none"
            return [f"{label}: unknown relation '{rel}' (schema allows: {known})"]
        return check_link_props(schema, rel, None, props, label)
    errors.extend(_link_endpoint_errors(g, src, rel, dst, rdef, label))
    errors.extend(_link_cardinality_errors(g, src, rel, dst, rdef, label))
    # A path dst ->* src never needs the edge src -> dst itself, so this holds whether
    # or not the edge is already in g. A self-link was refused above.
    if cycles and rdef.get("acyclic") and new and g.reaches(dst, src, rel):
        errors.append(f"{label}: would create a cycle in acyclic relation '{rel}'")
    errors.extend(check_link_props(schema, rel, rdef, props, label))
    errors.extend(check_state(schema, g, label, dst, props))
    return errors


def target_states(schema: dict, entity: dict) -> list:
    states = entity["props"].get("states")
    if "states" not in _type_pdefs(schema, entity["type"]) or not isinstance(states, list):
        return []
    return states


def edge_states(props: dict) -> list[str]:
    """Every state a link names in from_state / to_state."""
    out = []
    for key in STATE_PROPS:
        out += _text_values(props.get(key))
    return out


def check_state(schema: dict, g: Graph, label: str, dst: str, props: dict) -> list[str]:
    """from_state and to_state are each a string or a non-empty list of strings (a list when
    the transition starts from, or ends in, one of several states). Each must be one of the
    target's declared states, when it has any."""
    errors = []
    for key in STATE_PROPS:
        if key not in props:
            continue
        v = props[key]
        if not (isinstance(v, str) or (isinstance(v, list) and v and all(isinstance(x, str) for x in v))):
            errors.append(f"{label}: {key} must be a string or a non-empty list of strings, got {v!r}")
    if errors:
        return errors
    states = target_states(schema, g.entities[dst])
    if not states:
        return []
    for key in STATE_PROPS:
        if key not in props:
            continue
        for s in _text_values(props[key]):
            if s not in states:
                errors.append(f"{label}: {key} {s!r} is not a state of {dst} (states: {states})")
    return errors


def _string_field_errors(kind: str, op: dict) -> list[str]:
    """The required-string checks of op_shape_errors, for an op of a known kind."""
    errors = []
    for name in STRING_FIELDS[kind]:
        v = op.get(name)
        if not isinstance(v, str) or not v.strip():
            errors.append(f"missing or non-string field '{name}'")
    if kind == "add" and op.get("id") is not None and (not isinstance(op["id"], str) or not op["id"].strip()):
        errors.append("field 'id' must be a non-empty string when given")
    return errors


def _typed_field_errors(kind: str, op: dict) -> list[str]:
    """The object, array and boolean field checks of op_shape_errors, for an op of a known kind."""
    errors = []
    for name in OBJECT_FIELDS.get(kind, []):
        if name in op and not isinstance(op[name], dict):
            errors.append(f"field '{name}' must be an object, got {json_type(op[name])}")
    if kind == "update" and "unset" in op:
        u = op["unset"]
        if not isinstance(u, list) or not all(isinstance(x, str) and x for x in u):
            errors.append(f"field 'unset' must be an array of property names, got {json_type(u)}")
    if kind == "merge" and "force" in op and not isinstance(op["force"], bool):
        errors.append(f"field 'force' must be a boolean, got {json_type(op['force'])}")
    return errors


def op_shape_errors(op) -> list[str]:
    """Structural checks on one batch op, before anything is applied."""
    if not isinstance(op, dict):
        return [f"must be a JSON object, got {json_type(op)}"]
    if "sources" in op:
        return ["'sources' is not accepted: file paths are implementation, and the ontology records behavior only"]
    kind = op.get("op")
    if kind not in OPS:
        return [f"unknown op {kind!r} ({', '.join(OPS)})"]
    return _string_field_errors(kind, op) + _typed_field_errors(kind, op)


# ---------------------------------------------------------------- operations

def make_id(schema: dict, g: Graph, etype: str, props: dict) -> str | None:
    """The predictable id `<prefix>:<slug>` from the first naming property, or None when
    the entity has no naming property at all."""
    prefix = type_prefix(schema, etype)
    for key in _type_def(schema, etype).get("id_from", DEFAULT_NAME_KEYS):
        value = props.get(key)
        if not isinstance(value, str) or not value.strip():
            continue
        s = slug(value)
        if not s:
            raise OntologyError(f"cannot derive an id from {key} {value!r}: it has no ASCII letters or digits; "
                                f"pass an explicit \"id\" (e.g. \"{prefix}:<slug>\")")
        candidate = f"{prefix}:{s}"
        if candidate in g.entities:
            raise OntologyError(
                f"id '{candidate}' already exists; pass an explicit id or update the existing entity")
        return candidate
    return None


def type_prefix(schema: dict, etype: str) -> str:
    return _type_def(schema, etype).get("prefix") or slug(etype)[:4] or "ent"


def check_prefix(schema: dict, etype: str, eid: str) -> None:
    prefix = type_prefix(schema, etype) + ":"
    if not eid.startswith(prefix) or len(eid) == len(prefix):
        raise OntologyError(f"{eid}: a {etype} id must start with '{prefix}'")


def label_of(e: dict) -> str:
    p = e["props"]
    return next((p[k] for k in DEFAULT_NAME_KEYS if isinstance(p.get(k), str)), "")


def require_entity(g: Graph, eid: str) -> dict:
    """The entity `eid`, or a not-found error naming it."""
    e = g.entities.get(eid)
    if e is None:
        raise OntologyError(f"{eid}: not found")
    return e


def field(op: dict, name: str) -> str:
    """A required string field of a batch op, or a clear error naming it."""
    value = op.get(name)
    if not isinstance(value, str) or not value:
        raise OntologyError(f"missing or non-string field '{name}'")
    return value


def _merge_prop_conflicts(d: dict, k: dict, dup: str, keep: str) -> tuple[list[str], dict, list[dict]]:
    """DUP's properties a merge into KEEP would lose, as conflict lines and dropped_props, and
    the differing strings where KEEP's wording wins, as overridden: (conflicts, dropped_props,
    overridden)."""
    conflicts: list[str] = []
    dropped_props: dict = {}
    overridden: list[dict] = []
    for name, value in d["props"].items():
        if name in IDENTITY_PROPS:
            continue
        if name in k["props"] and isinstance(value, str) and isinstance(k["props"][name], str):
            if k["props"][name] != value:
                overridden.append({"prop": name, "dup_value": value})
            continue
        if name not in k["props"]:
            dropped_props[name] = value
            conflicts.append(f"property '{name}': {dup} has {value!r}, {keep} has none")
        elif k["props"][name] != value:
            dropped_props[name] = value
            conflicts.append(f"property '{name}': {dup} has {value!r}, {keep} has {k['props'][name]!r}")
    return conflicts, dropped_props, overridden


def _single_valued_held(schema: dict, scratch: Graph, keep: str, rel: str, src: str,
                        dst: str) -> tuple[dict | None, str]:
    """The edge KEEP already holds that leaves a single-valued relation no room for src -rel-> dst,
    or None, together with the relation's cardinality."""
    rdef = schema["relations"].get(rel)
    card = rdef.get("cardinality", "many_to_many") if isinstance(rdef, dict) else "many_to_many"
    out, in_ = cardinality_blockers(scratch, src, rel, dst, card)
    held = out if src == keep else None
    if held is None and dst == keep:
        held = in_
    return held, card


def _merge_edge_records(schema: dict, g: Graph, dup: str,
                        keep: str, ts: str) -> tuple[list[dict], list[str], list[dict], list[str], int]:
    """Link records moving DUP's edges onto KEEP, each checked on a scratch copy of g. Returns
    (records, errors, conflicting_edges, conflicts, skipped), with one conflict line per
    conflicting edge."""
    scratch = g.copy()
    dup_keys = g.touching(dup)
    for key in dup_keys:
        scratch.pop_edge(key)
    records: list[dict] = []
    errors: list[str] = []
    conflicting_edges: list[dict] = []
    conflicts: list[str] = []
    skipped = 0
    for key in dup_keys:
        e = g.edges[key]
        src = keep if e["from"] == dup else e["from"]
        dst = keep if e["to"] == dup else e["to"]
        if src == keep and dst == keep:
            skipped += 1
            continue
        existing = scratch.edges.get((src, e["rel"], dst))
        if existing is not None:
            skipped += 1
            if existing["props"] != e["props"]:
                conflicting_edges.append({"from": src, "rel": e["rel"], "to": dst,
                                          "dropped_props": e["props"], "kept_props": existing["props"]})
                conflicts.append(f"relation {edge_label(src, e['rel'], dst)}: {dup}'s props {e['props']} "
                                 f"differ from {keep}'s {existing['props']}")
            continue
        # A single-valued relation KEEP already holds (a second parent, say) is a conflict
        # like a differing edge: force drops DUP's edge, otherwise the merge is refused.
        held, card = _single_valued_held(schema, scratch, keep, e["rel"], src, dst)
        if held is not None:
            skipped += 1
            conflicting_edges.append({"from": src, "rel": e["rel"], "to": dst, "dropped_props": e["props"],
                                      "kept_props": held["props"], "kept": edge_label(*edge_key(held))})
            conflicts.append(f"relation {edge_label(src, e['rel'], dst)}: {keep} already has "
                             f"{edge_label(*edge_key(held))}; {card} allows one")
            continue
        errs = check_link(schema, scratch, src, e["rel"], dst, new=True, props=e["props"])
        if errs:
            errors.extend(errs)
            continue
        rec = {"op": "link", "from": src, "rel": e["rel"], "to": dst, "props": e["props"], "ts": ts}
        scratch.replay(rec)
        records.append(rec)
    return records, errors, conflicting_edges, conflicts, skipped


def _has_alias_array(schema: dict, etype: str) -> bool:
    """Whether the type declares an `aliases` property of array type."""
    pdef = _type_pdefs(schema, etype).get("aliases")
    return isinstance(pdef, dict) and pdef.get("type", "array") == "array"


def _merge_alias_records(schema: dict, d: dict, k: dict, keep: str, ts: str) -> tuple[list[dict], list[str]]:
    """The update record adding DUP's name and aliases to KEEP's aliases (none when the type
    has no `aliases` array or nothing is new), and the names it adds."""
    added_aliases: list[str] = []
    if not _has_alias_array(schema, k["type"]):
        return [], added_aliases
    current = k["props"].get("aliases", [])
    current = list(current) if isinstance(current, list) else []
    own = label_of(k)
    candidates = [label_of(d)] + [a for a in d["props"].get("aliases", []) or [] if isinstance(a, str)]
    for name in candidates:
        if name and name != own and name not in current:
            current.append(name)
            added_aliases.append(name)
    if not added_aliases:
        return [], added_aliases
    merged = {**k["props"], "aliases": current}
    errs = check_props(schema, k["type"], merged, keep)
    if errs:
        raise OntologyError("; ".join(errs))
    return [{"op": "update", "id": keep, "set": {"aliases": current}, "unset": [], "ts": ts}], added_aliases


def merge_records(schema: dict, g: Graph, dup: str, keep: str, ts: str,
                  force: bool = False) -> tuple[list[dict], dict]:
    """Expand a merge into primitive records (link, update, remove), validated against g.

    DUP's edges are moved onto KEEP, skipping ones KEEP already has and any KEEP->KEEP
    self-loop; DUP's name joins KEEP's aliases when the type has an `aliases` array;
    then DUP is removed. A property both hold as differing strings is only wording: KEEP's
    value wins and DUP's is listed under `overridden`. Anything else DUP holds that would
    be lost (a property other than name/title/aliases that KEEP lacks or holds as a
    differing non-string, or an edge KEEP already has with different props) refuses the
    merge unless `force`, which drops them and lists them in the result. Raises
    OntologyError on any schema violation.
    """
    if dup == keep:
        raise OntologyError(f"{dup}: cannot merge an entity into itself")
    d, k = require_entity(g, dup), require_entity(g, keep)
    if d["type"] != k["type"]:
        raise OntologyError(f"cannot merge {dup} ({d['type']}) into {keep} ({k['type']}): types differ")
    conflicts, dropped_props, overridden = _merge_prop_conflicts(d, k, dup, keep)
    records, errors, conflicting_edges, edge_conflicts, skipped = _merge_edge_records(schema, g, dup, keep, ts)
    conflicts += edge_conflicts
    moved = len(records)
    if errors or (conflicts and not force):
        parts = errors + ([] if force else conflicts)
        hint = "" if force or not conflicts else \
            " (resolve the conflicts first, or pass force to drop them)"
        raise OntologyError(f"merge {dup} into {keep} refused{hint}: " + "; ".join(parts))
    alias_records, added_aliases = _merge_alias_records(schema, d, k, keep, ts)
    records += alias_records
    records.append({"op": "remove", "id": dup, "ts": ts})
    result = {"merged": dup, "into": keep, "edges_moved": moved, "edges_skipped": skipped,
              "aliases_added": added_aliases, "forced": force, "overridden": overridden,
              "dropped_props": dropped_props, "conflicting_edges": conflicting_edges}
    return records, result


def retarget_questions(raw, old: str, new: str | None) -> list[dict]:
    """Replace `old` with `new` (or drop it, when new is None) in every competency question's
    answered_by, without duplicates, editing `raw` in place. A question left with no
    answered_by whose status was answered (stated or implied) goes back to open. Returns
    the touched questions as {n, question[, reopened]}, n counting from 1."""
    touched: list[dict] = []
    if not isinstance(raw, list):
        return touched
    for n, q in enumerate(raw, 1):
        if not isinstance(q, dict) or not isinstance(q.get("answered_by"), list) or old not in q["answered_by"]:
            continue
        ids = []
        for x in q["answered_by"]:
            y = new if x == old else x
            if y is not None and y not in ids:
                ids.append(y)
        q["answered_by"] = ids
        entry = {"n": n, "question": q.get("question")}
        if not ids and q.get("status", "answered") == "answered":
            q.pop("status", None)
            entry["reopened"] = True
        touched.append(entry)
    return touched


def removed_states(old: dict, new: dict) -> list:
    before, after = old.get("states"), new.get("states")
    old_s: list = before if isinstance(before, list) else []
    new_s: list = after if isinstance(after, list) else []
    return [s for s in old_s if s not in new_s]


def _apply_add(schema: dict, g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    etype = op["type"]
    props = op.get("props", {})
    eid = op.get("id") or make_id(schema, g, etype, props)
    if eid is None:
        errs = check_props(schema, etype, props, f"new {etype}")
        keys = _type_def(schema, etype).get("id_from", DEFAULT_NAME_KEYS)
        raise OntologyError("; ".join(errs + [
            f"cannot derive an id: none of {keys} is set; pass an explicit \"id\""]))
    if eid in g.entities:
        raise OntologyError(f"{eid}: already exists; use update")
    if op.get("id"):
        check_prefix(schema, etype, eid)
    errs = check_props(schema, etype, props, eid)
    if errs:
        raise OntologyError("; ".join(errs))
    entity = {"id": eid, "type": etype, "props": props, "created": ts, "updated": ts}
    return [{"op": "add", "entity": entity, "ts": ts}], {"added": eid}


def _apply_update(schema: dict, g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    eid = field(op, "id")
    e = require_entity(g, eid)
    sets, unset = op.get("set", {}), op.get("unset", [])
    merged = {**e["props"], **sets}
    for k in unset:
        merged.pop(k, None)
    errs = check_props(schema, e["type"], merged, eid)
    gone = removed_states(e["props"], merged)
    for edge in g.in_edges(eid) if gone else []:
        for s in edge_states(edge["props"]):
            if s in gone:
                errs.append(f"{eid}: cannot remove state {s!r}: "
                            f"{edge_label(*edge_key(edge))} still uses it "
                            "(re-link or unlink it first)")
    if errs:
        raise OntologyError("; ".join(errs))
    return [{"op": "update", "id": eid, "set": sets, "unset": unset, "ts": ts}], {"updated": eid}


def _apply_remove(g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    eid = field(op, "id")
    require_entity(g, eid)
    rec = {"op": "remove", "id": eid, "ts": ts}
    return [rec], {"removed": eid, "edges_removed": len(g.touching(eid))}


def _apply_link(schema: dict, g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    src, rel, dst = field(op, "from"), field(op, "rel"), field(op, "to")
    props = op.get("props", {})
    key = (src, rel, dst)
    exists = key in g.edges
    errs = check_link(schema, g, src, rel, dst, new=not exists, props=props)
    if errs:
        raise OntologyError("; ".join(errs))
    rec = {"op": "link", "from": src, "rel": rel, "to": dst, "props": props, "ts": ts}
    if not exists:
        return [rec], {"linked": edge_label(*key)}
    old = g.edges[key]["props"]
    if old == props:
        return [], {"exists": edge_label(*key)}
    if not old:
        return [rec], {"updated": edge_label(*key)}
    return [rec], {"updated": edge_label(*key), "replaced_props": old}


def op_warnings(result: dict) -> list[str]:
    """Warnings one op's result carries: a link whose earlier props it replaced."""
    if "replaced_props" not in result:
        return []
    return [f"{result['updated']}: replaced the link's earlier props {json.dumps(result['replaced_props'])}; "
            "one link holds one set of props"]


def _apply_unlink(g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    key = (field(op, "from"), field(op, "rel"), field(op, "to"))
    if key not in g.edges:
        raise OntologyError(f"{edge_label(*key)}: no such relation")
    rec = {"op": "unlink", "from": key[0], "rel": key[1], "to": key[2], "ts": ts}
    return [rec], {"unlinked": edge_label(*key)}


def _apply_rename(schema: dict, g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    old, new = field(op, "id"), field(op, "to")
    e = require_entity(g, old)
    if new in g.entities:
        raise OntologyError(f"{new}: already exists")
    check_prefix(schema, e["type"], new)
    rec = {"op": "rename", "id": old, "to": new, "ts": ts}
    return [rec], {"renamed": old, "to": new, "edges_rewritten": len(g.touching(old))}


def _apply_merge(schema: dict, g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    dup, keep = field(op, "from"), field(op, "into")
    return merge_records(schema, g, dup, keep, ts, force=op.get("force", False))


def _apply_op(schema: dict, g: Graph, op: dict, ts: str) -> tuple[list[dict], dict]:
    """One shape-checked op validated against g: the records it writes (none for a link that
    already exists as given) and its result."""
    kind = op["op"]
    if kind == "add":
        return _apply_add(schema, g, op, ts)
    if kind == "update":
        return _apply_update(schema, g, op, ts)
    if kind == "remove":
        return _apply_remove(g, op, ts)
    if kind == "link":
        return _apply_link(schema, g, op, ts)
    if kind == "unlink":
        return _apply_unlink(g, op, ts)
    if kind == "rename":
        return _apply_rename(schema, g, op, ts)
    return _apply_merge(schema, g, op, ts)  # op_shape_errors admits nothing else


def _batch_shape_errors(ops: list) -> list[str]:
    shape = []
    for i, op in enumerate(ops):
        where = f"op {i + 1} ({op.get('op')})" if isinstance(op, dict) else f"op {i + 1}"
        shape += [f"{where}: {err}" for err in op_shape_errors(op)]
    return shape


def apply_ops(store: Store, ops: list, dry_run: bool = False) -> dict:
    """Validate a batch against the current graph, then append it whole or not at all."""
    schema = store.schema()
    shape = _batch_shape_errors(ops)
    if shape:
        raise OntologyError("batch rejected, nothing written:\n  " + "\n  ".join(shape))
    with store.lock():
        g = store.load()
        # Read inside the lock: renames, merges and removes rewrite answered_by in place.
        questions = store.raw_schema().get("competency_questions")
        # A write reports only the warnings it introduces; validate reports them all.
        before = set(graph_warnings(schema, g, questions))
        records, results, errors, warnings = [], [], [], []
        for i, op in enumerate(ops):
            kind = op["op"]
            ts = now()
            where = f"op {i + 1} ({kind})"
            try:
                recs, result = _apply_op(schema, g, op, ts)
            except OntologyError as e:
                errors.append(f"{where}: {e}")
                continue
            if kind in RETARGET_FIELDS:
                # Remove, rename and merge rewrite answered_by in `questions` in place.
                old_key, new_key = RETARGET_FIELDS[kind]
                result["questions_updated"] = retarget_questions(questions, op[old_key],
                                                                 op[new_key] if new_key else None)
            results.append(result)
            warnings += op_warnings(result)
            for r in recs:
                g.replay(r)
                records.append(r)
        if errors:
            raise OntologyError("batch rejected, nothing written:\n  " + "\n  ".join(errors))
        # Checked on the graph as it stands after the batch, dry run or not, less any
        # warning that already held before it.
        warnings += [w for w in graph_warnings(schema, g, questions) if w not in before]
        if not dry_run:
            store.append(records)
            if any(res.get("questions_updated") for res in results):
                # The graph is written first: a crash in between leaves an answered_by that
                # names a missing id, which validate reports.
                raw = store.raw_schema()
                raw["competency_questions"] = questions
                store.write_schema(raw)
    return {"dry_run": dry_run, "written": 0 if dry_run else len(records), "results": results,
            "warnings": warnings}


# ---------------------------------------------------------------- competency questions

def _question_optional_fields(q: dict, where: str) -> tuple[list, str | None, str | None, list[str]]:
    """A question object's answered_by, status and expected, each reset to its empty value
    (with an error) when malformed."""
    answered_by, q_status, expected = q.get("answered_by", []), q.get("status"), q.get("expected")
    errors = []
    if not isinstance(answered_by, list) or not all(isinstance(x, str) and x for x in answered_by):
        errors.append(f"{where}: 'answered_by' must be an array of entity ids")
        answered_by = []
    if q_status is not None and q_status not in CQ_STATUSES:
        errors.append(f"{where}: 'status' must be one of {list(CQ_STATUSES)}, got {q_status!r}")
        q_status = None
    if expected is not None and not isinstance(expected, str):
        errors.append(f"{where}: 'expected' must be a string, got {json_type(expected)}")
        expected = None
    return answered_by, q_status, expected, errors


def normalize_question(q, n: int) -> tuple[dict | None, list[str]]:
    """One competency question as {n, question, answered_by, status, expected}. A plain
    string is an open question; an object's status defaults to "answered" when answered_by
    is set. Returns (None, errors) for an entry too malformed to use."""
    where = f"schema: competency_questions[{n}]"
    if isinstance(q, str):
        return {"n": n, "question": q, "answered_by": [], "status": None, "expected": None}, []
    if not isinstance(q, dict):
        return None, [f"{where} must be a string or an object, got {json_type(q)}"]
    question = q.get("question")
    if not isinstance(question, str) or not question.strip():
        return None, [f"{where}: 'question' must be a non-empty string"]
    answered_by, q_status, expected, errors = _question_optional_fields(q, where)
    if q_status is None and answered_by:
        q_status = "answered"
    return {"n": n, "question": question, "answered_by": answered_by, "status": q_status,
            "expected": expected or None}, errors


def parse_questions(schema: dict) -> tuple[list[dict], list[str]]:
    """Every usable competency question, normalized; `n` keeps its place in the list."""
    raw = schema.get("competency_questions", [])
    if raw is None:
        return [], []
    if not isinstance(raw, list):
        return [], ["schema: 'competency_questions' must be an array"]
    out, errors = [], []
    for n, q in enumerate(raw, 1):
        entry, errs = normalize_question(q, n)
        errors += errs
        if entry is not None:
            out.append(entry)
    return out, errors


def question_view(q: dict) -> dict:
    return {"n": q["n"], "question": q["question"], "status": q["status"] or "open",
            "answered_by": q["answered_by"], "expected": q["expected"]}


def split_ids(text: str) -> list[str]:
    """Comma-separated ids, trimmed, without blanks or repeats, in first-seen order."""
    return list(dict.fromkeys(x for x in (y.strip() for y in text.split(",")) if x))


def questions_list(store: Store) -> list[dict]:
    raw = store.raw_schema().get("competency_questions", []) or []
    if not isinstance(raw, list):
        raise OntologyError("schema: 'competency_questions' must be an array")
    out = []
    for n, q in enumerate(raw, 1):
        entry, errs = normalize_question(q, n)
        out.append(question_view(entry) if entry is not None else {"n": n, "error": "; ".join(errs)})
    return out


def _writable_questions(raw: dict, n: int | None) -> list:
    """schema.json's competency_questions list, checking that question `n` (if given) exists."""
    questions = raw.get("competency_questions")
    if questions is None:
        questions = []
    if not isinstance(questions, list):
        raise OntologyError("schema: 'competency_questions' must be an array")
    if n is not None and not 1 <= n <= len(questions):
        raise OntologyError(f"no question {n} (there are {len(questions)}; see `questions list`)")
    return questions


def _remove_question(store: Store, raw: dict, questions: list, n: int | None) -> dict:
    if n is None:
        raise UsageError("removing a question needs its number")
    old = questions.pop(n - 1)
    raw["competency_questions"] = questions
    store.write_schema(raw)
    label = old if isinstance(old, str) else old.get("question") if isinstance(old, dict) else old
    return {"removed": n, "question": label}


def _question_to_edit(questions: list, n: int | None, text: str | None) -> dict:
    """The question object to write: a new one from `text` (n is None), or a copy of
    question `n` with `text` as its new wording when given."""
    q: dict = {}
    if n is not None:
        current = questions[n - 1]
        if isinstance(current, str):
            q = {"question": current}  # a plain string is upgraded to an object
        elif isinstance(current, dict):
            q = dict(current)
        else:
            raise OntologyError(f"question {n} is a {json_type(current)}, not a question; remove it")
    if (text is None and n is None) or (text is not None and not text.strip()):
        raise OntologyError("--text must be a non-empty question")
    if text is not None:
        q["question"] = text
    return q


def _set_question_fields(store: Store, q: dict, answered_by: str | None, expected: str | None,
                         new_status: str | None) -> None:
    if answered_by is not None:
        ids = split_ids(answered_by)
        entities = store.load().entities
        missing = [eid for eid in ids if eid not in entities]
        if missing:
            raise OntologyError(f"--answered-by names ids that do not exist: {', '.join(missing)}")
        if ids:
            q["answered_by"] = ids
        else:
            q.pop("answered_by", None)
    if expected is not None:
        if expected.strip():
            q["expected"] = expected
        else:
            q.pop("expected", None)
    if new_status == "open":
        q.pop("status", None)
    elif new_status is not None:
        q["status"] = new_status


def _checked_question(q: dict, n: int, new_status: str | None) -> dict:
    """The normalized entry for the edited question `q`, refusing one that is malformed or
    whose status contradicts its answered_by."""
    entry, errs = normalize_question(q, n)
    if errs or entry is None:
        raise OntologyError("; ".join(errs))
    if q.get("status") == "answered" and not entry["answered_by"]:
        raise OntologyError("an answered question needs --answered-by (or pass --status open)")
    if new_status == "open" and entry["answered_by"]:
        raise OntologyError("a question with answered_by counts as answered; "
                            "pass --answered-by \"\" as well to reopen it")
    return entry


def questions_write(store: Store, n: int | None, text: str | None, answered_by: str | None,
                    expected: str | None, new_status: str | None, remove: bool = False) -> dict:
    """Add (n is None), update, or remove one competency question in schema.json.
    answered_by is comma-separated ids, each of which must exist; "" clears it, as
    expected "" does. status "open" clears the status."""
    with store.lock():
        raw = store.raw_schema()
        questions = _writable_questions(raw, n)
        if remove:
            return _remove_question(store, raw, questions, n)
        q = _question_to_edit(questions, n, text)
        _set_question_fields(store, q, answered_by, expected, new_status)
        entry = _checked_question(q, n or len(questions) + 1, new_status)
        if n is None:
            questions.append(q)
        else:
            questions[n - 1] = q
        raw["competency_questions"] = questions
        store.write_schema(raw)
    return {"added" if n is None else "updated": entry["n"], "question": question_view(entry)}


def question_marker(q: dict) -> str:
    if q["status"] == "out_of_scope":
        return "[out of scope]"
    return "[answered]" if q["answered_by"] else "[open]"


def _question_findings(g: Graph, questions: list[dict]) -> tuple[list[str], list[str]]:
    """Each competency question on its own: dangling answered_by ids, open questions, and
    answered questions with no expected answer."""
    errors, warnings = [], []
    for q in questions:
        for eid in q["answered_by"]:
            if eid not in g.entities:
                errors.append(f"competency question {q['question']!r}: answered_by names '{eid}', "
                              "which does not exist")
        if not q["answered_by"] and q["status"] != "out_of_scope":
            warnings.append(f"competency question {q['question']!r} is open: no answered_by and not out_of_scope")
        elif q["status"] == "answered" and not q["expected"]:
            warnings.append(f"competency question {q['question']!r} is answered but has no expected answer "
                            f"(`questions update --n {q['n']} --expected \"...\"`)")
    return errors, warnings


# Entities expected to hold an outgoing relation: (type, relation, warning), checked when
# the schema declares both.
ORPHAN_CHECKS = (("Capability", "part_of", "Capability is not part_of any Area"),
                 ("Rule", "constrains", "Rule constrains nothing"))


def _orphan_findings(schema: dict, g: Graph) -> list[str]:
    """Capabilities in no Area and Rules that constrain nothing, when the schema has them."""
    checks = [c for c in ORPHAN_CHECKS if c[0] in schema["types"] and c[1] in schema["relations"]]
    entities = sorted(g.entities.items()) if checks else []
    warnings = []
    for etype, rel, message in checks:
        for eid, e in entities:
            if e["type"] == etype and not g.out_edges(eid, rel):
                warnings.append(f"{eid}: {message}")
    return warnings


def _is_covered(g: Graph, eid: str, answered: set[str]) -> bool:
    """In an answered_by, one hop from an entity that is, or in an area (or an ancestor of
    one, as `rules --id` walks them) that a rule in an answered_by constrains."""
    if eid in answered:
        return True
    near = {e["to"] for e in g.out_edges(eid)} | {e["from"] for e in g.in_edges(eid)}
    if near & answered:
        return True
    return any(e["from"] in answered for area in _part_of_chain(g, eid) for e in g.in_edges(area, "constrains"))


def _uncovered_findings(g: Graph, questions: list[dict]) -> list[str]:
    """Concept/Capability/Rule entities no competency question reaches within one hop or
    through a rule on their area."""
    answered = {eid for q in questions for eid in q["answered_by"] if eid in g.entities}
    covered_types = ("Concept", "Capability", "Rule")
    candidates = sorted(eid for eid, e in g.entities.items() if e["type"] in covered_types)
    if not answered:
        if candidates and questions:
            return [f"no competency question has answered_by, so coverage of {len(candidates)} "
                    "Concept/Capability/Rule entities is unchecked (expected before questions are answered)"]
        return []
    return [f"{eid}: not covered by any competency question (not in an answered_by, nor one hop "
            "from an entity that is, nor in an area constrained by a rule that is)"
            for eid in candidates if not _is_covered(g, eid, answered)]


def is_reviewed(e: dict) -> bool:
    """An entity that holds a non-empty `reviewed` date."""
    date = e["props"].get("reviewed")
    return isinstance(date, str) and bool(date.strip())


def guidance_revision_of(e: dict) -> int:
    """The guidance revision an entity was last checked under: its `reviewed_guidance`, or
    the first revision when it holds none (or a value that is not an integer)."""
    value = e["props"].get("reviewed_guidance")
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return FIRST_GUIDANCE_REVISION


def behind_guidance(e: dict) -> bool:
    """A reviewed Area last checked under an older guidance revision than the current one.
    An unreviewed Area is not behind: refresh reviews it anyway."""
    return e["type"] == "Area" and is_reviewed(e) and guidance_revision_of(e) < GUIDANCE_REVISION


def areas_behind_guidance(g: Graph) -> list[dict]:
    """Each reviewed Area behind the current guidance revision, with the revision it was
    checked under, sorted by id."""
    return [{"id": eid, "reviewed_guidance": guidance_revision_of(e)}
            for eid, e in sorted(g.entities.items()) if behind_guidance(e)]


def guidance_findings(g: Graph) -> list[str]:
    """A warning for each reviewed Area checked under an older guidance revision."""
    return [f"{a['id']}: checked under guidance revision {a['reviewed_guidance']}, current is "
            f"{GUIDANCE_REVISION}; refresh re-checks it" for a in areas_behind_guidance(g)]


def coverage_findings(schema: dict, g: Graph, questions: list[dict]) -> tuple[list[str], list[str]]:
    errors, warnings = _question_findings(g, questions)
    warnings += _orphan_findings(schema, g)
    warnings += _uncovered_findings(g, questions)
    warnings += guidance_findings(g)
    return errors, warnings


# ---------------------------------------------------------------- lints (warnings only)

def norm_term(value) -> str | None:
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


def _entity_terms(e: dict, props: set[str]) -> list[str]:
    """The normalized, de-duplicated names and aliases of one entity, in NAME_PROPS order,
    from the name properties its type declares."""
    terms: list[str] = []
    for key in NAME_PROPS:
        if key not in props:
            continue
        for t in _text_values(e["props"].get(key)):
            n = norm_term(t)
            if n and n not in terms:
                terms.append(n)
    return terms


def _avoided_terms(e: dict, props: set[str]) -> list[str]:
    """The normalized terms in one entity's `avoid` list, when its type declares one."""
    if "avoid" not in props or not isinstance(e["props"].get("avoid"), list):
        return []
    return [n for n in (norm_term(t) for t in e["props"]["avoid"]) if n]


def vocabulary_findings(schema: dict, g: Graph) -> list[str]:
    """One term should mean one thing. Warns when a term (trimmed, case-insensitive) is the
    name or an alias of two entities, or is one entity's name or alias and sits in another's
    `avoid` list. Only types that declare `aliases` or `avoid` take part."""
    declared: dict[str, set[str]] = {}
    named: dict[str, list[str]] = {}
    avoided: list[tuple[str, str]] = []
    for eid, e in sorted(g.entities.items()):
        if e["type"] not in declared:
            declared[e["type"]] = set(_type_pdefs(schema, e["type"]))
        props = declared[e["type"]]
        if not props & {"aliases", "avoid"}:
            continue
        for n in _entity_terms(e, props):
            named.setdefault(n, []).append(eid)
        avoided += [(n, eid) for n in _avoided_terms(e, props)]
    warnings = []
    for term, ids in sorted(named.items()):
        if len(ids) > 1:
            warnings.append(f"vocabulary: {term!r} is the name or an alias of {', '.join(ids)}; "
                            "one term should mean one thing (merge them, or rename one)")
    for term, eid in avoided:
        for owner in named.get(term, []):
            if owner != eid:
                warnings.append(f"vocabulary: {term!r} is a name or alias of {owner} but is in {eid}'s avoid "
                                "list (if it means something else there, move it to distinct_from)")
    return warnings


# The code-in-text lint. Each pattern is conservative: it should fire on code that leaked
# into prose and stay quiet on ordinary product words. A snippet is reported when it is:
#   url    http:// or https:// and what follows up to whitespace
#   path   a slash-separated token with no spaces that either starts with `/` (2+ segments),
#          `./` or `~/`, or has 2+ segments of which one holds an underscore, ends in a dot
#          and a CODE_EXTENSIONS entry, or is lowerCamel as below (src/order.ts,
#          app_config/main, src/orderStore/x, /usr/local/bin, ./build); not and/or,
#          on/off/unknown, iOS/iPadOS/macOS, Settings/General/About, v1.2/v1.3, 1/2/2026
#   file   a stem then a dot and one of CODE_EXTENSIONS (lowercase), where the stem is 3+
#          characters or holds `_` or `-`, and is not a capitalised word before `.js`
#          (Info.plist, README.md, main.swift, app_config.json); not Node.js, Next.js, no.go
#   scope  `::` between word characters (Foo::bar)
#   call   an identifier immediately followed by `()` (start(), fetchDevices())
#   camel  lowerCamel whose first segment is 3+ lowercase letters and which has a hump of
#          an uppercase then a lowercase letter (deviceName, fetchAll); not iPhone, eBay,
#          macOS, tvOS
# There is no PascalCase pattern: a type name (OrderLineItem) cannot be told from a product
# name (MacBookPro, PayPal) by its shape.
# A snippet equal (case-insensitively) to an entry of the schema's `text_lint_allow` is skipped.
# Every pattern is anchored to the start of a token, so a long run of word characters costs
# linear time.
CODE_EXTENSIONS = ("swift", "py", "ts", "tsx", "js", "jsx", "json", "yml", "yaml", "rb", "go", "rs", "java",
                   "kt", "cs", "sql", "sh", "md", "html", "css", "plist")
EXT_ALT = "|".join(CODE_EXTENSIONS)
CAMEL_RE = re.compile(r"\b[a-z]{3,}[A-Z][A-Za-z0-9]*\b")
HUMP_RE = re.compile(r"[A-Z][a-z]")
CODE_EXT_END_RE = re.compile(r"\.(?:" + EXT_ALT + r")$")
STEM_SEP_RE = re.compile(r"[_-]")
CAPITALISED_RE = re.compile(r"[A-Z][a-z]+")
TEXT_LINT_PATTERNS = [
    ("url", re.compile(r"https?://[^\s]+")),
    ("path", re.compile(r"(?<![\w/.:~-])(?:(?:~/|\./|/)[\w.-]+(?:/[\w.-]+)*|[\w.-]+(?:/[\w.-]+)+)/?")),
    ("file", re.compile(r"(?<![\w/.-])(\w[\w.-]*)\.(" + EXT_ALT + r")(?![\w-]|\.\w)")),
    ("scope", re.compile(r"(?<!\w)\w+(?:::\w+)+")),
    ("call", re.compile(r"\b[A-Za-z_]\w*\(\)")),
    ("camel", CAMEL_RE),
]


def is_camel(word: str) -> bool:
    return bool(CAMEL_RE.fullmatch(word)) and bool(HUMP_RE.search(word))


def code_like_path(snippet: str) -> bool:
    segs = [x for x in snippet.split("/") if x]
    if snippet.startswith(("./", "~/")):
        return bool(segs)
    if snippet.startswith("/"):
        return len(segs) >= 2
    if len(segs) < 2:
        return False
    return any("_" in x or CODE_EXT_END_RE.search(x) or is_camel(x) for x in segs)


@functools.lru_cache(maxsize=4096)
def code_snippets(text: str) -> tuple[tuple[str, str], ...]:
    """Every (kind, snippet) in a string that looks like code, by TEXT_LINT_PATTERNS. Cached:
    a write lints the same values before and after it."""
    found: list[tuple[str, str]] = []
    taken: list[tuple[int, int]] = []
    for kind, rx in TEXT_LINT_PATTERNS:
        for m in rx.finditer(text):
            snippet = m.group(0)
            if kind == "path":
                snippet = snippet.rstrip(".")
                if not code_like_path(snippet):
                    continue
            if kind == "file":
                stem, ext = m.group(1), m.group(2)
                if len(stem) < 3 and not STEM_SEP_RE.search(stem):
                    continue
                if ext == "js" and CAPITALISED_RE.fullmatch(stem):
                    continue
            if kind == "camel" and not is_camel(snippet):
                continue
            # A span already reported (a URL, a path) is not reported again by a later pattern.
            if any(a <= m.start() and m.end() <= b for a, b in taken):
                continue
            taken.append((m.start(), m.end()))
            found.append((kind, snippet))
    return tuple(found)


def lint_allow(schema: dict) -> set[str]:
    """The schema's `text_lint_allow` terms, trimmed and lowercased; a term listed there is
    never flagged by a free-text check."""
    allow = schema.get("text_lint_allow", [])
    return {a.strip().lower() for a in allow if isinstance(a, str)} if isinstance(allow, list) else set()


def free_texts(g: Graph):
    """Every free-text value in the graph as (where, owner, prop, text): each string property
    and string array item, on entities (owner is the entity id) and on link props (owner is
    None). Sorted, so warnings come out in a stable order."""
    for eid, e in sorted(g.entities.items()):
        for name, value in e["props"].items():
            for text in _text_values(value):
                yield eid, eid, name, text
    for key in sorted(g.edges):
        for name, value in g.edges[key]["props"].items():
            for text in _text_values(value):
                yield edge_label(*key), None, name, text


def text_lint_findings(schema: dict, g: Graph) -> list[str]:
    """Warnings for free-text values (string properties, string items of arrays, on entities
    and on link props) that look like code. See TEXT_LINT_PATTERNS."""
    allow = lint_allow(schema)
    warnings = []
    seen: set[tuple[str, str, str]] = set()
    for where, _, name, text in free_texts(g):
        for kind, snippet in code_snippets(text):
            if snippet.lower() in allow or (where, name, snippet) in seen:
                continue
            seen.add((where, name, snippet))
            warnings.append(f"{where}: '{name}' looks like code ({kind}: {snippet!r}); the map records "
                            "behavior in domain words (if it is a domain word, add it to text_lint_allow)")
    return warnings


# The listed-term checks: words the map keeps in a list, found again in free text. A Concept's
# `avoid` words are banned synonyms; an Actor's `aliases` are outside systems' product or
# vendor names. Each warns when such a term appears, as a whole word and case-insensitively,
# in another free-text value. The lists themselves (TERM_LIST_PROPS) are never searched, nor
# are review stamps. A term shorter than MIN_LISTED_TERM characters, or in text_lint_allow,
# is never flagged.
TERM_LIST_PROPS = ("aliases", "avoid", "distinct_from")
TERM_SKIP_PROPS = frozenset(TERM_LIST_PROPS + ("reviewed", "reviewed_commit", "reviewed_guidance"))
MIN_LISTED_TERM = 3
# The props of an Actor searched for its own aliases: naming itself by product elsewhere is fine.
ACTOR_OWN_TEXT_PROPS = ("name", "summary")


def term_key(text: str) -> str:
    """A term as compared: lowercased, inner whitespace collapsed to one space."""
    return " ".join(text.lower().split())


@functools.lru_cache(maxsize=64)
def terms_regex(keys: tuple[str, ...]) -> re.Pattern:
    """One pattern matching any of `keys` as a whole word, case-insensitively, longest first."""
    alts = [r"\s+".join(re.escape(w) for w in k.split()) for k in sorted(keys, key=lambda k: (-len(k), k))]
    return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)", re.IGNORECASE)


def listed_terms(schema: dict, g: Graph, prop: str, etype: str | None = None) -> dict[str, list[tuple[str, str]]]:
    """term key -> [(term as written, owning entity id)] for the string items of each entity's
    `prop` list (only entities of `etype`, when given, and only types that declare `prop`),
    leaving out short terms and those in text_lint_allow."""
    allow = lint_allow(schema)
    found: dict[str, list[tuple[str, str]]] = {}
    for eid, e in sorted(g.entities.items()):
        if (etype and e["type"] != etype) or prop not in _type_pdefs(schema, e["type"]):
            continue
        value = e["props"].get(prop)
        for t in _text_values(value) if isinstance(value, list) else []:
            key = term_key(t)
            if len(key) >= MIN_LISTED_TERM and key not in allow and (t.strip(), eid) not in found.get(key, []):
                found.setdefault(key, []).append((t.strip(), eid))
    return found


def enum_props(schema: dict) -> frozenset[str]:
    """The names of properties that take a fixed set of values (an `enum`) on any type, such as
    an Actor's `kind`: their values are the schema's words, not free text."""
    return frozenset(name for tdef in schema.get("types", {}).values() if isinstance(tdef, dict)
                     for name, pdef in tdef.get("properties", {}).items()
                     if isinstance(pdef, dict) and "enum" in pdef)


def term_mentions(schema: dict, g: Graph, terms: dict[str, list[tuple[str, str]]]):
    """Each (where, owner, prop, term key) where a listed term appears in free text, once per
    value. Skips the term lists, review stamps and enum values, and a name that is exactly the
    term (the vocabulary check reports that one)."""
    if not terms:
        return
    rx = terms_regex(tuple(sorted(terms)))
    skip = TERM_SKIP_PROPS | enum_props(schema)
    for where, owner, name, text in free_texts(g):
        if name in skip:
            continue
        keys = dict.fromkeys(term_key(m.group(0)) for m in rx.finditer(text))
        for key in keys:
            if not (name in NAME_PROPS and term_key(text) == key):
                yield where, owner, name, key


def avoided_word_findings(schema: dict, g: Graph) -> list[str]:
    """Warns when a word in a Concept's `avoid` list (a banned synonym) is used in free text."""
    terms = listed_terms(schema, g, "avoid")
    warnings = []
    for where, _, name, key in term_mentions(schema, g, terms):
        for word, cid in terms[key]:
            warnings.append(f"{where}: '{name}' uses {word!r}, which {cid} lists in avoid (a banned synonym); "
                            f"use {cid}'s name or an alias (if the word is right here, add it to text_lint_allow)")
    return warnings


def _without_role_words(g: Graph, terms: dict[str, list[tuple[str, str]]]) -> dict[str, list[tuple[str, str]]]:
    """Drops an alias that is a word of its own Actor's name, such as "Provider" on "Contact
    provider": it names the role, not a product, so finding it in text is no vendor leak."""
    kept: dict[str, list[tuple[str, str]]] = {}
    for key, owners in terms.items():
        rx = terms_regex((key,))
        rest = [(w, aid) for w, aid in owners if not rx.search(str(g.entities[aid]["props"].get("name", "")))]
        if rest:
            kept[key] = rest
    return kept


def outside_name_findings(schema: dict, g: Graph) -> list[str]:
    """Warns when an Actor's alias (an outside system's product or vendor name) appears in the
    free text of another entity or link, or in that Actor's own name or summary."""
    terms = _without_role_words(g, listed_terms(schema, g, "aliases", "Actor"))
    warnings = []
    for where, owner, name, key in term_mentions(schema, g, terms):
        for word, aid in terms[key]:
            if owner == aid and name not in ACTOR_OWN_TEXT_PROPS:
                continue
            warnings.append(f"{where}: '{name}' names {word!r}, an alias of {aid}; name an outside system by its "
                            "role, and keep product or vendor names in the Actor's aliases (if it is an approved "
                            "domain term, add it to text_lint_allow)")
    return warnings


# ---------------------------------------------------------------- validate

def _acyclic_children(g: Graph, node: str, rel: str):
    """The targets of node's `rel` edges, sorted, leaving out a self-link (check_link reports it)."""
    return iter(sorted(e["to"] for e in g.out_edges(node, rel) if e["to"] != node))


def acyclic_violations(g: Graph, rel: str) -> list[str]:
    """One pass over a relation: every edge that closes a cycle."""
    errors: list[str] = []
    color: dict[str, int] = {}  # 1 = on the stack, 2 = done
    nodes = sorted({k[0] for k in g.edges if k[1] == rel})
    for root in nodes:
        if color.get(root):
            continue
        color[root] = 1
        stack = [(root, _acyclic_children(g, root, rel))]
        while stack:
            node, children = stack[-1]
            nxt = next(children, None)
            if nxt is None:
                color[node] = 2
                stack.pop()
                continue
            state = color.get(nxt)
            if state == 1:
                errors.append(f"{edge_label(node, rel, nxt)}: closes a cycle in acyclic relation '{rel}'")
            elif state is None:
                color[nxt] = 1
                stack.append((nxt, _acyclic_children(g, nxt, rel)))
    return errors


def _schema_type_errors(schema: dict) -> list[str]:
    """Each type, and each of its property definitions, is an object with a known type."""
    errors: list[str] = []
    for t, tdef in schema["types"].items():
        if not isinstance(tdef, dict):
            errors.append(f"schema: type '{t}' must be an object, got {json_type(tdef)}")
            continue
        pdefs = tdef.get("properties", {})
        if not isinstance(pdefs, dict):
            errors.append(f"schema: {t} properties must be an object, got {json_type(pdefs)}")
            continue
        for p, pdef in pdefs.items():
            if not isinstance(pdef, dict):
                errors.append(f"schema: {t}.{p} must be an object, got {json_type(pdef)}")
            elif pdef.get("type") and pdef["type"] not in TYPE_CHECKS:
                errors.append(f"schema: {t}.{p} has unknown type '{pdef['type']}'")
    return errors


def _schema_relation_errors(schema: dict, r: str, rdef: dict) -> list[str]:
    """One relation names a known cardinality and known types, and its link property
    definitions are objects with a known type."""
    errors: list[str] = []
    if rdef.get("cardinality", "many_to_many") not in CARDINALITIES:
        errors.append(f"schema: relation '{r}' has unknown cardinality '{rdef.get('cardinality')}'")
    for side in ("from", "to"):
        for t in rdef.get(side, ["*"]):
            if t != "*" and t not in schema["types"]:
                errors.append(f"schema: relation '{r}' names unknown type '{t}' in '{side}'")
    lprops = rdef.get("properties", {})
    if not isinstance(lprops, dict):
        errors.append(f"schema: relation '{r}' properties must be an object")
        return errors
    for p, pdef in lprops.items():
        if not isinstance(pdef, dict):
            errors.append(f"schema: relation '{r}' property '{p}' must be an object")
        elif pdef.get("type") and pdef["type"] not in TYPE_CHECKS:
            errors.append(f"schema: relation '{r}' property '{p}' has unknown type '{pdef['type']}'")
    return errors


def validate_all(store: Store) -> tuple[list[str], list[str]]:
    schema = store.schema()
    g = store.load()
    errors = _schema_type_errors(schema)
    questions, cq_errors = parse_questions(schema)
    errors += cq_errors
    allow = schema.get("text_lint_allow")
    if allow is not None and not (isinstance(allow, list) and all(isinstance(a, str) for a in allow)):
        errors.append("schema: 'text_lint_allow' must be an array of strings")
    for r, rdef in schema["relations"].items():
        errors.extend(_schema_relation_errors(schema, r, rdef))
    for eid, e in sorted(g.entities.items()):
        errors.extend(check_props(schema, e["type"], e["props"], eid))
    for key in sorted(g.edges):
        # Cardinality skips the edge itself; cycles are found once per relation below.
        errors.extend(check_link(schema, g, *key, new=True, props=g.edges[key]["props"], cycles=False))
    for r, rdef in sorted(schema["relations"].items()):
        if rdef.get("acyclic"):
            errors.extend(acyclic_violations(g, r))
    cov_errors, warnings = coverage_findings(schema, g, questions)
    return errors + cov_errors, warnings + lint_findings(schema, g)


def lint_findings(schema: dict, g: Graph) -> list[str]:
    return (vocabulary_findings(schema, g) + text_lint_findings(schema, g) + avoided_word_findings(schema, g)
            + outside_name_findings(schema, g))


def graph_warnings(schema: dict, g: Graph, raw_questions) -> list[str]:
    """validate's warnings (coverage, open questions, vocabulary, code-like text) for a
    graph that may not be written yet, with the competency questions as they would be."""
    questions, _ = parse_questions({"competency_questions": raw_questions})
    _, warnings = coverage_findings(schema, g, questions)
    return warnings + lint_findings(schema, g)


# ---------------------------------------------------------------- reads

def entity_view(g: Graph, eid: str) -> dict:
    e = require_entity(g, eid)
    return {**e,
            "out": [{"rel": x["rel"], "to": x["to"], **({"props": x["props"]} if x["props"] else {})}
                    for x in g.out_edges(eid)],
            "in": [{"rel": x["rel"], "from": x["from"], **({"props": x["props"]} if x["props"] else {})}
                   for x in g.in_edges(eid)]}


def brief(e: dict) -> dict:
    p = e["props"]
    out = {"id": e["id"], "type": e["type"], "label": label_of(e)}
    if isinstance(p.get("summary"), str):
        out["summary"] = p["summary"]
    return out


def _first_match(e: dict, needle: str) -> str | None:
    """The first field that matches: the id, then each property in stored order."""
    fields = [("id", [e["id"]])] + [(k, _text_values(v)) for k, v in e["props"].items()]
    return next((k for k, vals in fields if any(needle in x.lower() for x in vals)), None)


def find(store: Store, etype, where, text) -> list[dict]:
    g = store.load()
    needle = text.lower() if text else None
    hits = []
    for e in g.entities.values():
        if etype and e["type"] != etype:
            continue
        if any(e["props"].get(k) != v for k, v in where.items()):
            continue
        matched = None
        if needle:
            matched = _first_match(e, needle)
            if matched is None:
                continue
        hits.append({**brief(e), "matched": matched} if needle else brief(e))
    return sorted(hits, key=lambda h: h["id"])


def neighbors(store: Store, eid: str, rel, direction: str, depth: int) -> dict:
    g = store.load()
    require_entity(g, eid)
    seen = {eid: 0}
    edges: dict[Key, dict] = {}
    queue = deque([eid])
    while queue:
        cur = queue.popleft()
        if seen[cur] >= depth:
            continue
        steps = []
        if direction in ("out", "both"):
            steps += [(x, x["to"]) for x in g.out_edges(cur, rel)]
        if direction in ("in", "both"):
            steps += [(x, x["from"]) for x in g.in_edges(cur, rel)]
        for edge, nxt in steps:
            edges.setdefault(edge_key(edge), edge)
            if nxt not in seen:
                seen[nxt] = seen[cur] + 1
                queue.append(nxt)
    nodes = [{**brief(g.entities[n]), "depth": d} for n, d in sorted(seen.items(), key=lambda x: (x[1], x[0]))
             if n in g.entities]
    return {"root": eid, "nodes": nodes,
            "edges": [{"from": e["from"], "rel": e["rel"], "to": e["to"], "props": e["props"]}
                      for e in edges.values()]}


def is_a_ancestors(g: Graph, starts: list[str], skip: set[str]) -> list[str]:
    """Every is_a ancestor of `starts`, nearest first (breadth-first, ties by id), leaving
    out ids in `skip`."""
    out, seen = [], set(skip) | set(starts)
    level = list(starts)
    while level:
        nxt = []
        for cur in level:
            for parent in sorted(e["to"] for e in g.out_edges(cur, "is_a")):
                if parent not in seen:
                    seen.add(parent)
                    nxt.append(parent)
        out += sorted(nxt)
        level = nxt
    return out


def _rule_concepts(g: Graph, eid: str) -> list[str]:
    """The concepts an entity changes or reads, by relation in RULE_CONCEPT_RELS order."""
    concepts: list[str] = []
    for rel in RULE_CONCEPT_RELS:
        concepts += [e["to"] for e in sorted(g.out_edges(eid, rel), key=lambda e: e["to"]) if e["to"] not in concepts]
    return concepts


def _touching_capabilities(g: Graph, eid: str) -> list[str]:
    """The ids of the entities that change or read `eid` (its capabilities), sorted by id."""
    return sorted({e["from"] for rel in RULE_CONCEPT_RELS for e in g.in_edges(eid, rel)})


def _part_of_chain(g: Graph, eid: str) -> list[str]:
    """The entity's part_of area, that area's, and so on (first parent by id; stops at a cycle)."""
    chain: list[str] = []
    seen, cur = {eid}, eid
    while True:
        parents = sorted(e["to"] for e in g.out_edges(cur, "part_of"))
        if not parents or parents[0] in seen:
            break
        cur = parents[0]
        seen.add(cur)
        chain.append(cur)
    return chain


def rules_for(store: Store, eid: str) -> list[dict]:
    """Every rule that applies to an entity: rules that constrain it directly or one of its
    is_a ancestors, rules on the concepts it changes or reads and on their is_a ancestors,
    rules on its part_of area and that area's ancestors, rules on the capabilities that
    change or read it, and rules on those capabilities' part_of areas and their ancestors.
    Each rule is listed once, under the nearest path (`via`: "direct", or the ancestor,
    concept, area or capability id the rule constrains), in this order: direct, the
    entity's ancestors, its concepts, their ancestors, its areas, the capabilities that
    change or read it (by id), then each of those capabilities' areas (capabilities by id,
    each one's areas nearest first)."""
    g = store.load()
    require_entity(g, eid)
    vias: list[tuple[str, str]] = [(eid, "direct")]
    vias += [(a, a) for a in is_a_ancestors(g, [eid], set())]
    concepts = _rule_concepts(g, eid)
    vias += [(c, c) for c in concepts]
    vias += [(a, a) for a in is_a_ancestors(g, concepts, {eid})]
    vias += [(a, a) for a in _part_of_chain(g, eid)]
    capabilities = _touching_capabilities(g, eid)
    vias += [(c, c) for c in capabilities]
    vias += [(a, a) for c in capabilities for a in _part_of_chain(g, c)]
    out, listed = [], set()
    for target, via in vias:
        for edge in sorted(g.in_edges(target, "constrains"), key=lambda e: e["from"]):
            rid = edge["from"]
            if rid in listed or rid not in g.entities:
                continue
            listed.add(rid)
            props = g.entities[rid]["props"]
            out.append({"id": rid, "statement": props.get("statement", label_of(g.entities[rid])), "via": via})
    return out


def shortest_path(store: Store, src: str, dst: str, max_depth: int) -> list[dict] | None:
    g = store.load()
    for eid in (src, dst):
        require_entity(g, eid)
    prev: dict[str, tuple[str, dict, str] | None] = {src: None}
    queue = deque([(src, 0)])
    while queue:
        cur, d = queue.popleft()
        if cur == dst:
            break
        if d >= max_depth:
            continue
        for edge, nxt, direction in ([(x, x["to"], "out") for x in g.out_edges(cur)] +
                                     [(x, x["from"], "in") for x in g.in_edges(cur)]):
            if nxt not in prev:
                prev[nxt] = (cur, edge, direction)
                queue.append((nxt, d + 1))
    if dst not in prev:
        return None
    hops, cur = [], dst
    while (step := prev[cur]) is not None:
        before, edge, direction = step
        hops.append({"from": edge["from"], "rel": edge["rel"], "to": edge["to"], "walked": direction})
        cur = before
    return list(reversed(hops))


def _summary_question_lines(questions: list[dict]) -> list[str]:
    """The "Questions this map answers" section, or nothing when there are none."""
    if not questions:
        return []
    lines = ["## Questions this map answers"]
    for q in questions:
        ids = f" ({', '.join(q['answered_by'])})" if q["answered_by"] and q["status"] != "out_of_scope" else ""
        lines.append(f"- {question_marker(q)} {q['question']}{ids}")
        if q["expected"]:
            lines.append(f"  Expected: {q['expected']}")
    lines.append("")
    return lines


# What summary appends to a capability's line for each `availability`; nothing when available or unset.
AVAILABILITY_MARKERS = {"stubbed": " [stubbed]", "built_not_reachable": " [built, not reachable]",
                        "planned": " [planned]"}


def availability_marker(e: dict) -> str:
    value = e["props"].get("availability")
    return AVAILABILITY_MARKERS.get(value, "") if isinstance(value, str) else ""


# How many characters of a commit id summary shows.
SHORT_COMMIT = 7


def review_marker(e: dict) -> str:
    """What summary appends to an entity's line for its review: " (reviewed DATE at COMMIT)",
    with only the parts it holds, the commit shortened; nothing when it holds neither."""
    date, commit = e["props"].get("reviewed"), e["props"].get("reviewed_commit")
    parts = []
    if isinstance(date, str) and date.strip():
        parts.append(date.strip())
    if isinstance(commit, str) and commit.strip():
        parts.append("at " + commit.strip()[:SHORT_COMMIT])
    return f" (reviewed {' '.join(parts)})" if parts else ""


def guidance_marker(e: dict) -> str:
    """What summary appends to a reviewed Area's line when it was checked under an older
    guidance revision: " [guidance 1 < 2]"; nothing otherwise."""
    return f" [guidance {guidance_revision_of(e)} < {GUIDANCE_REVISION}]" if behind_guidance(e) else ""


def _text_list(value) -> list[str]:
    """The non-empty strings in a list property; nothing when it is not a list."""
    return [x for x in value if isinstance(x, str) and x.strip()] if isinstance(value, list) else []


def _concept_detail(e: dict) -> str:
    """A Concept's text in summary: its definition, then " (aliases: a, b; avoid: c)" with
    only the lists it holds."""
    p = e["props"]
    out = p["definition"] if isinstance(p.get("definition"), str) else ""
    extras = [f"{key}: {', '.join(vals)}" for key in ("aliases", "avoid") if (vals := _text_list(p.get(key)))]
    return out + (f" ({'; '.join(extras)})" if extras else "")


def _entity_detail(e: dict) -> str:
    """The text summary prints after an entity's label: a Rule's statement, a Concept's
    definition and names, otherwise its summary; empty when it has none."""
    p = e["props"]
    if e["type"] == "Concept":
        return _concept_detail(e)
    if e["type"] == "Rule" and isinstance(p.get("statement"), str) and p["statement"] != label_of(e):
        return p["statement"]
    return brief(e).get("summary", "")


def _summary_types(schema: dict) -> list[str]:
    """The types summary lists: summary_types, with Concept added after Actor (or before
    Capability, or at the end) when the schema defines it and summary_types leaves it out."""
    types = list(schema.get("summary_types", []))
    if "Concept" in types or "Concept" not in schema.get("types", {}):
        return types
    if "Actor" in types:
        types.insert(types.index("Actor") + 1, "Concept")
    elif "Capability" in types:
        types.insert(types.index("Capability"), "Concept")
    else:
        types.append("Concept")
    return types


def _summary_type_lines(schema: dict, g: Graph, limit: int) -> list[str]:
    """A section listing up to `limit` entities for each summary type that has any."""
    lines: list[str] = []
    for t in _summary_types(schema):
        items = sorted((e for e in g.entities.values() if e["type"] == t), key=lambda e: e["id"])
        if not items:
            continue
        plural = t[:-1] + "ies" if t.endswith("y") and t[-2:-1] not in "aeiou" else t + "s"
        lines += ["", f"## {plural}"]
        for e in items[:limit]:
            detail = _entity_detail(e)
            lines.append(f"- `{e['id']}` {label_of(e)}" + (f": {detail}" if detail else "")
                         + availability_marker(e) + review_marker(e) + guidance_marker(e))
        if len(items) > limit:
            lines.append(f"- … {len(items) - limit} more (`find --type {t}`)")
    return lines


def summary_text(store: Store, limit: int) -> str:
    schema = store.schema()
    g = store.load()
    counts: dict[str, int] = {}
    for e in g.entities.values():
        counts[e["type"]] = counts.get(e["type"], 0) + 1
    lines = [f"# Ontology: {store.repo_root.name}", "",
             f"{len(g.entities)} entities, {len(g.edges)} relations. Store: {store.dir}", ""]
    questions, _ = parse_questions(schema)
    lines += _summary_question_lines(questions)
    if not g.entities:
        lines.append("The graph is empty. Run the setup wizard to seed it.")
        return "\n".join(lines)
    lines.append("## Entities by type")
    for t in sorted(counts, key=lambda t: (-counts[t], t)):
        desc = schema["types"].get(t, {}).get("description", "")
        lines.append(f"- {t}: {counts[t]}" + (f" ({desc})" if desc else ""))
    lines += _summary_type_lines(schema, g, limit)
    return "\n".join(lines)


# ---------------------------------------------------------------- init

def template_path(name: str) -> Path:
    for d in TEMPLATE_DIRS:
        p = d / f"schema.{name}.json"
        if p.exists():
            return p
    names = sorted({p.name[len("schema."):-len(".json")] for d in TEMPLATE_DIRS if d.exists()
                    for p in d.glob("schema.*.json")})
    raise UsageError(f"unknown template '{name}' (available: {', '.join(names) or 'none'})")


def init(store: Store, template: str, shared: bool, force: bool) -> dict:
    src = template_path(template)
    store.dir.mkdir(parents=True, exist_ok=True)
    backed_up = None
    if store.schema_path.exists():
        if not force:
            raise UsageError(f"{store.schema_path} exists; pass --force to replace it (a .bak is kept)")
        backed_up = str(store.schema_path) + ".bak"
        shutil.copy2(store.schema_path, backed_up)
    shutil.copy2(src, store.schema_path)
    ignore = store.dir / ".gitignore"
    if shared:
        ignore.write_text(".lock\n*.bak\n*.tmp\nseed.jsonl\n", encoding="utf-8")
    else:
        ignore.write_text("# Local-only ontology: nothing in this directory is committed.\n*\n", encoding="utf-8")
    store.graph_path.touch()
    return {"initialized": str(store.dir), "template": template, "shared": shared,
            "schema_backup": backed_up}


def _upgrade_template(name) -> dict | None:
    """The parsed template a store's schema.json names, or None when there is no usable one."""
    tpl = None
    if isinstance(name, str) and name and name != "empty":
        try:
            tpl = json.loads(template_path(name).read_text(encoding="utf-8"))
        except (UsageError, json.JSONDecodeError):
            tpl = None
    return tpl if isinstance(tpl, dict) else None


def _add_type_properties(cur, tdef) -> list[str]:
    """Add the template's properties an existing type lacks; returns their names."""
    if not isinstance(cur, dict) or not isinstance(tdef, dict):
        return []
    cur_props = cur.setdefault("properties", {})
    if not isinstance(cur_props, dict):
        return []
    new: list[str] = []
    for p, pdef in (tdef.get("properties") or {}).items():
        if p not in cur_props:
            cur_props[p] = copy.deepcopy(pdef)
            new.append(p)
    return new


def _add_relation_link_props(r: str, cur, rdef) -> list[str]:
    """Add the template's link properties an existing relation lacks; returns their names."""
    if not isinstance(cur, dict) or not isinstance(rdef, dict) or not rdef.get("properties"):
        return []
    # A relation with no `properties` key falls back to LEGACY_LINK_PROPS; adding the
    # key would close it, so start from what it accepts today.
    # A legacy relation that accepts nothing stays closed.
    cur_props = cur.get("properties") if "properties" in cur else copy.deepcopy(relation_props(r, cur))
    if not isinstance(cur_props, dict) or ("properties" not in cur and not cur_props):
        return []
    missing = [p for p in rdef["properties"] if p not in cur_props]
    if missing:
        for p in missing:
            cur_props[p] = copy.deepcopy(rdef["properties"][p])
        cur["properties"] = cur_props
    return missing


def _add_template_section(current: dict, section, skip: set[str], added_names: list[str],
                          added_props: dict, add_props: Callable[[str, object, object], list[str]]) -> None:
    """Copy the template section's (types' or relations') entries `current` lacks, listing
    them in added_names; for the ones it has, add_props adds the missing properties, which are
    listed under added_props by name."""
    for name, tdef in (section or {}).items():
        if name in skip:
            continue
        if name not in current:
            current[name] = copy.deepcopy(tdef)
            added_names.append(name)
            continue
        new = add_props(name, current[name], tdef)
        if new:
            added_props[name] = new


def _extend_enum(cur_pdef, tpl_pdef) -> list:
    """Append, in template order, the values a template enum adds when it is a strict
    superset of the store's; returns them. Existing values are never removed or reordered."""
    if not isinstance(cur_pdef, dict) or not isinstance(tpl_pdef, dict):
        return []
    cur, tpl = cur_pdef.get("enum"), tpl_pdef.get("enum")
    if not isinstance(cur, list) or not isinstance(tpl, list) or not all(v in tpl for v in cur):
        return []
    new = [v for v in tpl if v not in cur]
    cur.extend(new)
    return new


def _extend_type_enums(types: dict, tpl_types, skip: set[str], added: dict) -> None:
    """For each existing property of an existing type, extend its enum to the template's
    when the template's is a strict superset; listed under added as "Type.prop"."""
    for t, tdef in (tpl_types or {}).items():
        cur = types.get(t)
        if t in skip or not isinstance(cur, dict) or not isinstance(cur.get("properties"), dict):
            continue
        tpl_props = tdef.get("properties") if isinstance(tdef, dict) else None
        for p, pdef in (tpl_props or {}).items():
            new = _extend_enum(cur["properties"].get(p), pdef)
            if new:
                added[f"{t}.{p}"] = new


def _add_template_summary_types(raw: dict, tpl: dict, skip: set[str], added: dict) -> None:
    summary = raw.get("summary_types")
    if isinstance(tpl.get("summary_types"), list) and (summary is None or isinstance(summary, list)):
        summary = list(summary or [])
        for t in tpl["summary_types"]:
            if t not in summary and t not in skip:
                summary.append(t)
                added["summary_types"].append(t)
        if added["summary_types"]:
            raw["summary_types"] = summary


def upgrade_schema(store: Store, apply: bool, exclude: list[str] | None = None) -> dict:
    """Add what the store's template now declares and its schema.json lacks: types,
    properties of existing types, relations, link properties of existing relations,
    summary_types entries, and enum values when the template's enum is a strict superset of
    an existing property's. Strictly additive: nothing existing is removed, renamed,
    reordered or otherwise changed, and competency questions and every user addition are
    left alone. Types and relations named in `exclude` (and their properties, enum values
    and summary_types entries) are skipped, for a store that dropped them on purpose."""
    skip = set(exclude or [])
    added: dict = {"types": [], "properties": {}, "relations": [], "relation_properties": {}, "summary_types": [],
                   "enum_values": {}}
    with store.lock():
        raw = store.raw_schema()
        name = raw.get("template")
        tpl = _upgrade_template(name)
        if tpl is None:
            return {"template": name, "added": added, "applied": False,
                    "note": "no known template to upgrade from; nothing to do"}
        types = raw.setdefault("types", {})
        relations = raw.setdefault("relations", {})
        _add_template_section(types, tpl.get("types"), skip, added["types"], added["properties"],
                              lambda _name, cur, tdef: _add_type_properties(cur, tdef))
        _extend_type_enums(types, tpl.get("types"), skip, added["enum_values"])
        _add_template_section(relations, tpl.get("relations"), skip, added["relations"],
                              added["relation_properties"], _add_relation_link_props)
        _add_template_summary_types(raw, tpl, skip, added)
        changed = any(added.values())
        if not apply or not changed:
            return {"template": name, "added": added, "applied": False}
        store.write_schema(raw)
    errors, _ = validate_all(store)
    return {"template": name, "added": added, "applied": True, "valid": not errors, "errors": errors}


def status(store: Store) -> dict:
    if not store.exists():
        return {"exists": False, "dir": str(store.dir), "repo_root": str(store.repo_root)}
    g = store.load()
    schema = store.schema()
    ignore = store.dir / ".gitignore"
    shared = not (ignore.exists() and any(line.strip() == "*" for line in ignore.read_text(encoding="utf-8").splitlines()))
    cq = schema.get("competency_questions", []) or []
    return {"exists": True, "dir": str(store.dir), "repo_root": str(store.repo_root), "shared": shared,
            "entities": len(g.entities), "relations": len(g.edges), "records": store.log_records,
            "types": sorted(schema["types"]),
            "competency_questions": len(cq) if isinstance(cq, list) else 0,
            "guidance_revision": GUIDANCE_REVISION, "areas_behind_guidance": areas_behind_guidance(g)}


def graph_backups(store: Store) -> list[Path]:
    """Timestamped graph backups, oldest first."""
    found = []
    for p in store.dir.glob("graph.jsonl.*.bak"):
        m = BACKUP_RE.match(p.name)
        if m:
            found.append(((m.group(1), int(m.group(2) or 0)), p))
    return [p for _, p in sorted(found)]


def new_backup_path(store: Store) -> Path:
    # Several backups in one second get a counter past the highest left for that second,
    # so a name freed by pruning is never reused out of order.
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    used = [int(m.group(2) or 0) for p in store.dir.glob(f"graph.jsonl.{stamp}*.bak")
            if (m := BACKUP_RE.match(p.name)) and m.group(1) == stamp]
    if not used:
        return store.dir / f"graph.jsonl.{stamp}.bak"
    return store.dir / f"graph.jsonl.{stamp}-{max(used) + 1}.bak"


def compact(store: Store) -> dict:
    """Rewrite the log as a snapshot that keeps every entity's created/updated and every
    link's latest timestamp, after copying the old log to a timestamped backup."""
    store.require()
    with store.lock():
        g = store.load()
        backup = new_backup_path(store)
        if store.graph_path.exists():
            shutil.copy2(store.graph_path, backup)
        else:
            backup.touch()
        stamp = now()
        records = [{"op": "add", "entity": e, "ts": e.get("updated") or e.get("created") or stamp}
                   for _, e in sorted(g.entities.items())]
        records += [{"op": "link", "from": e["from"], "rel": e["rel"], "to": e["to"], "props": e["props"],
                     "ts": e.get("ts") or stamp} for _, e in sorted(g.edges.items())]
        tmp = store.graph_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(r, sort_keys=True) + "\n" for r in records))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, store.graph_path)
        fsync_dir(store.dir)
        backups = graph_backups(store)
        pruned = backups[:-BACKUPS_KEPT] if len(backups) > BACKUPS_KEPT else []
        for p in pruned:
            p.unlink()
    return {"compacted": len(records), "backup": str(backup), "backups_pruned": [str(p) for p in pruned]}


# ---------------------------------------------------------------- cli

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ontology.py", description=__doc__.split("\n\n")[0])
    p.add_argument("--dir", help="ontology directory (default: $ONTOLOGY_DIR or <git root>/.ontology)")
    p.add_argument("--compact", action="store_true", help="print JSON output on one line")
    # Also accept --compact after the subcommand; SUPPRESS keeps the global value otherwise.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--compact", action="store_true", default=argparse.SUPPRESS,
                        help="print JSON output on one line")
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name: str, help_text: str) -> argparse.ArgumentParser:
        return sub.add_parser(name, help=help_text, parents=[common])

    s = cmd("init", "create the store from a schema template")
    s.add_argument("--template", default="application")
    s.add_argument("--shared", action="store_true", help="allow committing the graph (default: local-only)")
    s.add_argument("--force", action="store_true", help="replace an existing schema (keeps a .bak)")

    cmd("status", "does a store exist, and what is in it")
    cmd("types", "print the schema: types, properties, relations")

    s = cmd("summary", "markdown overview for an agent starting work")
    s.add_argument("--limit", type=int, default=25)

    s = cmd("add", "add an entity")
    s.add_argument("--type", required=True)
    s.add_argument("--props", default="{}")
    s.add_argument("--id")

    s = cmd("update", "change an entity's properties")
    s.add_argument("--id", required=True)
    s.add_argument("--set", default="{}")
    s.add_argument("--unset", default="", help="comma-separated property names")

    s = cmd("remove", "remove an entity and every relation touching it")
    s.add_argument("--id", required=True)

    for name in ("link", "unlink"):
        s = cmd(name, f"{name} two entities")
        s.add_argument("--from", dest="src", required=True)
        s.add_argument("--rel", required=True)
        s.add_argument("--to", dest="dst", required=True)
        if name == "link":
            s.add_argument("--props", default="{}")

    s = cmd("rename", "change an entity's id; every relation touching it follows")
    s.add_argument("--id", required=True)
    s.add_argument("--to", dest="new_id", required=True)

    s = cmd("merge", "fold a duplicate entity into another of the same type")
    s.add_argument("--from", dest="src", required=True, help="the duplicate, removed afterwards")
    s.add_argument("--into", dest="keep", required=True, help="the entity that stays")
    s.add_argument("--force", action="store_true",
                   help="drop the duplicate's conflicting properties and relation props instead of refusing")

    s = cmd("apply", "apply a JSONL batch of ops atomically")
    s.add_argument("--file", required=True, help="path, or - for stdin")
    s.add_argument("--dry-run", action="store_true")

    s = cmd("get", "one entity with its relations")
    s.add_argument("--id", required=True)

    s = cmd("find", "search entities")
    s.add_argument("--type")
    s.add_argument("--where", default="{}", help="exact-match properties as JSON")
    s.add_argument("--text", help="case-insensitive substring over id and string properties")

    s = cmd("neighbors", "walk relations out from an entity")
    s.add_argument("--id", required=True)
    s.add_argument("--rel")
    s.add_argument("--direction", "--dir", dest="direction", choices=["out", "in", "both"], default="both",
                   help="which edges to walk (--dir is the older spelling)")
    s.add_argument("--depth", type=int, default=1)

    s = cmd("path", "shortest relation path between two entities")
    s.add_argument("--from", dest="src", required=True)
    s.add_argument("--to", dest="dst", required=True)
    s.add_argument("--max-depth", type=int, default=6)

    s = cmd("rules", "every rule that applies to an entity, directly or through what it touches")
    s.add_argument("--id", required=True)

    s = cmd("questions", "list or edit the competency questions in schema.json")
    qsub = s.add_subparsers(dest="qcmd", required=True)
    qsub.add_parser("list", help="numbered questions with status, answered_by and expected", parents=[common])
    statuses = list(CQ_STATUSES)
    for name in ("add", "update"):
        q = qsub.add_parser(name, help=f"{name} a question", parents=[common])
        if name == "update":
            q.add_argument("--n", type=int, required=True, help="question number from `questions list`")
        q.add_argument("--text", required=name == "add", help="the question")
        q.add_argument("--answered-by", help="comma-separated ids of the entities that answer it (\"\" clears)")
        q.add_argument("--expected", help="the answer the map should give, in one to three sentences (\"\" clears)")
        q.add_argument("--status", choices=statuses + (["open"] if name == "update" else []),
                       help="out_of_scope, answered, or (update) open to clear it")
    q = qsub.add_parser("remove", help="remove a question", parents=[common])
    q.add_argument("--n", type=int, required=True, help="question number from `questions list`")

    cmd("validate", "re-check the whole graph against the schema")

    s = cmd("upgrade-schema", "add what the store's template gained since init (additive only)")
    s.add_argument("--apply", action="store_true", help="write the additions (default: show them only)")
    s.add_argument("--exclude", default="",
                   help="comma-separated type or relation names to leave out, e.g. one removed on purpose")

    cmd("compact", f"rewrite the log as a snapshot (keeps {BACKUPS_KEPT} timestamped backups)")
    return p


def read_ops(path: str) -> list:
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise UsageError(f"cannot read {path}: {e.strerror}") from None
    ops = []
    for n, line in enumerate(text.splitlines(), 1):
        if line.strip():
            try:
                ops.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise UsageError(f"{path}:{n}: not valid JSON ({e})") from None
    return ops


def _cmd_types(store: Store, _args: argparse.Namespace) -> dict:
    schema = store.schema()
    return {"types": schema["types"], "relations": schema["relations"]}


def _cmd_update(store: Store, args: argparse.Namespace) -> dict:
    op = {"op": "update", "id": args.id, "set": parse_json(args.set, "--set"),
          "unset": [k for k in args.unset.split(",") if k]}
    return apply_ops(store, [op])


def _cmd_path(store: Store, args: argparse.Namespace) -> list[dict]:
    hops = shortest_path(store, args.src, args.dst, args.max_depth)
    if hops is None:
        raise OntologyError(f"no path from {args.src} to {args.dst} within {args.max_depth} hops")
    return hops


def _cmd_questions(store: Store, args: argparse.Namespace) -> dict | list[dict]:
    if args.qcmd == "list":
        return questions_list(store)
    if args.qcmd == "remove":
        return questions_write(store, args.n, None, None, None, None, remove=True)
    return questions_write(store, getattr(args, "n", None), args.text, args.answered_by,
                           args.expected, args.status)


# Each command's handler returns the value `run` prints. `summary` (plain text) and
# `validate` (sets the exit code) are handled in `run` itself.
_COMMANDS = {
    "init": lambda store, args: init(store, args.template, args.shared, args.force),
    "status": lambda store, args: status(store),
    "types": _cmd_types,
    "add": lambda store, args: apply_ops(store, [{"op": "add", "type": args.type, "id": args.id,
                                                  "props": parse_json(args.props, "--props")}]),
    "update": _cmd_update,
    "remove": lambda store, args: apply_ops(store, [{"op": "remove", "id": args.id}]),
    "link": lambda store, args: apply_ops(store, [{"op": "link", "from": args.src, "rel": args.rel,
                                                   "to": args.dst,
                                                   "props": parse_json(args.props, "--props")}]),
    "unlink": lambda store, args: apply_ops(store, [{"op": "unlink", "from": args.src, "rel": args.rel,
                                                     "to": args.dst}]),
    "rename": lambda store, args: apply_ops(store, [{"op": "rename", "id": args.id, "to": args.new_id}]),
    "merge": lambda store, args: apply_ops(store, [{"op": "merge", "from": args.src, "into": args.keep,
                                                    "force": args.force}]),
    "apply": lambda store, args: apply_ops(store, read_ops(args.file), args.dry_run),
    "get": lambda store, args: entity_view(store.load(), args.id),
    "find": lambda store, args: find(store, args.type, parse_json(args.where, "--where"), args.text),
    "neighbors": lambda store, args: neighbors(store, args.id, args.rel, args.direction, args.depth),
    "path": _cmd_path,
    "rules": lambda store, args: rules_for(store, args.id),
    "questions": _cmd_questions,
    "upgrade-schema": lambda store, args: upgrade_schema(store, args.apply, split_ids(args.exclude)),
    "compact": lambda store, args: compact(store),
}

# Query commands, which need an existing store (`store.require()`) before they run.
_READ_COMMANDS = {"get", "find", "neighbors", "path", "rules"}


def run(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    one_line = bool(getattr(args, "compact", False))
    store = Store.locate(args.dir)
    c = args.cmd
    if c == "summary":
        print(summary_text(store, args.limit))
    elif c == "validate":
        errors, warnings = validate_all(store)
        emit({"valid": not errors, "errors": errors, "warnings": warnings}, one_line)
        return 1 if errors else 0
    elif c in _COMMANDS:
        if c in _READ_COMMANDS:
            store.require()
        emit(_COMMANDS[c](store, args), one_line)
    return 0


def main() -> int:
    try:
        return run(sys.argv[1:])
    except OntologyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    except UsageError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
