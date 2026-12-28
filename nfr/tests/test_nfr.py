import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


class Gate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith("GIT_")}
        self.git("init", "-q", "--template=")
        self.plan = self.root / ".nfr/plan.yaml"
        self.plan.parent.mkdir()
        self.plan.write_text("change: old\nchecks: {custom.unit: old}\n")
        self.policy = {
            "skip": ["docs/*", "nfr.yaml"],
            "categories": {
                "custom": {"checks": {"unit": [sys.executable, "-c", "print('proof')"]}},
                "disabled": False,
                "observability": "advisory",
                "accessibility": {"paths": ["web/*"], "checks": {"axe": ["false"]}},
            },
        }
        self.save()
        self.git("add", ".")
        self.git("-c", "user.name=test", "-c", "user.email=test@example.org",
                 "commit", "-qm", "base")
        (self.root / "app.py").touch()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, env=self.env, check=True)

    def save(self):
        (self.root / "nfr.yaml").write_text(yaml.safe_dump(self.policy))

    def gate(self, status, *args):
        run = subprocess.run([sys.executable, ROOT / "scripts/nfr.py",
                              *(args or ["--base", "HEAD"])], cwd=self.root,
                             env=dict(self.env, GITHUB_OUTPUT=str(self.root / ".git/output")),
                             capture_output=True, text=True, check=False)
        self.assertEqual(status, run.returncode, run.stdout + run.stderr)
        return run.stdout + run.stderr

    def test_stale_or_missing_warns(self):
        self.assertIn("::warning::", self.gate(0))
        self.plan.unlink()
        self.assertIn("::warning::", self.gate(0))
        self.assertEqual("missing=true\n" * 2, (self.root / ".git/output").read_text())

    def test_ci_scope(self):
        self.plan.write_text("change: API\nchecks: {custom.unit: app.py tests}\n")
        self.assertNotIn("proof", self.gate(0, "--base", "HEAD", "--scope"))
        self.assertEqual("run=true\n", (self.root / ".git/output").read_text())

    def test_skip(self):
        (self.root / "docs").mkdir()
        (self.root / "app.py").rename(self.root / "docs/app.py")
        self.assertIn("Skipped", self.gate(0))

    def test_plan_vs_run(self):
        self.plan.write_text("change: API\nchecks: {custom.unit: app.py tests}\n")
        self.assertNotIn("proof", self.gate(0, "--plan", "app.py"))
        self.assertIn("accessibility.axe", self.gate(1, "--plan", "web/index.ts"))
        self.git("add", ".")
        self.assertIn("proof", self.gate(0, "--base", "HEAD", "--staged"))
        self.assertIn("Advisory", self.gate(0))

    def test_invalid_plans(self):
        for checks in ["{}", "{custom.unit: assumed}", "{unknown.unit: pass}",
                       "{custom.unit: pass, custom.unit: pass}", "{observability.log: ok}",
                       "{custom.unit: [true]}"]:
            with self.subTest(checks=checks):
                self.plan.write_text(f"change: API\nchecks: {checks}\n")
                self.gate(1)

    def test_failed_or_missing_tool(self):
        self.plan.write_text("change: API\nchecks: {custom.unit: app.py tests}\n")
        for command in [["false"], ["nonexistent-nfr-tool"]]:
            self.policy["categories"]["custom"]["checks"]["unit"] = command
            self.save()
            self.assertIn("custom.unit", self.gate(1))

    def test_template(self):
        policy = yaml.safe_load((ROOT / "templates/nfr.yaml").read_text())
        self.policy = policy
        self.save()
        checks = {f"{name}.{key}": "verified in src" for name, spec in policy["categories"].items()
                  if isinstance(spec, dict) for key in spec["checks"]}
        self.plan.write_text(yaml.safe_dump({"change": "web app", "checks": checks}))
        self.gate(0, "--plan", "web/index.ts")

    def test_budgets(self):
        (self.root / "package.json").write_text('{"dependencies":{"a":"1"}}')
        for name, path in [("dependencies", "package.json"), ("bundle", "dist")]:
            if name == "bundle":
                (self.root / path).mkdir()
                (self.root / path / "app.js").write_text("a")
            for limit in (0, 1):
                run = subprocess.run([sys.executable, ROOT / "scripts/budget.py",
                                      name, path, str(limit)], cwd=self.root, check=False)
                self.assertEqual(run.returncode, 1 - limit)


if __name__ == "__main__":
    unittest.main()
