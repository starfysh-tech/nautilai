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
import http.client
import json
import os
import random
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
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
    return _Lexer(text, LANGS[lang]).run()


class _Lexer:
    """One pass over a file. Each _try_* step returns the next offset, or None."""

    def __init__(self, text, cfg):
        """Compile the marker tables for one language config."""
        self.text, self.cfg, self.n = text, cfg, len(text)
        self.line_m = sorted(cfg.get("line", []), key=len, reverse=True)
        self.block_m = sorted(cfg.get("block", []), key=lambda p: len(p[0]), reverse=True)
        self.strings = cfg.get("strings", [])
        self.multi = sorted(cfg.get("multi", []), key=len, reverse=True)
        self.ws = set(cfg.get("ws", []))
        self.out = []
        self.pending_heredoc = None
        firsts = {"\n"} | {m[0] for m in self.line_m + self.multi + list(self.strings)}
        firsts |= {p[0][0] for p in self.block_m}
        if cfg.get("chars"):
            firsts.add("'")
        if cfg.get("heredoc"):
            firsts.add("<")
        self.firsts = firsts
        self.jump = re.compile("[" + "".join(re.escape(c) for c in sorted(firsts)) + "]")

    def run(self):
        """Walk the text once and return the comment spans found."""
        steps = (self._try_newline, self._try_multi, self._try_block, self._try_line,
                 self._try_heredoc, self._try_char, self._try_string)
        i = 0
        while i < self.n:
            if self.text[i] not in self.firsts:
                m = self.jump.search(self.text, i)
                if not m:
                    break
                i = m.start()
            nxt = next((j for j in (step(i) for step in steps) if j is not None), None)
            i = i + 1 if nxt is None else nxt
        return self.out

    def _eol(self, i):
        """Return the offset of the newline ending the line at i, or the text length."""
        j = self.text.find("\n", i)
        return self.n if j == -1 else j

    def _try_newline(self, i):
        """Step past a newline, and past a pending heredoc body if one is open."""
        if self.text[i] != "\n":
            return None
        i += 1
        term, self.pending_heredoc = self.pending_heredoc, None
        while term and i < self.n:  # skip a heredoc body up to its terminator line
            j = self._eol(i)
            if self.text[i:j].strip() == term:
                return j
            i = j + 1
        return i

    def _try_multi(self, i):
        """Consume a multi-line string, recording it when it is a docstring."""
        text = self.text
        hit = next((m for m in self.multi if text.startswith(m, i)), None)
        if not hit:
            return None
        end = text.find(hit, i + len(hit))
        j = self.n if end == -1 else end + len(hit)
        if self.cfg.get("docstrings") and hit in ('"""', "'''") and _is_docstring(text, i):
            self.out.append(dict(start=i, end=j, marker=hit, kind="docstring"))
        return j

    def _marker_ok(self, marker, i):
        """Allow a whitespace-sensitive marker only at a word boundary."""
        return not (marker in self.ws and not _at_boundary(self.text, i))

    def _try_block(self, i):
        """Consume a block comment, marking doc blocks such as /** */."""
        text = self.text
        hit = next((p for p in self.block_m if text.startswith(p[0], i)), None)
        if not hit or not self._marker_ok(hit[0], i):
            return None
        end = text.find(hit[1], i + len(hit[0]))
        j = self.n if end == -1 else end + len(hit[1])
        is_doc = any(text.startswith(d, i) for d in self.cfg.get("doc_block", []))
        empty = text.startswith(hit[0] + hit[1], i)
        kind = "doc" if is_doc and not empty else "block"
        self.out.append(dict(start=i, end=j, marker=hit[0], close=hit[1], kind=kind))
        return j

    def _try_line(self, i):
        """Consume a line comment to the end of its line."""
        text = self.text
        hit = next((m for m in self.line_m if text.startswith(m, i)), None)
        if not hit or not self._marker_ok(hit, i):
            return None
        j = self._eol(i)
        is_doc = any(text.startswith(d, i) and not text.startswith(d + d[-1], i)
                     for d in self.cfg.get("doc_line", []))
        self.out.append(dict(start=i, end=j, marker=hit, kind="doc" if is_doc else "line"))
        return j

    def _try_heredoc(self, i):
        """Note a heredoc opener so its body is skipped at the next newline."""
        if not (self.cfg.get("heredoc") and self.text.startswith("<<", i)):
            return None
        m = HEREDOC_RE.match(self.text, i)
        if not m:
            return None
        self.pending_heredoc = m.group(2)
        return m.end()

    def _try_char(self, i):
        """Skip a character literal so its quote isn't read as a string."""
        if self.text[i] != "'" or not self.cfg.get("chars"):
            return None
        m = CHAR_RE.match(self.text, i)
        return m.end() if m else i + 1

    def _try_string(self, i):
        """Skip a string literal so markers inside it aren't read as comments."""
        text, ch = self.text, self.text[i]
        if ch not in self.strings:
            return None
        if self.cfg.get("quote_ws") and i > 0 and text[i - 1] not in QUOTE_OPENERS \
                and text[i - 1] != "\n":
            return i + 1
        j = i + 1
        while j < self.n and text[j] != ch and text[j] != "\n":
            j += 2 if text[j] == "\\" else 1
        return min(j + 1, self.n)


