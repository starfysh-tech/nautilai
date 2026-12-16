#!/usr/bin/env python3
"""comment-hygiene scanner: find, report on, and safely remove code comments.

Stdlib only, Python 3.9+. Three subcommands:

  scan PATH [--out DIR] [--check-links] [--sample N]
      Walk the tracked files of the git repo that holds PATH, extract comments
      with a per-language lexer that skips string literals, and write scan.json:
      rule candidates, inventories (URLs, issue references, TODO total), exempt
      counts, files not scanned, and a sample of comments for the model to judge.

  report DIR
      Merge DIR/scan.json with the model's verdicts in DIR/triage.json (optional)
      into DIR/report.md and DIR/findings.json.

  diff DIR [--ids ID,ID] [--dispositions auto-fix,ask-user]
      Build DIR/clean.patch from the edits in DIR/findings.json. Every edit is
      checked: the target must be a comment, the file must have no uncommitted
      changes, and the file with all comments stripped must be identical before
      and after. The patch is never applied here; the user applies it after
      reading it.

Network is used only by `scan --check-links`.
"""
import argparse
import bisect
import datetime
import difflib
import fnmatch
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request

# --------------------------------------------------------------------------
# Language table
# --------------------------------------------------------------------------
# line:   line-comment markers
# block:  (open, close) block-comment pairs
# strings: quote characters whose strings end at the closing quote or the end
#          of the line (unterminated strings stop at the newline so one bad
#          guess can't swallow the rest of a file)
# multi:  delimiters of strings that may span lines (python triple quotes,
#          JS template literals, Go raw strings)
# chars:  `'` opens a char literal only when it closes within the char
#          (Rust lifetimes, C chars)
# ws:     comment markers that count only at a word boundary (shell `#`)
# quote_ws: quotes open a string only after whitespace or punctuation
#          (YAML plain scalars like it's)
# doc_line / doc_block: markers that make a comment a doc comment
# heredoc: shell/ruby heredocs are skipped

C_LIKE = dict(line=["//"], block=[("/*", "*/")], strings=['"'], chars=True,
              doc_line=["///", "//!"], doc_block=["/**", "/*!"])
JS_LIKE = dict(line=["//"], block=[("/*", "*/")], strings=['"', "'"], multi=["`"],
               doc_block=["/**"])
HASH = dict(line=["#"], strings=['"', "'"], ws=["#"], heredoc=True)

LANGS = {
    "c": C_LIKE,
    "go": dict(C_LIKE, multi=["`"]),
    "rust": C_LIKE,
    "java": dict(C_LIKE, multi=['"""']),
    "kotlin": dict(C_LIKE, multi=['"""']),
    "swift": dict(C_LIKE, chars=False, multi=['"""']),
    "csharp": C_LIKE,
    "scala": dict(C_LIKE, multi=['"""']),
    "dart": dict(JS_LIKE, multi=['"""', "'''"], doc_line=["///"]),
    "js": JS_LIKE,
    "php": dict(JS_LIKE, multi=[], line=["//", "#"], ws=["#"]),
    "python": dict(line=["#"], strings=['"', "'"], multi=['"""', "'''"], docstrings=True),
    "shell": HASH,
    "ruby": dict(HASH, ws=[]),
    "perl": HASH,
    "r": dict(line=["#"], strings=['"', "'"]),
    "elixir": dict(line=["#"], strings=['"', "'"], multi=['"""']),
    "yaml": dict(line=["#"], strings=['"', "'"], ws=["#"], quote_ws=True),
    "toml": dict(line=["#"], strings=['"', "'"], multi=['"""', "'''"], ws=["#"], quote_ws=True),
    "make": dict(line=["#"], strings=[], ws=[]),
    "hcl": dict(line=["#", "//"], block=[("/*", "*/")], strings=['"'], heredoc=True),
    "nix": dict(line=["#"], block=[("/*", "*/")], strings=['"'], multi=["''"]),
    "sql": dict(line=["--"], block=[("/*", "*/")], strings=["'"]),
    "lua": dict(line=["--"], block=[("--[[", "]]")], strings=['"', "'"]),
    "applescript": dict(line=["--", "#"], block=[("(*", "*)")], strings=['"']),
    "haskell": dict(line=["--"], block=[("{-", "-}")], strings=['"']),
    "powershell": dict(line=["#"], block=[("<#", "#>")], strings=['"', "'"], ws=["#"]),
    "html": dict(line=[], block=[("<!--", "-->")], strings=[]),
    "css": dict(line=[], block=[("/*", "*/")], strings=['"', "'"]),
    "scss": dict(line=["//"], block=[("/*", "*/")], strings=['"', "'"], ws=["//"]),
}

EXT = {
    ".c": "c", ".h": "c", ".cc": "c", ".cpp": "c", ".cxx": "c", ".hpp": "c", ".hh": "c",
    ".m": "c", ".mm": "c", ".proto": "c", ".java": "java", ".kt": "kotlin", ".kts": "kotlin",
    ".go": "go", ".rs": "rust", ".swift": "swift", ".cs": "csharp", ".scala": "scala",
    ".dart": "dart", ".groovy": "java", ".gradle": "java",
    ".js": "js", ".jsx": "js", ".mjs": "js", ".cjs": "js", ".ts": "js", ".tsx": "js",
    ".mts": "js", ".cts": "js", ".php": "php",
    ".py": "python", ".pyi": "python",
    ".sh": "shell", ".bash": "shell", ".zsh": "shell", ".ksh": "shell", ".fish": "shell",
    ".rb": "ruby", ".rake": "ruby", ".pl": "perl", ".pm": "perl", ".r": "r", ".R": "r",
    ".ex": "elixir", ".exs": "elixir",
    ".yml": "yaml", ".yaml": "yaml", ".toml": "toml", ".tf": "hcl", ".hcl": "hcl",
    ".nix": "nix", ".cmake": "make", ".mk": "make",
    ".sql": "sql", ".lua": "lua", ".applescript": "applescript", ".hs": "haskell", ".ps1": "powershell", ".psm1": "powershell",
    ".html": "html", ".htm": "html", ".xml": "html", ".svg": "html", ".vue": "html",
    ".svelte": "html", ".xhtml": "html", ".plist": "html",
    ".css": "css", ".scss": "scss", ".less": "scss", ".sass": "scss",
}
NAMES = {
    "Makefile": "make", "GNUmakefile": "make", "makefile": "make", "Dockerfile": "shell",
    "Containerfile": "shell", "Rakefile": "ruby", "Gemfile": "ruby", "Brewfile": "ruby",
    "CMakeLists.txt": "make", "Justfile": "make", "justfile": "make", ".bashrc": "shell",
    ".zshrc": "shell", ".profile": "shell", ".gitignore": None,
}
# Files with no comment syntax, or prose: not code, listed separately so the
# report doesn't call them unscanned code.
NOT_CODE_EXT = {
    ".md", ".mdx", ".txt", ".rst", ".json", ".lock", ".csv", ".tsv", ".png", ".jpg",
    ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".woff", ".woff2", ".ttf", ".otf", ".eot",
    ".zip", ".gz", ".tgz", ".jar", ".mp4", ".mp3", ".wav", ".mov", ".bin", ".exe",
    ".so", ".dylib", ".dll", ".a", ".o", ".class", ".pyc", ".map", ".snap", ".ipynb",
    ".env", ".example", ".tsbuildinfo",
}

