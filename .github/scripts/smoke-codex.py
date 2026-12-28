"""Install the local catalog into a disposable Codex home and verify discovery."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def smoke(home):
    def codex(*args):
        return subprocess.check_output(
            ["codex", "plugin", *args], cwd=ROOT, env=dict(os.environ, CODEX_HOME=home),
            text=True, timeout=60,
        )

    codex("marketplace", "add", str(ROOT))
    catalog = json.loads((ROOT / ".agents/plugins/marketplace.json").read_text())
    expected = {p["name"] + "@" + catalog["name"] for p in catalog["plugins"]}
    for plugin in sorted(expected):
        result = json.loads(codex("add", plugin, "--json"))
        assert result["pluginId"] == plugin, result
        source = ROOT / result["name"]
        cache = Path(result["installedPath"])
        for item in (source / "skills").glob("*/SKILL.md"):
            assert (cache / item.relative_to(source)).read_bytes() == item.read_bytes(), item
    installed = json.loads(codex("list", "--marketplace", catalog["name"], "--json"))
    assert {p["pluginId"] for p in installed["installed"] if p["enabled"]} == expected
    print(f"Installed and enabled {len(expected)} plugins in a temporary CODEX_HOME")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        smoke(temp)