def _at_boundary(text, i):
    """True when offset i starts a line or follows a word-boundary character."""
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
    """Source text with offset-to-line lookups."""
    def __init__(self, text):
        """Index line start offsets for the text."""
        self.text = text
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self.lines = text.split("\n")

    def lineno(self, off):
        """Return the 1-based line number holding offset off."""
        return bisect.bisect_right(self.starts, off)

    def col(self, off):
        """Return the 0-based column of offset off within its line."""
        return off - self.starts[self.lineno(off) - 1]

    def line(self, no):
        """Return line no (1-based), or an empty string when out of range."""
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


def _new_comment(ft, sp):
    """Build the comment record for one lexed span."""
    sl, el = ft.lineno(sp["start"]), ft.lineno(max(sp["end"] - 1, sp["start"]))
    before = ft.text[ft.starts[sl - 1]:sp["start"]]
    line_end = ft.starts[el] - 1 if el < len(ft.starts) else len(ft.text)
    after = ft.text[sp["end"]:line_end]
    body = strip_marker(ft.text[sp["start"]:sp["end"]], sp)
    return dict(start_line=sl, end_line=el, kind=sp["kind"], marker=sp["marker"],
                spans=[sp], whole_line=not before.strip() and not after.strip(),
                trailing=bool(before.strip()), code_before=before.strip(),
                lines=[(sl + k, t) for k, t in enumerate(body)], col=ft.col(sp["start"]))


def _joins(prev, c, ft):
    """True when whole-line comment c continues the line comment just above it."""
    if not prev:
        return False
    header = prev["end_line"] <= 2 and (
        ft.text.startswith("#!") or ENCODING_RE.search(prev["lines"][-1][1]))
    if header:
        return False
    same_shape = all(prev[k] == c[k] for k in ("kind", "col", "marker", "whole_line"))
    return (same_shape and c["kind"] == "line" and c["whole_line"]
            and prev["end_line"] == c["start_line"] - 1)


def build_comments(ft, spans):
    """Group spans into comments; consecutive whole-line line comments merge."""
    comments = []
    for sp in spans:
        c = _new_comment(ft, sp)
        prev = comments[-1] if comments else None
        if _joins(prev, c, ft):
            prev["end_line"] = c["end_line"]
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
    """Return the paths .gitattributes marks as generated or vendored."""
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
    """Return why a file is skipped, or None when it should be scanned."""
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
    """Return the language key for a path, or None when unsupported."""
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


PROSE_LEAD_RE = re.compile(r"^(e\.g\.|i\.e\.|note|see|todo|fixme|example|usage)\b", re.I)
PLAIN_WORDS_RE = re.compile(r"(?:\b[A-Za-z][a-z]*\b ){3}[A-Za-z][a-z]*\b")
CODE_LEAD_RE = re.compile(r"^(?:import|from|export|package|using|select|insert|update|"
                          r"delete|create|drop|alter|with|return|if|elif|else|for|while)\b",
                          re.I)


def _reads_as_prose(s, stop):
    """True when a line reads as a sentence or a label, whatever its punctuation."""
    if PROSE_LEAD_RE.match(s):
        return True
    if s.endswith((".", "?", "!")) and not s.endswith((")", "...")) and stop >= 2:
        return True
    if re.search(r"[a-z]{2}[.?!] +[A-Z][a-z]", s) and stop >= 2:
        return True
    # Four plain words in a row reads as a sentence, not code (imports aside).
    if PLAIN_WORDS_RE.search(s) and not CODE_LEAD_RE.match(s):
        return True
    # "Risk = volume / 3000" documents a formula; code names rarely start Title-case.
    if re.match(r"^[A-Z][a-z]+\s*=\s*[^=]", s):
        return True
    # "Format: { KEY: VALUE }" or "Example: foo()" labels a shape; it isn't code.
    return bool(re.match(r"^[A-Z][a-z]+:\s+\S", s))


def code_like(line):
    """Guess whether a comment line is commented-out code rather than prose."""
    s = line.strip()
    if not s or len(s) > 200:
        return False
    words = re.findall(r"[A-Za-z]+", s)
    stop = sum(1 for w in words if w.lower() in STOP)
    if _reads_as_prose(s, stop):
        return False
    if s.endswith((";", "{", "}", "};", "});", "),", "],")) or s in ("}", "]", ")", "end"):
        return True
    if CODE_STRONG.match(s):
        return stop <= 2 or s.endswith((":", ")", ";"))
    return bool(ASSIGN_RE.match(s) and stop <= 1 and len(words) <= 8)


