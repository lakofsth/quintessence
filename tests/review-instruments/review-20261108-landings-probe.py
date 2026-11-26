#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Review probe (20261108): AST sweep of quintessence/ for open()/os.fdopen()/urlopen() calls
that are not inside the context expression of a `with`.
Usage: review-20261108-landings-probe.py <repo-root> [--selftest]
Prints one line per hit: file:line call (in function).  The count is the datum.
--selftest plants a leaking file and a with-guarded one and checks only the former is reported."""
import ast, os, sys

OPENERS = {"open", "fdopen", "urlopen", "popen"}


def name_of(call):
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)


def sweep(src, fname):
    tree = ast.parse(src)
    guarded = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.With, ast.AsyncWith)):
            for it in n.items:
                for c in ast.walk(it.context_expr):
                    guarded.add(id(c))
    hits = []

    def visit(n, fn):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            fn = n.name
        if isinstance(n, ast.Call) and name_of(n) in OPENERS and id(n) not in guarded:
            hits.append((fname, n.lineno, name_of(n), fn))
        for c in ast.iter_child_nodes(n):
            visit(c, fn)
    visit(tree, "<module>")
    return hits


def main():
    root = sys.argv[1]
    if "--selftest" in sys.argv:
        bad = sweep("def f(p):\n    return open(p).read()\n", "x")
        ok = sweep("def f(p):\n    with open(p) as h:\n        return h.read()\n", "y")
        assert len(bad) == 1 and not ok, (bad, ok)
        print("selftest ok: leak reported, with-guarded not")
        return
    pkg = os.path.join(root, "quintessence")
    n = 0
    for fn in sorted(os.listdir(pkg)):
        if fn.endswith(".py"):
            with open(os.path.join(pkg, fn)) as fh:
                src = fh.read()
            for h in sweep(src, fn):
                n += 1
                print("%s:%d %s (in %s)" % h)
    print("hits:", n)


main()
