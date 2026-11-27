# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Every test module under tests/py imports and runs under plain `unittest discover`.

`tests/test-py.sh` (and so `tests/run.sh`, the cold install's self-check, and CI's `test` and
`cold-install` jobs) runs this directory with `python3 -m unittest discover` on a python that
has no pytest. A module that imports pytest fails to import there; a module-level `def test_*`
imports fine and is never collected, so its checks pass by not running. Both were met at 0.17.0:
`test_file_object_named_certify.py` imported pytest, so CI was red on a box with no pytest, and
where pytest was installed it imported, ran zero tests, and the gates read green.

Site derivation: every `test_*.py` in this directory, by glob, parsed with `ast`. `conftest.py`
is pytest's own file and the one place pytest may be named.
"""
import ast
import pathlib
import unittest

HERE = pathlib.Path(__file__).resolve().parent


def offences(source, name):
    """[(lineno, what)] for each thing that stops `source` working under unittest."""
    tree = ast.parse(source, filename=name)
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split(".")[0] == "pytest":
                    out.append((node.lineno, "imports pytest"))
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] == "pytest":
                out.append((node.lineno, "imports from pytest"))
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
            out.append((node.lineno, f"module-level {node.name}() is never collected by unittest"))
    return out


class DetectorKnownAnswers(unittest.TestCase):
    def test_sees_each_shape(self):
        for src in ("import pytest", "import pytest as pt", "from pytest import mark",
                    "import os, pytest", "def test_x():\n    pass",
                    "async def test_y():\n    pass"):
            with self.subTest(src=src):
                self.assertEqual(len(offences(src, "<src>")), 1, src)

    def test_passes_unittest_shapes(self):
        for src in ("import unittest", "import pytestish", "class T(unittest.TestCase):\n"
                    "    def test_a(self):\n        pass", "def helper_test():\n    pass"):
            with self.subTest(src=src):
                self.assertEqual(offences(src, "<src>"), [], src)


class EveryModuleRunsUnderUnittest(unittest.TestCase):
    def test_every_module(self):
        files = sorted(HERE.glob("test_*.py"))
        self.assertGreater(len(files), 20, f"glob found too few test modules under {HERE}")
        found = [f"{p.name}:{ln}: {what}"
                 for p in files for ln, what in offences(p.read_text(encoding="utf-8"), p.name)]
        self.assertEqual(found, [], "tests/py must run under plain unittest discover:\n  "
                         + "\n  ".join(found))


if __name__ == "__main__":
    unittest.main()