VENDOR_DIRS = {"vendor", "node_modules", "third_party", "third-party", "dist", "build",
               "bower_components", ".venv", "venv", "Pods", "__pycache__", ".next",
               "target", "out", ".yarn"}
LOCK_FILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "Cargo.lock",
              "poetry.lock", "Gemfile.lock", "composer.lock", "go.sum", "uv.lock",
              "Pipfile.lock", "bun.lockb", "flake.lock", "mix.lock", "Podfile.lock",
              "packages.lock.json", "gradle.lockfile"}
MAX_BYTES = 1_000_000

# --------------------------------------------------------------------------
# Lexer
# --------------------------------------------------------------------------
CHAR_RE = re.compile(r"'(?:\\u\{[0-9a-fA-F]+\}|\\x[0-9a-fA-F]{2}|\\.|[^\\'\n])'")
HEREDOC_RE = re.compile(r"<<[-~]?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
WORD_BOUNDARY = set(" \t;|&()")
QUOTE_OPENERS = set(" \t=:([{,!")


def lex(text, lang):
    """Return comment spans: dicts with start, end, marker, kind (line/block/doc).

    Python docstrings come back with kind "docstring": they are string
    literals, never stripped from the code skeleton, and never edited.
    """
    cfg = LANGS[lang]
    line_m = sorted(cfg.get("line", []), key=len, reverse=True)
    block_m = sorted(cfg.get("block", []), key=lambda p: len(p[0]), reverse=True)
    strings = cfg.get("strings", [])
    multi = sorted(cfg.get("multi", []), key=len, reverse=True)
    ws = set(cfg.get("ws", []))
    doc_line = cfg.get("doc_line", [])
    doc_block = cfg.get("doc_block", [])
    out = []
    i, n = 0, len(text)
    pending_heredoc = None
    firsts = {"\n"} | {m[0] for m in line_m + multi + list(strings)} | {p[0][0] for p in block_m}
    if cfg.get("chars"):
        firsts.add("'")
    if cfg.get("heredoc"):
        firsts.add("<")
    jump = re.compile("[" + "".join(re.escape(c) for c in sorted(firsts)) + "]")
    while i < n:
        ch = text[i]
        if ch not in firsts:
            m = jump.search(text, i)
            if not m:
                break
            i = m.start()
            ch = text[i]
        if ch == "\n":
            i += 1
            if pending_heredoc:
                # skip heredoc body up to its terminator line
                term = pending_heredoc
                pending_heredoc = None
                while i < n:
                    j = text.find("\n", i)
                    j = n if j == -1 else j
                    if text[i:j].strip() == term:
                        i = j
                        break
                    i = j + 1
            continue
        # multi-line strings
        hit = next((m for m in multi if text.startswith(m, i)), None)
        if hit:
            end = text.find(hit, i + len(hit))
            j = n if end == -1 else end + len(hit)
            if cfg.get("docstrings") and hit in ('"""', "'''") and _is_docstring(text, i):
                out.append(dict(start=i, end=j, marker=hit, kind="docstring"))
            i = j
            continue
        # block comments
        hit = next((p for p in block_m if text.startswith(p[0], i)), None)
        if hit and not (hit[0] in ws and not _at_boundary(text, i)):
            end = text.find(hit[1], i + len(hit[0]))
            j = n if end == -1 else end + len(hit[1])
            kind = "doc" if any(text.startswith(d, i) for d in doc_block) and \
                not text.startswith(hit[0] + hit[1], i) else "block"
            out.append(dict(start=i, end=j, marker=hit[0], close=hit[1], kind=kind))
            i = j
            continue
        # line comments
        hit = next((m for m in line_m if text.startswith(m, i)), None)
        if hit and not (hit in ws and not _at_boundary(text, i)):
            j = text.find("\n", i)
            j = n if j == -1 else j
            kind = "doc" if any(text.startswith(d, i) and not text.startswith(d + d[-1], i)
                                for d in doc_line) else "line"
            out.append(dict(start=i, end=j, marker=hit, kind=kind))
            i = j
            continue
        # heredoc start
        if cfg.get("heredoc") and text.startswith("<<", i):
            m = HEREDOC_RE.match(text, i)
            if m:
                pending_heredoc = m.group(2)
                i = m.end()
                continue
        # strings
        if ch == "'" and cfg.get("chars"):
            m = CHAR_RE.match(text, i)
            i = m.end() if m else i + 1
            continue
        if ch in strings:
            if cfg.get("quote_ws") and i > 0 and text[i - 1] not in QUOTE_OPENERS \
                    and text[i - 1] != "\n":
                i += 1
                continue
            j = i + 1
            while j < n and text[j] != ch and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            i = min(j + 1, n)
            continue
        i += 1
    return out


def _at_boundary(text, i):
    return i == 0 or text[i - 1] == "\n" or text[i - 1] in WORD_BOUNDARY


def _is_docstring(text, i):
    """True when a triple-quoted string at i starts a module, class or def body."""
    line_start = text.rfind("\n", 0, i) + 1
    if text[line_start:i].strip():
        return False
    before = text[:line_start].rstrip()
    if not before:
        return True
    lines = before.split("\n")
    code = [ln for ln in lines if ln.strip() and not ln.strip().startswith("#")]
    if not code:
        return True
    if not code[-1].rstrip().endswith(":"):
        return False
    for ln in reversed(code[-12:]):
        s = ln.strip()
        if re.match(r"(async\s+)?def\s|class\s", s):
            return True
        if s.endswith(":") and re.match(r"(if|elif|else|for|while|try|except|finally|with)\b", s):
            return False
    return False


# --------------------------------------------------------------------------
# Comment model
# --------------------------------------------------------------------------
class FileText:
    def __init__(self, text):
        self.text = text
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self.lines = text.split("\n")

    def lineno(self, off):
        return bisect.bisect_right(self.starts, off)

    def col(self, off):
        return off - self.starts[self.lineno(off) - 1]

    def line(self, no):
        return self.lines[no - 1] if 0 < no <= len(self.lines) else ""


def strip_marker(raw, span):
    """Comment body without its markers, one entry per physical line."""
    body = raw
    if span["kind"] in ("block", "doc") and span.get("close"):
        body = body[len(span["marker"]):]
        if body.endswith(span["close"]):
            body = body[: -len(span["close"])]
        if span["kind"] == "doc":
            body = body.lstrip("*!")
        out = []
        for ln in body.split("\n"):
            s = ln.strip()
            if s.startswith("*") and not s.startswith("*/"):
                s = s[1:].strip()
            out.append(s)
        return out
    if span["kind"] == "docstring":
        return [ln.strip() for ln in body[3:-3].split("\n")]
    m = span["marker"]
    body = body[len(m):]
    while body[:1] == m[-1:] and m in ("//", "#", "--"):
        body = body[1:]
    body = body.lstrip("!")
    return [body.strip()]


def build_comments(ft, spans):
    """Group spans into comments; consecutive whole-line line comments merge."""
    comments = []
    for sp in spans:
        sl, el = ft.lineno(sp["start"]), ft.lineno(max(sp["end"] - 1, sp["start"]))
        before = ft.text[ft.starts[sl - 1]:sp["start"]]
        line_end = ft.starts[el] - 1 if el < len(ft.starts) else len(ft.text)
        after = ft.text[sp["end"]:line_end]
        c = dict(start_line=sl, end_line=el, kind=sp["kind"], marker=sp["marker"],
                 spans=[sp], whole_line=not before.strip() and not after.strip(),
                 trailing=bool(before.strip()), code_before=before.strip(),
                 lines=[], col=ft.col(sp["start"]))
        body = strip_marker(ft.text[sp["start"]:sp["end"]], sp)
        c["lines"] = [(sl + k, t) for k, t in enumerate(body)]
        prev = comments[-1] if comments else None
        header = prev and prev["end_line"] <= 2 and (
            ft.text.startswith("#!") or ENCODING_RE.search(prev["lines"][-1][1]))
        if (prev and not header and sp["kind"] == "line" and prev["kind"] == "line" and c["whole_line"]
                and prev["whole_line"] and prev["end_line"] == sl - 1
                and prev["col"] == c["col"] and prev["marker"] == c["marker"]):
            prev["end_line"] = el
            prev["spans"].append(sp)
            prev["lines"].extend(c["lines"])
            continue
        comments.append(c)
    for c in comments:
        c["text"] = "\n".join(t for _, t in c["lines"]).strip()
    return comments


# --------------------------------------------------------------------------
# Exemptions
# --------------------------------------------------------------------------
DIRECTIVE_RE = re.compile(
    r"(eslint-(disable|enable)|eslint\s|prettier-ignore|noqa|type:\s*ignore|pyright:|mypy:|"
    r"pylint:\s*(disable|enable)|isort:|fmt:\s*(off|on|skip)|#?pragma\b|^go:|^\+build|"
    r"@ts-(ignore|expect-error|nocheck|check)|rubocop:|nolint|NOLINT|istanbul ignore|"
    r"c8 ignore|jshint|jscs:|globals?\s|tslint:|biome-ignore|deno-lint|shellcheck\s|"
    r"swiftlint:|ktlint|@formatter:|clang-format|coverage:|pragma:|nosec|nosemgrep|"
    r"cspell:|spell-checker:|webpackChunkName|@vite-ignore|sourceMappingURL|"
    r"^\s*-\*-|vim?:\s*set|^\s*vi:|^\s*ex:|@jsx|@flow|^\s*#region|^\s*#endregion|"
    r"^region\b|^endregion\b|^<reference|^\s*yaml-language-server|^\s*language=|"
    r"^\s*\$schema|^SPDX|^@license|^@preserve|^!|^@vitest-environment|^@jest-environment)",
    re.I)
LICENSE_RE = re.compile(r"(copyright|\(c\)\s*\d{4}|licen[sc]ed?\b|SPDX-License|all rights reserved)", re.I)
ENCODING_RE = re.compile(r"(coding[:=]\s*[-\w.]+|-\*-.*-\*-)")
GEN_PREFIXES = ("#", "//", "/*", "*", "<!--", "--", '"""', "'''", ";", "%")
GENERATED_RE = re.compile(r"(DO NOT EDIT|@generated|Code generated .* DO NOT EDIT|"
                          r"auto-?generated|This file (is|was) (automatically )?generated)", re.I)


def exempt_class(c, ft, idx):
    """Return the exempt class of a comment, or None."""
    text = c["text"]
    first = c["start_line"]
    if first == 1 and c["end_line"] == 1 and c["marker"] == "#" and ft.line(1).startswith("#!"):
        return "shebang"
    if first <= 2 and ENCODING_RE.search(text) and len(text) < 120:
        return "encoding"
    if "SPDX-License-Identifier" in text or (LICENSE_RE.search(text) and idx <= 1 and first <= 40):
        return "license"
    if c["kind"] in ("doc", "docstring"):
        return None  # doc comments are scanned for inventories, report-only
    if DIRECTIVE_RE.search(text):
        return "directive"
    return None


def load_gitattributes(root):
    pats = []
    p = os.path.join(root, ".gitattributes")
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as fh:
            for ln in fh:
                parts = ln.split()
                if len(parts) >= 2 and any(a.startswith(("linguist-generated", "linguist-vendored"))
                                           and not a.endswith("=false") for a in parts[1:]):
                    pats.append(parts[0])
    return pats


def file_skip_reason(rel, gattr):
    parts = rel.split("/")
    name = parts[-1]
    if any(p in VENDOR_DIRS for p in parts[:-1]):
        return "vendored or build dir"
    if name in LOCK_FILES or name.endswith(".lock"):
        return "lock file"
    if ".min." in name:
        return "minified"
    for pat in gattr:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel, pat.lstrip("/")) or \
                fnmatch.fnmatch(name, pat):
            return "generated (gitattributes)"
    return None


