# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Check of `no-file-object-any-shipped-python-file-opens-is-left-without-a-name-to-close-it`
(tests/INVARIANTS.md): no call in ANY shipped python file — the `quintessence/` package, the
`tools/` scripts, and the extensionless entry points `qq`, `qq-ask`, `qq-search`, the two MCP
servers and the top-level `*.py` tools — that returns a file object is used as a bare temporary.
This is the package-scoped row `no-file-object-the-package-opens-is-left-without-a-name-to-close-it`
taken to the whole shipped tree: the same handle, the same held descriptor, in code that is shipped
and run by hand but is not imported by the package.

  1. the derivation names the corpus it claims (47 shipped python files outside `tests/` at the
     revision this was written, entry points included) and not the test suite;
  2. the package row's population is a subset of this one, so the two rows leave no gap;
  3. every file-opening call in the corpus sits in a form this check classifies — `with`-guarded,
     named, or returned — which is what a non-vacuous walk over the corpus looks like; the opener
     set is the package walk's own (`is_file_object_expr`), and since 2026-11-10 a planted receiver
     of every opener in OPENER_FIXTURES is counted unclassified and its closable shapes classified.
     The package row relies on this census for the positions its walk does not read (a `yield
     from`, a starred argument, a list display: any parent but the walk's own positions);
  4. the walk over the corpus names no bare temporary, and names the exact shape the class was
     found at (`txt = open(path, ...).read()` inside a `try:`) when it is planted.
"""
import ast
import os
import sys
import unittest

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ENGINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _treefiles import engine_files  # noqa: E402  (a checkout or a plain export; git ls-files exits 128 in one)
from test_assurance_counts import _is_python_source  # noqa: E402  (shebang, not extension: `qq` has no `.py`)
from test_no_unbound_file_object import (  # noqa: E402
    CLOSABLE_SHAPES, OPENER_FIXTURES, is_file_object_expr, opener_aliases, package_files, planted,
    unbound_openers)

# The context a file-opening call can sit in, as the walk below classifies it, and why each of the
# first three is out of the class: a caller can close a named handle and a returned one, and a
# `with` closes its own. `Attribute` is the bug — `open(p).read()`, a handle nothing names.
CLASSIFIED_FORMS = ("withitem", "Assign", "Return")

# A floor, not a figure: what the corpus held at the revision this was written (72 opening calls).
# Below this the walk is reading almost nothing, which is the failure a derivation has when its
# file predicate stops matching the tree — the `*.py` glob that could not see `qq`.
MIN_OPENER_CALLS_SEEN = 40


def _top(path: str) -> str:
    return path.replace(os.sep, "/").split("/")[0]


def shipped_python() -> list:
    """Every python file the engine ships, outside `tests/`, relative to the engine and sorted.

    `engine_files` (not `git ls-files` inline, not `os.walk`): the tracked set in a checkout, the
    ignore-aware walk in an export, so the check passes from a `git archive` too. The python
    predicate is the assurance gate's own — extension or shebang — so an entry point added tomorrow
    is in the corpus the day its shebang is written."""
    return sorted(p for p in engine_files(ENGINE)
                  if _top(p) != "tests" and _is_python_source(os.path.join(ENGINE, p)))


def opener_forms(src: str, rel: str) -> list:
    """Each file-object expression in `src` (the package walk's own `is_file_object_expr`, over the
    same opener set and the same module aliases) as (form, where): `form` is `withitem` for the
    context expression of a `with`, else the class name of the expression's parent node."""
    tree = ast.parse(src, rel)
    aliases = opener_aliases(tree)
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[id(child)] = node
    out = []
    for node in ast.walk(tree):
        if is_file_object_expr(node, aliases):
            p = parent.get(id(node))
            form = "withitem" if isinstance(p, ast.withitem) else type(p).__name__
            out.append((form, f"{rel}:{node.lineno}"))
    return out


def _read(rel: str) -> str:
    with open(os.path.join(ENGINE, rel), encoding="utf-8", errors="replace") as fh:
        return fh.read()


class NoUnboundFileObjectShippedPython(unittest.TestCase):
    def test_derivation_names_the_shipped_python_and_not_the_suite(self):
        files = shipped_python()
        self.assertGreater(len(files), 40, f"the derivation found only {len(files)} files")
        # Only names a public export also carries: the release strip removes some top-level
        # files and refuses any shipped line that still names them, this test included.
        for must in ("quintessence/admin.py", "tools/topology_scan.py",
                     "qq", "qq-ask", "qq-search", "qq-search-mcp", "qq-remote-mcp"):
            self.assertIn(must, files, f"a shipped python file the corpus does not name")
        for must_not in ("README.md", "tests/run.sh", "tests/py/test_cli.py", "tests/py/_treefiles.py"):
            self.assertNotIn(must_not, files, "the corpus reaches past its own scope")

    def test_the_package_row_population_is_a_subset_of_this_one(self):
        ship = set(shipped_python())
        pkg = {os.path.relpath(p, ENGINE).replace(os.sep, "/") for p in package_files()}
        self.assertGreater(len(pkg), 10, "the package walk found almost nothing")
        self.assertLessEqual(pkg, ship,
                             "the package row walks files this one does not: " + ", ".join(sorted(pkg - ship)))

    def test_the_corpus_opens_files_only_in_forms_this_check_classifies(self):
        seen = {}
        for rel in shipped_python():
            for form, where in opener_forms(_read(rel), rel):
                seen.setdefault(form, []).append(where)
        total = sum(len(v) for v in seen.values())
        self.assertGreaterEqual(total, MIN_OPENER_CALLS_SEEN,
                                f"the walk saw {total} opening calls across the corpus; it is not reading it")
        unknown = sorted(w for form, sites in seen.items() if form not in CLASSIFIED_FORMS for w in sites)
        self.assertEqual(unknown, [],
                         "file-object opens in a form this check does not classify: " + ", ".join(unknown))

    def test_the_walk_names_the_shape_the_shipped_tree_had(self):
        # The site the class was found at, verbatim in shape: the try/except-per-file read loop of
        # tools/topology_scan.py, which the package-scoped walk could not reach.
        src = (
            "def read_bodies(all_files):\n"
            "    body = {}\n"
            "    for key, path in all_files.items():\n"
            "        try:\n"
            "            txt = open(path, encoding='utf-8', errors='replace').read()\n"
            "        except OSError:\n"
            "            txt = ''\n"
            "        body[key] = txt\n"
            "    return body\n"
        )
        self.assertEqual(unbound_openers(src, "x"), ["x:5"])
        self.assertEqual(opener_forms(src, "x"), [("Attribute", "x:5")])

    def test_the_corpus_walk_names_iteration_and_bare_statement_shapes(self):
        # Widening 2026-11-09: the corpus walk is the package walk, so it reads these shapes too.
        for src in ("for ln in open(p):\n    pass\n", "x = [l for l in open(p)]\n", "open(p)\n"):
            with self.subTest(src):
                self.assertEqual(unbound_openers(src, "x"), ["x:1"])

    def test_the_census_sees_every_opener_and_classifies_its_closable_shapes(self):
        # Widening 2026-11-10: the census reads the walk's opener set, so each opener the walk knows
        # is counted here too — unclassified as a receiver, classified when with-bound or named.
        for oname, (pre, expr) in OPENER_FIXTURES.items():
            with self.subTest(opener=oname):
                src, line = planted(pre, expr + ".read()")
                self.assertEqual(opener_forms(src, "x"), [("Attribute", f"x:{line}")], src)
                for shape, tmpl in CLOSABLE_SHAPES.items():
                    src, line = planted(pre, tmpl.replace("E", expr))
                    forms = [f for f, _w in opener_forms(src, "x")]
                    self.assertEqual(len(forms), 1, (shape, src))
                    self.assertIn(forms[0], CLASSIFIED_FORMS, (shape, src))

    def test_shipped_python_has_no_unbound_file_object(self):
        hits = []
        for rel in shipped_python():
            hits += unbound_openers(_read(rel), rel)
        self.assertEqual(hits, [], "file objects opened as bare temporaries: " + ", ".join(sorted(set(hits))))


if __name__ == "__main__":
    unittest.main()