def ident_tokens(code):
    """Split code into lower-cased identifiers, word parts and operators."""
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
    """Return the first code line within two lines after a comment, or ''."""
    for no in range(after + 1, min(after + 3, len(ft.lines)) + 1):
        s = ft.line(no).strip()
        if s and no not in comment_lines:
            return s
        if not s:
            return ""
    return ""


DOC_PARAM_RE = re.compile(r"^:param\s+(?:[\w\[\], .|]+\s+)?(\*{0,2}\w+)\s*:|^@param\s+(?:\{[^}]*\}\s*)?(\w+)")
GOOGLE_ARGS_RE = re.compile(r"^(?:Args|Arguments|Parameters|Params):\s*$")


def _def_signature(c, ft):
    """Source of the def line(s) directly above a docstring, or None."""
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
    return "\n".join(sig_lines)


def _signature_params(sig):
    """Return the parameter names declared in a def signature."""
    m = re.search(r"def\s+\w+\s*\((.*)\)", sig, re.S)
    if not m:
        return set()
    params = set()
    for p in re.split(r",(?![^\[\(]*[\]\)])", m.group(1)):
        params.add(re.sub(r"[:=].*", "", p, flags=re.S).strip().lstrip("*"))
    return params - {"self", "cls", "/", ""}


def _doc_param_names(lines):
    """Parameter names a docstring documents (:param, @param, Google Args:)."""
    named = []
    in_args = False
    for _, t in lines:
        mm = DOC_PARAM_RE.match(t)
        if mm:
            named.append((mm.group(1) or mm.group(2)).lstrip("*"))
        elif GOOGLE_ARGS_RE.match(t):
            in_args = True
        elif in_args and re.match(r"^[A-Z][A-Za-z ]+:\s*$", t):
            in_args = False
        elif in_args:
            g = re.match(r"^\*{0,2}(\w+)\s*(\([^)]*\))?\s*:(\s|$)", t)
            if g:
                named.append(g.group(1))
    return named


def stale_docstring(c, ft):
    """Python docstring params that name no parameter of the def above."""
    if c["kind"] != "docstring":
        return None
    sig = _def_signature(c, ft)
    if sig is None:
        return None
    params = _signature_params(sig)
    named = _doc_param_names(c["lines"])
    if not named or not params:
        return None
    unknown = [p for p in named if p not in params]
    return unknown or None


def candidate(rule, kind, disp, c, line, why, end_line=None):
    """Build one scanner candidate for comment c."""
    return dict(rule=rule, kind=kind, disposition=disp, line=line,
                end_line=end_line or line, why=why, comment_kind=c["kind"],
                trailing=c["trailing"])


def _check_todo(c):
    """R9: flag an incomplete-work marker with no owner, issue or link."""
    for no, t in c["lines"]:
        m = TODO_RE.search(t)
        if not m:
            continue
        owned = TODO_OWNER_RE.search(t[m.start():]) or ISSUE_RE.search(t) or URL_RE.search(t)
        if owned:
            return []
        return [candidate("R9", "todo-no-owner", "ask-user", c, no,
                          f"{m.group(1)} with no owner or issue reference")]
    return []


def _check_copied(c):
    """R6: flag copied code whose comment gives no source link."""
    lines = c["lines"]
    for k, (no, t) in enumerate(lines):
        if not COPIED_RE.search(t):
            continue
        nxt = lines[k + 1][1] if k + 1 < len(lines) else ""
        if URL_RE.search(t) or URL_RE.match(nxt.lstrip("<(")):
            return []
        return [candidate("R6", "copied-no-source", "ask-user", c, no,
                          "says code was copied but links no source")]
    return []


def _check_http(c):
    """R7: flag http:// links that aren't on the safe list."""
    return [candidate("R7", "insecure-url", "ask-user", c, no, f"http:// link: {u}")
            for no, t in c["lines"] for u in URL_RE.findall(t)
            if u.startswith("http://") and not SAFE_HTTP.match(u)]


def _check_stale(c, ft):
    """STALE: flag a docstring that names parameters the function lacks."""
    unknown = stale_docstring(c, ft)
    if not unknown:
        return []
    return [candidate("STALE", "docstring-params", "ask-user", c, c["start_line"],
                      "docstring names parameters the function doesn't have: "
                      + ", ".join(unknown))]


def _check_restates(c, ft, comment_lines):
    """R1: flag a one-line comment that repeats the code it sits on."""
    if len(c["lines"]) != 1 or TODO_RE.search(c["text"]):
        return []
    if c["trailing"] and CLOSING_RE.match(c["code_before"]) and 0 < len(c["text"].split()) <= 6:
        return [candidate("R1", "closing-label", "auto-fix", c, c["start_line"],
                          "end-of-block label repeats what the brace closes")]
    if c["trailing"]:
        code = c["code_before"]
    elif c["whole_line"]:
        code = next_code_line(ft, c["end_line"], comment_lines)
    else:
        code = ""
    if code and restates(c["text"], code):
        return [candidate("R1", "restates-code", "ask-user", c, c["start_line"],
                          "comment repeats the code it describes")]
    return []


