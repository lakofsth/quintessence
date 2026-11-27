# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Certify: no file object the package opens is left without a name to close it.

Sentence under certification:
  No call in the `quintessence/` package that returns a file object (builtin `open`,
  `io.open`, `os.fdopen`, any `.open` but `os.open`) is the receiver of a method call or an
  argument of another call.

Written from the sentence alone. The sentence has two positions in which a file-object call
loses its name, and each is its own direction here:

  * RECEIVER -- `open(p).read()`, `p.open().read()`, `os.fdopen(fd).write(...)`: the call is
    the `value` of an Attribute that is itself called.
  * ARGUMENT -- `json.load(open(p))`, `f(fh=io.open(p))`: the call is a positional or keyword
    argument (starred included) of another call.

and four opener shapes, each covered by `_is_file_opener`: bare `open(...)`, `io.open(...)`,
`os.fdopen(...)`, and any `<expr>.open(...)` whose receiver is not the name `os`.

Site derivation: every `*.py` under `quintessence/`, found by walking the directory (not a
hand-list), parsed with `ast`. The detector itself is pinned by `test_detector_*` on synthetic
sources, so a scanner that stopped seeing a shape goes red there rather than reading the package
as clean.
"""
import ast
import os
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PKG = ROOT / "quintessence"


def _is_file_opener(call):
    """True when `call` is one of the sentence's file-object-returning calls."""
    if not isinstance(call, ast.Call):
        return False
    fn = call.func
    if isinstance(fn, ast.Name):
        return fn.id == "open"
    if isinstance(fn, ast.Attribute):
        if fn.attr == "fdopen":
            return isinstance(fn.value, ast.Name) and fn.value.id == "os"
        if fn.attr == "open":
            # any `.open` but `os.open` (which returns a descriptor, not a file object);
            # `io.open` falls in here too.
            return not (isinstance(fn.value, ast.Name) and fn.value.id == "os")
    return False


def violations(source, filename="<src>"):
    """Return [(lineno, direction, snippet)] for every site the sentence forbids."""
    tree = ast.parse(source, filename=filename)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        # Direction 1: the opener is the receiver of a method call.
        if isinstance(node.func, ast.Attribute) and _is_file_opener(node.func.value):
            out.append((node.lineno, "receiver", ast.unparse(node)))
        # Direction 2: the opener is an argument (positional, starred or keyword) of a call.
        args = [a.value if isinstance(a, ast.Starred) else a for a in node.args]
        args += [k.value for k in node.keywords]
        for a in args:
            if _is_file_opener(a):
                out.append((a.lineno, "argument", ast.unparse(node)))
    return out


def _package_files():
    files = sorted(p for p in PKG.rglob("*.py") if p.is_file())
    assert files, f"no python files found under {PKG}"
    return files


# --- the detector, on sources whose answer is known ------------------------------------------

class Detector(unittest.TestCase):
    def test_detector_sees_receiver(self):
        for src in [
            "open(p).read()",
            "open(p, 'rb').readline().strip()",
            "io.open(p).read()",
            "os.fdopen(fd, 'w').write(s)",
            "pathlib.Path(p).open().read()",
            "self.path.open('rb').read()",
            "gzip.open(p).read()",
        ]:
            with self.subTest(src=src):
                self.assertTrue([d for _, d, _ in violations(src)] == ["receiver"], src)

    def test_detector_sees_argument(self):
        for src in [
            "json.load(open(p))",
            "json.load(fp=open(p))",
            "f(*[x], open(p))",
            "f(io.open(p, encoding='utf-8'))",
            "csv.reader(os.fdopen(fd))",
            "list(Path(p).open())",
            "stack.enter_context(open(p))",
        ]:
            with self.subTest(src=src):
                self.assertTrue("argument" in [d for _, d, _ in violations(src)], src)

    def test_detector_passes_named_or_non_file(self):
        for src in [
            "with open(p) as fh:\n    fh.read()",
            "fh = open(p)\ntry:\n    fh.read()\nfinally:\n    fh.close()",
            "fd = os.open(p, os.O_RDONLY)\nos.close(fd)",
            "f(os.open(p, os.O_RDONLY))",
            "os.open(p, 0).bit_length()",
            "with os.fdopen(fd, 'w') as fh:\n    fh.write(s)",
            "return_value = Path(p).read_text()",
            "urllib.request.urlopen(u)",
        ]:
            with self.subTest(src=src):
                self.assertTrue(violations(src) == [], src)


# --- the package ------------------------------------------------------------------------------

class Package(unittest.TestCase):
    def test_no_unnamed_file_object_in_package(self):
        found = []
        for path in _package_files():
            rel = path.relative_to(ROOT)
            for lineno, direction, snippet in violations(path.read_text(encoding="utf-8"), str(rel)):
                found.append(f"{rel}:{lineno}: {direction}: {snippet}")
        self.assertFalse(found, (
            "file object opened without a name to close it (receiver of a method call, or "
            "argument of another call):\n  " + "\n  ".join(found)
        ))


if __name__ == "__main__":
    unittest.main()
