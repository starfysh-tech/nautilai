#!/usr/bin/env python3
"""Self-contained tests for comment-hygiene's comments.py.

Builds throwaway git repos under a temp dir. No network beyond a loopback
server, no third-party runner.
Run directly:

    python3 comment-hygiene/tests/test_comments.py
"""
import http.server
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

# Loaded by path: the script ships standalone, not as an importable package.
_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "comments.py"
_spec = importlib.util.spec_from_file_location("comments", _SCRIPT)
assert _spec and _spec.loader, f"cannot load comments.py at {_SCRIPT}"
ch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ch)

GIT = shutil.which("git")
assert GIT, "these tests need git on PATH"
FAILURES = []


def check(label, cond, detail=""):
    """Print ok or FAIL for one assertion and record failures."""
    if cond:
        print(f"  ok   {label}")
    else:
        print(f"  FAIL {label} {detail}")
        FAILURES.append(label)


def bodies(text, lang):
    """Comment texts the lexer finds, in order."""
    ft = ch.FileText(text)
    return [c["text"] for c in ch.build_comments(ft, ch.lex(text, lang))]


def rules(text, lang):
    """Return (rule, kind, line) per candidate, plus exempt and note, for text."""
    _, cands, exempt, note = ch.analyze_text(text, lang)
    return [(c["rule"], c["kind"], c["line"]) for c in cands], exempt, note


def run(args, cwd):
    """Run comments.py with args in cwd and return its stdout."""
    return subprocess.run([sys.executable, str(_SCRIPT), *args], cwd=cwd,
                          capture_output=True, text=True, check=True).stdout


def make_repo(files):
    """Commit files to a new git repo in a temp dir and return its path."""
    root = tempfile.mkdtemp(prefix="ch-test-")
    for rel, body in files.items():
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    for cmd in (["init", "-q"], ["config", "user.email", "t@example.com"],
                ["config", "user.name", "t"], ["add", "-A"], ["commit", "-qm", "init"]):
        subprocess.run([GIT, *cmd], cwd=root, check=True, capture_output=True)
    return root


print("lexer: string literals are not comments")
check("js double-quoted // is a string",
      bodies('const u = "http://x.org // no";\n', "js") == [])
check("js single-quoted with escape",
      bodies("const s = 'it\\'s // no'; // yes\n", "js") == ["yes"])
check("js template literal spans lines",
      bodies("const t = `a\n// no\n`; // yes\n", "js") == ["yes"])
check("applescript line and block comments",
      bodies('set x to "-- no" -- yes\n(* block *)\n', "applescript") == ["yes", "block"])
check("python # inside string", bodies('s = "# no"  # yes\n', "python") == ["yes"])
check("python triple-quoted string is not a comment",
      bodies('x = """\n# no\n"""\n', "python") == [])
check("shell ${#arr} is not a comment",
      bodies('echo "${#arr[@]}" ${#x} # yes\n', "shell") == ["yes"])
check("shell heredoc body is skipped",
      bodies("cat <<EOF\n# no\nEOF\n# yes\n", "shell") == ["yes"])
check("rust lifetime does not open a string",
      bodies("fn f<'a>(x: &'a str) {} // yes\n", "rust") == ["yes"])
check("c char literal with quote", bodies("char c = '\"'; // yes\n", "c") == ["yes"])
check("yaml apostrophe in plain scalar", bodies("k: it's fine # yes\n", "yaml") == ["yes"])
check("scss url() is not a comment",
      bodies("a { b: url(http://x.org/i.png); } // yes\n", "scss") == ["yes"])
check("sql line and block", bodies("select 1; -- one\n/* two */\n", "sql") == ["one", "two"])
check("html comment", bodies("<p>x</p><!-- note -->\n", "html") == ["note"])
check("consecutive line comments merge",
      bodies("// a\n// b\nx();\n// c\n", "js") == ["a\nb", "c"])