def lang_of(rel):
    name = os.path.basename(rel)
    if name in NAMES:
        return NAMES[name]
    if name.startswith("Dockerfile"):
        return "shell"
    ext = os.path.splitext(name)[1]
    return EXT.get(ext) or EXT.get(ext.lower())


# --------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------
URL_RE = re.compile(r"https?://[^\s)>\]\"'`,]+")
SAFE_HTTP = re.compile(r"http://(localhost|127\.|0\.0\.0\.0|\[::1\]|example\.|www\.w3\.org|"
                       r"schemas\.|purl\.org|xmlns\.|ns\.adobe|www\.apache\.org/licenses)", re.I)
ISSUE_RE = re.compile(r"(?:(?<![\w&/])#\d{2,}\b|\bgh-\d+\b|/issues/\d+|/pull/\d+|"
                      r"\b(?!UTF-|SHA-|ISO-|MD-|AES-|RFC-|X-|HTTP-|TLS-|ES-|ECMA-|UCS-)"
                      r"[A-Z][A-Z0-9]{1,9}-\d+\b)")
TODO_RE = re.compile(r"(?<![\w-])(TODO|FIXME|HACK|XXX|@todo)\b")
TODO_OWNER_RE = re.compile(r"(TODO|FIXME|HACK|XXX)\s*(\([^)]+\)|\[[^\]]+\]|@[\w.-]+|:\s*@[\w.-]+)")
COPIED_RE = re.compile(r"\b(copied|borrowed|adapted|ported|stolen|cribbed)\s+"
                       r"(straight\s+)?from\b|stack\s?overflow|\bSO answer\b", re.I)
