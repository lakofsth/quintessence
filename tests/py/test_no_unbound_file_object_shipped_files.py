# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Check of `no-file-object-any-shipped-python-file-opens-is-left-without-a-name-to-close-it`
(tests/INVARIANTS.md): no call in ANY shipped python file — the `quintessence/` package, `tools/`,
or an extensionless entry point — that returns a file object (builtin `open`, `io.open`,
`os.fdopen`, any `.open` but `os.open`) is the receiver of a method call (`open(p).read()`) or an
argument of another call (`json.load(open(p))`). Such a handle is closed only when the interpreter
collects it: a ResourceWarning under `python -X dev` / `-W error::ResourceWarning`, a held
descriptor on a non-refcounting interpreter.

The two directions of the sentence, pinned separately by the planted-source control below:

  * receiver of a method call — `open(p).read()`, `io.open(p).read()`, `Path(p).open().read()`,
    `os.fdopen(fd).read()`;
  * argument of another call — positional, keyword and starred.

The scope is the sentence's, not the package's: the walk runs over `quintessence/` and `tools/`
(both recursively) and over every extensionless file at the repository root whose shebang is
python. "Is this python" is read from the shebang because that is the estate's own answer to the
question — `qq`, `qq-ask` and `qq-search` are python with no `.py`, and the MCP servers declare
python through uv (a PEP 723 script) — the same reading as `_is_python_source` in
`tests/py/test_assurance_counts.py`.

Two things the sentence does NOT say, and so this check does not claim, stated because a walk that
silently reads more than its sentence is a walk nobody can re-derive:

  * an open whose result is bound and never closed (`h = open(p)` with no close) — a name exists,
    which is what the sentence asks for;
  * an open used as an iteration source (`for ln in open(p)`, `[ln for ln in open(p)]`) — neither
    the receiver of a method call nor an argument of a call. Both are asserted NOT named by the
    control below, so the boundary is pinned in both directions.