print("rules")
r, _, _ = rules("i = i + 1; // add one to i\n", "js")
check("R1 restates the line", ("R1", "restates-code", 1) in r, r)
r, _, _ = rules("if (x) {\n  y();\n} // if\n", "js")
check("R1 closing-brace label", ("R1", "closing-label", 3) in r, r)
r, _, _ = rules("// Retry because the upstream API drops the first request after idle.\nretry();\n", "js")
check("a why-comment is not flagged", r == [], r)
r, _, _ = rules("// TODO fix\n// TODO(ann): ok\n// FIXME #12 ok\n// TODO see ABC-42\n", "js")
check("R9 only the unowned TODO", [x for x in r if x[0] == "R9"] == [("R9", "todo-no-owner", 1)], r)
r, _, _ = rules("// copied from stackoverflow\nx();\n// adapted from https://a.example/b\ny();\n", "js")
check("R6 copied with no link only", [x for x in r if x[0] == "R6"] == [("R6", "copied-no-source", 1)], r)
r, _, _ = rules("# see http://docs.example.net/a\n# see https://ok.example/b\n# ns http://www.w3.org/2000/svg\n", "python")
check("R7 flags only insecure http", [x for x in r if x[0] == "R7"] == [("R7", "insecure-url", 1)], r)
r, _, _ = rules("x = 1\n# result = compute(x)\n# print(result)\ny = 2\n", "python")
check("commented-out code block", ("CODE", "commented-out-code", 2) in r, r)
r, _, _ = rules("# We cache the token here because refresh is slow.\nx = 1\n", "python")
check("prose is not commented-out code", r == [], r)
r, _, _ = rules("// the handlers load db.ts and\n// import it transitively. If .env is absent,\n"
               "// seed a dummy value.\nconst a = 1;\n", "js")
check("prose line starting with a keyword is not code", r == [], r)
r, _, _ = rules("# Article files are named NN-<slug(title)>.md;\n# the evals reverse this.\nx = 1\n", "python")
check("prose ending in ';' is not code", r == [], r)
r, _, _ = rules("let a = 1\n// Risk = volume / 3000\n// Volume = length * log2(vocabulary)\nlet b = 2\n", "swift")
check("documented formula is not code", [x for x in r if x[0] == "CODE"] == [], r)
r, _, _ = rules("x = 1\n# return cached\ny = 2\n", "python")
check("lone keyword line is still code", ("CODE", "commented-out-code", 2) in r, r)
r, _, _ = rules("// The token is lifted from the stored URL.\nx();\n", "js")
check("'lifted from' prose is not R6", [x for x in r if x[0] == "R6"] == [], r)
r, _, _ = rules("// Don't touch this, it's magic\nx();\n", "js")
check("R3 warning hint", ("R3", "warning-comment", 1) in r, r)
r, _, _ = rules('def g(x, y):\n    """Do g.\n\n    Args:\n        x: one\n        z: gone\n    """\n', "python")
check("STALE docstring names a missing param", ("STALE", "docstring-params", 2) in r, r)
r, _, _ = rules('def g(x, y):\n    """Do g.\n\n    Args:\n        x: one\n        y: two\n    """\n', "python")
check("matching docstring is not stale", r == [], r)

print("exemptions")
r, ex, _ = rules("// Copyright 2024 Example. Licensed under MIT.\n/* eslint-disable no-console */\nx();\n", "js")
check("license and directive are exempt", r == [] and ex == {"license": 1, "directive": 1}, (r, ex))
r, ex, _ = rules("#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\nimport os  # noqa: F401\n", "python")
check("shebang, encoding, noqa exempt", r == [] and ex == {"shebang": 1, "encoding": 1, "directive": 1}, (r, ex))
r, ex, note = rules("// Code generated by protoc. DO NOT EDIT.\npackage x\n// TODO nope\n", "go")
check("generated file skipped", note == "generated" and r == [], (r, note))
r, _, _ = rules("/**\n * Adds. TODO later\n * @param {number} a\n */\nfunction f(a) {}\n", "js")
check("doc comment gets inventory rules only", r == [("R9", "todo-no-owner", 2)], r)