WARNING_RE = re.compile(r"(not expected to understand|don'?t (touch|change|modify)|do not "
                        r"(touch|change|modify)|black magic|\bmagic\b|here be dragons|no idea why|"
                        r"don'?t know why|not sure why|somehow (this )?works|i have no idea|"
                        r"don'?t ask|it just works|voodoo)", re.I)
CLOSING_RE = re.compile(r"^([}\])]+[;,]?|end\b.*|fi|done|esac|endif|endfor|endwhile|"
                        r"#endif|\)\s*;?)$")
SHORT_DECL_RE = re.compile(r"(?:\b(?:let|var|const|val|int|long|float|double|bool|char|"
                           r"auto|string|String|my|local)\s+)?\b([a-zA-Z]{1,2}\d?)\s*(?::[^=]+)?=[^=]")

STOP = set("a an the of to in on for and or is are be this that it its with by as at from "
           "we our here then so do does if else when into".split())
OPS = {"add": "+", "plus": "+", "increment": "+", "increase": "+", "sum": "+",
       "subtract": "-", "minus": "-", "decrement": "-", "decrease": "-",
       "multiply": "*", "times": "*", "divide": "/", "set": "=", "assign": "=",
       "sets": "=", "equals": "=", "store": "=", "save": "=", "one": "1", "zero": "0",
       "two": "2", "call": "(", "calls": "(", "return": "return", "returns": "return",
       "loop": "for", "iterate": "for", "check": "if", "print": "print", "log": "log",
       "true": "true", "false": "false", "null": "null", "none": "none", "new": "new",
       "create": "new", "import": "import", "imports": "import", "variable": "",
       "value": "", "counter": "", "function": "", "method": ""}

CODE_STRONG = re.compile(
    r"^\s*(?:def |class |return\b|import |from \S+ import |export |public |private |"
    r"protected |static |func |fn |let |var |const |val |if\s*\(|for\s*\(|while\s*\(|"
    r"switch\s*\(|else\b|elif |try\s*[:{]|catch\s*\(|except\b|finally\b|#include|package |"
    r"using |console\.|print\(|printf\(|System\.out|await |async |yield |throw |raise |"
    r"self\.|this\.|\$\w+\s*=|@\w+\(|[\w.]+\([^)]*\)\s*;?\s*$)")
ASSIGN_RE = re.compile(r"^\s*[\w.\[\]'\"]+\s*(?:[+\-*/%|&]?=|:=)\s*\S")


def code_like(line):
    s = line.strip()
    if not s or len(s) > 200:
        return False
    if re.match(r"^(e\.g\.|i\.e\.|note|see|todo|fixme|example|usage)\b", s, re.I):
        return False
    words = re.findall(r"[A-Za-z]+", s)
    stop = sum(1 for w in words if w.lower() in STOP)
    if s.endswith((".", "?", "!")) and not s.endswith((")", "...")) and stop >= 2:
        return False
    if re.search(r"[a-z]{2}[.?!] +[A-Z][a-z]", s) and stop >= 2:
        return False
    # Four plain words in a row reads as a sentence, not code (imports aside).
    if (re.search(r"(?:\b[A-Za-z][a-z]*\b ){3}[A-Za-z][a-z]*\b", s)
            and not re.match(r"^(?:import|from|export|package|using|select|insert|update|"
                             r"delete|create|drop|alter|with|return|if|elif|else|for|while)\b",
                             s, re.I)):
        return False
    # "Risk = volume / 3000" documents a formula; code names rarely start Title-case.
    if re.match(r"^[A-Z][a-z]+\s*=\s*[^=]", s):
        return False
    # "Format: { KEY: VALUE }" or "Example: foo()" labels a shape; it isn't code.
    if re.match(r"^[A-Z][a-z]+:\s+\S", s):
        return False
    if s.endswith((";", "{", "}", "};", "});", "),", "],")) or s in ("}", "]", ")", "end"):
        return True
    if CODE_STRONG.match(s):
        return stop <= 2 or s.endswith((":", ")", ";"))
    if ASSIGN_RE.match(s) and stop <= 1 and len(words) <= 8:
        return True
    return False


def ident_tokens(code):
    toks = set()
    for w in re.findall(r"[A-Za-z_][A-Za-z0-9_]*|\d+|\+\+|--|[+\-*/=<>!]=?|\(", code):
        toks.add(w.lower())
        for part in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", w):
            toks.add(part.lower())
        if w in ("++", "+="):
            toks.add("+")
        if w in ("--", "-="):
            toks.add("-")
    return toks


def restates(comment, code):
    """True when the comment's content words are mostly the code's own tokens."""
    words = [w.lower() for w in re.findall(r"[A-Za-z]+|\d+", comment)]
    if not 2 <= len(words) <= 12 or not code.strip():
        return False
    content = [w for w in words if w not in STOP]
    if len(content) < 2:
        return False
    toks = ident_tokens(code)
    covered = 0
    for w in content:
        stem = w[:-1] if w.endswith("s") and len(w) > 3 else w
        if w in toks or stem in toks or (w in OPS and (OPS[w] in toks or OPS[w] == "")):
            covered += 1
    return covered / len(content) >= 0.8


def next_code_line(ft, after, comment_lines):
    for no in range(after + 1, min(after + 3, len(ft.lines)) + 1):
        s = ft.line(no).strip()
        if s and no not in comment_lines:
            return s
        if not s:
            return ""
    return ""


DOC_PARAM_RE = re.compile(r"^:param\s+(?:[\w\[\], .|]+\s+)?(\*{0,2}\w+)\s*:|^@param\s+(?:\{[^}]*\}\s*)?(\w+)")
GOOGLE_ARGS_RE = re.compile(r"^(?:Args|Arguments|Parameters|Params):\s*$")


