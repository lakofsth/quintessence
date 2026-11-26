#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Complement sweep for unbound_openers (tests/py/test_no_unbound_file_object.py).
Usage: complement-sweep.py <quintessence tree>
Part A: one planted snippet per grammar position a call's value can be consumed in without a
binding; reports whether the walk (unbound_openers) names it and whether the shipped-python form
census (opener_forms + CLASSIFIED_FORMS) flags it as an unclassified form. A position missed by
BOTH is a blind spot of the combined guard.
Part B: every file-opening call in the shipped corpus and in tests/, by parent form."""
import ast, os, sys, collections
root = os.path.abspath(sys.argv[1]); sys.path[:0] = [root, os.path.join(root, "tests/py")]
from test_no_unbound_file_object import unbound_openers, _is_file_opener
from test_no_unbound_file_object_shipped_python import opener_forms, CLASSIFIED_FORMS, shipped_python
POS = {
 # position: (snippet, is it a leak? i.e. nothing names the handle)
 "subscript-value":   ("x = [open(p)][0]", True),
 "subscript-slice":   ("x = d[open(p)]", True),
 "starred-in-call":   ("print(*open(p))", True),
 "starred-in-list":   ("x = [*open(p)]", True),
 "yield":             ("def g(p):\n    yield open(p)", False),  # caller receives it, like return
 "yield-from":        ("def g(p):\n    yield from open(p)", True),
 "return":            ("def g(p):\n    return open(p)", False),
 "await":             ("async def g(p):\n    await open(p)", True),
 "fstring":           ("x = f'{open(p)}'", True),
 "lambda-body":       ("f = lambda p: open(p)", False),        # returned to caller
 "lambda-body-read":  ("f = lambda p: open(p).read()", True),
 "ifexp":             ("x = open(p) if c else None", False),   # bound to x
 "ifexp-in-for":      ("for l in (open(p) if c else []):\n    pass", True),
 "boolop":            ("x = open(p) or None", False),
 "boolop-bare":       ("c and open(p)", True),
 "compare":           ("x = open(p) == y", True),
 "binop":             ("x = open(p) + y", True),
 "decorator":         ("@open(p)\ndef h(): pass", True),
 "default-arg":       ("def h(fh=open(p)): pass", False),      # bound to parameter, module-lifetime
 "kwdefault":         ("def h(*, fh=open(p)): pass", False),
 "with-no-as":        ("with open(p):\n    pass", False),       # with closes it
 "with-as":           ("with open(p) as h:\n    pass", False),
 "tuple-elt-assign":  ("a, b = open(p), open(q)", False),       # unpacked to names
 "tuple-elt-bare":    ("x = (open(p), 1)", False),             # held in a named tuple
 "list-elt":          ("x = [open(p) for p in ps]", False),     # elt of comprehension, held
 "dict-value":        ("x = {'a': open(p)}", False),
 "annassign":         ("x: object = open(p)", False),
 "augassign":         ("x += open(p)", True),
 "namedexpr":         ("if (h := open(p)):\n    pass", False),
 "assert":            ("assert open(p)", True),
 "if-test":           ("if open(p):\n    pass", True),
 "while-test":        ("while open(p):\n    break", True),
 "raise":             ("raise open(p)", True),
 "class-kw":          ("class K(metaclass=open(p)): pass", True),
 "class-base":        ("class K(open(p)): pass", True),
 "del-target":        ("del open(p).x", True),
 "match-subject":     ("match open(p):\n    case _: pass", True),
 "subscript-of-read": ("x = open(p).read()[0]", True),
 "comp-elt-read":     ("x = [open(q).read() for q in ps]", True),
 "assign-attr-read":  ("x = open(p).read", True),
 "return-tuple":      ("def g(p):\n    return open(p), 1", False),
 "unary":             ("x = not open(p)", True),
 "global-assign-_":   ("_ = open(p)", True),                   # named, nothing closes it
}
print("PART A  position                 leak  walk  census  blind")
blind = []
for name, (src, leak) in POS.items():
    w = bool(unbound_openers(src, "x"))
    forms = [f for f, _ in opener_forms(src, "x")]
    c = any(f not in CLASSIFIED_FORMS for f in forms)
    b = leak and not w and not c
    if b: blind.append(name)
    print(f"        {name:22} {str(leak):5} {str(w):5} {str(c):5}  {'BLIND' if b else ''}  forms={forms}")
print("blind spots of walk+census:", blind)
print("walk-only misses (leak, walk False):", [n for n,(s,l) in POS.items() if l and not unbound_openers(s,'x')])
def corpus(rels, label):
    cnt = collections.Counter(); sites = collections.defaultdict(list); hits=[]; bad=[]
    for rel in rels:
        try:
            src = open(os.path.join(root, rel), encoding="utf-8", errors="replace").read()
            forms = opener_forms(src, rel); hits += unbound_openers(src, rel)
        except SyntaxError as e:
            bad.append(rel); continue
        for f, wh in forms: cnt[f] += 1; sites[f].append(wh)
    print(f"PART B {label}: files={len(rels)} openers={sum(cnt.values())} forms={dict(cnt)} walk_hits={len(hits)} unparseable={bad}")
    for f in cnt:
        if f not in CLASSIFIED_FORMS: print("   unclassified", f, sites[f][:12])
    return sites
ship = shipped_python(); s = corpus(ship, "shipped corpus")
print("   Assign sites:", s.get("Assign")); print("   Return sites:", s.get("Return"))
pkg = [r for r in ship if r.startswith("quintessence/")]; print("   package files:", len(pkg))
import subprocess
tests = [l for l in subprocess.run(["git","-C",root,"ls-files","tests"],capture_output=True,text=True).stdout.split() if l.endswith(".py")]
corpus(tests, "tests/ (out of scope by the row)")