print("scan, report and diff end to end")
root = make_repo({
    "src/a.js": "x();\nif (x) {\n  y();\n} // if\n// const old = f();\n// old.run();\nz();\n",
    "src/b.py": "x = 1\n# t = compute(x)\n# print(t)\ntotal = 2  # trailing note\n",
    "node_modules/v/i.js": "// TODO vendored\n",
    "README.md": "# Title\n",
    "data.xyz": "?\n",
})
out = tempfile.mkdtemp(prefix="ch-out-")
summary = json.loads(run(["scan", ".", "--out", out], root))
scan = json.load(open(os.path.join(out, "scan.json")))
check("vendored file not scanned", "node_modules/v/i.js" in scan["files_not_scanned"].get("vendored or build dir", []))
check("unknown type listed", any(k.startswith("unknown type") for k in scan["files_not_scanned"]))
check("markdown counted as not code", scan["not_code"].get(".md") == 1, scan["not_code"])
check("summary counts candidates", summary["candidates"] == len(scan["candidates"]) == 3, summary)
run(["report", out], root)
report = open(os.path.join(out, "report.md")).read()
check("report lists file:line", "`src/a.js:4`" in report, report[:400])
diff = json.loads(run(["diff", out], root))
check("diff applies the auto-fix edits", diff["edits"] == 3 and not diff["refused"], diff)
chk = subprocess.run([GIT, "apply", "--check", diff["patch"]], cwd=root, capture_output=True,
                     text=True, check=False)
check("git apply --check passes", chk.returncode == 0, chk.stderr)
subprocess.run([GIT, "apply", diff["patch"]], cwd=root, check=True)
check("code untouched after apply",
      Path(root, "src/a.js").read_text() == "x();\nif (x) {\n  y();\n}\nz();\n",
      Path(root, "src/a.js").read_text())
check("python trailing note kept",
      Path(root, "src/b.py").read_text() == "x = 1\ntotal = 2  # trailing note\n")

print("diff safety")
root2 = make_repo({"a.js": "x(); // old note\nlet y = 2; // y\n"})
out2 = tempfile.mkdtemp(prefix="ch-out-")
json.dump(dict(root=root2, findings=[
    dict(id="M1", file="a.js", line=1, end_line=1, rule="R1", disposition="ask-user",
         text="old note", edit=dict(action="replace", text="new note")),
    dict(id="M2", file="a.js", line=2, end_line=2, rule="R1", disposition="ask-user",
         text="y", edit=dict(action="delete")),
]), open(os.path.join(out2, "findings.json"), "w"))
d = json.loads(run(["diff", out2, "--ids", "M1,M2"], root2))
subprocess.run([GIT, "apply", d["patch"]], cwd=root2, check=True)
check("replace keeps code and marker", Path(root2, "a.js").read_text() == "x(); // new note\nlet y = 2;\n",
      Path(root2, "a.js").read_text())
subprocess.run([GIT, "checkout", "-q", "--", "a.js"], cwd=root2, check=True)
json.dump(dict(root=root2, findings=[
    dict(id="M3", file="a.js", line=2, end_line=2, rule="R1", disposition="ask-user",
         text="", edit=dict(action="replace", text="x */ evil(); /*")),
]), open(os.path.join(out2, "findings.json"), "w"))
Path(root2, "b.js").write_text("/* note */ x();\n")
d = json.loads(run(["diff", out2, "--ids", "M3"], root2))
check("line comment replace with code-looking text stays a comment", d["edits"] == 1, d)
json.dump(dict(root=root2, findings=[
    dict(id="M4", file="a.js", line=1, end_line=1, rule="R1", disposition="auto-fix", text="old note"),
]), open(os.path.join(out2, "findings.json"), "w"))
Path(root2, "a.js").write_text("x(); // old note\nlet y = 3; // y\n")
d = json.loads(run(["diff", out2], root2))
check("refuses a file with uncommitted changes",
      d["edits"] == 0 and d["refused"] and "uncommitted" in d["refused"][0]["reason"], d)