def stale_docstring(c, ft):
    """Python docstring params that name no parameter of the def above."""
    if c["kind"] != "docstring":
        return None
    sig_lines = []
    no = c["start_line"] - 1
    while no > 0 and len(sig_lines) < 15:
        s = ft.line(no)
        sig_lines.insert(0, s)
        if re.match(r"\s*(async\s+)?def\s", s):
            break
        if re.match(r"\s*class\s", s):
            return None
        no -= 1
    sig = "\n".join(sig_lines)
    m = re.search(r"def\s+\w+\s*\((.*)\)", sig, re.S)
    if not m:
        return None
    params = set()
    for p in re.split(r",(?![^\[\(]*[\]\)])", m.group(1)):
        name = re.sub(r"[:=].*", "", p, flags=re.S).strip().lstrip("*")
        if name:
            params.add(name)
    params -= {"self", "cls", "/", ""}
    named = []
    in_args = False
    for _, t in c["lines"]:
        mm = DOC_PARAM_RE.match(t)
        if mm:
            named.append((mm.group(1) or mm.group(2)).lstrip("*"))
            continue
        if GOOGLE_ARGS_RE.match(t):
            in_args = True
            continue
        if in_args:
            if re.match(r"^[A-Z][A-Za-z ]+:\s*$", t):
                in_args = False
                continue
            g = re.match(r"^\*{0,2}(\w+)\s*(\([^)]*\))?\s*:(\s|$)", t)
            if g:
                named.append(g.group(1))
    if not named or not params:
        return None
    unknown = [p for p in named if p not in params]
    return unknown or None


def candidate(rule, kind, disp, c, line, why, end_line=None):
    return dict(rule=rule, kind=kind, disposition=disp, line=line,
                end_line=end_line or line, why=why, comment_kind=c["kind"],
                trailing=c["trailing"])


def check_comment(c, ft, comment_lines):
    out = []
    is_doc = c["kind"] in ("doc", "docstring")
    # R9: TODO markers without owner or issue
    for no, t in c["lines"]:
        for m in TODO_RE.finditer(t):
            owned = TODO_OWNER_RE.search(t[m.start():]) or ISSUE_RE.search(t) or URL_RE.search(t)
            if not owned:
                out.append(candidate("R9", "todo-no-owner", "ask-user", c, no,
                                     f"{m.group(1)} with no owner or issue reference"))
            break
    # R6: copied code with no source link
    for k, (no, t) in enumerate(c["lines"]):
        if COPIED_RE.search(t):
            nxt = c["lines"][k + 1][1] if k + 1 < len(c["lines"]) else ""
            if not URL_RE.search(t) and not URL_RE.match(nxt.lstrip("<(")):
                out.append(candidate("R6", "copied-no-source", "ask-user", c, no,
                                     "says code was copied but links no source"))
            break
    # R7: insecure http links
    for no, t in c["lines"]:
        for u in URL_RE.findall(t):
            if u.startswith("http://") and not SAFE_HTTP.match(u):
                out.append(candidate("R7", "insecure-url", "ask-user", c, no,
                                     f"http:// link: {u}"))
    if is_doc:
        unknown = stale_docstring(c, ft)
        if unknown:
            out.append(candidate("STALE", "docstring-params", "ask-user", c, c["start_line"],
                                 "docstring names parameters the function doesn't have: "
                                 + ", ".join(unknown)))
        return out
    # R1: closing-brace labels
    if c["trailing"] and len(c["lines"]) == 1 and CLOSING_RE.match(c["code_before"]) and \
            0 < len(c["text"].split()) <= 6 and not TODO_RE.search(c["text"]):
        out.append(candidate("R1", "closing-label", "auto-fix", c, c["start_line"],
                             "end-of-block label repeats what the brace closes"))
    # R1: comment restates the line it sits on or above
    elif len(c["lines"]) == 1 and not TODO_RE.search(c["text"]):
        code = c["code_before"] if c["trailing"] else (
            next_code_line(ft, c["end_line"], comment_lines) if c["whole_line"] else "")
        if code and restates(c["text"], code):
            out.append(candidate("R1", "restates-code", "ask-user", c, c["start_line"],
                                 "comment repeats the code it describes"))
    # commented-out code: runs of code-like lines
    if c["kind"] in ("line", "block") and not c["trailing"]:
        run = []
        lines = c["lines"]
        for k, (no, t) in enumerate(lines + [(None, "")]):
            if no is not None and code_like(t):
                run.append(no)
                continue
            if no is not None and not t.strip() and run:
                continue
            if run:
                body = dict(lines)
                prev = body.get(run[0] - 1, "").strip()
                in_prose = len(run) == 1 and (
                    body[run[0]].rstrip().endswith(",") or
                    (prev and not code_like(prev) and not prev.endswith((".", "!", "?", ":"))))
                strong = not in_prose and (len(run) >= 2 or any(
                    body[r].rstrip().endswith((";", "{", "}")) or
                    CODE_STRONG.match(body[r]) for r in run))
                if strong:
                    first, last = run[0], run[-1]
                    if c["kind"] == "block":
                        first, last = c["start_line"], c["end_line"]
                    out.append(candidate("CODE", "commented-out-code", "auto-fix", c, first,
                                         f"{len(run)} line(s) of commented-out code", last))
                    if c["kind"] == "block":
                        break
                run = []
    # R2 / R3 hints for the model
    for no, t in c["lines"]:
        if WARNING_RE.search(t):
            out.append(candidate("R3", "warning-comment", "ask-user", c, no,
                                 "warning comment; the code may need fixing instead"))
            break
    if c["trailing"] and SHORT_DECL_RE.search(c["code_before"]) and \
            len(c["text"].split()) >= 2 and not out:
        out.append(candidate("R2", "explains-short-name", "ask-user", c, c["start_line"],
                             "comment explains a short name; a clearer name may replace it"))
    return out


# --------------------------------------------------------------------------
# Scan
# --------------------------------------------------------------------------
def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def git(args, cwd):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=False)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"git {' '.join(args)} failed")
    return r.stdout


def repo_files(path):
    path = os.path.abspath(path)
    base = path if os.path.isdir(path) else os.path.dirname(path)
    try:
        root = git(["rev-parse", "--show-toplevel"], base).strip()
    except (RuntimeError, FileNotFoundError):
        root = base
        files = []
        for d, dirs, fs in os.walk(base):
            dirs[:] = [x for x in dirs if x != ".git"]
            files += [os.path.relpath(os.path.join(d, f), root) for f in fs]
        return root, sorted(f.replace(os.sep, "/") for f in files), False
    rel = os.path.relpath(path, root)
    out = git(["ls-files", "-z", "--", rel if rel != "." else "."], root)
    return root, sorted(f for f in out.split("\0") if f), True


