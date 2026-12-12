#!/usr/bin/env python3
"""Offline tests for ontology/scripts/ontology.py.

Each test builds a throwaway git repo under a temp dir and drives the CLI as a
subprocess, the way the skill does. No network; nothing outside the temp dir.

    python3 ontology/tests/test_ontology.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "ontology.py"
TEMPLATE = SCRIPT.parent.parent / "templates" / "schema.application.json"
GIT_ENV = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


class Repo:
    def __init__(self, use_git=True):
        self.root = Path(tempfile.mkdtemp(prefix="ontology-test-"))
        self.write("README.md", "fixture\n")
        if use_git:
            self.git("init", "-q")
            self.commit("init")

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True,
                       env={**os.environ, **GIT_ENV})

    def commit(self, msg):
        self.git("add", "-A", "--", "README.md")
        self.git("commit", "-qm", msg)

    def run(self, *args, stdin=None):
        env = {k: v for k, v in os.environ.items() if k != "ONTOLOGY_DIR"}
        return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=self.root, input=stdin,
                              capture_output=True, text=True, env=env, check=False)

    def ok(self, *args, stdin=None):
        r = self.run(*args, stdin=stdin)
        assert r.returncode == 0, f"{args} exited {r.returncode}: {r.stderr}"
        return json.loads(r.stdout) if r.stdout.lstrip().startswith(("{", "[")) else r.stdout

    def fails(self, *args, code=1, stdin=None):
        r = self.run(*args, stdin=stdin)
        assert r.returncode == code, f"{args} exited {r.returncode}, wanted {code}: {r.stdout}{r.stderr}"
        return r.stderr

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)


def seed(repo):
    repo.ok("init")
    repo.ok("add", "--type", "Area", "--props",
            '{"name":"Checkout","responsibility":"Turns a cart into a paid order"}')
    repo.ok("add", "--type", "Capability", "--props",
            '{"name":"Place order","summary":"A customer buys what is in their cart"}')
    repo.ok("add", "--type", "Concept", "--props", '{"name":"Order","definition":"A customer request to buy"}')
    repo.ok("link", "--from", "cap:place-order", "--rel", "part_of", "--to", "area:checkout")
    repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order")


def batch(*ops):
    return "\n".join(json.dumps(o) for o in ops)


def log_path(repo):
    return repo.root / ".ontology/graph.jsonl"


def schema_path(repo):
    return repo.root / ".ontology/schema.json"


def edit_schema(repo, fn):
    path = schema_path(repo)
    schema = json.loads(path.read_text(encoding="utf-8"))
    fn(schema)
    path.write_text(json.dumps(schema, ensure_ascii=False), encoding="utf-8")


def records_in_log(repo):
    """Every record in the log, with batch lines expanded."""
    out = []
    for line in log_path(repo).read_text().splitlines():
        r = json.loads(line)
        out += r["records"] if r["op"] == "batch" else [r]
    return out


def validate_out(repo):
    r = repo.run("validate")
    return r.returncode, json.loads(r.stdout)


class RepoFixture:
    """Mixin: each test gets a throwaway repo. Combine with unittest.TestCase."""
    use_git = True

    def setUp(self):
        self.repo = Repo(self.use_git)

    def tearDown(self):
        self.repo.cleanup()


_seeded: dict = {}  # "repo": the one seeded Repo, built on first use


def tearDownModule():
    if "repo" in _seeded:
        _seeded.pop("repo").cleanup()


class SeededFixture(RepoFixture):
    """Mixin: each test gets a throwaway repo holding a copy of one seeded store.

    The store holds no absolute paths, so seeding once per module and copying
    `.ontology` into each fresh repo gives the same state as `seed` per test.
    """

    def setUp(self):
        super().setUp()
        if "repo" not in _seeded:
            _seeded["repo"] = Repo()
            seed(_seeded["repo"])
        shutil.copytree(_seeded["repo"].root / ".ontology", self.repo.root / ".ontology")


class InitTests(RepoFixture, unittest.TestCase):
    def test_missing_store_is_usage_error(self):
        self.assertIn("setup wizard", self.repo.fails("summary", code=2))
        self.assertFalse(self.repo.ok("status")["exists"])

    def test_local_by_default_ignores_whole_dir(self):
        self.repo.ok("init")
        self.assertEqual((self.repo.root / ".ontology/.gitignore").read_text().splitlines()[-1], "*")
        self.assertFalse(self.repo.ok("status")["shared"])

    def test_shared_keeps_graph_committable(self):
        self.repo.ok("init", "--shared")
        self.assertTrue(self.repo.ok("status")["shared"])

    def test_reinit_needs_force_and_keeps_backup(self):
        self.repo.ok("init")
        self.repo.fails("init", "--template", "empty", code=2)
        out = self.repo.ok("init", "--template", "empty", "--force")
        self.assertTrue(Path(out["schema_backup"]).exists())
        self.assertEqual(self.repo.ok("status")["types"], [])

    def test_unknown_template(self):
        self.assertIn("application", self.repo.fails("init", "--template", "nope", code=2))


class WriteValidationTests(SeededFixture, unittest.TestCase):
    def test_readable_ids(self):
        ids = [e["id"] for e in self.repo.ok("find")]
        self.assertEqual(ids, ["area:checkout", "cap:place-order", "term:order"])

    def test_long_names_keep_full_slug(self):
        name = "Diagnostic log holds no account identifier network name or password"
        ops_text = "\n".join(json.dumps(o) for o in [
            {"op": "add", "type": "Rule", "props": {"name": name, "statement": "x"}},
            {"op": "link", "from": "rule:diagnostic-log-holds-no-account-identifier-network-name-or-password",
             "rel": "constrains", "to": "area:checkout"},
        ])
        self.assertEqual(self.repo.ok("apply", "--file", "-", stdin=ops_text)["written"], 2)

    def test_id_collision_rejected(self):
        self.assertIn("already exists", self.repo.fails(
            "add", "--type", "Area", "--props", '{"name":"checkout","responsibility":"x"}'))

    def test_unknown_type(self):
        self.assertIn("unknown type", self.repo.fails("add", "--type", "Widget", "--props", '{"name":"w"}'))

    def test_required_property(self):
        self.assertIn("missing required property 'responsibility'",
                      self.repo.fails("add", "--type", "Area", "--props", '{"name":"x"}'))

    def test_enum(self):
        self.assertIn("must be one of", self.repo.fails(
            "add", "--type", "Actor", "--props", '{"name":"x","kind":"spaceship"}'))

    def test_property_type(self):
        self.assertIn("must be a array", self.repo.fails(
            "add", "--type", "Concept", "--props", '{"name":"x","definition":"d","aliases":"y"}'))

    def test_secrets_forbidden(self):
        self.assertIn("forbidden", self.repo.fails(
            "add", "--type", "Actor", "--props", '{"name":"Payment provider","kind":"system","api_key":"x"}'))

    def test_implementation_detail_rejected(self):
        err = self.repo.fails("add", "--type", "Area", "--props",
                              '{"name":"Search","responsibility":"Find products","framework":"django"}')
        self.assertIn("'framework' is not defined for Area", err)
        self.assertIn("behavior, not implementation", err)

    def test_missing_op_fields_named(self):
        err = self.repo.fails("apply", "--file", "-", stdin=json.dumps({"op": "link", "from": "area:checkout"}))
        self.assertIn("missing or non-string field 'rel'", err)
        err = self.repo.fails("apply", "--file", "-", stdin=json.dumps({"op": "remove", "id": 7}))
        self.assertIn("missing or non-string field 'id'", err)

    def test_code_links_rejected(self):
        ops_text = json.dumps({"op": "add", "type": "Area", "sources": ["src/api"],
                            "props": {"name": "Search", "responsibility": "Find products"}})
        self.assertIn("'sources' is not accepted", self.repo.fails("apply", "--file", "-", stdin=ops_text))
        self.assertEqual(self.repo.run("add", "--type", "Area", "--props", "{}", "--source", "x").returncode, 2)

    def test_update_cannot_drop_required(self):
        self.assertIn("missing required", self.repo.fails("update", "--id", "area:checkout", "--unset", "responsibility"))

    def test_link_to_missing_entity(self):
        self.assertIn("does not exist", self.repo.fails(
            "link", "--from", "cap:place-order", "--rel", "part_of", "--to", "area:ghost"))

    def test_link_endpoint_types(self):
        self.assertIn("cannot end at a Concept", self.repo.fails(
            "link", "--from", "area:checkout", "--rel", "part_of", "--to", "term:order"))

    def test_unknown_relation(self):
        self.assertIn("unknown relation", self.repo.fails(
            "link", "--from", "area:checkout", "--rel", "loves", "--to", "term:order"))

    def test_cardinality_one_parent(self):
        self.repo.ok("add", "--type", "Area", "--props", '{"name":"Payments","responsibility":"Take money"}')
        self.assertIn("many_to_one allows one", self.repo.fails(
            "link", "--from", "cap:place-order", "--rel", "part_of", "--to", "area:payments"))

    def test_acyclic(self):
        self.repo.ok("add", "--type", "Area", "--props", '{"name":"Storefront","responsibility":"Selling"}')
        self.repo.ok("link", "--from", "area:checkout", "--rel", "part_of", "--to", "area:storefront")
        self.assertIn("cycle", self.repo.fails(
            "link", "--from", "area:storefront", "--rel", "part_of", "--to", "area:checkout"))
        self.repo.ok("add", "--type", "Decision", "--props", '{"title":"A","status":"accepted"}')
        self.repo.ok("add", "--type", "Decision", "--props", '{"title":"B","status":"accepted"}')
        self.repo.ok("link", "--from", "dec:b", "--rel", "supersedes", "--to", "dec:a")
        self.assertIn("cycle", self.repo.fails("link", "--from", "dec:a", "--rel", "supersedes", "--to", "dec:b"))

    def test_duplicate_link_is_noop(self):
        out = self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order")
        self.assertEqual(out["written"], 0)
        self.assertEqual(len(self.repo.ok("get", "--id", "cap:place-order")["out"]), 2)

    def test_remove_cascades_relations(self):
        out = self.repo.ok("remove", "--id", "cap:place-order")
        self.assertEqual(out["results"][0]["edges_removed"], 2)
        self.assertEqual(self.repo.ok("get", "--id", "area:checkout")["in"], [])
        self.assertTrue(self.repo.ok("validate")["valid"])


class BatchTests(RepoFixture, unittest.TestCase):
    def test_batch_is_atomic(self):
        self.repo.ok("init")
        ops_text = "\n".join(json.dumps(o) for o in [
            {"op": "add", "type": "Area", "props": {"name": "Checkout", "responsibility": "Sell"}},
            {"op": "add", "type": "Capability", "props": {"name": "Place order", "summary": "Buy"}},
            {"op": "link", "from": "cap:place-order", "rel": "part_of", "to": "area:checkout"},
            {"op": "link", "from": "cap:place-order", "rel": "changes", "to": "term:ghost"},
        ])
        err = self.repo.fails("apply", "--file", "-", stdin=ops_text)
        self.assertIn("op 4", err)
        self.assertIn("nothing written", err)
        self.assertEqual(self.repo.ok("status")["entities"], 0)
        good = "\n".join(ops_text.splitlines()[:3])
        self.assertEqual(self.repo.ok("apply", "--file", "-", "--dry-run", stdin=good)["written"], 0)
        self.assertEqual(self.repo.ok("status")["entities"], 0)
        self.assertEqual(self.repo.ok("apply", "--file", "-", stdin=good)["written"], 3)
        self.assertEqual(self.repo.ok("status")["relations"], 1)


class ReadTests(SeededFixture, unittest.TestCase):
    def test_find_text_and_where(self):
        self.assertEqual([e["id"] for e in self.repo.ok("find", "--text", "request to")], ["term:order"])
        self.assertEqual([e["id"] for e in self.repo.ok("find", "--where", '{"name":"Order"}')], ["term:order"])

    def test_neighbors_depth(self):
        one = self.repo.ok("neighbors", "--id", "area:checkout", "--depth", "1")
        two = self.repo.ok("neighbors", "--id", "area:checkout", "--depth", "2")
        self.assertEqual({n["id"] for n in one["nodes"]}, {"area:checkout", "cap:place-order"})
        self.assertEqual({n["id"] for n in two["nodes"]}, {"area:checkout", "cap:place-order", "term:order"})

    def test_path(self):
        hops = self.repo.ok("path", "--from", "term:order", "--to", "area:checkout")
        self.assertEqual([h["rel"] for h in hops], ["changes", "part_of"])
        self.repo.ok("add", "--type", "Actor", "--props", '{"name":"Island","kind":"person"}')
        self.repo.fails("path", "--from", "actor:island", "--to", "area:checkout")

    def test_summary_lists_components(self):
        text = self.repo.ok("summary")
        self.assertIn("`area:checkout` Checkout", text)
        self.assertIn("## Capabilities", text)
        self.assertIn("3 entities, 2 relations", text)

    def test_validate_catches_schema_drift(self):
        edit_schema(self.repo, lambda s: s["types"]["Concept"]["required"].append("states"))
        out = self.repo.run("validate")
        self.assertEqual(out.returncode, 1)
        self.assertIn("term:order", out.stdout)

    def test_compact_preserves_state(self):
        self.repo.ok("update", "--id", "area:checkout", "--set", '{"summary":"Where buying happens"}')
        self.repo.ok("unlink", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order")
        before = self.repo.ok("get", "--id", "area:checkout")
        self.repo.ok("compact")
        self.assertEqual(self.repo.ok("get", "--id", "area:checkout"), before)
        self.assertEqual(self.repo.ok("status")["relations"], 1)


class NoGitTests(RepoFixture, unittest.TestCase):
    use_git = False

    def test_works_without_git(self):
        seed(self.repo)
        self.assertEqual(Path(self.repo.ok("status")["dir"]).resolve(), (self.repo.root / ".ontology").resolve())
        self.assertEqual(self.repo.ok("status")["entities"], 3)


class LegacyLogTests(SeededFixture, unittest.TestCase):
    def test_old_code_links_are_dropped_on_read(self):
        log = log_path(self.repo)
        # Rewrite the log the old way, one record per line, with code links on the first add.
        records = records_in_log(self.repo)
        records[0]["entity"]["sources"] = ["src/api"]
        records[0]["entity"]["verified"] = {"fingerprint": "x"}
        log.write_text("".join(json.dumps(r) + "\n" for r in records))
        entity = self.repo.ok("get", "--id", "area:checkout")
        self.assertNotIn("sources", entity)
        self.repo.ok("compact")
        self.assertNotIn("sources", log.read_text())


class RenameTests(SeededFixture, unittest.TestCase):
    def test_edges_follow(self):
        out = self.repo.ok("rename", "--id", "term:order", "--to", "term:purchase")
        self.assertEqual(out["results"][0]["edges_rewritten"], 1)
        self.repo.fails("get", "--id", "term:order")
        self.assertEqual(self.repo.ok("get", "--id", "term:purchase")["in"],
                         [{"rel": "changes", "from": "cap:place-order"}])
        self.assertIn({"rel": "changes", "to": "term:purchase"},
                      self.repo.ok("get", "--id", "cap:place-order")["out"])
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_collision_and_missing_rejected(self):
        self.repo.ok("add", "--type", "Concept", "--props", '{"name":"Purchase","definition":"x"}')
        self.assertIn("already exists", self.repo.fails("rename", "--id", "term:order", "--to", "term:purchase"))
        self.assertIn("not found", self.repo.fails("rename", "--id", "term:ghost", "--to", "term:spirit"))

    def test_wrong_prefix_rejected(self):
        self.assertIn("must start with 'term:'",
                      self.repo.fails("rename", "--id", "term:order", "--to", "area:order"))
        self.assertIn("must start with", self.repo.fails("rename", "--id", "term:order", "--to", "term:"))

    def test_batch_links_to_new_id(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "rename", "id": "area:checkout", "to": "area:buying"},
            {"op": "add", "type": "Capability", "props": {"name": "Refund", "summary": "Money back"}},
            {"op": "link", "from": "cap:refund", "rel": "part_of", "to": "area:buying"}))
        self.assertEqual(len(self.repo.ok("get", "--id", "area:buying")["in"]), 2)

    def test_replay_and_compact(self):
        self.repo.ok("rename", "--id", "cap:place-order", "--to", "cap:buy")
        before = self.repo.ok("get", "--id", "cap:buy")
        self.repo.ok("compact")
        self.assertNotIn('"rename"', log_path(self.repo).read_text())
        after = self.repo.ok("get", "--id", "cap:buy")
        key = lambda e: json.dumps(e, sort_keys=True)
        for side in ("out", "in"):
            self.assertEqual(sorted(after.pop(side), key=key), sorted(before.pop(side), key=key))
        self.assertEqual(after, before)
        self.assertEqual(self.repo.ok("status")["relations"], 2)
        self.assertTrue(self.repo.ok("validate")["valid"])


class MergeTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Purchase", "definition": "A customer request to buy",
                                                        "aliases": ["Sale"]}},
            {"op": "add", "type": "Capability", "props": {"name": "Refund", "summary": "Money back"}},
            {"op": "link", "from": "cap:place-order", "rel": "changes", "to": "term:purchase"},
            {"op": "link", "from": "cap:refund", "rel": "changes", "to": "term:purchase",
             "props": {"to_state": "refunded"}},
            {"op": "link", "from": "term:purchase", "rel": "relates_to", "to": "term:order"}))

    def test_edges_moved_duplicates_and_self_loops_skipped(self):
        out = self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")
        r = out["results"][0]
        self.assertEqual((r["edges_moved"], r["edges_skipped"]), (1, 2))
        self.repo.fails("get", "--id", "term:purchase")
        order = self.repo.ok("get", "--id", "term:order")
        self.assertEqual(sorted((e["from"], e.get("props", {}).get("to_state")) for e in order["in"]),
                         [("cap:place-order", None), ("cap:refund", "refunded")])
        self.assertEqual(order["out"], [])
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_aliases_appended_without_duplicates(self):
        self.repo.ok("update", "--id", "term:order", "--set", '{"aliases":["Sale"]}')
        self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")
        self.assertEqual(self.repo.ok("get", "--id", "term:order")["props"]["aliases"], ["Sale", "Purchase"])

    def test_replays_after_compact(self):
        self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")
        before = self.repo.ok("get", "--id", "term:order")
        self.repo.ok("compact")
        self.assertEqual(self.repo.ok("get", "--id", "term:order"), before)

    def test_type_mismatch_and_missing_rejected(self):
        self.assertIn("types differ", self.repo.fails("merge", "--from", "cap:refund", "--into", "term:order"))
        self.assertIn("not found", self.repo.fails("merge", "--from", "term:ghost", "--into", "term:order"))
        self.assertIn("into itself", self.repo.fails("merge", "--from", "term:order", "--into", "term:order"))

    def test_atomic_on_violation(self):
        # Each capability has one parent area; merging two with different parents breaks that.
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Area", "props": {"name": "Payments", "responsibility": "Take money"}},
            {"op": "link", "from": "cap:refund", "rel": "part_of", "to": "area:payments"}))
        log = log_path(self.repo).read_text()
        err = self.repo.fails("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Event", "props": {"name": "Refund issued"}},
            {"op": "merge", "from": "cap:refund", "into": "cap:place-order"}))
        self.assertIn("many_to_one allows one", err)
        self.assertIn("nothing written", err)
        self.assertEqual(log_path(self.repo).read_text(), log)
        self.assertEqual(len(self.repo.ok("find", "--type", "Capability")), 2)


class StateTransitionTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","paid"]}')

    @staticmethod
    def link(state):
        return ("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order",
                "--props", json.dumps({"to_state": state}))

    def test_unknown_state_rejected(self):
        self.assertIn("is not a state of term:order", self.repo.fails(*self.link("shipped")))

    def test_known_state_accepted(self):
        self.assertEqual(self.repo.ok(*self.link("paid"))["written"], 1)

    def test_ignored_without_states(self):
        self.repo.ok("update", "--id", "term:order", "--unset", "states")
        self.assertEqual(self.repo.ok(*self.link("anything"))["written"], 1)

    def test_validate_catches_dropped_state(self):
        # `update` now refuses to drop a state in use, so simulate drift with a raw record.
        self.repo.ok(*self.link("paid"))
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write(json.dumps({"op": "update", "id": "term:order", "set": {"states": ["open"]},
                                "unset": [], "ts": "2026-01-01T00:00:00+00:00"}) + "\n")
        out = self.repo.run("validate")
        self.assertEqual(out.returncode, 1)
        self.assertIn("'paid' is not a state", out.stdout)


class CompetencyQuestionTests(SeededFixture, unittest.TestCase):
    def test_template_starts_empty(self):
        self.assertEqual(self.repo.ok("status")["competency_questions"], 0)
        self.assertNotIn("Questions this map answers", self.repo.ok("summary"))

    def test_summary_and_status(self):
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions",
                                                       ["What changes an order?", "Who can refund?"]))
        self.assertEqual(self.repo.ok("status")["competency_questions"], 2)
        text = self.repo.ok("summary")
        self.assertIn("## Questions this map answers\n- [open] What changes an order?\n- [open] Who can refund?", text)
        self.assertLess(text.index("3 entities"), text.index("## Questions"))
        self.assertLess(text.index("## Questions"), text.index("## Entities by type"))
        self.assertTrue(self.repo.ok("validate")["valid"])


class TemplateTests(unittest.TestCase):
    def test_typed_concept_relations(self):
        schema = json.loads(TEMPLATE.read_text())
        for rel in ("owns", "identified_by", "derived_from"):
            rdef = schema["relations"][rel]
            self.assertEqual((rdef["from"], rdef["to"], rdef["cardinality"]),
                             (["Concept"], ["Concept"], "many_to_many"))
        self.assertIn("fallback", schema["relations"]["relates_to"]["description"])
        self.assertEqual(schema["types"]["Area"]["properties"]["reviewed"]["type"], "string")
        self.assertEqual(schema["competency_questions"], [])
        self.assertTrue(all(t["additional_properties"] is False for t in schema["types"].values()))

    def test_link_props_declared_and_rules_summarized(self):
        schema = json.loads(TEMPLATE.read_text())
        declared = {r: sorted(d["properties"]) for r, d in schema["relations"].items() if d.get("properties")}
        self.assertEqual(declared, {"changes": ["from_state", "to_state"], "relates_to": ["kind", "note"]})
        rel = schema["relations"]
        # Step order is code, not behavior: involves is closed rather than left to the legacy fallback.
        self.assertEqual(rel["involves"]["properties"], {})
        self.assertNotIn("steps", schema["types"]["Process"]["properties"])
        for key in ("from_state", "to_state"):
            self.assertNotIn("type", rel["changes"]["properties"][key])
            self.assertIn("list", rel["changes"]["properties"][key]["description"])
        self.assertIn("Rule", schema["summary_types"])


def load_engine():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ontology_engine", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DurabilityTests(SeededFixture, unittest.TestCase):
    def test_batch_is_one_write_then_fsync(self):
        from unittest import mock
        engine = load_engine()
        store = engine.Store(self.repo.root / ".ontology")
        ops = [{"op": "add", "type": "Event", "props": {"name": f"E{i}"}} for i in range(3)]
        with mock.patch.object(engine.os, "write", wraps=os.write) as w, \
                mock.patch.object(engine.os, "fsync", wraps=os.fsync) as fs:
            self.assertEqual(engine.apply_ops(store, ops)["written"], 3)
        self.assertEqual(w.call_count, 1)
        self.assertEqual(fs.call_count, 1)
        self.assertEqual(self.repo.ok("status")["entities"], 6)

    def test_truncated_last_line_is_ignored_then_dropped(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write('{"op": "add", "entity": {"id": "evt:x", "ty')
        r = self.repo.run("status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("warning", r.stderr)
        self.assertIn("ignoring unreadable final record", r.stderr)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)
        self.assertEqual(json.loads(r.stdout)["entities"], 3)
        self.repo.ok("add", "--type", "Event", "--props", '{"name":"Paid"}')
        r = self.repo.run("validate")
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertEqual(self.repo.ok("status")["entities"], 4)

    def test_unparseable_complete_last_line_is_ignored(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write("not json at all\n")
        self.assertEqual(self.repo.ok("status")["entities"], 3)
        self.repo.ok("add", "--type", "Event", "--props", '{"name":"Paid"}')
        self.assertEqual(self.repo.run("status").stderr, "")

    def test_bad_middle_line_is_an_error(self):
        lines = log_path(self.repo).read_text().splitlines()
        lines.insert(1, '{"op": "add", "entity"')
        log_path(self.repo).write_text("\n".join(lines) + "\n")
        err = self.repo.fails("status", code=2)
        self.assertIn("graph.jsonl:2: unreadable record", err)
        self.assertNotIn("Traceback", err)

    def test_last_line_without_newline_is_kept(self):
        text = log_path(self.repo).read_text()
        log_path(self.repo).write_text(text.rstrip("\n"))
        self.repo.ok("add", "--type", "Event", "--props", '{"name":"Paid"}')
        self.assertEqual(self.repo.ok("status")["entities"], 4)
        self.assertEqual(self.repo.run("status").stderr, "")


class MergeConflictTests(SeededFixture, unittest.TestCase):
    def add_purchase(self, **props):
        self.repo.ok("add", "--type", "Concept", "--props",
                     json.dumps({"name": "Purchase", "definition": "A customer request to buy", **props}))

    def test_differing_non_string_prop_refused(self):
        self.add_purchase(states=["open"])
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","paid"]}')
        log = log_path(self.repo).read_text()
        err = self.repo.fails("merge", "--from", "term:purchase", "--into", "term:order")
        self.assertIn("refused", err)
        self.assertIn("property 'states'", err)
        self.assertIn("pass force", err)
        self.assertEqual(log_path(self.repo).read_text(), log)

    def test_differing_wording_merges_without_force(self):
        self.add_purchase(definition="Same as order")
        r = self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")["results"][0]
        self.assertFalse(r["forced"])
        self.assertEqual(r["overridden"], [{"prop": "definition", "dup_value": "Same as order"}])
        self.assertEqual(r["dropped_props"], {})
        self.assertEqual(self.repo.ok("get", "--id", "term:order")["props"]["definition"],
                         "A customer request to buy")
        self.repo.fails("get", "--id", "term:purchase")

    def test_wording_override_in_batch_but_non_string_still_blocks(self):
        self.add_purchase(definition="Other wording")
        self.repo.ok("add", "--type", "Rule", "--props", '{"name":"A","statement":"One","rationale":"X"}')
        self.repo.ok("add", "--type", "Rule", "--props", '{"name":"B","statement":"Two","rationale":"Y"}')
        r = self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "merge", "from": "term:purchase", "into": "term:order"},
            {"op": "merge", "from": "rule:b", "into": "rule:a"}))["results"]
        self.assertEqual(r[0]["overridden"], [{"prop": "definition", "dup_value": "Other wording"}])
        self.assertEqual(sorted(o["prop"] for o in r[1]["overridden"]), ["rationale", "statement"])
        # A string KEEP lacks still blocks: it would be lost, not reworded.
        self.repo.ok("add", "--type", "Rule", "--props", '{"name":"C","statement":"Three","rationale":"Why"}')
        self.repo.ok("add", "--type", "Rule", "--props", '{"name":"D","statement":"Four"}')
        self.assertIn("property 'rationale'", self.repo.fails(
            "apply", "--file", "-", stdin=batch({"op": "merge", "from": "rule:c", "into": "rule:d"})))

    def test_prop_keep_lacks_refused(self):
        self.add_purchase(states=["open"])
        self.assertIn("property 'states': term:purchase has ['open'], term:order has none",
                      self.repo.fails("merge", "--from", "term:purchase", "--into", "term:order"))

    def test_conflicting_edge_refused(self):
        self.add_purchase()
        self.repo.ok("update", "--id", "term:purchase", "--set", '{"states":["paid"]}')
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["paid"]}')
        self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:purchase",
                     "--props", '{"to_state":"paid"}')
        err = self.repo.fails("merge", "--from", "term:purchase", "--into", "term:order")
        self.assertIn("relation cap:place-order -changes-> term:order", err)

    def test_force_drops_and_reports(self):
        self.add_purchase(definition="Same as order", states=["paid"])
        self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:purchase",
                     "--props", '{"to_state":"paid"}')
        r = self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order", "--force")["results"][0]
        self.assertTrue(r["forced"])
        self.assertEqual(r["dropped_props"], {"states": ["paid"]})
        self.assertEqual(r["overridden"], [{"prop": "definition", "dup_value": "Same as order"}])
        self.assertEqual(r["conflicting_edges"], [{"from": "cap:place-order", "rel": "changes", "to": "term:order",
                                                   "dropped_props": {"to_state": "paid"}, "kept_props": {}}])
        order = self.repo.ok("get", "--id", "term:order")
        self.assertEqual(order["props"]["definition"], "A customer request to buy")
        self.assertEqual(order["in"], [{"rel": "changes", "from": "cap:place-order"}])
        self.repo.fails("get", "--id", "term:purchase")

    def test_force_in_batch_and_clean_merge_reports_empty(self):
        self.add_purchase(aliases=["Sale"], avoid=["Deal"])
        r = self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "merge", "from": "term:purchase", "into": "term:order", "force": True}))["results"][0]
        self.assertEqual(r["dropped_props"], {"avoid": ["Deal"]})
        self.add_purchase()
        r = self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")["results"][0]
        self.assertEqual((r["forced"], r["dropped_props"], r["conflicting_edges"], r["overridden"]),
                         (False, {}, [], []))


class RelationIdentityTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","paid","failed"]}')

    @staticmethod
    def link(props):
        return ("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order",
                "--props", json.dumps(props))

    def test_relink_with_new_props_reports_updated(self):
        out = self.repo.ok(*self.link({"to_state": "paid"}))
        self.assertEqual(out["results"], [{"updated": "cap:place-order -changes-> term:order"}])
        self.assertEqual(out["warnings"], [])
        self.assertEqual(out["written"], 1)
        self.assertEqual(self.repo.ok(*self.link({"to_state": "paid"}))["results"],
                         [{"exists": "cap:place-order -changes-> term:order"}])
        self.assertIn({"rel": "changes", "to": "term:order", "props": {"to_state": "paid"}},
                      self.repo.ok("get", "--id", "cap:place-order")["out"])

    def test_new_link_reports_linked(self):
        self.repo.ok("unlink", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order")
        self.assertEqual(self.repo.ok(*self.link({}))["results"],
                         [{"linked": "cap:place-order -changes-> term:order"}])

    def test_multi_state_to_state(self):
        self.assertEqual(self.repo.ok(*self.link({"to_state": ["paid", "failed"]}))["written"], 1)
        self.assertIn("'shipped' is not a state", self.repo.fails(*self.link({"to_state": ["paid", "shipped"]})))
        self.assertIn("non-empty list of strings", self.repo.fails(*self.link({"to_state": []})))
        self.assertIn("non-empty list of strings", self.repo.fails(*self.link({"to_state": [1]})))
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_from_state(self):
        self.assertEqual(self.repo.ok(*self.link({"from_state": "open", "to_state": "paid"}))["written"], 1)
        self.assertIn("from_state 'closed' is not a state",
                      self.repo.fails(*self.link({"from_state": "closed", "to_state": "paid"})))

    def test_from_state_list(self):
        self.assertEqual(self.repo.ok(*self.link({"from_state": ["open", "failed"], "to_state": "paid"}))["written"], 1)
        self.assertIn("from_state 'closed' is not a state",
                      self.repo.fails(*self.link({"from_state": ["open", "closed"]})))
        for bad in ([], [1], 3):
            self.assertIn("from_state must be a string or a non-empty list of strings",
                          self.repo.fails(*self.link({"from_state": bad})))
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_validate_checks_from_state(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write(json.dumps({"op": "link", "from": "cap:place-order", "rel": "changes", "to": "term:order",
                                "props": {"from_state": "nope"}, "ts": "2026-01-01T00:00:00+00:00"}) + "\n")
        out = self.repo.run("validate")
        self.assertEqual(out.returncode, 1)
        self.assertIn("from_state 'nope' is not a state", out.stdout)


class OpShapeTests(SeededFixture, unittest.TestCase):
    def rejected(self, *ops, raw=None):
        err = self.repo.fails("apply", "--file", "-", stdin=raw if raw is not None else batch(*ops))
        self.assertNotIn("Traceback", err)
        self.assertIn("nothing written", err)
        return err

    def test_non_object_op(self):
        self.assertIn("op 1: must be a JSON object, got array", self.rejected(raw="[1,2]"))
        self.assertIn("op 1: must be a JSON object, got string", self.rejected(raw='"add"'))

    def test_set_must_be_object(self):
        self.assertIn("op 1 (update): field 'set' must be an object, got array",
                      self.rejected({"op": "update", "id": "term:order", "set": [1]}))

    def test_props_must_be_object(self):
        self.assertIn("op 1 (add): field 'props' must be an object, got array",
                      self.rejected({"op": "add", "type": "Concept", "props": ["a"]}))
        self.assertIn("field 'props' must be an object",
                      self.rejected({"op": "link", "from": "cap:place-order", "rel": "changes",
                                     "to": "term:order", "props": "x"}))

    def test_unset_must_be_list_of_strings(self):
        self.assertIn("field 'unset' must be an array of property names, got string",
                      self.rejected({"op": "update", "id": "term:order", "unset": "definition"}))
        self.assertIn("field 'unset' must be an array", self.rejected({"op": "update", "id": "term:order",
                                                                        "unset": [1]}))

    def test_strings_ids_and_flags(self):
        self.assertIn("missing or non-string field 'type'", self.rejected({"op": "add", "props": {}}))
        self.assertIn("field 'id' must be a non-empty string",
                      self.rejected({"op": "add", "type": "Event", "id": "", "props": {"name": "X"}}))
        self.assertIn("missing or non-string field 'rel'",
                      self.rejected({"op": "link", "from": "cap:place-order", "rel": " ", "to": "term:order"}))
        self.assertIn("field 'force' must be a boolean",
                      self.rejected({"op": "merge", "from": "term:order", "into": "term:order", "force": "yes"}))
        self.assertIn("unknown op 'frobnicate'", self.rejected({"op": "frobnicate"}))
        self.assertIn("unknown op None", self.rejected({"id": "x"}))

    def test_every_shape_error_reported_before_any_op_runs(self):
        err = self.rejected({"op": "add", "type": "Event", "props": {"name": "Fine"}}, [1],
                            {"op": "update", "id": "term:order", "set": [1]})
        self.assertIn("op 2:", err)
        self.assertIn("op 3 (update):", err)
        self.assertEqual(self.repo.ok("status")["entities"], 3)

    def test_aliases_type_still_checked(self):
        self.assertIn("'aliases' must be a array", self.repo.fails(
            "update", "--id", "term:order", "--set", '{"aliases":"Sale"}'))

    def test_state_narrowing_refused_while_in_use(self):
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","paid","void"]}')
        self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order",
                     "--props", '{"from_state":"open","to_state":["paid"]}')
        err = self.repo.fails("update", "--id", "term:order", "--set", '{"states":["open"]}')
        self.assertIn("cannot remove state 'paid'", err)
        self.assertIn("cap:place-order -changes-> term:order still uses it", err)
        self.assertIn("cannot remove state 'open'",
                      self.repo.fails("update", "--id", "term:order", "--unset", "states"))
        # Dropping an unused state is fine; so is dropping a used one after re-linking.
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","paid"]}')
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "link", "from": "cap:place-order", "rel": "changes", "to": "term:order",
             "props": {"to_state": "open"}},
            {"op": "update", "id": "term:order", "set": {"states": ["open"]}}))
        self.assertEqual(self.repo.ok("get", "--id", "term:order")["props"]["states"], ["open"])

    def test_non_ascii_name_needs_explicit_id(self):
        err = self.repo.fails("add", "--type", "Concept", "--props", '{"name":"注文","definition":"注文です"}')
        self.assertIn("no ASCII letters or digits", err)
        self.assertIn('explicit "id"', err)
        self.assertEqual(self.repo.ok("status")["entities"], 3)
        out = self.repo.ok("add", "--type", "Concept", "--id", "term:chumon",
                           "--props", '{"name":"注文","definition":"注文です"}')
        self.assertEqual(out["results"], [{"added": "term:chumon"}])

    def test_no_naming_property_needs_explicit_id(self):
        err = self.repo.fails("add", "--type", "Event", "--props", "{}")
        self.assertIn("missing required property 'name'", err)
        self.assertIn('pass an explicit "id"', err)


class LinkPropertyTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Cart", "definition": "Things to buy"}},
            {"op": "add", "type": "Process", "props": {"name": "Checkout flow", "outcome": "Order placed"}}))

    def test_undeclared_link_prop_rejected(self):
        err = self.repo.fails("link", "--from", "term:cart", "--rel", "relates_to", "--to", "term:order",
                              "--props", '{"cardinality":"has_many"}')
        self.assertIn("link property 'cardinality' is not declared on 'relates_to' (allowed: kind, note)", err)
        self.assertIn("is not declared on 'owns' (allowed: none)", self.repo.fails(
            "link", "--from", "term:cart", "--rel", "owns", "--to", "term:order", "--props", '{"kind":"x"}'))
        self.assertIn("not declared on 'changes'", self.repo.fails(
            "link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:cart",
            "--props", '{"kind":"x"}'))

    def test_secret_like_link_prop_rejected(self):
        for name in ("api_key", "Token"):
            err = self.repo.fails("link", "--from", "term:cart", "--rel", "relates_to", "--to", "term:order",
                                  "--props", json.dumps({name: "x"}))
            self.assertIn(f"link property '{name.lower()}' is forbidden", err)

    def test_step_rejected_by_template(self):
        self.assertIn("link property 'step' is not declared on 'involves' (allowed: none)", self.repo.fails(
            "link", "--from", "proc:checkout-flow", "--rel", "involves", "--to", "term:cart",
            "--props", '{"step":1}'))
        self.repo.ok("link", "--from", "proc:checkout-flow", "--rel", "involves", "--to", "term:cart")
        self.assertIn("'steps' is not defined for Process", self.repo.fails(
            "update", "--id", "proc:checkout-flow", "--set", '{"steps":["a"]}'))

    def test_declared_props_accepted_and_typed(self):
        # A store whose own schema still declares `step` keeps it.
        edit_schema(self.repo, lambda s: s["relations"]["involves"].__setitem__(
            "properties", {"step": {"type": "number"}}))
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "link", "from": "term:cart", "rel": "relates_to", "to": "term:order",
             "props": {"kind": "becomes", "note": "at checkout"}},
            {"op": "link", "from": "proc:checkout-flow", "rel": "involves", "to": "term:cart",
             "props": {"step": 1}}))
        self.assertIn("'step' must be a number", self.repo.fails(
            "link", "--from", "proc:checkout-flow", "--rel", "involves", "--to", "term:order",
            "--props", '{"step":"two"}'))
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_old_schema_without_declarations_still_validates(self):
        # Schemas written before relations declared properties fall back to LEGACY_LINK_PROPS.
        def strip(schema):
            for rdef in schema["relations"].values():
                rdef.pop("properties", None)
        edit_schema(self.repo, strip)
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "link", "from": "term:cart", "rel": "relates_to", "to": "term:order", "props": {"kind": "x"}},
            {"op": "link", "from": "proc:checkout-flow", "rel": "involves", "to": "term:cart",
             "props": {"step": 1}},
            {"op": "link", "from": "cap:place-order", "rel": "changes", "to": "term:cart",
             "props": {"from_state": ["a", "b"], "to_state": "gone"}}))
        self.assertTrue(self.repo.ok("validate")["valid"])
        self.assertIn("not declared on 'owns'", self.repo.fails(
            "link", "--from", "term:cart", "--rel", "owns", "--to", "term:order", "--props", '{"kind":"x"}'))

    def test_validate_flags_undeclared_link_prop_in_log(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write(json.dumps({"op": "link", "from": "cap:place-order", "rel": "part_of", "to": "area:checkout",
                                "props": {"weight": 2}, "ts": "2026-01-01T00:00:00+00:00"}) + "\n")
        out = self.repo.run("validate")
        self.assertEqual(out.returncode, 1)
        self.assertIn("link property 'weight' is not declared on 'part_of'", out.stdout)


class CompetencyAnswerTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Cart", "definition": "Things to buy"}},
            {"op": "add", "type": "Concept", "props": {"name": "Island", "definition": "Linked to nothing"}},
            {"op": "add", "type": "Capability", "props": {"name": "Browse", "summary": "Look around"}},
            {"op": "add", "type": "Rule", "props": {"name": "Loose rule", "statement": "Applies to nothing"}},
            {"op": "add", "type": "Rule", "props": {"name": "Paid once", "statement": "Pay once"}},
            {"op": "link", "from": "rule:paid-once", "rel": "constrains", "to": "cap:place-order"},
            {"op": "link", "from": "term:cart", "rel": "relates_to", "to": "term:order"}))

    def set_questions(self, questions):
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions", questions))

    def test_warnings_without_failing(self):
        self.set_questions([
            {"question": "What changes an order?", "answered_by": ["cap:place-order"]},
            "Who can refund?",
            {"question": "How is tax filed?", "status": "out_of_scope"}])
        code, out = validate_out(self.repo)
        self.assertEqual(code, 0)
        self.assertTrue(out["valid"])
        self.assertEqual(out["errors"], [])
        w = "\n".join(out["warnings"])
        self.assertIn("'Who can refund?' is open", w)
        self.assertNotIn("How is tax filed", w)
        self.assertIn("cap:browse: Capability is not part_of any Area", w)
        self.assertIn("rule:loose-rule: Rule constrains nothing", w)
        self.assertIn("term:island: not covered by any competency question", w)
        self.assertIn("cap:browse: not covered", w)
        # In answered_by, or one hop from something that is, counts as covered.
        for eid in ("cap:place-order", "term:order", "rule:paid-once"):
            self.assertNotIn(f"{eid}: not covered", w)
        self.assertIn("term:cart: not covered", w)  # two hops away

    def test_unknown_answered_by_is_an_error(self):
        self.set_questions([{"question": "Q?", "answered_by": ["cap:ghost"]}])
        code, out = validate_out(self.repo)
        self.assertEqual(code, 1)
        self.assertIn("answered_by names 'cap:ghost', which does not exist", "\n".join(out["errors"]))

    def test_malformed_questions_are_errors(self):
        self.set_questions([{"question": "Q?", "status": "maybe"}, {"answered_by": []}, 7])
        code, out = validate_out(self.repo)
        self.assertEqual(code, 1)
        errs = "\n".join(out["errors"])
        self.assertIn("'status' must be one of", errs)
        self.assertIn("'question' must be a non-empty string", errs)
        self.assertIn("must be a string or an object, got number", errs)

    def test_no_answers_gives_one_coverage_warning(self):
        self.set_questions(["Who can refund?"])
        _, out = validate_out(self.repo)
        self.assertFalse(any("not covered" in w for w in out["warnings"]))
        self.assertIn("no competency question has answered_by, so coverage of 7 Concept/Capability/Rule "
                      "entities is unchecked (expected before questions are answered)", out["warnings"])

    def test_rule_on_area_or_its_ancestor_covers_its_capabilities(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Area", "props": {"name": "Shop", "responsibility": "Everything sold"}},
            {"op": "add", "type": "Rule", "props": {"name": "Shop rule", "statement": "Prices include tax"}},
            {"op": "add", "type": "Capability", "props": {"name": "Wishlist", "summary": "Save for later"}},
            {"op": "link", "from": "area:checkout", "rel": "part_of", "to": "area:shop"},
            {"op": "link", "from": "rule:shop-rule", "rel": "constrains", "to": "area:shop"},
            {"op": "link", "from": "cap:wishlist", "rel": "part_of", "to": "area:shop"},
            {"op": "link", "from": "cap:browse", "rel": "part_of", "to": "area:checkout"}))
        self.set_questions([{"question": "What applies to prices?", "answered_by": ["rule:shop-rule"]}])
        w = "\n".join(validate_out(self.repo)[1]["warnings"])
        # cap:wishlist via its own area; cap:browse and cap:place-order via an ancestor area.
        for eid in ("cap:wishlist", "cap:browse", "cap:place-order"):
            self.assertNotIn(f"{eid}: not covered", w)
        self.assertIn("term:island: not covered by any competency question (not in an answered_by, nor one hop "
                      "from an entity that is, nor in an area constrained by a rule that is)", w)
        self.assertIn("term:cart: not covered", w)  # a concept, not part_of any area

    def test_summary_markers_and_rules(self):
        self.set_questions([
            {"question": "What changes an order?", "answered_by": ["cap:place-order"]},
            "Who can refund?",
            {"question": "How is tax filed?", "status": "out_of_scope"}])
        text = self.repo.ok("summary")
        self.assertIn("- [answered] What changes an order? (cap:place-order)", text)
        self.assertIn("- [open] Who can refund?", text)
        self.assertIn("- [out of scope] How is tax filed?", text)
        self.assertIn("## Rules\n- `rule:loose-rule` Loose rule: Applies to nothing\n"
                      "- `rule:paid-once` Paid once: Pay once", text)
        self.assertEqual(self.repo.ok("status")["competency_questions"], 3)


class SummaryRulesAndConceptsTests(SeededFixture, unittest.TestCase):
    def test_rule_line_shows_statement_or_label_only(self):
        edit_schema(self.repo, lambda s: s["types"]["Rule"].update(required=[]))
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Rule", "props": {"name": "Paid once", "statement": "An order is paid once"}},
            {"op": "add", "type": "Rule", "props": {"statement": "Prices include tax"}},
            {"op": "add", "type": "Rule", "props": {"name": "No statement"}}))
        text = self.repo.ok("summary")
        self.assertIn("- `rule:paid-once` Paid once: An order is paid once\n", text)
        self.assertIn("- `rule:prices-include-tax` Prices include tax\n", text)
        self.assertIn("- `rule:no-statement` No statement\n", text)

    def test_concepts_section_sits_between_actors_and_capabilities(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Actor", "props": {"name": "Buyer", "kind": "person"}},
            {"op": "add", "type": "Concept", "props": {"name": "Cart", "definition": "Things to buy",
                                                       "aliases": ["basket", "bag"], "avoid": ["trolley"]}}))
        text = self.repo.ok("summary")
        self.assertIn("## Actors\n- `actor:buyer` Buyer\n\n## Concepts\n"
                      "- `term:cart` Cart: Things to buy (aliases: basket, bag; avoid: trolley)\n"
                      "- `term:order` Order: A customer request to buy\n\n## Capabilities\n", text)

    def test_concept_shows_only_the_lists_it_holds(self):
        self.repo.ok("add", "--type", "Concept", "--props",
                     '{"name":"Refund","definition":"Money returned","avoid":["chargeback"]}')
        self.assertIn("- `term:refund` Refund: Money returned (avoid: chargeback)\n", self.repo.ok("summary"))

    def test_limit_applies_to_concepts(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Cart", "definition": "Things to buy"}},
            {"op": "add", "type": "Concept", "props": {"name": "Refund", "definition": "Money returned"}}))
        text = self.repo.ok("summary", "--limit", "1")
        self.assertIn("## Concepts\n- `term:cart` Cart: Things to buy\n- … 2 more (`find --type Concept`)", text)
        self.assertNotIn("term:refund", text)


class CompactHistoryTests(SeededFixture, unittest.TestCase):
    def test_compact_preserves_timestamps(self):
        old = "2020-01-01T00:00:00+00:00"
        raw = [
            {"op": "add", "ts": old, "entity": {"id": "evt:paid", "type": "Event", "props": {"name": "Paid"},
                                                "created": old, "updated": old}},
            {"op": "add", "ts": old, "entity": {"id": "proc:pay", "type": "Process",
                                                "props": {"name": "Pay", "outcome": "Paid"},
                                                "created": old, "updated": old}},
            {"op": "update", "id": "proc:pay", "set": {"trigger": "Buyer"}, "unset": [],
             "ts": "2020-02-01T00:00:00+00:00"},
            {"op": "link", "from": "proc:pay", "rel": "emits", "to": "evt:paid", "props": {},
             "ts": "2020-03-01T00:00:00+00:00"},
            {"op": "link", "from": "proc:pay", "rel": "emits", "to": "evt:paid", "props": {},
             "ts": "2020-04-01T00:00:00+00:00"},
        ]
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(r) + "\n" for r in raw))
        self.repo.ok("compact")
        records = [json.loads(line) for line in log_path(self.repo).read_text().splitlines()]
        adds = {r["entity"]["id"]: r for r in records if r["op"] == "add"}
        self.assertEqual((adds["evt:paid"]["ts"], adds["evt:paid"]["entity"]["created"]), (old, old))
        self.assertEqual(adds["proc:pay"]["ts"], "2020-02-01T00:00:00+00:00")
        self.assertEqual((adds["proc:pay"]["entity"]["created"], adds["proc:pay"]["entity"]["updated"]),
                         (old, "2020-02-01T00:00:00+00:00"))
        link = next((r for r in records if r["op"] == "link" and r["from"] == "proc:pay"), None)
        self.assertIsNotNone(link)
        self.assertEqual(link["ts"], "2020-04-01T00:00:00+00:00")
        self.assertNotIn("ts", self.repo.ok("get", "--id", "proc:pay")["out"][0])

    def test_backups_are_timestamped_and_rotated(self):
        import re
        outs = [self.repo.ok("compact") for _ in range(7)]
        backups = sorted(p.name for p in (self.repo.root / ".ontology").glob("graph.jsonl.*.bak"))
        self.assertEqual(len(backups), 5)
        for name in backups:
            self.assertRegex(name, r"^graph\.jsonl\.\d{8}T\d{6}(-\d+)?\.bak$")
        self.assertTrue(Path(outs[-1]["backup"]).exists())
        self.assertFalse(Path(outs[0]["backup"]).exists())
        self.assertEqual(len(outs[-1]["backups_pruned"]), 1)
        self.assertEqual(outs[0]["backups_pruned"], [])
        self.assertIsNotNone(re.search(r"\d{8}T\d{6}", outs[0]["backup"]))


class CliTests(SeededFixture, unittest.TestCase):
    def test_direction_and_dir_alias(self):
        a = self.repo.ok("neighbors", "--id", "cap:place-order", "--direction", "out")
        b = self.repo.ok("neighbors", "--id", "cap:place-order", "--dir", "out")
        self.assertEqual(a, b)
        self.assertEqual({e["to"] for e in a["edges"]}, {"area:checkout", "term:order"})
        self.assertEqual(self.repo.ok("neighbors", "--id", "cap:place-order", "--direction", "in")["edges"], [])

    def test_compact_json_output(self):
        for args in (("--compact", "find"), ("find", "--compact"), ("--compact", "validate"),
                     ("--compact", "get", "--id", "term:order"), ("status", "--compact")):
            r = self.repo.run(*args)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.count("\n"), 1, args)
            plain = self.repo.run(*[a for a in args if a != "--compact"])
            self.assertEqual(json.loads(r.stdout), json.loads(plain.stdout))
            self.assertGreater(plain.stdout.count("\n"), 1)


class CrashAtomicityTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.events = batch(*({"op": "add", "type": "Event", "props": {"name": f"E{i}"}} for i in range(3)))

    def test_every_write_is_one_batch_line(self):
        before = log_path(self.repo).read_text().splitlines()
        self.repo.ok("apply", "--file", "-", stdin=self.events)
        lines = log_path(self.repo).read_text().splitlines()
        self.assertEqual(len(lines), len(before) + 1)
        last = json.loads(lines[-1])
        self.assertEqual((last["op"], [r["op"] for r in last["records"]]), ("batch", ["add"] * 3))
        self.assertIn("ts", last)
        # Single-record commands and merges go the same way.
        self.repo.ok("add", "--type", "Concept", "--props", '{"name":"Sale","definition":"d"}')
        self.repo.ok("merge", "--from", "term:sale", "--into", "term:order", "--force")
        lines = log_path(self.repo).read_text().splitlines()
        self.assertEqual(len(lines), len(before) + 3)
        self.assertTrue(all(json.loads(line)["op"] == "batch" for line in lines))

    def test_torn_batch_keeps_none_of_its_records(self):
        self.repo.ok("apply", "--file", "-", stdin=self.events)
        text = log_path(self.repo).read_text()
        last_start = text.rstrip("\n").rindex("\n") + 1
        cut = last_start + (len(text) - last_start) // 2  # crash half-way through the batch line
        log_path(self.repo).write_text(text[:cut])
        r = self.repo.run("status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("ignoring unreadable final record", r.stderr)
        self.assertEqual(json.loads(r.stdout)["entities"], 3)
        self.assertEqual(self.repo.ok("find", "--type", "Event"), [])
        self.repo.ok("add", "--type", "Event", "--props", '{"name":"Paid"}')
        self.assertEqual(self.repo.run("validate").stderr, "")
        self.assertEqual([e["id"] for e in self.repo.ok("find", "--type", "Event")], ["evt:paid"])

    @staticmethod
    def bad_batch():
        good = {"op": "add", "ts": "2026-01-01T00:00:00+00:00",
                "entity": {"id": "evt:x", "type": "Event", "props": {"name": "X"}}}
        return json.dumps({"op": "batch", "ts": "t", "records": [good, {"op": "add"}]})

    def test_torn_batch_failing_part_way_through_replay_keeps_none(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write(self.bad_batch())  # no trailing newline: the write was cut short
        r = self.repo.run("status")
        self.assertIn("ignoring unreadable final record", r.stderr)
        self.assertEqual(json.loads(r.stdout)["entities"], 3)
        self.repo.fails("get", "--id", "evt:x")

    def test_complete_final_line_that_fails_replay_is_an_error(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write(self.bad_batch() + "\n")
        log = log_path(self.repo).read_text()
        err = self.repo.fails("status", code=2)
        self.assertIn("unreadable record", err)
        self.assertIn("fix or remove that line", err)
        self.repo.fails("add", "--type", "Event", "--props", '{"name":"Paid"}', code=2)
        self.assertEqual(log_path(self.repo).read_text(), log)

    def test_old_per_record_lines_replay_alongside_batches(self):
        records = records_in_log(self.repo)
        log_path(self.repo).write_text("".join(json.dumps(r) + "\n" for r in records))
        self.repo.ok("apply", "--file", "-", stdin=self.events)
        self.assertEqual(self.repo.ok("status"), {**self.repo.ok("status"), "entities": 6, "relations": 2})
        self.repo.ok("compact")
        self.assertEqual(self.repo.ok("status")["entities"], 6)
        self.assertTrue(self.repo.ok("validate")["valid"])


class AnsweredByIntegrityTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("add", "--type", "Concept", "--props", '{"name":"Purchase","definition":"A customer request to buy"}')
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions", [
            {"question": "What changes an order?", "answered_by": ["cap:place-order", "term:order"],
             "expected": "Placing an order."},
            {"question": "What is a purchase?", "answered_by": ["term:purchase", "term:order"],
             "status": "answered"},
            {"question": "Only purchase?", "answered_by": ["term:purchase"]},
            {"question": "Tax?", "answered_by": ["term:purchase"], "status": "out_of_scope"},
            "Who can refund?"]))

    def questions(self):
        return self.repo.ok("questions", "list")

    def test_rename_rewrites_answered_by(self):
        r = self.repo.ok("rename", "--id", "term:order", "--to", "term:sale")["results"][0]
        self.assertEqual(r["questions_updated"], [{"n": 1, "question": "What changes an order?"},
                                                  {"n": 2, "question": "What is a purchase?"}])
        qs = self.questions()
        self.assertEqual(qs[0]["answered_by"], ["cap:place-order", "term:sale"])
        self.assertEqual(qs[0]["expected"], "Placing an order.")
        self.assertEqual(qs[4]["question"], "Who can refund?")
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_merge_replaces_and_dedupes(self):
        r = self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")["results"][0]
        self.assertEqual([q["n"] for q in r["questions_updated"]], [2, 3, 4])
        qs = self.questions()
        self.assertEqual([q["answered_by"] for q in qs[1:4]], [["term:order"]] * 3)
        self.assertEqual(qs[3]["status"], "out_of_scope")
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_remove_drops_and_reopens(self):
        r = self.repo.ok("remove", "--id", "term:purchase")["results"][0]
        self.assertEqual(r["questions_updated"], [
            {"n": 2, "question": "What is a purchase?"},
            {"n": 3, "question": "Only purchase?", "reopened": True},
            {"n": 4, "question": "Tax?"}])
        qs = self.questions()
        self.assertEqual((qs[1]["answered_by"], qs[1]["status"]), (["term:order"], "answered"))
        self.assertEqual((qs[2]["answered_by"], qs[2]["status"]), ([], "open"))
        self.assertEqual((qs[3]["answered_by"], qs[3]["status"]), ([], "out_of_scope"))
        self.assertTrue(self.repo.ok("validate")["valid"])
        # An explicit "answered" status is cleared too.
        r = self.repo.ok("remove", "--id", "term:order")["results"][0]
        self.assertIn({"n": 2, "question": "What is a purchase?", "reopened": True}, r["questions_updated"])
        raw = json.loads(schema_path(self.repo).read_text())["competency_questions"][1]
        self.assertNotIn("status", raw)

    def test_untouched_questions_leave_schema_alone(self):
        schema = schema_path(self.repo).read_text()
        r = self.repo.ok("remove", "--id", "area:checkout")["results"][0]
        self.assertEqual(r["questions_updated"], [])
        self.assertEqual(schema_path(self.repo).read_text(), schema)

    def test_batch_forms(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "rename", "id": "term:order", "to": "term:sale"},
            {"op": "merge", "from": "term:purchase", "into": "term:sale"},
            {"op": "remove", "id": "cap:place-order"}))
        qs = self.questions()
        self.assertEqual([q["answered_by"] for q in qs[:4]], [["term:sale"]] * 4)
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_dry_run_and_rejected_batch_leave_schema_alone(self):
        path = schema_path(self.repo)
        schema = path.read_text()
        out = self.repo.ok("apply", "--dry-run", "--file", "-", stdin=batch(
            {"op": "remove", "id": "term:purchase"}))
        self.assertEqual(len(out["results"][0]["questions_updated"]), 3)
        self.repo.fails("apply", "--file", "-", stdin=batch(
            {"op": "remove", "id": "term:purchase"}, {"op": "remove", "id": "term:ghost"}))
        self.assertEqual(path.read_text(), schema)
        self.assertFalse(list(path.parent.glob("*.tmp")))


class QuestionsCommandTests(SeededFixture, unittest.TestCase):
    def test_add_list_update_remove(self):
        out = self.repo.ok("questions", "add", "--text", "What changes an order?")
        self.assertEqual(out, {"added": 1, "question": {"n": 1, "question": "What changes an order?",
                                                        "status": "open", "answered_by": [], "expected": None}})
        out = self.repo.ok("questions", "add", "--text", "Who sells?", "--answered-by", "area:checkout, cap:place-order",
                           "--expected", "Checkout does.")
        self.assertEqual(out["question"], {"n": 2, "question": "Who sells?", "status": "answered",
                                           "answered_by": ["area:checkout", "cap:place-order"],
                                           "expected": "Checkout does."})
        self.repo.ok("questions", "add", "--text", "How is tax filed?", "--status", "out_of_scope")
        self.assertEqual([(q["n"], q["status"]) for q in self.repo.ok("questions", "list")],
                         [(1, "open"), (2, "answered"), (3, "out_of_scope")])
        out = self.repo.ok("questions", "update", "--n", "1", "--answered-by", "cap:place-order",
                           "--expected", "Placing it.", "--status", "answered")
        self.assertEqual((out["updated"], out["question"]["status"]), (1, "answered"))
        out = self.repo.ok("questions", "update", "--n", "1", "--answered-by", "", "--expected", "", "--status", "open")
        self.assertEqual(out["question"], {"n": 1, "question": "What changes an order?", "status": "open",
                                           "answered_by": [], "expected": None})
        self.assertEqual(self.repo.ok("questions", "update", "--n", "2", "--text", "Who sells things?")
                         ["question"]["answered_by"], ["area:checkout", "cap:place-order"])
        self.assertEqual(self.repo.ok("questions", "remove", "--n", "3"),
                         {"removed": 3, "question": "How is tax filed?"})
        self.assertEqual(self.repo.ok("status")["competency_questions"], 2)
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_plain_string_upgraded_on_update(self):
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions", ["Who can refund?"]))
        self.repo.ok("questions", "update", "--n", "1", "--status", "out_of_scope")
        raw = json.loads(schema_path(self.repo).read_text())["competency_questions"]
        self.assertEqual(raw, [{"question": "Who can refund?", "status": "out_of_scope"}])

    def test_rejections(self):
        self.assertIn("do not exist: cap:ghost", self.repo.fails(
            "questions", "add", "--text", "Q?", "--answered-by", "cap:ghost"))
        self.assertIn("needs --answered-by", self.repo.fails(
            "questions", "add", "--text", "Q?", "--status", "answered"))
        self.assertIn("non-empty", self.repo.fails("questions", "add", "--text", " "))
        self.assertIn("no question 1", self.repo.fails("questions", "update", "--n", "1", "--text", "x"))
        self.assertIn("no question 0", self.repo.fails("questions", "remove", "--n", "0"))
        self.repo.ok("questions", "add", "--text", "Q?", "--answered-by", "term:order")
        self.assertIn("to reopen it", self.repo.fails("questions", "update", "--n", "1", "--status", "open"))
        self.repo.fails("questions", "add", "--text", "Q?", "--status", "open", code=2)
        self.assertEqual(self.repo.ok("status")["competency_questions"], 1)

    def test_malformed_entry_listed_with_error(self):
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions", [7, "Fine?"]))
        qs = self.repo.ok("questions", "list")
        self.assertIn("must be a string or an object", qs[0]["error"])
        self.assertEqual((qs[1]["n"], qs[1]["question"]), (2, "Fine?"))


class ExpectedAnswerTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions", [
            {"question": "What changes an order?", "answered_by": ["cap:place-order"],
             "expected": "Placing an order changes it."},
            {"question": "What is an order?", "answered_by": ["term:order"]},
            {"question": "Open one?", "expected": "Not yet known."}]))

    def test_summary_shows_expected(self):
        text = self.repo.ok("summary")
        self.assertIn("- [answered] What changes an order? (cap:place-order)\n"
                      "  Expected: Placing an order changes it.\n- [answered] What is an order?", text)
        self.assertIn("- [open] Open one?\n  Expected: Not yet known.", text)

    def test_validate_warns_answered_without_expected(self):
        r = self.repo.run("validate")
        out = json.loads(r.stdout)
        self.assertEqual(r.returncode, 0)
        self.assertEqual([w for w in out["warnings"] if "no expected answer" in w],
                         ["competency question 'What is an order?' is answered but has no expected answer "
                          '(`questions update --n 2 --expected "..."`)'])

    def test_expected_must_be_string(self):
        edit_schema(self.repo, lambda s: s["competency_questions"][0].__setitem__("expected", ["x"]))
        r = self.repo.run("validate")
        self.assertEqual(r.returncode, 1)
        self.assertIn("'expected' must be a string", r.stdout)


class AddPrefixTests(SeededFixture, unittest.TestCase):
    def test_explicit_id_needs_type_prefix(self):
        self.assertIn("a Concept id must start with 'term:'", self.repo.fails(
            "add", "--type", "Concept", "--id", "area:cart", "--props", '{"name":"Cart","definition":"d"}'))
        self.assertIn("must start with 'term:'", self.repo.fails(
            "add", "--type", "Concept", "--id", "term:", "--props", '{"name":"Cart","definition":"d"}'))
        self.assertIn("op 1 (add): evt-paid: a Event id must start with 'evt:'", self.repo.fails(
            "apply", "--file", "-", stdin=batch({"op": "add", "type": "Event", "id": "evt-paid",
                                                 "props": {"name": "Paid"}})))
        self.assertEqual(self.repo.ok("add", "--type", "Concept", "--id", "term:basket",
                                      "--props", '{"name":"Cart","definition":"d"}')["results"],
                         [{"added": "term:basket"}])


class RulesTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Area", "props": {"name": "Store", "responsibility": "Sell"}},
            {"op": "link", "from": "area:checkout", "rel": "part_of", "to": "area:store"},
            {"op": "add", "type": "Concept", "props": {"name": "Price", "definition": "What it costs"}},
            {"op": "link", "from": "cap:place-order", "rel": "reads", "to": "term:price"},
            {"op": "add", "type": "Rule", "props": {"name": "Pay once", "statement": "An order is paid once"}},
            {"op": "add", "type": "Rule", "props": {"statement": "Orders have an owner"}},
            {"op": "add", "type": "Rule", "props": {"name": "Prices shown", "statement": "Prices are shown"}},
            {"op": "add", "type": "Rule", "props": {"name": "Checkout open", "statement": "Checkout is open"}},
            {"op": "add", "type": "Rule", "props": {"name": "Store legal", "statement": "The store obeys law"}},
            {"op": "add", "type": "Rule", "props": {"name": "Elsewhere", "statement": "Unrelated"}},
            {"op": "link", "from": "rule:pay-once", "rel": "constrains", "to": "cap:place-order"},
            {"op": "link", "from": "rule:pay-once", "rel": "constrains", "to": "term:order"},
            {"op": "link", "from": "rule:orders-have-an-owner", "rel": "constrains", "to": "term:order"},
            {"op": "link", "from": "rule:prices-shown", "rel": "constrains", "to": "term:price"},
            {"op": "link", "from": "rule:checkout-open", "rel": "constrains", "to": "area:checkout"},
            {"op": "link", "from": "rule:store-legal", "rel": "constrains", "to": "area:store"}))

    def test_direct_concepts_and_areas(self):
        self.assertEqual(self.repo.ok("rules", "--id", "cap:place-order"), [
            {"id": "rule:pay-once", "statement": "An order is paid once", "via": "direct"},
            {"id": "rule:orders-have-an-owner", "statement": "Orders have an owner", "via": "term:order"},
            {"id": "rule:prices-shown", "statement": "Prices are shown", "via": "term:price"},
            {"id": "rule:checkout-open", "statement": "Checkout is open", "via": "area:checkout"},
            {"id": "rule:store-legal", "statement": "The store obeys law", "via": "area:store"}])

    def test_area_sees_its_ancestors_and_missing_id(self):
        self.assertEqual([(r["id"], r["via"]) for r in self.repo.ok("rules", "--id", "area:checkout")],
                         [("rule:checkout-open", "direct"), ("rule:store-legal", "area:store")])
        self.assertEqual(self.repo.ok("rules", "--id", "term:price")[0]["via"], "direct")
        self.assertIn("not found", self.repo.fails("rules", "--id", "cap:ghost"))

    def test_neighbors_edges_carry_props(self):
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","paid"]}')
        self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order",
                     "--props", '{"to_state":"paid"}')
        edges = self.repo.ok("neighbors", "--id", "term:order", "--direction", "in")["edges"]
        self.assertIn({"from": "cap:place-order", "rel": "changes", "to": "term:order",
                       "props": {"to_state": "paid"}}, edges)
        self.assertTrue(all("props" in e for e in edges))


class SchemaShapeTests(SeededFixture, unittest.TestCase):
    def test_non_object_definitions_reported_not_crashed(self):
        def break_schema(s):
            s["types"]["Area"]["properties"]["summary"] = "string"
            s["types"]["Event"] = "nope"
            s["types"]["Actor"]["properties"] = ["name"]
        edit_schema(self.repo, break_schema)
        r = self.repo.run("validate")
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        errs = "\n".join(json.loads(r.stdout)["errors"])
        self.assertIn("schema: Area.summary must be an object, got string", errs)
        self.assertIn("schema: type 'Event' must be an object, got string", errs)
        self.assertIn("schema: Actor properties must be an object, got array", errs)

    def test_malformed_top_level_is_a_clean_error(self):
        cases = [
            (lambda s: s.__setitem__("types", ["Area"]), "'types' must be an object, got array"),
            (lambda s: s["relations"].__setitem__("part_of", "x"),
             "relation 'part_of' must be an object, got string"),
        ]
        for break_schema, message in cases:
            with self.subTest(message=message):
                original = schema_path(self.repo).read_text()
                edit_schema(self.repo, break_schema)
                try:
                    for args in (("validate",), ("upgrade-schema", "--apply"), ("summary",)):
                        r = self.repo.run(*args)
                        self.assertEqual(r.returncode, 2, (args, r.stderr))
                        self.assertNotIn("Traceback", r.stderr)
                        self.assertIn(message, r.stderr)
                finally:
                    schema_path(self.repo).write_text(original)

    def test_missing_batch_file_is_a_clean_error(self):
        r = self.repo.run("apply", "--file", "no-such-batch.jsonl")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("cannot read no-such-batch.jsonl", r.stderr)


class VocabularyTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Reservation", "definition": "Credit set aside",
                                                        "aliases": ["Hold"], "avoid": ["Charge"],
                                                        "distinct_from": ["charge: a reservation is not a payment"]}},
            {"op": "add", "type": "Concept", "props": {"name": "Payment", "definition": "Money taken",
                                                        "aliases": ["Charge"]}}))

    def vocab(self):
        code, out = validate_out(self.repo)
        self.assertEqual(code, 0)
        return [w for w in out["warnings"] if w.startswith("vocabulary:")]

    def test_template_describes_avoid_and_distinct_from(self):
        schema = json.loads(TEMPLATE.read_text())
        props = schema["types"]["Concept"]["properties"]
        self.assertIn("banned synonyms", props["avoid"]["description"])
        self.assertEqual(props["distinct_from"]["type"], "array")
        self.assertIn("charge: a reservation is not a payment", props["distinct_from"]["description"])

    def test_avoided_term_used_by_another_concept_warns(self):
        self.assertEqual(self.vocab(), [
            "vocabulary: 'charge' is a name or alias of term:payment but is in term:reservation's avoid list "
            "(if it means something else there, move it to distinct_from)"])

    def test_shared_name_or_alias_warns_case_insensitive_trimmed(self):
        self.repo.ok("update", "--id", "term:payment", "--set", '{"aliases":["  hold "]}')
        self.assertEqual(self.vocab(), [
            "vocabulary: 'hold' is the name or an alias of term:payment, term:reservation; "
            "one term should mean one thing (merge them, or rename one)"])
        self.repo.ok("update", "--id", "term:payment", "--set", '{"aliases":["ORDER"]}')
        self.assertTrue(any("'order' is the name or an alias of term:order, term:payment" in w for w in self.vocab()))

    def test_clean_and_own_avoid_quiet(self):
        self.repo.ok("update", "--id", "term:payment", "--set", '{"aliases":["Settlement"]}')
        self.repo.ok("update", "--id", "term:reservation", "--set", '{"avoid":["Hold", "Charge"]}')
        self.assertEqual(self.vocab(), [])

    def test_only_types_that_declare_the_properties(self):
        # A Capability shares the name "Order" but declares neither aliases nor avoid.
        self.repo.ok("add", "--type", "Capability", "--props", '{"name":"Order","summary":"x"}')
        self.repo.ok("update", "--id", "term:payment", "--set", '{"aliases":["Settlement"]}')
        self.assertEqual(self.vocab(), [])

    def test_find_text_reports_matched_property(self):
        hits = {h["id"]: h for h in self.repo.ok("find", "--text", "charge")}
        self.assertEqual(hits["term:payment"]["matched"], "aliases")
        self.assertEqual(hits["term:reservation"]["matched"], "avoid")
        self.assertEqual(self.repo.ok("find", "--text", "payment")[0],
                         {"id": "term:payment", "type": "Concept", "label": "Payment", "matched": "id"})
        self.assertEqual(self.repo.ok("find", "--text", "set aside")[0]["matched"], "definition")
        self.assertNotIn("matched", self.repo.ok("find", "--type", "Concept")[0])


class TextLintTests(SeededFixture, unittest.TestCase):
    def lint(self):
        code, out = validate_out(self.repo)
        self.assertEqual(code, 0)
        self.assertTrue(out["valid"])
        return [w for w in out["warnings"] if "looks like code" in w]

    def set_definition(self, text):
        self.repo.ok("update", "--id", "term:order", "--set", json.dumps({"definition": text}))

    def test_hits(self):
        cases = {
            "Stored in Info.plist": ("file", "Info.plist"),
            "See README.md.": ("file", "README.md"),
            "Lives under src/orderStore/main": ("path", "src/orderStore/main"),
            "Installed in /usr/local/bin": ("path", "/usr/local/bin"),
            "Run ./scripts/build first": ("path", "./scripts/build"),
            "Read from app_config/main": ("path", "app_config/main"),
            "Built by src/order.ts": ("path", "src/order.ts"),
            "Uses Order::create": ("scope", "Order::create"),
            "Calls submit() first": ("call", "submit()"),
            "Keyed by deviceName": ("camel", "deviceName"),
            "Uses app-config.json": ("file", "app-config.json"),
            "Documented at https://example.com/orders": ("url", "https://example.com/orders"),
        }
        for text, (kind, snippet) in cases.items():
            with self.subTest(text=text):
                self.set_definition(text)
                self.assertEqual(self.lint(), [
                    f"term:order: 'definition' looks like code ({kind}: {snippet!r}); the map records behavior "
                    "in domain words (if it is a domain word, add it to text_lint_allow)"])

    def test_non_hits(self):
        self.set_definition("Joins 2.4 GHz Wi-Fi and/or Apple Home on an iPhone over UPnP using the SSID; "
                            "PayPal, YouTube, macOS, TCP/IP, e.g. on 1/2/2026; 2.4/5 GHz radios; a SmartPlug; "
                            "on/off/unknown, read/write/delete, iOS/iPadOS/macOS, Settings/General/About, "
                            "Wi-Fi/Bluetooth/Zigbee, v1.2/v1.3, Node.js, Next.js, MacBookPro, OrderLineItem, no.go")
        self.assertEqual(self.lint(), [])

    def test_arrays_and_link_props(self):
        self.repo.ok("update", "--id", "term:order", "--set", '{"aliases":["Sale","orderRecord"]}')
        self.repo.ok("add", "--type", "Concept", "--props", '{"name":"Cart","definition":"Things to buy"}')
        self.repo.ok("link", "--from", "term:cart", "--rel", "relates_to", "--to", "term:order",
                     "--props", '{"note":"see cart.swift"}')
        w = "\n".join(self.lint())
        self.assertIn("term:order: 'aliases' looks like code (camel: 'orderRecord')", w)
        self.assertIn("term:cart -relates_to-> term:order: 'note' looks like code (file: 'cart.swift')", w)

    def test_allowlist(self):
        self.set_definition("Kept by deviceName and Info.plist")
        edit_schema(self.repo, lambda s: s.__setitem__("text_lint_allow", ["DEVICENAME"]))
        self.assertEqual([w.split("(")[1].split(")")[0] for w in self.lint()], ["file: 'Info.plist'"])
        edit_schema(self.repo, lambda s: s.__setitem__("text_lint_allow", "nope"))
        code, out = validate_out(self.repo)
        self.assertEqual(code, 1)
        self.assertIn("schema: 'text_lint_allow' must be an array of strings", out["errors"])


    def test_long_inputs_run_in_linear_time(self):
        import time
        engine = load_engine()
        start = time.monotonic()
        for text in ("a" * 40000, "a::" * 13333, "a/" * 20000, "a." * 20000, "aB" * 20000, "a_" * 20000,
                     "/a" * 20000, "x(" * 20000):
            engine.code_snippets(text)
        self.assertLess(time.monotonic() - start, 1.0)


class WriteWarningTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.op = {"op": "add", "type": "Concept", "props": {"name": "fetchDevices",
                                                              "definition": "see src/app/main.swift",
                                                              "aliases": ["Order"]}}

    def test_dry_run_and_real_apply_report_warnings(self):
        for args in (("apply", "--dry-run", "--file", "-"), ("apply", "--file", "-")):
            w = "\n".join(self.repo.ok(*args, stdin=batch(self.op))["warnings"])
            self.assertIn("'name' looks like code (camel: 'fetchDevices')", w)
            self.assertIn("'definition' looks like code (path: 'src/app/main.swift')", w)
            self.assertIn("vocabulary: 'order' is the name or an alias of term:fetchdevices, term:order", w)
            if args[1] == "--dry-run":
                self.assertEqual(self.repo.ok("status")["entities"], 3)

    def test_single_commands_carry_only_new_warnings(self):
        out = self.repo.ok("add", "--type", "Rule", "--props", '{"name":"Loose","statement":"x"}')
        self.assertEqual(out["warnings"], ["rule:loose: Rule constrains nothing"])
        out = self.repo.ok("update", "--id", "term:order", "--set", '{"definition":"Kept by orderStore"}')
        self.assertEqual(len(out["warnings"]), 1)
        self.assertIn("camel: 'orderStore'", out["warnings"][0])
        # Fixing a warning reports nothing new; the full set stays with validate.
        out = self.repo.ok("link", "--from", "rule:loose", "--rel", "constrains", "--to", "term:order")
        self.assertEqual(out["warnings"], [])
        out = self.repo.ok("add", "--type", "Event", "--props", '{"name":"Paid"}')
        self.assertEqual(out["warnings"], [])
        self.assertTrue(any("camel: 'orderStore'" in w for w in self.repo.ok("validate")["warnings"]))

    def test_existing_warnings_not_repeated_in_batch(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(self.op))
        # term:fetchdevices' three warnings already hold, so a clean batch reports none.
        out = self.repo.ok("apply", "--dry-run", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Sale", "definition": "A completed purchase"}}))
        self.assertEqual(out["warnings"], [])
        self.assertEqual(len([w for w in self.repo.ok("validate")["warnings"] if "fetchdevices" in w]), 3)
        out = self.repo.ok("apply", "--dry-run", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Refund", "definition": "See refund.swift"}}))
        self.assertEqual(len(out["warnings"]), 1)
        self.assertIn("term:refund: 'definition' looks like code (file: 'refund.swift')", out["warnings"][0])


class ReviewFixTests(SeededFixture, unittest.TestCase):
    def test_force_merge_past_second_parent(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Area", "props": {"name": "Payments", "responsibility": "Take money"}},
            {"op": "add", "type": "Capability", "props": {"name": "Buy", "summary": "A customer buys what is in their cart"}},
            {"op": "link", "from": "cap:buy", "rel": "part_of", "to": "area:payments"}))
        err = self.repo.fails("merge", "--from", "cap:buy", "--into", "cap:place-order")
        self.assertIn("relation cap:place-order -part_of-> area:payments: cap:place-order already has "
                      "cap:place-order -part_of-> area:checkout; many_to_one allows one", err)
        r = self.repo.ok("merge", "--from", "cap:buy", "--into", "cap:place-order", "--force")["results"][0]
        self.assertEqual(r["conflicting_edges"], [{
            "from": "cap:place-order", "rel": "part_of", "to": "area:payments", "dropped_props": {},
            "kept_props": {}, "kept": "cap:place-order -part_of-> area:checkout"}])
        self.assertEqual([e["to"] for e in self.repo.ok("get", "--id", "cap:place-order")["out"]
                          if e["rel"] == "part_of"], ["area:checkout"])
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_null_link_props_replay_as_empty(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            f.write(json.dumps({"op": "link", "from": "cap:place-order", "rel": "part_of", "to": "area:checkout",
                                "props": None, "ts": "2026-01-01T00:00:00+00:00"}) + "\n")
        edges = self.repo.ok("neighbors", "--id", "area:checkout")["edges"]
        self.assertEqual(edges[0]["props"], {})
        self.assertTrue(self.repo.ok("validate")["valid"])

    def test_status_counts_records(self):
        self.assertEqual(self.repo.ok("status")["records"], 5)
        self.repo.ok("apply", "--file", "-", stdin=batch(
            *({"op": "add", "type": "Event", "props": {"name": f"E{i}"}} for i in range(3))))
        status = self.repo.ok("status")
        self.assertEqual(status["records"], 8)
        self.assertEqual(len(log_path(self.repo).read_text().splitlines()), 6)

    def test_upgrade_schema_exclude(self):
        def drop(s):
            del s["types"]["Decision"]
            for r in ("governs", "supersedes"):
                del s["relations"][r]
            del s["types"]["Rule"]["properties"]["rationale"]
        edit_schema(self.repo, drop)
        out = self.repo.ok("upgrade-schema", "--exclude", "Decision, governs,supersedes", "--apply")
        self.assertEqual((out["added"]["types"], out["added"]["relations"], out["added"]["properties"]),
                         ([], [], {"Rule": ["rationale"]}))
        self.assertTrue(out["valid"])
        self.assertNotIn("Decision", json.loads(schema_path(self.repo).read_text())["types"])
        self.assertIn("--exclude", self.repo.ok("upgrade-schema", "--help"))

    def test_shared_gitignore_and_non_dict_aliases(self):
        repo = Repo()
        try:
            repo.ok("init", "--shared")
            self.assertEqual((repo.root / ".ontology/.gitignore").read_text().splitlines(),
                             [".lock", "*.bak", "*.tmp", "seed.jsonl"])
        finally:
            repo.cleanup()
        self.repo.ok("add", "--type", "Concept", "--props", '{"name":"Purchase","definition":"d"}')
        edit_schema(self.repo, lambda s: s["types"]["Concept"]["properties"].__setitem__("aliases", "array"))
        r = self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")["results"][0]
        self.assertEqual(r["aliases_added"], [])

    def test_utf8_round_trip(self):
        # Non-ASCII text goes through files, not argv, so this also holds under a C locale.
        ops = self.repo.root / "ops.jsonl"
        ops.write_text(json.dumps({"op": "add", "type": "Concept", "id": "term:chumon",
                                   "props": {"name": "注文", "definition": "注文です"}}, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        self.repo.ok("apply", "--file", str(ops))
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions", [{"question": "注文とは?"}]))
        self.repo.ok("questions", "update", "--n", "1", "--answered-by", "term:chumon", "--expected", "An order")
        self.assertEqual(self.repo.ok("get", "--id", "term:chumon")["props"]["name"], "注文")
        self.assertIn("注文とは?", schema_path(self.repo).read_bytes().decode("utf-8"))
        self.assertEqual(self.repo.ok("questions", "list")[0]["question"], "注文とは?")


OLD_RULE_PROPS = {"severity": {"enum": ["must", "should"]},
                  "basis": {"enum": ["confirmed_in_code", "stated_by_owner"]},
                  "reviewed": {"type": "string"}}


class DroppedPropertiesTests(SeededFixture, unittest.TestCase):
    def test_template_drops_unused_properties(self):
        types = json.loads(TEMPLATE.read_text())["types"]
        self.assertEqual(sorted(types["Rule"]["properties"]), ["name", "rationale", "statement"])
        self.assertEqual(sorted(types["Capability"]["properties"]), ["availability", "name", "summary"])
        self.assertIn("reviewed", types["Area"]["properties"])
        self.assertIn("property 'basis'", self.repo.fails(
            "add", "--type", "Rule", "--props", '{"statement":"x","basis":"stated_by_owner"}'))

    def test_old_store_with_rule_provenance_still_works(self):
        edit_schema(self.repo, lambda s: s["types"]["Rule"]["properties"].update(OLD_RULE_PROPS))
        self.repo.ok("add", "--type", "Rule", "--props", json.dumps(
            {"name": "Pay once", "statement": "An order is paid once", "severity": "must",
             "basis": "confirmed_in_code", "reviewed": "2026-11-29"}))
        self.repo.ok("link", "--from", "rule:pay-once", "--rel", "constrains", "--to", "cap:place-order")
        self.assertIn("'basis' must be one of", self.repo.fails(
            "update", "--id", "rule:pay-once", "--set", '{"basis":"guessed"}'))
        self.assertTrue(self.repo.ok("validate")["valid"])
        self.assertEqual(self.repo.ok("rules", "--id", "cap:place-order"),
                         [{"id": "rule:pay-once", "statement": "An order is paid once", "via": "direct"}])
        self.repo.ok("upgrade-schema", "--apply")
        kept = json.loads(schema_path(self.repo).read_text())["types"]["Rule"]["properties"]
        self.assertEqual({p: kept[p] for p in OLD_RULE_PROPS}, OLD_RULE_PROPS)
        self.assertTrue(self.repo.ok("validate")["valid"])


class RulesIsATests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Request", "definition": "Something asked for"}},
            {"op": "add", "type": "Concept", "props": {"name": "Record", "definition": "Something kept"}},
            {"op": "add", "type": "Concept", "props": {"name": "Gift order", "definition": "An order for another"}},
            {"op": "link", "from": "term:order", "rel": "is_a", "to": "term:request"},
            {"op": "link", "from": "term:request", "rel": "is_a", "to": "term:record"},
            {"op": "link", "from": "term:gift-order", "rel": "is_a", "to": "term:order"},
            {"op": "add", "type": "Rule", "props": {"name": "Requests answered", "statement": "Answer requests"}},
            {"op": "add", "type": "Rule", "props": {"name": "Records kept", "statement": "Keep records"}},
            {"op": "add", "type": "Rule", "props": {"name": "Orders owned", "statement": "Orders have an owner"}},
            {"op": "link", "from": "rule:requests-answered", "rel": "constrains", "to": "term:request"},
            {"op": "link", "from": "rule:records-kept", "rel": "constrains", "to": "term:record"},
            {"op": "link", "from": "rule:records-kept", "rel": "constrains", "to": "term:order"},
            {"op": "link", "from": "rule:orders-owned", "rel": "constrains", "to": "term:order"}))

    def test_concept_inherits_ancestor_rules_nearest_first(self):
        self.assertEqual([(r["id"], r["via"]) for r in self.repo.ok("rules", "--id", "term:gift-order")],
                         [("rule:orders-owned", "term:order"), ("rule:records-kept", "term:order"),
                          ("rule:requests-answered", "term:request")])

    def test_capability_sees_ancestors_of_what_it_changes(self):
        self.repo.ok("unlink", "--from", "rule:records-kept", "--rel", "constrains", "--to", "term:order")
        self.assertEqual([(r["id"], r["via"]) for r in self.repo.ok("rules", "--id", "cap:place-order")],
                         [("rule:orders-owned", "term:order"), ("rule:requests-answered", "term:request"),
                          ("rule:records-kept", "term:record")])

    def test_concept_sees_rules_on_capabilities_that_change_or_read_it(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Capability", "props": {"name": "Audit order", "summary": "Staff check an order"}},
            {"op": "link", "from": "cap:audit-order", "rel": "reads", "to": "term:order"},
            {"op": "add", "type": "Rule", "props": {"name": "Audits logged", "statement": "Log every audit"}},
            {"op": "add", "type": "Rule", "props": {"name": "Carts priced", "statement": "Price the cart first"}},
            {"op": "link", "from": "rule:audits-logged", "rel": "constrains", "to": "cap:audit-order"},
            {"op": "link", "from": "rule:carts-priced", "rel": "constrains", "to": "cap:place-order"},
            {"op": "link", "from": "rule:carts-priced", "rel": "constrains", "to": "cap:audit-order"},
            {"op": "link", "from": "rule:orders-owned", "rel": "constrains", "to": "cap:place-order"}))
        self.assertEqual([(r["id"], r["via"]) for r in self.repo.ok("rules", "--id", "term:order")],
                         [("rule:orders-owned", "direct"), ("rule:records-kept", "direct"),
                          ("rule:requests-answered", "term:request"),
                          ("rule:audits-logged", "cap:audit-order"), ("rule:carts-priced", "cap:audit-order")])
        self.assertEqual([(r["id"], r["via"]) for r in self.repo.ok("rules", "--id", "term:gift-order")][-1],
                         ("rule:requests-answered", "term:request"))


    def test_concept_sees_rules_on_areas_of_capabilities_that_change_or_read_it(self):
        # A rule on an area reaches a concept through a capability in that area (or a sub-area)
        # that reads or changes the concept: "maintenance never touches contacts".
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Area", "props": {"name": "Operations", "responsibility": "Keep it running"}},
            {"op": "add", "type": "Area", "props": {"name": "Maintenance", "responsibility": "Tidy up"}},
            {"op": "add", "type": "Concept", "props": {"name": "Contact", "definition": "A person to reach"}},
            {"op": "add", "type": "Capability", "props": {"name": "Clean up caches", "summary": "Drop stale"}},
            {"op": "add", "type": "Capability", "props": {"name": "Archive old", "summary": "Move old away"}},
            {"op": "link", "from": "area:maintenance", "rel": "part_of", "to": "area:operations"},
            {"op": "link", "from": "cap:clean-up-caches", "rel": "part_of", "to": "area:maintenance"},
            {"op": "link", "from": "cap:clean-up-caches", "rel": "reads", "to": "term:contact"},
            {"op": "link", "from": "cap:archive-old", "rel": "part_of", "to": "area:maintenance"},
            {"op": "link", "from": "cap:archive-old", "rel": "changes", "to": "term:contact"},
            {"op": "add", "type": "Rule", "props": {"name": "Hands off contacts",
                                                    "statement": "Maintenance never touches contacts"}},
            {"op": "add", "type": "Rule", "props": {"name": "Ops logged", "statement": "Log all operations"}},
            {"op": "add", "type": "Rule", "props": {"name": "Archive dry run", "statement": "Dry-run first"}},
            {"op": "link", "from": "rule:hands-off-contacts", "rel": "constrains", "to": "area:maintenance"},
            {"op": "link", "from": "rule:ops-logged", "rel": "constrains", "to": "area:operations"},
            {"op": "link", "from": "rule:ops-logged", "rel": "constrains", "to": "area:maintenance"},
            {"op": "link", "from": "rule:archive-dry-run", "rel": "constrains", "to": "cap:archive-old"}))
        self.assertEqual([(r["id"], r["via"]) for r in self.repo.ok("rules", "--id", "term:contact")],
                         [("rule:archive-dry-run", "cap:archive-old"),
                          ("rule:hands-off-contacts", "area:maintenance"), ("rule:ops-logged", "area:maintenance")])
        self.repo.ok("unlink", "--from", "rule:ops-logged", "--rel", "constrains", "--to", "area:maintenance")
        self.assertEqual([(r["id"], r["via"]) for r in self.repo.ok("rules", "--id", "term:contact")][-1],
                         ("rule:ops-logged", "area:operations"))


class OldStateSchemaTests(SeededFixture, unittest.TestCase):
    def test_list_state_accepted_when_schema_declares_string(self):
        edit_schema(self.repo, lambda s: s["relations"]["changes"].__setitem__(
            "properties", {"from_state": {"type": "string"}, "to_state": {"type": "string"}}))
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","held","paid"]}')
        link = ("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order", "--props")
        self.repo.ok(*link, '{"from_state":["open","held"],"to_state":"paid"}')
        self.assertTrue(self.repo.ok("validate")["valid"])
        self.assertIn("'shipped' is not a state", self.repo.fails(*link, '{"to_state":["paid","shipped"]}'))
        self.assertIn("non-empty list of strings", self.repo.fails(*link, '{"to_state":[]}'))
        self.assertIn("non-empty list of strings", self.repo.fails(*link, '{"to_state":3}'))


class UpgradeSchemaTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.path = schema_path(self.repo)

        def make_old(s):
            del s["types"]["Rule"]["properties"]["rationale"]
            del s["types"]["Concept"]["properties"]["distinct_from"]
            s["types"]["Concept"]["properties"]["owner_note"] = {"type": "string"}  # user-added
            s["types"]["Concept"]["description"] = "Our own words"
            s["relations"]["changes"]["properties"] = {"from_state": {"type": "string"}}
            del s["relations"]["supersedes"]
            s["summary_types"] = ["Area"]
            s["competency_questions"] = ["Who pays?"]
            s["text_lint_allow"] = ["FooBarBaz"]
        edit_schema(self.repo, make_old)

    def test_dry_run_lists_exactly_the_missing_pieces_and_writes_nothing(self):
        before = self.path.read_text()
        out = self.repo.ok("upgrade-schema")
        self.assertEqual(out, {"template": "application", "applied": False, "added": {
            "types": [], "properties": {"Concept": ["distinct_from"], "Rule": ["rationale"]},
            "relations": ["supersedes"], "relation_properties": {"changes": ["to_state"]},
            "summary_types": ["Actor", "Capability", "Rule"], "enum_values": {}}})
        self.assertEqual(self.path.read_text(), before)

    def test_apply_is_additive_then_a_no_op(self):
        out = self.repo.ok("upgrade-schema", "--apply")
        self.assertEqual((out["applied"], out["valid"], out["errors"]), (True, True, []))
        s = json.loads(self.path.read_text())
        concept = s["types"]["Concept"]
        self.assertEqual(concept["description"], "Our own words")
        self.assertEqual(concept["properties"]["owner_note"], {"type": "string"})
        self.assertIn("banned synonyms", concept["properties"]["avoid"]["description"])
        self.assertIn("rationale", s["types"]["Rule"]["properties"])
        # The old string type on from_state is left as it is; the engine tolerates it.
        self.assertEqual(s["relations"]["changes"]["properties"]["from_state"], {"type": "string"})
        self.assertIn("to_state", s["relations"]["changes"]["properties"])
        self.assertEqual(s["summary_types"], ["Area", "Actor", "Capability", "Rule"])
        self.assertEqual((s["competency_questions"], s["text_lint_allow"]), (["Who pays?"], ["FooBarBaz"]))
        self.repo.ok("add", "--type", "Rule", "--props", '{"statement":"x","rationale":"why"}')
        text = self.path.read_text()
        again = self.repo.ok("upgrade-schema", "--apply")
        self.assertFalse(again["applied"])
        self.assertFalse(any(again["added"].values()))
        self.assertEqual(self.path.read_text(), text)

    def test_legacy_relation_without_properties_keeps_its_fallback(self):
        edit_schema(self.repo, lambda s: s["relations"]["changes"].pop("properties"))
        out = self.repo.ok("upgrade-schema", "--apply")
        self.assertNotIn("changes", out["added"]["relation_properties"])
        self.assertNotIn("properties", json.loads(self.path.read_text())["relations"]["changes"])

    def test_empty_or_missing_template_is_a_no_op(self):
        for template in ("empty", None, "nope"):
            edit_schema(self.repo, lambda s, t=template: s.__setitem__("template", t) if t else s.pop("template"))
            text = self.path.read_text()
            out = self.repo.ok("upgrade-schema", "--apply")
            self.assertFalse(out["applied"])
            self.assertFalse(any(out["added"].values()))
            self.assertEqual(self.path.read_text(), text)


class AvailabilityAndActorAliasTests(SeededFixture, unittest.TestCase):
    def test_summary_marks_unreachable_and_planned_capabilities(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Capability", "props": {"name": "Gift cards", "summary": "Pay with a gift card",
                                                          "availability": "planned"}},
            {"op": "add", "type": "Capability", "props": {"name": "Reorder", "summary": "Buy the last order again",
                                                          "availability": "built_not_reachable"}},
            {"op": "add", "type": "Capability", "props": {"name": "Track order", "summary": "See where it is",
                                                          "availability": "available"}},
            {"op": "add", "type": "Capability", "props": {"name": "Gift wrap", "summary": "Wrap it",
                                                          "availability": "stubbed"}}))
        text = self.repo.ok("summary")
        self.assertIn("- `cap:gift-wrap` Gift wrap: Wrap it [stubbed]\n", text)
        self.assertIn("- `cap:gift-cards` Gift cards: Pay with a gift card [planned]\n", text)
        self.assertIn("- `cap:reorder` Reorder: Buy the last order again [built, not reachable]\n", text)
        self.assertIn("- `cap:track-order` Track order: See where it is\n", text)
        self.assertIn("- `cap:place-order` Place order: A customer buys what is in their cart\n", text)
        self.assertIn("must be one of", self.repo.fails("update", "--id", "cap:reorder", "--set",
                                                        '{"availability":"someday"}'))

    def test_upgrade_schema_adds_availability_and_actor_aliases(self):
        def drop(s):
            del s["types"]["Capability"]["properties"]["availability"]
            del s["types"]["Actor"]["properties"]["aliases"]
        edit_schema(self.repo, drop)
        self.repo.fails("update", "--id", "cap:place-order", "--set", '{"availability":"planned"}')
        out = self.repo.ok("upgrade-schema", "--apply")
        self.assertEqual(out["added"]["properties"], {"Actor": ["aliases"], "Capability": ["availability"]})
        self.assertTrue(out["valid"])
        self.repo.ok("update", "--id", "cap:place-order", "--set", '{"availability":"planned"}')

    def test_upgrade_schema_extends_a_strict_subset_enum(self):
        old = ["available", "built_not_reachable", "planned"]
        edit_schema(self.repo, lambda s: s["types"]["Capability"]["properties"]["availability"].__setitem__(
            "enum", list(old)))
        self.assertIn("must be one of", self.repo.fails("update", "--id", "cap:place-order", "--set",
                                                        '{"availability":"stubbed"}'))
        dry = self.repo.ok("upgrade-schema")
        self.assertEqual(dry["added"]["enum_values"], {"Capability.availability": ["stubbed"]})
        self.assertFalse(dry["applied"])
        out = self.repo.ok("upgrade-schema", "--apply")
        self.assertEqual((out["applied"], out["valid"]), (True, True))
        enum = json.loads(schema_path(self.repo).read_text())["types"]["Capability"]["properties"]["availability"]["enum"]
        self.assertEqual(enum, old + ["stubbed"])  # existing order kept, new values appended
        self.repo.ok("update", "--id", "cap:place-order", "--set", '{"availability":"stubbed"}')
        self.assertFalse(self.repo.ok("upgrade-schema")["added"]["enum_values"])

    def test_upgrade_schema_leaves_a_diverged_enum_alone(self):
        mine = ["available", "retired"]
        edit_schema(self.repo, lambda s: s["types"]["Capability"]["properties"]["availability"].__setitem__(
            "enum", list(mine)))
        out = self.repo.ok("upgrade-schema", "--apply")
        self.assertEqual(out["added"]["enum_values"], {})
        enum = json.loads(schema_path(self.repo).read_text())["types"]["Capability"]["properties"]["availability"]["enum"]
        self.assertEqual(enum, mine)

    def test_actor_aliases_take_part_in_vocabulary_and_merge(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Actor", "props": {"name": "Payment provider", "kind": "system",
                                                     "aliases": ["Card processor"]}},
            {"op": "add", "type": "Actor", "props": {"name": "Card processor", "kind": "system"}}))
        warnings = self.repo.ok("validate")["warnings"]
        self.assertIn("vocabulary: 'card processor' is the name or an alias of actor:card-processor, "
                      "actor:payment-provider; one term should mean one thing (merge them, or rename one)",
                      warnings)
        self.repo.ok("update", "--id", "actor:payment-provider", "--set", '{"aliases":[]}')
        self.repo.ok("merge", "--from", "actor:card-processor", "--into", "actor:payment-provider")
        self.assertEqual(self.repo.ok("get", "--id", "actor:payment-provider")["props"]["aliases"],
                         ["Card processor"])


class LinkPropsAndSelfLinkTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("update", "--id", "term:order", "--set", '{"states":["open","paid","failed"]}')
        self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order",
                     "--props", '{"to_state":"paid"}')

    LABEL = "cap:place-order -changes-> term:order"

    def test_relink_with_different_props_warns_with_old_props(self):
        out = self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order",
                           "--props", '{"to_state":"failed"}')
        self.assertEqual(out["results"], [{"updated": self.LABEL, "replaced_props": {"to_state": "paid"}}])
        self.assertEqual(out["warnings"], [
            f'{self.LABEL}: replaced the link\'s earlier props {{"to_state": "paid"}}; one link holds one set of props'])
        self.assertEqual(out["written"], 1)

    def test_identical_relink_is_a_silent_noop(self):
        out = self.repo.ok("link", "--from", "cap:place-order", "--rel", "changes", "--to", "term:order",
                           "--props", '{"to_state":"paid"}')
        self.assertEqual((out["results"], out["warnings"], out["written"]), ([{"exists": self.LABEL}], [], 0))

    def test_batch_relinks_each_warn(self):
        link = {"op": "link", "from": "cap:place-order", "rel": "changes", "to": "term:order"}
        out = self.repo.ok("apply", "--file", "-", stdin=batch(
            {**link, "props": {"to_state": "failed"}}, {**link, "props": {"from_state": "open"}}))
        self.assertEqual([r.get("replaced_props") for r in out["results"]],
                         [{"to_state": "paid"}, {"to_state": "failed"}])
        self.assertEqual([w.split(": replaced")[0] for w in out["warnings"] if "replaced" in w],
                         [self.LABEL, self.LABEL])
        self.assertEqual(self.repo.ok("get", "--id", "term:order")["in"],
                         [{"rel": "changes", "from": "cap:place-order", "props": {"from_state": "open"}}])

    def test_self_link_refused_for_every_relation(self):
        self.repo.ok("add", "--type", "Rule", "--props", '{"statement":"Orders are paid once"}')
        cases = [("term:order", "relates_to"), ("term:order", "is_a"), ("area:checkout", "part_of"),
                 ("rule:orders-are-paid-once", "constrains")]
        for eid, rel in cases:
            err = self.repo.fails("link", "--from", eid, "--rel", rel, "--to", eid)
            self.assertIn(f"{eid} -{rel}-> {eid}: an entity cannot link to itself", err)
            self.assertNotIn("cycle", err)

    def test_validate_reports_old_self_link(self):
        with open(log_path(self.repo), "a", encoding="utf-8") as f:
            for rel in ("relates_to", "is_a"):
                f.write(json.dumps({"op": "link", "from": "term:order", "rel": rel, "to": "term:order",
                                    "props": {}, "ts": "2026-01-01T00:00:00+00:00"}) + "\n")
        code, out = validate_out(self.repo)
        self.assertEqual(code, 1)
        self.assertEqual(out["errors"], ["term:order -is_a-> term:order: an entity cannot link to itself",
                                         "term:order -relates_to-> term:order: an entity cannot link to itself"])
        self.assertEqual(len(self.repo.ok("get", "--id", "term:order")["out"]), 2)

    def test_merge_skips_self_loop_it_would_create(self):
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Purchase", "definition": "A request to buy"}},
            {"op": "link", "from": "term:purchase", "rel": "relates_to", "to": "term:order"}))
        r = self.repo.ok("merge", "--from", "term:purchase", "--into", "term:order")["results"][0]
        self.assertEqual(r["edges_skipped"], 1)
        self.assertTrue(self.repo.ok("validate")["valid"])


class ReviewedCommitTests(SeededFixture, unittest.TestCase):
    def test_template_describes_reviewed_commit(self):
        props = json.loads(TEMPLATE.read_text())["types"]["Area"]["properties"]
        self.assertEqual(props["reviewed_commit"]["type"], "string")
        self.assertIn("commit id", props["reviewed_commit"]["description"])

    def test_upgrade_schema_offers_reviewed_commit(self):
        edit_schema(self.repo, lambda s: s["types"]["Area"]["properties"].pop("reviewed_commit"))
        self.repo.fails("update", "--id", "area:checkout", "--set", '{"reviewed_commit":"1d94dd4"}')
        self.assertEqual(self.repo.ok("upgrade-schema")["added"]["properties"], {"Area": ["reviewed_commit"]})
        out = self.repo.ok("upgrade-schema", "--apply")
        self.assertTrue(out["valid"])
        self.repo.ok("update", "--id", "area:checkout", "--set", '{"reviewed_commit":"1d94dd4"}')

    def test_summary_shows_the_review_parts_present(self):
        line = "- `area:checkout` Checkout"
        current = load_engine().GUIDANCE_REVISION
        cases = [({"reviewed": "2026-12-05", "reviewed_commit": "1d94dd4c0ffee1234567890abcdef12345678901",
                   "reviewed_guidance": current}, " (reviewed 2026-12-05 at 1d94dd4)"),
                 ({"reviewed": "2026-12-05", "reviewed_guidance": current}, " (reviewed 2026-12-05)"),
                 ({"reviewed_commit": "1d94dd4"}, " (reviewed at 1d94dd4)"),
                 ({}, "")]
        for props, marker in cases:
            with self.subTest(props=props):
                self.repo.ok("update", "--id", "area:checkout", "--unset",
                             "reviewed,reviewed_commit,reviewed_guidance")
                if props:
                    self.repo.ok("update", "--id", "area:checkout", "--set", json.dumps(props))
                text = self.repo.ok("summary")
                self.assertIn(f"\n{line}{marker}\n", text)
                self.assertIn("- `cap:place-order` Place order: A customer buys what is in their cart\n", text)


REFRESH_MD = Path(__file__).resolve().parent.parent / "skills" / "ontology" / "workflows" / "refresh.md"


class GuidanceRevisionTests(SeededFixture, unittest.TestCase):
    """An Area's `reviewed_guidance` against the engine's GUIDANCE_REVISION."""
    CURRENT = load_engine().GUIDANCE_REVISION

    def set_area(self, props):
        self.repo.ok("update", "--id", "area:checkout", "--unset", "reviewed,reviewed_commit,reviewed_guidance")
        if props:
            self.repo.ok("update", "--id", "area:checkout", "--set", json.dumps(props))

    def guidance_warnings(self):
        return [w for w in self.repo.ok("validate")["warnings"] if "guidance revision" in w]

    def test_template_declares_an_integer_reviewed_guidance(self):
        prop = json.loads(TEMPLATE.read_text())["types"]["Area"]["properties"]["reviewed_guidance"]
        self.assertEqual(prop["type"], "integer")
        self.assertIn("guidance revision", prop["description"])
        self.repo.fails("update", "--id", "area:checkout", "--set", '{"reviewed_guidance":"2"}')
        self.repo.fails("update", "--id", "area:checkout", "--set", '{"reviewed_guidance":1.5}')
        self.repo.fails("update", "--id", "area:checkout", "--set", '{"reviewed_guidance":true}')

    def test_status_reports_the_revision_and_the_areas_behind_it(self):
        self.repo.ok("add", "--type", "Area", "--props",
                     json.dumps({"name": "Catalog", "responsibility": "Lists what is for sale",
                                 "reviewed": "2026-12-01", "reviewed_guidance": self.CURRENT}))
        self.repo.ok("add", "--type", "Area", "--props", '{"name":"Returns","responsibility":"Takes goods back"}')
        status = self.repo.ok("status")
        self.assertEqual(status["guidance_revision"], self.CURRENT)
        self.assertEqual(status["areas_behind_guidance"], [])
        self.set_area({"reviewed": "2026-12-01"})
        self.assertEqual(self.repo.ok("status")["areas_behind_guidance"],
                         [{"id": "area:checkout", "reviewed_guidance": 1}])

    def test_validate_warns_for_a_reviewed_area_behind(self):
        expected = [f"area:checkout: checked under guidance revision 1, current is {self.CURRENT}; "
                    "refresh re-checks it"]
        cases = [({"reviewed": "2026-12-01"}, expected),
                 ({"reviewed": "2026-12-01", "reviewed_guidance": 1}, expected),
                 ({"reviewed": "2026-12-01", "reviewed_guidance": self.CURRENT}, []),
                 ({}, []),
                 ({"reviewed_guidance": 1}, [])]
        for props, warnings in cases:
            with self.subTest(props=props):
                self.set_area(props)
                self.assertEqual(self.guidance_warnings(), warnings)

    def test_a_write_reports_the_warning_only_when_it_introduces_it(self):
        out = self.repo.ok("update", "--id", "area:checkout", "--set", '{"reviewed":"2026-12-01"}')
        self.assertEqual([w for w in out["warnings"] if "guidance revision" in w],
                         [f"area:checkout: checked under guidance revision 1, current is {self.CURRENT}; "
                          "refresh re-checks it"])
        out = self.repo.ok("update", "--id", "term:order", "--set", '{"definition":"A request to buy"}')
        self.assertFalse([w for w in out["warnings"] if "guidance revision" in w])

    def test_summary_marks_an_area_behind(self):
        line = "- `area:checkout` Checkout (reviewed 2026-12-01)"
        cases = [({"reviewed": "2026-12-01"}, f"{line} [guidance 1 < {self.CURRENT}]"),
                 ({"reviewed": "2026-12-01", "reviewed_guidance": self.CURRENT}, line),
                 ({}, "- `area:checkout` Checkout")]
        for props, expected in cases:
            with self.subTest(props=props):
                self.set_area(props)
                self.assertIn(f"\n{expected}\n", self.repo.ok("summary"))

    def test_upgrade_schema_offers_reviewed_guidance(self):
        edit_schema(self.repo, lambda s: s["types"]["Area"]["properties"].pop("reviewed_guidance"))
        self.repo.fails("update", "--id", "area:checkout", "--set", '{"reviewed_guidance":2}')
        self.assertEqual(self.repo.ok("upgrade-schema")["added"]["properties"], {"Area": ["reviewed_guidance"]})
        self.assertTrue(self.repo.ok("upgrade-schema", "--apply")["valid"])
        self.repo.ok("update", "--id", "area:checkout", "--set", '{"reviewed_guidance":2}')

    def test_refresh_table_lists_the_current_revision(self):
        text = REFRESH_MD.read_text(encoding="utf-8")
        self.assertIn("### Guidance revisions", text)
        table = text.split("### Guidance revisions", 1)[1].split("\n#", 1)[0]
        revisions = [int(row.split("|")[1]) for row in table.splitlines()
                     if row.startswith("|") and row.split("|")[1].strip().isdigit()]
        self.assertTrue(revisions)
        self.assertEqual(max(revisions), self.CURRENT)


class ListedTermTests(SeededFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Concept", "props": {"name": "Customer", "definition": "A person who buys",
                                                        "aliases": ["Buyer"], "avoid": ["client", "end user", "me"],
                                                        "distinct_from": ["Account: the client's login"]}},
            {"op": "add", "type": "Actor", "props": {"name": "Payment provider", "kind": "system",
                                                      "summary": "Takes the money",
                                                      "aliases": ["Stripe", "PP"], "goals": ["Stripe settles"]}}))

    def avoided(self):
        return [w for w in self.repo.ok("validate")["warnings"] if "lists in avoid" in w]

    def outside(self):
        return [w for w in self.repo.ok("validate")["warnings"] if "an alias of actor:" in w]

    def set_definition(self, text):
        return self.repo.ok("update", "--id", "term:order", "--set", json.dumps({"definition": text}))

    def test_quiet_on_lists_short_terms_and_own_goals(self):
        # avoid, distinct_from and aliases are not searched; "me" and "PP" are too short;
        # an Actor's own goals may name it by product.
        self.assertEqual((self.avoided(), self.outside()), ([], []))

    def test_avoided_word_warns_whole_word_case_insensitive(self):
        self.set_definition("What a Client asks for, as an END\nUSER sees it")
        self.assertEqual(self.avoided(), [
            "term:order: 'definition' uses 'client', which term:customer lists in avoid (a banned synonym); "
            "use term:customer's name or an alias (if the word is right here, add it to text_lint_allow)",
            "term:order: 'definition' uses 'end user', which term:customer lists in avoid (a banned synonym); "
            "use term:customer's name or an alias (if the word is right here, add it to text_lint_allow)"])

    def test_avoided_word_quiet_on_partial_words(self):
        self.set_definition("Clientele and subclients, an end username, a theme")
        self.assertEqual(self.avoided(), [])

    def test_avoided_word_in_any_entity_text(self):
        self.repo.ok("add", "--type", "Rule", "--props", '{"name":"Client pays once","statement":"x"}')
        self.repo.ok("update", "--id", "term:customer", "--set", '{"definition":"Not a client"}')
        w = self.avoided()
        self.assertEqual([x.split(" uses ")[0] for x in w],
                         ["rule:client-pays-once: 'name'", "term:customer: 'definition'"])

    def test_outside_name_warns_in_other_entities_and_own_name_or_summary(self):
        self.set_definition("Paid through stripe")
        self.repo.ok("update", "--id", "actor:payment-provider", "--set", '{"summary":"Stripe takes money"}')
        self.assertEqual(self.outside(), [
            "actor:payment-provider: 'summary' names 'Stripe', an alias of actor:payment-provider; name an outside "
            "system by its role, and keep product or vendor names in the Actor's aliases (if it is an approved "
            "domain term, add it to text_lint_allow)",
            "term:order: 'definition' names 'Stripe', an alias of actor:payment-provider; name an outside "
            "system by its role, and keep product or vendor names in the Actor's aliases (if it is an approved "
            "domain term, add it to text_lint_allow)"])

    def test_outside_name_quiet_on_partial_words_and_term_lists(self):
        self.set_definition("Pinstripes on Striped paper")
        self.repo.ok("update", "--id", "term:customer", "--set",
                     '{"aliases":["Buyer","Stripe customer"],"distinct_from":["Stripe: the provider"]}')
        self.assertEqual(self.outside(), [])

    def test_quiet_on_enum_values_and_role_word_aliases(self):
        # "system" is an Actor kind (an enum value), not free text; "Provider" is a word of the
        # Actor's own name, so it names the role, not a product.
        self.repo.ok("update", "--id", "term:customer", "--set", '{"avoid":["client","system"]}')
        self.repo.ok("update", "--id", "actor:payment-provider", "--set", '{"aliases":["Stripe","Provider"]}')
        self.set_definition("Sent to the provider")
        self.assertEqual((self.avoided(), self.outside()), ([], []))

    def test_text_lint_allow_suppresses_both(self):
        self.set_definition("A client pays with Stripe")
        self.assertEqual((len(self.avoided()), len(self.outside())), (1, 1))
        edit_schema(self.repo, lambda s: s.__setitem__("text_lint_allow", ["CLIENT", "stripe"]))
        self.assertEqual((self.avoided(), self.outside()), ([], []))

    def test_write_returns_only_introduced_warnings(self):
        out = self.set_definition("A client pays")
        self.assertEqual(len(out["warnings"]), 1)
        self.assertIn("uses 'client'", out["warnings"][0])
        out = self.repo.ok("add", "--type", "Event", "--props", '{"name":"Stripe paid"}')
        self.assertEqual(len(out["warnings"]), 1)
        self.assertIn("evt:stripe-paid: 'name' names 'Stripe'", out["warnings"][0])
        out = self.repo.ok("apply", "--file", "-", stdin=batch(
            {"op": "add", "type": "Event", "props": {"name": "Refunded", "summary": "Money went back"}}))
        self.assertEqual(out["warnings"], [])
        self.assertEqual((len(self.avoided()), len(self.outside())), (1, 1))


class PerformanceTests(RepoFixture, unittest.TestCase):
    def test_validate_scales(self):
        import time
        self.repo.ok("init")
        ops = [{"op": "add", "type": "Area", "props": {"name": f"Area {i}", "responsibility": "r"}}
               for i in range(50)]
        ops += [{"op": "add", "type": "Capability", "props": {"name": f"Cap {i}", "summary": "s"}}
                for i in range(1450)]
        ops += [{"op": "add", "type": "Concept", "props": {"name": f"Concept {i}", "definition": "d"}}
                for i in range(1500)]
        ops += [{"op": "link", "from": f"area:area-{i}", "rel": "part_of", "to": "area:area-0"}
                for i in range(1, 50)]
        for i in range(1450):
            ops.append({"op": "link", "from": f"cap:cap-{i}", "rel": "part_of", "to": f"area:area-{i % 50}"})
            for j in (2 * i % 1500, (2 * i + 1) % 1500):
                ops.append({"op": "link", "from": f"cap:cap-{i}", "rel": "changes", "to": f"term:concept-{j}"})
        ops += [{"op": "link", "from": f"term:concept-{j}", "rel": "is_a", "to": f"term:concept-{j + 1}"}
                for j in range(101)]
        edit_schema(self.repo, lambda s: s.__setitem__("competency_questions", [
            {"question": "What do capabilities change?", "answered_by": [f"cap:cap-{i}" for i in range(20)]}]))
        out = self.repo.ok("apply", "--file", "-", stdin=batch(*ops))
        status = self.repo.ok("status")
        self.assertEqual(status["entities"], 3000)
        self.assertGreaterEqual(status["relations"], 4500)
        self.assertEqual(out["written"], len(ops))
        start = time.monotonic()
        r = self.repo.run("--compact", "validate")
        elapsed = time.monotonic() - start
        self.assertEqual(r.returncode, 0, r.stderr[:500])
        self.assertTrue(json.loads(r.stdout)["valid"])
        self.assertLess(elapsed, 10.0, f"validate took {elapsed:.1f}s")
        start = time.monotonic()
        self.repo.ok("neighbors", "--id", "area:area-0", "--depth", "3")
        self.assertLess(time.monotonic() - start, 10.0)


if __name__ == "__main__":
    unittest.main(verbosity=1)