subprocess.run([GIT, "checkout", "-q", "--", "a.js"], cwd=root2, check=True)
json.dump(dict(root=root2, findings=[
    dict(id="M5", file="a.js", line=1, end_line=1, rule="R1", disposition="auto-fix", text="something else"),
]), open(os.path.join(out2, "findings.json"), "w"))
d = json.loads(run(["diff", out2], root2))
check("refuses when the comment changed since the scan", d["edits"] == 0 and d["refused"], d)
json.dump(dict(root=root2, findings=[
    dict(id="M6", file="../escape.js", line=1, end_line=1, rule="R1", disposition="auto-fix", text="x"),
]), open(os.path.join(out2, "findings.json"), "w"))
d = json.loads(run(["diff", out2], root2))
check("refuses a finding whose path leaves the repo",
      d["edits"] == 0 and "outside" in d["refused"][0]["reason"], d)
empty = tempfile.mkdtemp(prefix="ch-out-")
bad = subprocess.run([sys.executable, str(_SCRIPT), "report", empty], capture_output=True,
                     text=True, check=False)
check("report on a dir with no scan says what to run",
      bad.returncode == 1 and "run `comments.py scan" in bad.stderr, bad.stderr)
text = "a = 1  # one\n"
new, errs = ch.apply_edits(text, "python", [dict(line=1, action="replace", text="one")])
check("apply_edits keeps the code skeleton", ch.skeleton(new, "python") == ch.skeleton(text, "python") and not errs)
new, errs = ch.apply_edits("a = 1\n", "python", [dict(line=1, action="delete")])
check("an edit on a code line is refused", errs and new is None, errs)
new, errs = ch.apply_edits('"""Doc."""\n', "python", [dict(line=1, action="delete")])
check("a docstring is never edited", errs and new is None, errs)

print()
check("link check never opens non-http schemes",
      ch.check_links({"file:///etc/passwd", "ftp://example.com/x"}) == {})

check("a Title-case label before a shape is not code",
      not ch.code_like("Format: { THEME_NAME: CSS_SELECTOR }"))

class _Links(http.server.BaseHTTPRequestHandler):
    """Loopback server: /moved redirects to /ok, /nohead refuses HEAD, /gone is 404."""

    def _answer(self, head):
        """Send the status the route table gives for this path."""
        if self.path == "/moved":
            self.send_response(301)
            self.send_header("Location", "/ok")
        elif self.path == "/nohead" and head:
            self.send_response(405)
        else:
            self.send_response(200 if self.path in ("/ok", "/nohead") else 404)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_HEAD(self):  # noqa: N802 - http.server's method name
        """Answer HEAD from the route table."""
        self._answer(True)

    def do_GET(self):  # noqa: N802 - http.server's method name
        """Answer GET from the route table."""
        self._answer(False)

    def log_message(self, *args):
        """Keep request lines out of the test output."""


_srv = http.server.HTTPServer(("127.0.0.1", 0), _Links)
threading.Thread(target=_srv.serve_forever, daemon=True).start()
_base = f"http://127.0.0.1:{_srv.server_port}"
_saved = {k: os.environ.pop(k) for k in list(os.environ) if k.lower().endswith("_proxy")}
try:
    got = ch.check_links({f"{_base}/moved", f"{_base}/nohead", f"{_base}/gone"})
finally:
    os.environ.update(_saved)
    _srv.shutdown()
check("link check follows redirects, retries HEAD refusals with GET, reports 404",
      got == {f"{_base}/moved": 200, f"{_base}/nohead": 200, f"{_base}/gone": 404}, got)


if FAILURES:
    print(f"{len(FAILURES)} failure(s): {', '.join(FAILURES)}")
    sys.exit(1)
print("all comment-hygiene tests passed")