def _strong_code_run(run, body):
    """A run of code-like lines that is commented-out code, not prose that looks like it."""
    prev = body.get(run[0] - 1, "").strip()
    in_prose = len(run) == 1 and (
        body[run[0]].rstrip().endswith(",") or
        (prev and not code_like(prev) and not prev.endswith((".", "!", "?", ":"))))
    if in_prose:
        return False
    return len(run) >= 2 or any(body[r].rstrip().endswith((";", "{", "}")) or
                                CODE_STRONG.match(body[r]) for r in run)


def _code_runs(lines):
    """Runs of code-like line numbers; blank lines inside a run don't break it."""
    run = []
    for no, t in lines:
        if code_like(t):
            run.append(no)
        elif run and t.strip():
            yield run
            run = []
    if run:
        yield run


def _check_dead_code(c):
    """CODE: flag runs of commented-out code."""
    if c["kind"] not in ("line", "block") or c["trailing"]:
        return []
    body = dict(c["lines"])
    out = []
    for run in _code_runs(c["lines"]):
        if not _strong_code_run(run, body):
            continue
        first, last = run[0], run[-1]
        if c["kind"] == "block":
            first, last = c["start_line"], c["end_line"]
        out.append(candidate("CODE", "commented-out-code", "auto-fix", c, first,
                             f"{len(run)} line(s) of commented-out code", last))
        if c["kind"] == "block":
            break
    return out


def _check_hints(c, found):
    """R2 / R3 hints for the model."""
    out = []
    warn = next((no for no, t in c["lines"] if WARNING_RE.search(t)), None)
    if warn is not None:
        out.append(candidate("R3", "warning-comment", "ask-user", c, warn,
                             "warning comment; the code may need fixing instead"))
    if c["trailing"] and SHORT_DECL_RE.search(c["code_before"]) and \
            len(c["text"].split()) >= 2 and not (found or out):
        out.append(candidate("R2", "explains-short-name", "ask-user", c, c["start_line"],
                             "comment explains a short name; a clearer name may replace it"))
    return out


def check_comment(c, ft, comment_lines):
    """Run every rule over one comment and return its candidates."""
    out = _check_todo(c) + _check_copied(c) + _check_http(c)
    if c["kind"] in ("doc", "docstring"):
        return out + _check_stale(c, ft)
    out += _check_restates(c, ft, comment_lines) + _check_dead_code(c)
    return out + _check_hints(c, out)


# --------------------------------------------------------------------------
# Scan
# --------------------------------------------------------------------------
def work_dir(path, need):
    """The resolved output directory; exits with a message if it lacks the file need."""
    real = os.path.realpath(path)
    if not os.path.isfile(os.path.join(real, need)):
        step = "scan --out DIR" if need == "scan.json" else "report DIR"
        sys.exit(f"comments.py: {path} has no {need}; run `comments.py {step}` first")
    return real


def read_json(work, name):
    """Load a JSON file from the work dir after resolving its real path."""
    path = os.path.realpath(os.path.join(work, name))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def git(args, cwd):
    """Run git in cwd and return stdout, raising RuntimeError on failure."""
    exe = shutil.which("git")
    if not exe:
        raise FileNotFoundError("git not found on PATH")
    r = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True, check=False)
    if r.returncode:
        raise RuntimeError(r.stderr.strip() or f"git {' '.join(args)} failed")
    return r.stdout


def repo_files(path):
    """Return (root, relative paths, is_git) for the files to scan."""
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
    """Read a file as text, returning (text, None) or (None, skip reason)."""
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


REDIRECTS = (301, 302, 303, 307, 308)


def _connection(parts):
    """An http.client connection for an http(s) URL, through the environment's proxy if set."""
    host, port = parts.hostname, parts.port
    proxy = urllib.request.getproxies().get(parts.scheme)
    if proxy and not urllib.request.proxy_bypass(host):
        pp = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
        if parts.scheme == "https":
            conn = http.client.HTTPSConnection(pp.hostname, pp.port or 80, timeout=6,
                                               context=ssl.create_default_context())
            conn.set_tunnel(host, port or 443)
            return conn, False
        return http.client.HTTPConnection(pp.hostname, pp.port or 80, timeout=6), True
    if parts.scheme == "https":
        return http.client.HTTPSConnection(host, port, timeout=6,
                                           context=ssl.create_default_context()), False
    return http.client.HTTPConnection(host, port, timeout=6), False