def read_text(abspath):
    try:
        if os.path.getsize(abspath) > MAX_BYTES:
            return None, "too large"
        with open(abspath, "rb") as fh:
            data = fh.read()
    except OSError as e:
        return None, f"unreadable: {e.__class__.__name__}"
    if b"\0" in data[:8192]:
        return None, "binary"
    try:
        return data.decode("utf-8"), None
    except UnicodeDecodeError:
        return data.decode("latin-1"), None


def analyze_text(text, lang):
    """Lex and check one file. Returns (comments, candidates, exempt, file_note)."""
    ft = FileText(text)
    for ln in ft.lines[:15]:
        if GENERATED_RE.search(ln) and ln.lstrip().startswith(GEN_PREFIXES):
            return [], [], {}, "generated"
    spans = lex(text, lang)
    comments = build_comments(ft, spans)
    comment_lines = set()
    for c in comments:
        comment_lines.update(range(c["start_line"], c["end_line"] + 1))
    cands, exempt = [], {}
    for idx, c in enumerate(comments):
        ex = exempt_class(c, ft, idx)
        c["exempt"] = ex
        if ex:
            exempt[ex] = exempt.get(ex, 0) + 1
            continue
        for cd in check_comment(c, ft, comment_lines):
            own = "\n".join(t for no, t in c["lines"] if cd["line"] <= no <= cd["end_line"]).strip()
            cd["text"] = (own or c["text"])[:300]
            cd["comment_start"], cd["comment_end"] = c["start_line"], c["end_line"]
            cd["context"] = [f"{no}: {ft.line(no)}" for no in
                             range(max(1, cd["line"] - 2), min(len(ft.lines), cd["end_line"] + 2) + 1)]
            cands.append(cd)
    return comments, cands, exempt, None


def check_links(urls, limit=200):
    status = {}
    for u in sorted(urls)[:limit]:
        if urllib.parse.urlsplit(u).scheme not in ("http", "https"):
            continue  # never let urlopen reach file:// or custom schemes
        req = urllib.request.Request(u, method="HEAD", headers={"User-Agent": "comment-hygiene"})
        try:
            with urllib.request.urlopen(req, timeout=6) as r:
                status[u] = r.status
        except urllib.error.HTTPError as e:
            if e.code in (403, 405, 429):
                try:
                    g = urllib.request.Request(u, headers={"User-Agent": "comment-hygiene"})
                    with urllib.request.urlopen(g, timeout=6) as r:
                        status[u] = r.status
                        continue
                except urllib.error.HTTPError as e2:
                    status[u] = e2.code
                    continue
                except Exception as e2:  # noqa: BLE001 - any network failure is "unreachable"
                    status[u] = f"error: {e2.__class__.__name__}"
                    continue
            status[u] = e.code
        except Exception as e:  # noqa: BLE001 - any network failure is "unreachable"
            status[u] = f"error: {e.__class__.__name__}"
    return status


def cmd_scan(a):
    root, files, is_git = repo_files(a.path)
    gattr = load_gitattributes(root)
    not_scanned = {}
    not_code = {}
    exempt_total = {}
    candidates, sample_pool = [], []
    urls, issues = {}, {}
    todo_total = 0
    scanned = 0
    comment_total = 0

    def skip(reason, rel):
        not_scanned.setdefault(reason, []).append(rel)

    for rel in files:
        reason = file_skip_reason(rel, gattr)
        if reason:
            skip(reason, rel)
            continue
        lang = lang_of(rel)
        if not lang:
            ext = os.path.splitext(rel)[1].lower() or os.path.basename(rel)
            if ext in NOT_CODE_EXT or os.path.basename(rel).startswith("."):
                not_code[ext] = not_code.get(ext, 0) + 1
            else:
                skip(f"unknown type ({ext})", rel)
            continue
        text, err = read_text(os.path.join(root, rel))
        if text is None:
            skip(err, rel)
            continue
        comments, cands, exempt, note = analyze_text(text, lang)
        if note:
            skip(note, rel)
            continue
        scanned += 1
        for k, v in exempt.items():
            exempt_total[k] = exempt_total.get(k, 0) + v
        for c in comments:
            if c.get("exempt"):
                continue
            comment_total += 1
            for no, t in c["lines"]:
                todo_total += len(TODO_RE.findall(t))
                for u in URL_RE.findall(t):
                    urls.setdefault(u, []).append(f"{rel}:{no}")
                for m in ISSUE_RE.findall(t):
                    issues.setdefault(m, []).append(f"{rel}:{no}")
            if c["kind"] in ("line", "block") and len(c["text"].split()) >= 4:
                sample_pool.append((rel, c, lang))
        for cd in cands:
            cd["file"] = rel
            cd["lang"] = lang
            candidates.append(cd)

    candidates.sort(key=lambda d: (d["file"], d["line"], d["rule"]))
    flagged = {(d["file"], d["comment_start"]) for d in candidates}
    for i, d in enumerate(candidates, 1):
        d["id"] = f"C{i:04d}"
    rng = random.Random(0)
    pool = [p for p in sample_pool if (p[0], p[1]["start_line"]) not in flagged]
    rng.shuffle(pool)
    sample = []
    for i, (rel, c, lang) in enumerate(sorted(pool[: a.sample], key=lambda p: (p[0], p[1]["start_line"])), 1):
        sample.append(dict(id=f"S{i:04d}", file=rel, line=c["start_line"], end_line=c["end_line"],
                           lang=lang, comment_kind=c["kind"], trailing=c["trailing"],
                           text=c["text"][:400], comment_start=c["start_line"],
                           comment_end=c["end_line"]))

    link_status = check_links(urls) if a.check_links else None
    if link_status:
        for u, st in link_status.items():
            if not (isinstance(st, int) and st < 400):
                for loc in urls[u][:5]:
                    rel, no = loc.rsplit(":", 1)
                    candidates.append(dict(id=f"L{len(candidates) + 1:04d}", rule="R7",
                                           kind="dead-link", disposition="ask-user", file=rel,
                                           line=int(no), end_line=int(no), why=f"link returned {st}: {u}",
                                           text=u, comment_kind="line", trailing=False))

    out_dir = a.out or tempfile.mkdtemp(prefix="comment-hygiene-")
    os.makedirs(out_dir, exist_ok=True)
    result = dict(
        tool="comment-hygiene", version=1, root=root, git=is_git,
        scanned_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        files_scanned=scanned, comments_seen=comment_total,
        files_not_scanned={k: sorted(v) for k, v in sorted(not_scanned.items())},
        not_code=dict(sorted(not_code.items())),
        exempt=dict(sorted(exempt_total.items())),
        inventory=dict(todo_total=todo_total,
                       urls=[dict(url=u, where=w[:5], count=len(w),
                                  status=(link_status or {}).get(u)) for u, w in sorted(urls.items())],
                       issue_refs=[dict(ref=k, where=w[:5], count=len(w)) for k, w in sorted(issues.items())],
                       links_checked=bool(a.check_links)),
        candidates=candidates, sample=sample)
    with open(os.path.join(out_dir, "scan.json"), "w") as fh:
        json.dump(result, fh, indent=1)
    by_rule = {}
    for d in candidates:
        by_rule[d["rule"]] = by_rule.get(d["rule"], 0) + 1
    print(json.dumps(dict(out=out_dir, scan=os.path.join(out_dir, "scan.json"),
                          files_scanned=scanned, comments=comment_total,
                          candidates=len(candidates), by_rule=dict(sorted(by_rule.items())),
                          sample=len(sample), todo_total=todo_total), indent=1))
    return 0


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------
RULE_NAMES = {
    "R1": "Comment duplicates the code",
    "R2": "Comment excuses unclear code",
    "R3": "Comment warns instead of the code being fixed",
    "R4": "Confusing comment",
    "R5": "Unidiomatic code with no explanation",
    "R6": "Copied code with no source link",
    "R7": "External link problem",
    "R8": "Bug-fix note",
    "R9": "Incomplete work with no owner",
    "CODE": "Commented-out code",
    "STALE": "Comment contradicts the code",
}


