"""Check Codex packaging against the linked release and Claude catalog."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf8"))


def check():
    upstream = read(".claude-plugin/marketplace.json")
    catalog = read(".agents/plugins/marketplace.json")
    versions = read("release-please-config.json")["packages"]["."]["extra-files"]
    entries = {entry["name"]: entry for entry in catalog["plugins"]}
    assert catalog["name"] == upstream["name"]
    assert len(entries) == len(catalog["plugins"])
    assert entries.keys() == {p["name"] for p in upstream["plugins"]}
    count = 0
    for plugin in upstream["plugins"]:
        name = plugin["name"]
        assert entries[name]["source"] == {"source": "local", "path": "./" + name}, name
        assert entries[name]["policy"]["installation"] == "AVAILABLE", name
        docs = [(ROOT / name / "README.md").read_text(encoding="utf8"),
                (ROOT / f"docs/plugins/{name}.html").read_text(encoding="utf8")]
        assert all(f"codex plugin add {name}@nautilai" in doc for doc in docs), name
        path = f"{name}/plugin.json"
        manifest = read(path)
        assert manifest["$schema"] == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json", path
        assert manifest["name"] == name and manifest["version"] == plugin["version"], path
        assert {"type": "json", "path": path, "jsonpath": "$.version"} in versions, path
        skills = list((ROOT / name / "skills").glob("*/SKILL.md"))
        assert skills, name
        for skill in skills:
            front, body = skill.read_text(encoding="utf8").split("---\n", 2)[1:]
            invocation = f"${name}:{skill.parent.name}"
            assert all(invocation in doc for doc in docs), invocation
            assert "**Codex**" in body, skill
            if "disable-model-invocation: true" in front:
                policy = skill.parent / "agents/openai.yaml"
                assert "  allow_implicit_invocation: false" in policy.read_text().splitlines(), policy
            count += 1
    print(f"Codex catalog OK: {len(entries)} plugins, {count} skills")


if __name__ == "__main__":
    check()
