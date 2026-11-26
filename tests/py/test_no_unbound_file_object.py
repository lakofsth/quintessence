# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Check of `no-file-object-the-package-opens-is-left-without-a-name-to-close-it`
(tests/INVARIANTS.md): no file object the quintessence/ package opens — any call whose result is a
file object (OPENER_NAMES below: builtin `open`, any `.open` but `os.open`, `io.FileIO`,
`io.open_code`, `os.fdopen`, `os.popen`, `tempfile.*TemporaryFile`, `GzipFile`/`BZ2File`/`LZMAFile`,
`urlopen`, `socket.makefile`, a `partial` of an opener called, a name bound to an opener) or the
pipe of a `subprocess.Popen(...)` — is used as a bare temporary: the receiver of a method call
(`open(p).read()`), an argument of another call (`json.load(open(p))`), the iterable of a `for`
or comprehension, or a bare expression statement. Such a handle is closed only when the
interpreter collects it, which is a ResourceWarning under `python -X dev` /
`-W error::ResourceWarning` and a held descriptor on a non-refcounting interpreter.

  1. the AST walk over every quintessence/*.py names no such call;
  2. the walk can show a positive: planted `open(p).read()` and `json.load(open(p))` are both
     named, while a `with`-guarded open, a named one and `os.open` (an int fd) are not;
  2b. (widening 2026-11-09) the same holds for an opener that is the iterable of a `for` or of a
     comprehension / generator expression, and for a bare `open(p)` expression statement;
  2c. (widening 2026-11-10) every opener in OPENER_FIXTURES is named in every position of
     WALK_POSITIONS and in neither CLOSABLE_SHAPES; non-file-objects are not named; every name in
     the set has a fixture; and the stdlib namespace the set was derived from is re-enumerated so
     an undecided name goes red;
  3. the site the class was found at, `qq doctor`'s CONTRACT.md read, raises no
     ResourceWarning under a recorder that catches both the warning and the unraisable channel.
"""
import ast
import gc
import os
import sys
import tempfile
import unittest
import warnings
from unittest import mock

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ENGINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scratchroot import unrooted  # noqa: E402  (tests/INVARIANTS.md a-test-oracle-over-paths-does-not-read-the-scratch-directory-name)

PKG = os.path.join(ENGINE, "quintessence")


# The opener set: every call whose result is a file object (an `io.IOBase`, or `os.popen`'s
# wrapper of one). Derived from the stdlib namespace, not from the corpus (which uses three of
# them): each public `io.IOBase` subclass and each public function named `*open*`/`*file*` of
# io, os, tempfile, codecs, tokenize, gzip, bz2, lzma, tarfile, zipfile, socket, pty, webbrowser,
# shelve, dbm, wave and urllib.request was decided, and `test_opener_set_decides_the_stdlib_namespace`
# re-enumerates them so a name added to that namespace is decided rather than missed. Matched by
# the called name, whether reached as a bare name (`from tempfile import TemporaryFile`) or as an
# attribute (`tempfile.TemporaryFile`), because the walk has no types.
OPENER_NAMES = frozenset({
    "open",                  # builtin, io.open, codecs/gzip/bz2/lzma/tarfile/tokenize/wave.open, Path.open
    "bltn_open",             # tarfile's alias of the builtin
    "open_code",             # io.open_code
    "fdopen",                # os.fdopen
    "popen",                 # os.popen: a wrapper that owns a pipe and the child
    "FileIO",                # io.FileIO
    "TemporaryFile", "NamedTemporaryFile", "SpooledTemporaryFile",   # tempfile
    "GzipFile", "BZ2File", "LZMAFile",                                # constructors of the .open files
    "urlopen",               # urllib.request.urlopen and quintessence.httpdirect.urlopen: a response object
    "makefile",              # socket.makefile: a SocketIO wrapped in a buffer
})

# Decided OUT of the opener set, each with the reason; the namespace self-test reads this table.
NOT_OPENERS = {
    "io.BytesIO": "in memory, no descriptor", "io.StringIO": "in memory, no descriptor",
    "shelve.BytesIO": "in memory, no descriptor",
    "io.BufferedReader": "wraps a raw stream its caller holds", "io.BufferedWriter": "wraps a raw stream its caller holds",
    "io.BufferedRWPair": "wraps two raw streams its caller holds", "io.BufferedRandom": "wraps a raw stream its caller holds",
    "io.TextIOWrapper": "wraps a buffer its caller holds (`TextIOWrapper(sys.stdout.buffer)` is the idiom)",
    "tokenize.TextIOWrapper": "the same io.TextIOWrapper",
    "codecs.EncodedFile": "wraps a stream its caller holds",
    "io.IOBase": "abstract base", "io.RawIOBase": "abstract base", "io.BufferedIOBase": "abstract base",
    "io.TextIOBase": "abstract base",
    "socket.SocketIO": "made by socket.makefile, which is in the set",
    "tarfile.ExFileObject": "a view on the TarFile's own handle (TarFile.extractfile)",
    "zipfile.ZipExtFile": "a view made by ZipFile.open, which `.open` already matches",
    "os.open": "an int descriptor", "os.openpty": "two int descriptors", "os.posix_openpt": "an int descriptor",
    "os.pidfd_open": "an int descriptor", "pty.openpty": "two int descriptors",
    "pty.master_open": "int descriptors", "pty.slave_open": "an int descriptor",
    "os.sendfile": "a byte count", "os.copy_file_range": "a byte count",
    "tarfile.copyfileobj": "returns None", "tarfile.is_tarfile": "a bool", "zipfile.is_zipfile": "a bool",
    "webbrowser.open_new": "a bool", "webbrowser.open_new_tab": "a bool",
    "urllib.request.install_opener": "returns None", "urllib.request.build_opener": "an OpenerDirector (its .open is matched)",
}

# `subprocess.Popen(...).stdout` (and .stdin/.stderr) is a file object reached by attribute, not
# returned by a call: a Popen whose pipe is used unnamed leaves the pipe and the child to collection.
PIPE_ATTRS = frozenset({"stdout", "stdin", "stderr"})


def _callee_name(f):
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _is_opener_ref(f, aliases=frozenset()) -> bool:
    """`f` names an opener as a callable (not a call of one): `open`, `io.FileIO`, `tempfile.TemporaryFile`,
    or a name this module bound to one. `os.open` returns an int descriptor, not a file object."""
    name = _callee_name(f)
    if isinstance(f, ast.Name) and f.id in aliases:
        return True
    if name not in OPENER_NAMES:
        return False
    return not (name == "open" and isinstance(f, ast.Attribute)
                and isinstance(f.value, ast.Name) and f.value.id == "os")


def _is_partial_of_opener(node, aliases=frozenset()) -> bool:
    """`functools.partial(open, p)` / `partial(io.FileIO, p)`: a callable whose call opens a file."""
    return (isinstance(node, ast.Call) and _callee_name(node.func) == "partial"
            and bool(node.args) and _is_opener_ref(node.args[0], aliases))


def opener_aliases(tree) -> frozenset:
    """Names a module binds to an opener: `op = open`, `rd = functools.partial(open, p)`,
    `from io import open as iopen`. A call of one of these names opens a file. Module-wide, not
    scoped: a name bound so anywhere is an opener everywhere in the file (the strict side)."""
    names = set()
    for _ in range(2):   # a second pass reaches an alias of an alias
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                v = node.value
                if _is_opener_ref(v, names) or _is_partial_of_opener(v, names):
                    names.update(t.id for t in node.targets if isinstance(t, ast.Name))
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if a.asname and a.name in OPENER_NAMES and not (node.module == "os" and a.name == "open"):
                        names.add(a.asname)
    return frozenset(names)


def _is_file_opener(call: ast.Call, aliases=frozenset()) -> bool:
    """A call whose result is a file object: an opener called by name or attribute (`.open` but
    `os.open`), a call of a name `aliases` holds, or a call of a `partial` of an opener."""
    if not isinstance(call, ast.Call):
        return False
    return _is_opener_ref(call.func, aliases) or _is_partial_of_opener(call.func, aliases)


def is_file_object_expr(node, aliases=frozenset()) -> bool:
    """An expression whose value is a newly opened file object: a file-opening call, or the pipe
    attribute of a `Popen(...)` call (`subprocess.Popen(cmd, stdout=PIPE).stdout`)."""
    if isinstance(node, ast.Call):
        return _is_file_opener(node, aliases)
    return (isinstance(node, ast.Attribute) and node.attr in PIPE_ATTRS
            and isinstance(node.value, ast.Call) and _callee_name(node.value.func) == "Popen")


def unbound_openers(src: str, fname: str) -> list[str]:
    """Every file-object expression in `src` (`is_file_object_expr`) that is a bare temporary: the
    `.value` of an attribute access, a positional/keyword argument of another call, the iterable of
    a `for` or comprehension, or a bare expression statement."""
    tree = ast.parse(src, fname)
    aliases = opener_aliases(tree)
    hits = []
    for node in ast.walk(tree):
        temps = []
        if isinstance(node, ast.Attribute):
            temps.append(node.value)
        if isinstance(node, ast.Call):
            temps.extend(node.args)
            temps.extend(k.value for k in node.keywords)
        # Widening 2026-11-09: the opener is the iterable of a for statement or comprehension
        # (`for ln in open(p)`), or a bare expression statement (`open(p)`).
        if isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            temps.append(node.iter)
        if isinstance(node, ast.Expr):
            temps.append(node.value)
        for c in temps:
            if is_file_object_expr(c, aliases):
                hits.append(f"{fname}:{c.lineno}")
    return sorted(set(hits))


# Planted fixtures for the opener set, one per opener (and per way of reaching one), shared with
# the shipped-python census test. (preamble, expression): the expression evaluates to a newly
# opened file object; the preamble binds what it needs. Every member of OPENER_NAMES and every
# reach (alias, import-as, partial bound and called, Popen pipe) has a row; a self-test holds that.
OPENER_FIXTURES = {
    "tempfile.TemporaryFile": ("import tempfile", "tempfile.TemporaryFile()"),
    "from-import TemporaryFile": ("from tempfile import TemporaryFile", "TemporaryFile()"),
    "tempfile.NamedTemporaryFile": ("import tempfile", "tempfile.NamedTemporaryFile()"),
    "tempfile.SpooledTemporaryFile": ("import tempfile", "tempfile.SpooledTemporaryFile()"),
    "io.FileIO": ("import io", "io.FileIO(p)"),
    "io.open_code": ("import io", "io.open_code(p)"),
    "os.popen": ("import os", "os.popen(c)"),
    "os.fdopen": ("import os", "os.fdopen(fd)"),
    "builtin open": ("", "open(p)"),
    "urllib.request.urlopen": ("import urllib.request", "urllib.request.urlopen(u)"),
    "httpdirect.urlopen": ("from quintessence import httpdirect", "httpdirect.urlopen(u)"),
    "gzip.GzipFile": ("import gzip", "gzip.GzipFile(p)"),
    "bz2.BZ2File": ("import bz2", "bz2.BZ2File(p)"),
    "lzma.LZMAFile": ("import lzma", "lzma.LZMAFile(p)"),
    "socket.makefile": ("", "sock.makefile()"),
    "tarfile.bltn_open": ("import tarfile", "tarfile.bltn_open(p)"),
    "functools.partial(open) called": ("import functools", "functools.partial(open, p)()"),
    "partial(io.FileIO) called": ("import io\nfrom functools import partial", "partial(io.FileIO, p)()"),
    "functools.partial(open) bound": ("import functools\nrd = functools.partial(open, p)", "rd()"),
    "alias of open": ("op = open", "op(p)"),
    "alias of an alias": ("op = open\nop2 = op", "op2(p)"),
    "from io import open as": ("from io import open as iopen", "iopen(p)"),
    "Popen().stdout": ("import subprocess", "subprocess.Popen(c, stdout=subprocess.PIPE).stdout"),
    "Popen().stdin": ("import subprocess", "subprocess.Popen(c, stdin=subprocess.PIPE).stdin"),
    "Popen().stderr": ("from subprocess import Popen, PIPE", "Popen(c, stderr=PIPE).stderr"),
}

# Every grammar position the walk names, as a template over the opener expression E.
WALK_POSITIONS = {
    "receiver": "E.read()",
    "positional argument": "g(E)",
    "keyword argument": "g(x=E)",
    "for iterable": "for ln in E:\n    pass",
    "comprehension iterable": "[ln for ln in E]",
    "generator iterable": "sum(1 for ln in E)",
    "bare statement": "E",
}

# What a caller can close: the `with` and the named-and-closed handle. Must not be named.
CLOSABLE_SHAPES = {
    "with-bound": "with E as h:\n    h.read()",
    "named-and-closed": "h = E\ntry:\n    h.read()\nfinally:\n    h.close()",
}


def planted(preamble: str, body: str) -> tuple:
    """(source, line of the body's first line)."""
    pre = [ln for ln in preamble.split("\n") if ln]
    return "\n".join(pre + [body]) + "\n", len(pre) + 1


def package_files() -> list[str]:
    return sorted(os.path.join(PKG, n) for n in os.listdir(PKG) if n.endswith(".py"))


class NoUnboundFileObject(unittest.TestCase):
    def test_package_has_no_unbound_file_object(self):
        files = package_files()
        self.assertGreater(len(files), 10, "the walk found almost no package files")
        hits = []
        for p in files:
            with open(p, encoding="utf-8") as fh:
                hits += unbound_openers(fh.read(), os.path.relpath(p, ENGINE))
        self.assertEqual(hits, [], "file objects opened as bare temporaries: " + ", ".join(hits))

    def test_walk_names_a_planted_unbound_open_and_nothing_else(self):
        src = (
            "import io, json, os\n"
            "def bad1(p):\n    return open(p).read()\n"
            "def bad2(p):\n    return json.load(open(p))\n"
            "def bad3(fd):\n    return os.fdopen(fd).read()\n"
            "def ok1(p):\n    with open(p) as h:\n        return h.read()\n"
            "def ok2(p):\n    h = open(p)\n    try:\n        return h.read()\n    finally:\n        h.close()\n"
            "def ok3(p):\n    return os.fdopen(os.open(p, os.O_RDONLY))\n"
        )
        self.assertEqual(unbound_openers(src, "x"), ["x:3", "x:5", "x:7"])

    def test_walk_names_iteration_and_bare_statement_shapes(self):
        cases = {
            "for-loop": ("def f(p):\n    for ln in open(p):\n        print(ln)\n", ["x:2"]),
            "for-io-open": ("import io\ndef f(p):\n    for ln in io.open(p):\n        print(ln)\n", ["x:3"]),
            "list-comp": ("def f(p):\n    return [l for l in open(p)]\n", ["x:2"]),
            "generator": ("def f(p):\n    return sum(1 for l in open(p))\n", ["x:2"]),
            "set-comp": ("def f(p):\n    return {l for l in open(p)}\n", ["x:2"]),
            "dict-comp": ("def f(p):\n    return {l: 1 for l in open(p)}\n", ["x:2"]),
            "bare-statement": ("def f(p):\n    open(p)\n", ["x:2"]),
            "bare-fdopen": ("import os\ndef f(fd):\n    os.fdopen(fd)\n", ["x:3"]),
            "bare-path-open": ("def f(p):\n    p.open()\n", ["x:2"]),
            # negatives: closable or not file objects
            "with-for": ("def f(p):\n    with open(p) as h:\n        for ln in h:\n            print(ln)\n", []),
            "with-comp": ("def f(p):\n    with open(p) as h:\n        return [l for l in h]\n", []),
            "for-os-open": ("import os\ndef f(p):\n    for x in os.open(p, 0):\n        pass\n", []),
            "bare-os-open": ("import os\ndef f(p):\n    os.open(p, 0)\n", []),
            "bare-other-call": ("def f(p):\n    print(p)\n", []),
            "for-other-call": ("def f(p):\n    for x in range(p):\n        pass\n", []),
        }
        for name, (src, want) in cases.items():
            with self.subTest(name):
                self.assertEqual(unbound_openers(src, "x"), want)

    def test_walk_names_every_opener_in_every_position(self):
        for oname, (pre, expr) in OPENER_FIXTURES.items():
            for pos, tmpl in WALK_POSITIONS.items():
                with self.subTest(opener=oname, position=pos):
                    src, line = planted(pre, tmpl.replace("E", expr))
                    self.assertEqual(unbound_openers(src, "x"), [f"x:{line}"], src)

    def test_walk_does_not_name_a_closable_handle_of_any_opener(self):
        for oname, (pre, expr) in OPENER_FIXTURES.items():
            for shape, tmpl in CLOSABLE_SHAPES.items():
                with self.subTest(opener=oname, shape=shape):
                    src, _ = planted(pre, tmpl.replace("E", expr))
                    self.assertEqual(unbound_openers(src, "x"), [], src)

    def test_walk_does_not_name_what_is_not_a_file_object(self):
        cases = {
            "os.openpty": "import os\nos.openpty()\n",
            "BytesIO": "import io\nio.BytesIO(b'x').read()\n",
            "TextIOWrapper over a held stream": "import io, sys\nio.TextIOWrapper(sys.stdout.buffer).write('x')\n",
            "a named Popen's pipe": "import subprocess\npr = subprocess.Popen(c, stdout=subprocess.PIPE)\npr.stdout.read()\n",
            "Popen communicate": "import subprocess\nsubprocess.Popen(c).wait()\n",
            "partial of a non-opener": "import functools\nfunctools.partial(print, 1)()\n",
            "partial of os.open": "import os, functools\nfunctools.partial(os.open, p, 0)()\n",
            "from os import open as": "from os import open as oopen\noopen(p, 0)\n",
            "alias of a non-opener": "pr = print\npr(p)\n",
            "an opener passed uncalled": "g(open)\nsorted(xs, key=open)\n",
        }
        for name, src in cases.items():
            with self.subTest(name):
                self.assertEqual(unbound_openers(src, "x"), [])

    def test_strict_side_any_dot_open_is_an_opener(self):
        # Kept on purpose (not exempted): `.open` is matched by name, so `webbrowser.open(url)` as a
        # bare statement is named although it returns a bool. The shipped tree has no such call; a
        # caller that adds one binds the bool (`_ = webbrowser.open(url)`) or the row is widened.
        self.assertEqual(unbound_openers("import webbrowser\nwebbrowser.open(u)\n", "x"), ["x:2"])

    def test_the_fixtures_reach_every_opener_name_and_every_position(self):
        # The scope cannot go green by being empty: every name in the set has a planted row, and the
        # position and shape tables hold what the docstrings say.
        exprs = " ".join(e for _p, e in OPENER_FIXTURES.values())
        for name in OPENER_NAMES:
            self.assertRegex(exprs, r"\b%s\(" % name, f"opener {name} has no planted fixture")
        self.assertGreaterEqual(len(OPENER_FIXTURES), len(OPENER_NAMES) + 5)
        self.assertEqual(len(WALK_POSITIONS), 7)
        self.assertEqual(len(CLOSABLE_SHAPES), 2)
        for pre, expr in OPENER_FIXTURES.values():
            src, _ = planted(pre, expr)
            ast.parse(src)

    def test_opener_set_decides_the_stdlib_namespace(self):
        # R7.13: the namespace is the source. Every public io.IOBase subclass and every public
        # function named *open*/*file*/*popen* of these modules is in OPENER_NAMES or NOT_OPENERS.
        import importlib, inspect, io
        mods = ("io", "os", "tempfile", "codecs", "tokenize", "gzip", "bz2", "lzma", "tarfile",
                "zipfile", "socket", "pty", "webbrowser", "shelve", "dbm", "wave", "urllib.request")
        undecided, seen = [], 0
        for mname in mods:
            m = importlib.import_module(mname)
            for n, v in vars(m).items():
                if n.startswith("_"):
                    continue
                is_cls = inspect.isclass(v) and issubclass(v, io.IOBase)
                is_fn = (callable(v) and not inspect.isclass(v)
                         and any(k in n.lower() for k in ("open", "file", "popen")))
                if not (is_cls or is_fn):
                    continue
                seen += 1
                if n not in OPENER_NAMES and f"{mname}.{n}" not in NOT_OPENERS:
                    undecided.append(f"{mname}.{n}")
        self.assertGreater(seen, 40, "the namespace enumeration read almost nothing")
        self.assertEqual(undecided, [], "stdlib callables the opener set has not decided")

    def test_doctor_reads_contract_without_leaking_a_handle(self):
        from quintessence import admin
        from quintessence.config import Config
        with tempfile.TemporaryDirectory() as base:
            engine = os.path.join(base, "engine")
            os.makedirs(engine)
            home = os.path.join(base, "home")
            os.makedirs(home)
            config = Config(env={}, config_file="/nonexistent", overrides={
                "QUINTESSENCE_DIR": os.path.join(base, "store"),
                "QQ_MEMDIR": os.path.join(base, "mem"),
                "QQ_STATE_DIR": os.path.join(base, "state"),
                "QQ_KB_ROOT": os.path.join(base, "kb"),
                "QQ_OLLAMA_URL": "http://127.0.0.1:1",   # never a live embedder
                "QQ_ASK_ENDPOINTS": [],
            })
            version = config.get_int("QQ_CONTRACT_VERSION")
            with open(os.path.join(engine, "CONTRACT.md"), "w", encoding="utf-8") as fh:
                fh.write(f"<!-- qq-contract v{version} -->\n")
            leaks = []
            env = {"HOME": home, "GIT_CONFIG_GLOBAL": os.path.join(home, ".gitconfig"),
                   "GIT_CONFIG_SYSTEM": os.path.join(home, "none")}
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ResourceWarning)
                with mock.patch.dict(os.environ, env), \
                        mock.patch("sys.unraisablehook", lambda u: leaks.append(u)):
                    _rc, text = admin.doctor(config, engine)
                    gc.collect()
        found = [str(w.message) for w in caught if issubclass(w.category, ResourceWarning)]
        found += [str(u.exc_value) for u in leaks]
        # doctor also spawns git and probes a closed port; only the CONTRACT.md handle is ours.
        contract = os.path.join(engine, "CONTRACT.md")
        found = [m for m in found if contract in m]
        self.assertIn(f"CONTRACT.md v{version} matches", unrooted(text))   # the read really happened
        self.assertEqual(found, [], "doctor left CONTRACT.md's handle open")


if __name__ == "__main__":
    unittest.main()