def cmd_report(a):
    scan = read_json(os.path.join(a.dir, "scan.json"))
    tpath = os.path.join(a.dir, "triage.json")
    triage = read_json(tpath) if os.path.isfile(tpath) else None
    items = {d["id"]: d for d in scan["candidates"] + scan["sample"]}
    findings, kept = [], {}
    if triage is None:
        for d in scan["candidates"]:
            findings.append(dict(d, reviewed=False, edit=None, note=""))
    else:
        verdicts = triage.get("verdicts", triage if isinstance(triage, list) else [])
        seen = set()
        for v in verdicts:
            base = items.get(v.get("id"), {})
            seen.add(v.get("id"))
            if v.get("verdict") == "keep":
                r = base.get("rule", v.get("rule", "?"))
                kept[r] = kept.get(r, 0) + 1
                continue
            f = dict(base)
            for k in ("rule", "kind", "file", "line", "end_line", "disposition", "why"):
                if v.get(k) is not None:
                    f[k] = v[k]
            f.update(reviewed=True, note=v.get("note", ""), edit=v.get("edit"),
                     suggestion=v.get("suggestion"))
            f.setdefault("id", v.get("id"))
            findings.append(f)
        for d in scan["candidates"]:
            if d["id"] not in seen:
                findings.append(dict(d, reviewed=False, edit=None, note=""))
    findings.sort(key=lambda f: (f.get("file", ""), f.get("line", 0)))
    with open(os.path.join(a.dir, "findings.json"), "w") as fh:
        json.dump(dict(root=scan["root"], findings=findings, kept=kept), fh, indent=1)

    inv = scan["inventory"]
    by_rule, by_disp = {}, {}
    for f in findings:
        by_rule[f["rule"]] = by_rule.get(f["rule"], 0) + 1
        by_disp[f["disposition"]] = by_disp.get(f["disposition"], 0) + 1
    http = sum(1 for u in inv["urls"] if u["url"].startswith("http://"))
    dead = sum(1 for u in inv["urls"] if u.get("status") is not None and
               not (isinstance(u["status"], int) and u["status"] < 400))
    unowned = sum(1 for f in findings if f["rule"] == "R9")
    L = [f"# Comment hygiene report: {os.path.basename(scan['root'])}", "",
         f"Scanned {scan['files_scanned']} files and {scan['comments_seen']} comments at "
         f"{scan['scanned_at']}." + ("" if triage else " Not yet triaged: every scanner "
                                     "candidate is listed as found."), "",
         "## Summary", "", "| Rule | Findings | Kept after review |", "|---|---:|---:|"]
    for r in RULE_NAMES:
        if by_rule.get(r) or kept.get(r):
            L.append(f"| {r} {RULE_NAMES[r]} | {by_rule.get(r, 0)} | {kept.get(r, 0)} |")
    L += ["", "| Disposition | Count |", "|---|---:|"]
    L += [f"| {k} | {v} |" for k, v in sorted(by_disp.items())]
    L += ["", "## Inventory", "",
          f"- TODO, FIXME, HACK and XXX markers: {inv['todo_total']} ({unowned} with no owner or issue)",
          f"- Links in comments: {len(inv['urls'])} unique ({http} use http://"
          + (f", {dead} failed the link check)" if inv["links_checked"] else
             "; not checked, run with --check-links)"),
          f"- Issue references in comments: {len(inv['issue_refs'])} unique",
          "- Skipped as exempt: " + (", ".join(f"{k} {v}" for k, v in scan["exempt"].items()) or "none")]
    ns = scan["files_not_scanned"]
    if ns:
        L.append("- Files not scanned: " + "; ".join(f"{k} {len(v)}" for k, v in ns.items()))
    L += ["", "## Findings", ""]
    if not findings:
        L.append("None.")
    cur = None
    for f in findings:
        if f["file"] != cur:
            cur = f["file"]
            L += ["", f"### {cur}", ""]
        loc = f"{f['file']}:{f['line']}" + (f"-{f['end_line']}" if f.get("end_line", f["line"]) != f["line"] else "")
        note = (f.get("note") or f.get("why", "")).strip()
        if note and not note.endswith((".", "!", "?")):
            note += "."
        line = f"- `{loc}` {f['rule']} {f.get('kind', '')} ({f['disposition']}): {note}"
        if f.get("edit"):
            e = f["edit"]
            line += " Proposed: " + ("delete the comment" if e.get("action") == "delete"
                                     else f"reword to \"{e.get('text', '')}\"")
        L.append(line)
    sugg = [f for f in findings if f.get("suggestion")]
    if sugg:
        L += ["", "## Code changes suggested (not made)", ""]
        L += [f"- `{f['file']}:{f['line']}` {f['suggestion']}" for f in sugg]
    with open(os.path.join(a.dir, "report.md"), "w") as fh:
        fh.write("\n".join(L) + "\n")
    print(json.dumps(dict(report=os.path.join(a.dir, "report.md"),
                          findings=os.path.join(a.dir, "findings.json"),
                          count=len(findings), by_rule=by_rule, by_disposition=by_disp), indent=1))
    return 0