def _status(url, method, hops=5):
    """HTTP status for url after following up to hops redirects; http and https only."""
    status = None
    for _ in range(hops + 1):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"not an http(s) URL: {url}")
        conn, absolute = _connection(parts)
        target = url if absolute else (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        try:
            conn.request(method, target, headers={"User-Agent": "comment-hygiene"})
            resp = conn.getresponse()
            status, loc = resp.status, resp.getheader("Location")
        finally:
            conn.close()
        if status not in REDIRECTS or not loc:
            return status
        url = urllib.parse.urljoin(url, loc)
    return status


def check_links(urls, limit=200):
    """Return the HTTP status, or an error name, for each http(s) URL."""
    status = {}
    for u in sorted(urls)[:limit]:
        if urllib.parse.urlsplit(u).scheme not in ("http", "https"):
            continue  # file:// and custom schemes are never fetched
        try:
            st = _status(u, "HEAD")
            if st in (403, 405, 429):
                st = _status(u, "GET")  # some servers refuse HEAD but serve the page
            status[u] = st
        except Exception as e:  # noqa: BLE001 - any network failure is "unreachable"
            status[u] = f"error: {e.__class__.__name__}"
    return status


class _Scan:
    """Running totals for one scan over a repo's files."""

    def __init__(self, root, gattr):
        """Start empty tallies for a scan of root."""
        self.root, self.gattr = root, gattr
        self.not_scanned, self.not_code, self.exempt = {}, {}, {}
        self.candidates, self.sample_pool = [], []
        self.urls, self.issues = {}, {}
        self.todo_total = self.scanned = self.comment_total = 0

    def skip(self, reason, rel):
        """Record a file left out of the scan and why."""
        self.not_scanned.setdefault(reason, []).append(rel)

    def add_file(self, rel):
        """Lex one file and add its comments and candidates to the scan."""
        reason = file_skip_reason(rel, self.gattr)
        if reason:
            self.skip(reason, rel)
            return
        lang = lang_of(rel)
        if not lang:
            ext = os.path.splitext(rel)[1].lower() or os.path.basename(rel)
            if ext in NOT_CODE_EXT or os.path.basename(rel).startswith("."):
                self.not_code[ext] = self.not_code.get(ext, 0) + 1
            else:
                self.skip(f"unknown type ({ext})", rel)
            return
        text, err = read_text(os.path.join(self.root, rel))
        if text is None:
            self.skip(err, rel)
            return
        comments, cands, exempt, note = analyze_text(text, lang)
        if note:
            self.skip(note, rel)
            return
        self.scanned += 1
        for k, v in exempt.items():
            self.exempt[k] = self.exempt.get(k, 0) + v
        for c in comments:
            if not c.get("exempt"):
                self._tally(rel, c, lang)
        for cd in cands:
            cd["file"] = rel
            cd["lang"] = lang
            self.candidates.append(cd)

    def _tally(self, rel, c, lang):
        """Count TODOs, URLs and issue references in one comment."""
        self.comment_total += 1
        for no, t in c["lines"]:
            self.todo_total += len(TODO_RE.findall(t))
            for u in URL_RE.findall(t):
                self.urls.setdefault(u, []).append(f"{rel}:{no}")
            for m in ISSUE_RE.findall(t):
                self.issues.setdefault(m, []).append(f"{rel}:{no}")
        if c["kind"] in ("line", "block") and len(c["text"].split()) >= 4:
            self.sample_pool.append((rel, c, lang))

    def sample(self, n):
        """A seeded random sample of unflagged prose comments, for the model to read."""
        flagged = {(d["file"], d["comment_start"]) for d in self.candidates}
        rng = random.Random(0)
        pool = [p for p in self.sample_pool if (p[0], p[1]["start_line"]) not in flagged]
        rng.shuffle(pool)
        picked = sorted(pool[:n], key=lambda p: (p[0], p[1]["start_line"]))
        return [dict(id=f"S{i:04d}", file=rel, line=c["start_line"], end_line=c["end_line"],
                     lang=lang, comment_kind=c["kind"], trailing=c["trailing"],
                     text=c["text"][:400], comment_start=c["start_line"],
                     comment_end=c["end_line"])
                for i, (rel, c, lang) in enumerate(picked, 1)]

    def add_dead_links(self, link_status):
        """Add an R7 candidate for each place a failing link appears."""
        for u, st in link_status.items():
            if isinstance(st, int) and st < 400:
                continue
            for loc in self.urls[u][:5]:
                rel, no = loc.rsplit(":", 1)
                self.candidates.append(dict(
                    id=f"L{len(self.candidates) + 1:04d}", rule="R7", kind="dead-link",
                    disposition="ask-user", file=rel, line=int(no), end_line=int(no),
                    why=f"link returned {st}: {u}", text=u, comment_kind="line", trailing=False))

    def inventory(self, link_status, checked):
        """Return the work-marker count, URL and issue-reference inventory for scan.json."""
        return dict(todo_total=self.todo_total,
                    urls=[dict(url=u, where=w[:5], count=len(w),
                               status=(link_status or {}).get(u))
                          for u, w in sorted(self.urls.items())],
                    issue_refs=[dict(ref=k, where=w[:5], count=len(w))
                                for k, w in sorted(self.issues.items())],
                    links_checked=checked)


def cmd_scan(a):
    """Scan a repo, write scan.json to --out or a temp dir, and print a summary."""
    root, files, is_git = repo_files(a.path)
    sc = _Scan(root, load_gitattributes(root))
    for rel in files:
        sc.add_file(rel)
    sc.candidates.sort(key=lambda d: (d["file"], d["line"], d["rule"]))
    for i, d in enumerate(sc.candidates, 1):
        d["id"] = f"C{i:04d}"
    sample = sc.sample(a.sample)
    link_status = check_links(sc.urls) if a.check_links else None
    if link_status:
        sc.add_dead_links(link_status)

    out_dir = a.out or tempfile.mkdtemp(prefix="comment-hygiene-")
    os.makedirs(out_dir, exist_ok=True)
    result = dict(
        tool="comment-hygiene", version=1, root=root, git=is_git,
        scanned_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        files_scanned=sc.scanned, comments_seen=sc.comment_total,
        files_not_scanned={k: sorted(v) for k, v in sorted(sc.not_scanned.items())},
        not_code=dict(sorted(sc.not_code.items())),
        exempt=dict(sorted(sc.exempt.items())),
        inventory=sc.inventory(link_status, bool(a.check_links)),
        candidates=sc.candidates, sample=sample)
    with open(os.path.join(out_dir, "scan.json"), "w") as fh:
        json.dump(result, fh, indent=1)
    by_rule = {}
    for d in sc.candidates:
        by_rule[d["rule"]] = by_rule.get(d["rule"], 0) + 1
    print(json.dumps(dict(out=out_dir, scan=os.path.join(out_dir, "scan.json"),
                          files_scanned=sc.scanned, comments=sc.comment_total,
                          candidates=len(sc.candidates), by_rule=dict(sorted(by_rule.items())),
                          sample=len(sample), todo_total=sc.todo_total), indent=1))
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


def _untriaged(d):
    """Return a scanner candidate as an unreviewed finding."""
    return dict(d, reviewed=False, edit=None, note="")


def _triaged(v, base):
    """Return a finding with the triage verdict v laid over its candidate."""
    f = dict(base)
    for k in ("rule", "kind", "file", "line", "end_line", "disposition", "why"):
        if v.get(k) is not None:
            f[k] = v[k]
    f.update(reviewed=True, note=v.get("note", ""), edit=v.get("edit"),
             suggestion=v.get("suggestion"))
    f.setdefault("id", v.get("id"))
    return f


def merge_triage(scan, triage):
    """Findings and per-rule keep counts from scanner candidates plus the model's verdicts."""
    if triage is None:
        return [_untriaged(d) for d in scan["candidates"]], {}
    items = {d["id"]: d for d in scan["candidates"] + scan["sample"]}
    verdicts = triage.get("verdicts", triage if isinstance(triage, list) else [])
    findings, kept, seen = [], {}, set()
    for v in verdicts:
        base = items.get(v.get("id"), {})
        seen.add(v.get("id"))
        if v.get("verdict") == "keep":
            r = base.get("rule", v.get("rule", "?"))
            kept[r] = kept.get(r, 0) + 1
        else:
            findings.append(_triaged(v, base))
    findings += [_untriaged(d) for d in scan["candidates"] if d["id"] not in seen]
    return findings, kept


def _count(findings, key):
    """Count findings by the value of key."""
    out = {}
    for f in findings:
        out[f[key]] = out.get(f[key], 0) + 1
    return out


def _summary_lines(scan, triage, by_rule, by_disp, kept):
    """Return the report's header and per-rule summary table."""
    L = [f"# Comment hygiene report: {os.path.basename(scan['root'])}", "",
         f"Scanned {scan['files_scanned']} files and {scan['comments_seen']} comments at "
         f"{scan['scanned_at']}." + ("" if triage else " Not yet triaged: every scanner "
                                     "candidate is listed as found."), "",
         "## Summary", "", "| Rule | Findings | Kept after review |", "|---|---:|---:|"]
    L += [f"| {r} {name} | {by_rule.get(r, 0)} | {kept.get(r, 0)} |"
          for r, name in RULE_NAMES.items() if by_rule.get(r) or kept.get(r)]
    L += ["", "| Disposition | Count |", "|---|---:|"]
    L += [f"| {k} | {v} |" for k, v in sorted(by_disp.items())]
    return L


def _inventory_lines(scan, findings):
    """Return the report's inventory section."""
    inv = scan["inventory"]
    plain = sum(1 for u in inv["urls"] if u["url"].startswith("http://"))
    dead = sum(1 for u in inv["urls"] if u.get("status") is not None and
               not (isinstance(u["status"], int) and u["status"] < 400))
    unowned = sum(1 for f in findings if f["rule"] == "R9")
    checked = (f", {dead} failed the link check)" if inv["links_checked"] else
               "; not checked, run with --check-links)")
    exempt = ", ".join(f"{k} {v}" for k, v in scan["exempt"].items()) or "none"
    L = ["", "## Inventory", "",
         f"- TODO, FIXME, HACK and XXX markers: {inv['todo_total']} ({unowned} with no owner or issue)",
         f"- Links in comments: {len(inv['urls'])} unique ({plain} use http://" + checked,
         f"- Issue references in comments: {len(inv['issue_refs'])} unique",
         "- Skipped as exempt: " + exempt]
    ns = scan["files_not_scanned"]
    if ns:
        L.append("- Files not scanned: " + "; ".join(f"{k} {len(v)}" for k, v in ns.items()))
    return L


def _finding_line(f):
    """Return the report line for one finding."""
    end = f.get("end_line", f["line"])
    loc = f"{f['file']}:{f['line']}" + (f"-{f['end_line']}" if end != f["line"] else "")
    note = (f.get("note") or f.get("why", "")).strip()
    if note and not note.endswith((".", "!", "?")):
        note += "."
    line = f"- `{loc}` {f['rule']} {f.get('kind', '')} ({f['disposition']}): {note}"
    e = f.get("edit")
    if e:
        line += " Proposed: " + ("delete the comment" if e.get("action") == "delete"
                                 else f"reword to \"{e.get('text', '')}\"")
    return line


def _findings_lines(findings):
    """Return the report's findings section, grouped by file."""
    L = ["", "## Findings", ""]
    if not findings:
        L.append("None.")
    cur = None
    for f in findings:
        if f["file"] != cur:
            cur = f["file"]
            L += ["", f"### {cur}", ""]
        L.append(_finding_line(f))
    sugg = [f for f in findings if f.get("suggestion")]
    if sugg:
        L += ["", "## Code changes suggested (not made)", ""]
        L += [f"- `{f['file']}:{f['line']}` {f['suggestion']}" for f in sugg]
    return L


def cmd_report(a):
    """Merge triage into findings.json and write report.md."""
    work = work_dir(a.dir, "scan.json")
    scan = read_json(work, "scan.json")
    has_triage = os.path.isfile(os.path.join(work, "triage.json"))
    triage = read_json(work, "triage.json") if has_triage else None
    findings, kept = merge_triage(scan, triage)
    findings.sort(key=lambda f: (f.get("file", ""), f.get("line", 0)))
    with open(os.path.join(work, "findings.json"), "w") as fh:
        json.dump(dict(root=scan["root"], findings=findings, kept=kept), fh, indent=1)
    by_rule, by_disp = _count(findings, "rule"), _count(findings, "disposition")
    L = (_summary_lines(scan, triage, by_rule, by_disp, kept)
         + _inventory_lines(scan, findings) + _findings_lines(findings))
    with open(os.path.join(work, "report.md"), "w") as fh:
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


def _span_col(ft, c, no):
    """Return the comment's first span and its column on line no."""
    sp = c["spans"][0]
    return sp, sp["start"] - ft.starts[no - 1]


def _edit_error(e, c):
    """Why edit e can't apply to comment c, or None."""
    no = e["line"]
    if not c or c["kind"] == "docstring":
        return f"line {no}: no editable comment there"
    if c["kind"] == "doc":
        return f"line {no}: doc comments are report-only"
    expect = (e.get("expect") or "")[:40].strip()
    if e.get("expect") and not c["text"].startswith(expect) and expect not in c["text"]:
        return f"line {no}: comment changed since the scan"
    return None


def _delete(ft, lines, c, e, drop, repl):
    """Apply a delete edit to lines, returning an error string or None."""
    no, end = e["line"], e.get("end_line") or e["line"]
    if c["trailing"]:
        sp, col = _span_col(ft, c, no)
        tail = ft.text[sp["end"]:ft.starts[no] - 1 if no < len(ft.starts) else len(ft.text)]
        repl[no] = (lines[no - 1][:col].rstrip() + tail).rstrip()
    elif c["kind"] == "line":
        if not c["start_line"] <= no <= end <= c["end_line"]:
            return f"line {no}: range runs past the comment"
        drop.update(range(no, end + 1))
    elif c["whole_line"]:
        drop.update(range(c["start_line"], c["end_line"] + 1))
    elif c["start_line"] == c["end_line"]:
        sp, col = _span_col(ft, c, no)
        ln = lines[no - 1]
        repl[no] = (ln[:col] + ln[col + (sp["end"] - sp["start"]):]).rstrip()
    else:
        return f"line {no}: multi-line block comment shares lines with code"
    return None


def _replace(ft, lines, c, e, repl):
    """Apply a one-line replace edit, returning an error string or None."""
    no = e["line"]
    new = (e.get("text") or "").strip()
    if not new or "\n" in new or c["start_line"] != c["end_line"] or len(c["spans"]) != 1:
        return f"line {no}: replace needs a one-line comment and one-line text"
    sp, col = _span_col(ft, c, no)
    if sp.get("close") and sp["close"] in new:
        return f"line {no}: new text contains the comment's closing marker"
    ln = lines[no - 1]
    close = f" {sp['close']}" if sp.get("close") else ""
    rest = ln[col + (sp["end"] - sp["start"]):]
    repl[no] = ln[:col] + f"{sp['marker']} {new}{close}" + rest
    return None


def apply_edits(text, lang, edits):
    """Apply comment-only edits to text. Returns (new_text, errors)."""
    ft = FileText(text)
    by_line = {}
    for c in build_comments(ft, lex(text, lang)):
        for no in range(c["start_line"], c["end_line"] + 1):
            by_line.setdefault(no, c)
    lines = text.split("\n")
    drop, repl, errors = set(), {}, []
    for e in sorted(edits, key=lambda e: e["line"]):
        c = by_line.get(e["line"])
        err = _edit_error(e, c)
        if err is None and e["action"] == "delete":
            err = _delete(ft, lines, c, e, drop, repl)
        elif err is None and e["action"] == "replace":
            err = _replace(ft, lines, c, e, repl)
        elif err is None:
            err = f"line {e['line']}: unknown action {e['action']}"
        if err:
            errors.append(err)
    if errors:
        return None, errors
    out = [repl.get(i, ln) for i, ln in enumerate(lines, 1) if i not in drop]
    return "\n".join(out), []


def unified(rel, old, new):
    """Return a unified diff of old and new for path rel."""
    a = old.splitlines(keepends=True)
    b = new.splitlines(keepends=True)
    out = []
    for ln in difflib.unified_diff(a, b, f"a/{rel}", f"b/{rel}"):
        out.append(ln if ln.endswith("\n") else ln + "\n\\ No newline at end of file\n")
    return "".join(out)


def _selected_edits(findings, ids, disps):
    """Edits per file for the findings chosen by id, or else by disposition."""
    by_file = {}
    for f in findings:
        if not (f.get("edit") or f.get("disposition") == "auto-fix"):
            continue
        if (f["id"] not in ids) if ids is not None else (f.get("disposition") not in disps):
            continue
        e = dict(f.get("edit") or {"action": "delete"})
        e["line"] = f["line"]
        if e["action"] == "delete":
            e["end_line"] = f.get("end_line", f["line"])
        e["expect"] = (f.get("text") or "")[:40]
        e["id"] = f["id"]
        by_file.setdefault(f["file"], []).append(e)
    return by_file


def _refuse(edits, rel, reason):
    """Return a refusal record for each edit, with the reason."""
    return [dict(id=e["id"], file=rel, reason=reason) for e in edits]


def _diff_file(root, rel, edits):
    """(patch text or None, applied, refused) for one file's edits."""
    lang = lang_of(rel)
    path = os.path.realpath(os.path.join(root, rel))
    if os.path.commonpath([path, os.path.realpath(root)]) != os.path.realpath(root):
        return None, [], _refuse(edits, rel, "path is outside the scanned repo")
    try:
        dirty = git(["status", "--porcelain", "--", rel], root).strip()
    except (RuntimeError, FileNotFoundError):
        dirty = "not a git repo"
    if dirty:
        return None, [], _refuse(edits, rel, "file has uncommitted changes")
    with open(path, encoding="utf-8") as fh:
        old = fh.read()
    good, refused = [], []
    for e in edits:
        trial, err = apply_edits(old, lang, [e])
        if err:
            refused += _refuse([e], rel, "; ".join(err))
        elif skeleton(trial, lang) != skeleton(old, lang):
            refused += _refuse([e], rel, "edit would change code")
        else:
            good.append(e)
    if not good:
        return None, [], refused
    new, errs = apply_edits(old, lang, good)
    if errs or skeleton(new, lang) != skeleton(old, lang):
        reason = "edits conflict: " + "; ".join(errs or ["code changed"])
        return None, [], refused + _refuse(good, rel, reason)
    applied = [dict(id=e["id"], file=rel, line=e["line"], action=e["action"]) for e in good]
    return unified(rel, old, new), applied, refused


def cmd_diff(a):
    """Write clean.patch for the selected findings and list refusals."""
    work = work_dir(a.dir, "findings.json")
    data = read_json(work, "findings.json")
    root = data["root"]
    ids = set(a.ids.split(",")) if a.ids else None
    disps = set(a.dispositions.split(",")) if a.dispositions else {"auto-fix"}
    patch, applied, refused = [], [], []
    for rel, edits in sorted(_selected_edits(data["findings"], ids, disps).items()):
        p, ok, bad = _diff_file(root, rel, edits)
        if p:
            patch.append(p)
        applied += ok
        refused += bad
    ppath = os.path.join(a.dir, "clean.patch")
    with open(os.path.join(work, "clean.patch"), "w") as fh:
        fh.write("".join(patch))
    print(json.dumps(dict(patch=ppath if patch else None, root=root, edits=len(applied),
                          files=len(patch), applied=applied, refused=refused), indent=1))
    return 0


def main(argv=None):
    """Parse arguments and run the scan, report or diff command."""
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