"""
import ast
import os
import re
import unittest

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".venv"}

# Shebang, not extension: `qq`/`qq-ask`/`qq-search` say `#!/usr/bin/env python3`, the MCP servers
# say `#!/usr/bin/env -S uv run --script` (PEP 723). `tsk` (bash) and `LICENSE` are not python and
# must not be walked — an instrument that parses a shell script as python reports the silence of
# its own scope as a pass.
_PY_SHEBANG = re.compile(r"^#!.*(?:python|\buv\b)")


def _is_python_source(path: str) -> bool:
    if path.endswith(".py"):
        return True
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return bool(_PY_SHEBANG.match(fh.readline()))
    except OSError:
        return False


def shipped_python_files(engine: str = ENGINE) -> list:
    """Every file the sentence ships python in: `quintessence/`, `tools/`, extensionless entry points.

    A walk for the two directories so a subpackage or a new tool is read the day it is added, and
    the repository root only for the extensionless part — that is where the entry points live.
    """
    found = []
    for part in ("quintessence", "tools"):
        base = os.path.join(engine, part)
        for root, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if d not in _SKIP_DIRS]
            found += [os.path.join(root, n) for n in names if n.endswith(".py")]
    for n in sorted(os.listdir(engine)):
        path = os.path.join(engine, n)
        if "." in n or not os.path.isfile(path):
            continue
        if _is_python_source(path):
            found.append(path)
    return sorted(set(found))


def _is_file_opener(call: ast.Call) -> bool:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id == "open"
    if isinstance(func, ast.Attribute):
        if func.attr == "fdopen":
            return True
        if func.attr == "open":
            # os.open returns an int descriptor, not a file object; every other `.open` this tree
            # could call (io.open, Path.open, an opener's .open) returns one.
            return not (isinstance(func.value, ast.Name) and func.value.id == "os")
    return False


def _unwrapped(arg):
    """The node behind a `*starred` argument — `print(*open(p))` passes the handle as an argument."""
    return arg.value if isinstance(arg, ast.Starred) else arg


class _Finder(ast.NodeVisitor):
    def __init__(self, name: str):
        self.name = name
        self.hits = []

    def visit_Call(self, node: ast.Call):            # noqa: N802 - ast.NodeVisitor's spelling
        func = node.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call) \
                and _is_file_opener(func.value):
            self.hits.append(f"{self.name}:{func.value.lineno} receiver of .{func.attr}()")
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            arg = _unwrapped(arg)
            if isinstance(arg, ast.Call) and _is_file_opener(arg):
                self.hits.append(f"{self.name}:{arg.lineno} argument of another call")
        self.generic_visit(node)


def unbound_opens(src: str, fname: str) -> list:
    """Every file-opening call in `src` the sentence forbids: receiver of a method call, or an
    argument (positional, keyword or starred) of another call."""
    try:
        tree = ast.parse(src, fname)
    except SyntaxError as exc:
        return [f"{fname}: unparseable, so unsweepable ({exc})"]
    finder = _Finder(fname)
    finder.visit(tree)
    return sorted(set(finder.hits))


_PLANTED = (
    "import io, json, os, pathlib\n"                                        # 1
    "def bad_receiver(p):\n"                                                # 2
    "    return open(p).read()\n"                                           # 3   receiver
    "def bad_receiver_io(p):\n"                                             # 4
    "    return io.open(p).read()\n"                                        # 5   receiver
    "def bad_receiver_path(p):\n"                                           # 6
    "    return pathlib.Path(p).open().read()\n"                            # 7   receiver (.open)
    "def bad_receiver_fdopen(fd):\n"                                        # 8
    "    return os.fdopen(fd).read()\n"                                     # 9   receiver
    "def bad_argument(p):\n"                                                # 10
    "    return json.load(open(p))\n"                                       # 11  argument
    "def bad_argument_keyword(p):\n"                                        # 12
    "    return print(open(p), file=open(os.devnull, 'w'))\n"               # 13  argument x2
    "def bad_argument_starred(p):\n"                                        # 14
    "    return print(*open(p))\n"                                          # 15  starred argument
    "def ok_with(p):\n"                                                     # 16
    "    with open(p) as h:\n"                                              # 17
    "        return h.read()\n"                                              # 18
    "def ok_named(p):\n"                                                    # 19
    "    h = open(p)\n"                                                     # 20
    "    try:\n"                                                            # 21
    "        return h.read()\n"                                              # 22
    "    finally:\n"                                                        # 23
    "        h.close()\n"                                                    # 24
    "def ok_returned(p):\n"                                                 # 25
    "    return open(p)\n"                                                  # 26  caller closes
    "def ok_os_open(p):\n"                                                  # 27
    "    return os.fdopen(os.open(p, os.O_RDONLY))\n"                       # 28  int descriptor
    "def ok_attribute_not_a_call(p):\n"                                     # 29
    "    return open(p).name\n"                                              # 30  not a method call
    "def ok_comprehension_iterable(p):\n"                                   # 31
    "    return [ln for ln in open(p)]\n"                                   # 32  not an argument
    "def ok_for_iterable(p):\n"                                             # 33
    "    for ln in open(p):\n"                                              # 34  not an argument
    "        return ln\n"                                                   # 35
)

_PLANTED_HITS = [
    "x:11 argument of another call",
    "x:13 argument of another call",
    "x:15 argument of another call",
    "x:3 receiver of .read()",
    "x:5 receiver of .read()",
    "x:7 receiver of .read()",
    "x:9 receiver of .read()",
]


class NoUnboundFileObjectInShippedFiles(unittest.TestCase):
    def test_no_shipped_python_file_opens_a_bare_file_object(self):
        files = shipped_python_files()
        hits = []
        for path in files:
            with open(path, encoding="utf-8", errors="replace") as fh:
                hits += unbound_opens(fh.read(), os.path.relpath(path, ENGINE))
        self.assertEqual(hits, [], "file objects opened as bare temporaries in shipped python: "
                                   + ", ".join(hits))

    def test_scope_reaches_all_three_parts_of_the_sentence(self):
        """The walk is not silently the package walk again: each named part must contribute."""
        rels = [os.path.relpath(p, ENGINE) for p in shipped_python_files()]
        pkg = [r for r in rels if r.startswith("quintessence" + os.sep)]
        tools = [r for r in rels if r.startswith("tools" + os.sep)]
        entry = [r for r in rels if os.sep not in r]
        self.assertGreater(len(pkg), 10, f"the package half is nearly empty: {pkg}")
        self.assertGreater(len(tools), 0, "the walk reads no file under tools/ — the scope broke")
        for name in ("qq", "qq-ask", "qq-search"):
            self.assertIn(name, entry, f"the extensionless python entry point {name} is not walked")
        self.assertNotIn("tsk", entry, "a bash script is being walked as python")
        self.assertNotIn("LICENSE", entry, "a text file is being walked as python")

    def test_planted_source_is_named_in_both_directions_and_the_boundary_is_held(self):
        self.assertEqual(unbound_opens(_PLANTED, "x"), _PLANTED_HITS)


if __name__ == "__main__":
    unittest.main()