# --------------------------------------------------------------------------
# Clean (diff only)
# --------------------------------------------------------------------------
def skeleton(text, lang):
    """The file with every comment removed, trailing space and blank lines dropped."""
    spans = [s for s in lex(text, lang) if s["kind"] != "docstring"]
    parts, pos = [], 0
    for s in spans:
        parts.append(text[pos:s["start"]])
        pos = s["end"]
    parts.append(text[pos:])
    return [ln.rstrip() for ln in "".join(parts).split("\n") if ln.strip()]


def apply_edits(text, lang, edits):
    """Apply comment-only edits to text. Returns (new_text, errors)."""
    ft = FileText(text)
    comments = build_comments(ft, lex(text, lang))
    by_line = {}
    for c in comments:
        for no in range(c["start_line"], c["end_line"] + 1):
            by_line.setdefault(no, c)
    lines = text.split("\n")
    drop, errors = set(), []
    repl = {}
    for e in sorted(edits, key=lambda e: e["line"]):
        no, end = e["line"], e.get("end_line") or e["line"]
        c = by_line.get(no)
        if not c or c["kind"] == "docstring":
            errors.append(f"line {no}: no editable comment there")
            continue
        if c["kind"] == "doc":
            errors.append(f"line {no}: doc comments are report-only")
            continue
        if e.get("expect") and not c["text"].startswith(e["expect"][:40].strip()) and \
                e["expect"][:40].strip() not in c["text"]:
            errors.append(f"line {no}: comment changed since the scan")
            continue
        if e["action"] == "delete":
            if c["trailing"]:
                sp = c["spans"][0]
                ln = lines[no - 1]
                col = sp["start"] - ft.starts[no - 1]
                tail = ft.text[sp["end"]:ft.starts[no] - 1 if no < len(ft.starts) else len(ft.text)]
                repl[no] = (ln[:col].rstrip() + tail).rstrip()
            elif c["kind"] == "line":
                if not (c["start_line"] <= no <= end <= c["end_line"]):
                    errors.append(f"line {no}: range runs past the comment")
                    continue
                drop.update(range(no, end + 1))
            elif c["whole_line"]:
                drop.update(range(c["start_line"], c["end_line"] + 1))
            elif c["start_line"] == c["end_line"]:
                sp = c["spans"][0]
                col = sp["start"] - ft.starts[no - 1]
                ln = lines[no - 1]
                repl[no] = (ln[:col] + ln[col + (sp["end"] - sp["start"]):]).rstrip()
            else:
                errors.append(f"line {no}: multi-line block comment shares lines with code")
                continue
        elif e["action"] == "replace":
            new = (e.get("text") or "").strip()
            if not new or "\n" in new or c["start_line"] != c["end_line"] or len(c["spans"]) != 1:
                errors.append(f"line {no}: replace needs a one-line comment and one-line text")
                continue
            sp = c["spans"][0]
            col = sp["start"] - ft.starts[no - 1]
            ln = lines[no - 1]
            close = f" {sp['close']}" if sp.get("close") else ""
            if sp.get("close") and (sp["close"] in new):
                errors.append(f"line {no}: new text contains the comment's closing marker")
                continue
            rest = ln[col + (sp["end"] - sp["start"]):]
            repl[no] = ln[:col] + f"{sp['marker']} {new}{close}" + rest
        else:
            errors.append(f"line {no}: unknown action {e['action']}")
    if errors:
        return None, errors
    out = []
    for i, ln in enumerate(lines, 1):
        if i in drop:
            continue
        out.append(repl.get(i, ln))
    return "\n".join(out), []


def unified(rel, old, new):
    a = old.splitlines(keepends=True)
    b = new.splitlines(keepends=True)
    out = []
    for ln in difflib.unified_diff(a, b, f"a/{rel}", f"b/{rel}"):
        out.append(ln if ln.endswith("\n") else ln + "\n\\ No newline at end of file\n")
    return "".join(out)


def cmd_diff(a):
    data = read_json(os.path.join(a.dir, "findings.json"))
    root = data["root"]
    ids = set(a.ids.split(",")) if a.ids else None
    disps = set(a.dispositions.split(",")) if a.dispositions else {"auto-fix"}
    chosen = [f for f in data["findings"] if f.get("edit") or f.get("disposition") == "auto-fix"]
    sel = []
    for f in chosen:
        if ids is not None:
            if f["id"] in ids:
                sel.append(f)
        elif f.get("disposition") in disps:
            sel.append(f)
    by_file = {}
    for f in sel:
        e = dict(f.get("edit") or {"action": "delete"})
        e["line"] = f["line"]
        if e["action"] == "delete":
            e["end_line"] = f.get("end_line", f["line"])
        e["expect"] = (f.get("text") or "")[:40]
        e["id"] = f["id"]
        by_file.setdefault(f["file"], []).append(e)
    patch, applied, refused = [], [], []
    for rel, edits in sorted(by_file.items()):
        lang = lang_of(rel)
        try:
            dirty = git(["status", "--porcelain", "--", rel], root).strip()
        except (RuntimeError, FileNotFoundError):
            dirty = "not a git repo"
        if dirty:
            refused += [dict(id=e["id"], file=rel, reason="file has uncommitted changes") for e in edits]
            continue
        with open(os.path.join(root, rel), encoding="utf-8") as fh:
            old = fh.read()
        good = []
        for e in edits:
            trial, err = apply_edits(old, lang, [e])
            if err:
                refused.append(dict(id=e["id"], file=rel, reason="; ".join(err)))
            elif skeleton(trial, lang) != skeleton(old, lang):
                refused.append(dict(id=e["id"], file=rel, reason="edit would change code"))
            else:
                good.append(e)
        if not good:
            continue
        new, errs = apply_edits(old, lang, good)
        if errs or skeleton(new, lang) != skeleton(old, lang):
            refused += [dict(id=e["id"], file=rel, reason="edits conflict: " + "; ".join(errs or ["code changed"]))
                        for e in good]
            continue
        applied += [dict(id=e["id"], file=rel, line=e["line"], action=e["action"]) for e in good]
        patch.append(unified(rel, old, new))
    ppath = os.path.join(a.dir, "clean.patch")
    with open(ppath, "w") as fh:
        fh.write("".join(patch))
    print(json.dumps(dict(patch=ppath if patch else None, root=root, edits=len(applied),
                          files=len(patch), applied=applied, refused=refused), indent=1))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="comments.py", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("path", nargs="?", default=".")
    s.add_argument("--out")
    s.add_argument("--check-links", action="store_true")
    s.add_argument("--sample", type=int, default=60)
    r = sub.add_parser("report")
    r.add_argument("dir")
    d = sub.add_parser("diff")
    d.add_argument("dir")
    d.add_argument("--ids")
    d.add_argument("--dispositions")
    a = p.parse_args(argv)
    return {"scan": cmd_scan, "report": cmd_report, "diff": cmd_diff}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
