#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""opener-identity-probe.py <engine-root> — fresh second-leg probe of the unbound-file-object walk.

For each planted snippet: (a) does `unbound_openers` name it, (b) does the shipped-python form census
(`opener_forms`) put it outside CLASSIFIED_FORMS, (c) does it ACTUALLY leak — executed against a real
temp file under a ResourceWarning/unraisable recorder (Rule 3: the probe shows its own positives).
A row that leaks with walk=False and census-unclassified=False is a BLIND spot of both.
Part B greps the shipped corpus for each blind opener identity, so a blind form is a finding only if
the tree has it.
"""
import ast, gc, os, sys, tempfile, warnings, io
root = os.path.abspath(sys.argv[1]); sys.path[:0] = [root, os.path.join(root, "tests/py")]
import test_no_unbound_file_object_shipped_python as T
from test_no_unbound_file_object import unbound_openers

PRE = "import io, os, codecs, gzip, builtins, pathlib, tempfile, urllib.request, functools\nfrom io import open as iopen\n"
CASES = {  # name: (body using P (a text file) and G (a gzip file); leaks expected?)
 "lambda-read":        ("(lambda: open(P).read())()", True),
 "lambda-handle":      ("f = lambda: open(P)\nf().read()", True),
 "default-arg":        ("def g(h=open(P)):\n    return h.read()\ng()", True),
 "pathlib-read_text":  ("pathlib.Path(P).read_text()", False),
 "pathlib-open-read":  ("pathlib.Path(P).open().read()", True),
 "io-open-read":       ("io.open(P).read()", True),
 "fdopen-read":        ("os.fdopen(os.open(P, os.O_RDONLY)).read()", True),
 "walrus":             ("if (h := open(P)):\n    pass\ndel h", True),
 "chained":            ("open(P).readline().strip()", True),
 "genexpr":            ("sum(1 for _ in open(P))", True),
 # opener identities the shared predicate does not know
 "from-io-alias":      ("iopen(P).read()", True),
 "name-alias":         ("op = open\nop(P).read()", True),
 "getattr-io":         ("getattr(io, 'open')(P).read()", True),
 "partial-open":       ("functools.partial(open, P)().read()", True),
 "codecs-open":        ("codecs.open(P).read()", True),
 "gzip-open":          ("gzip.open(G).read()", True),
 "builtins-open":      ("builtins.open(P).read()", True),
 "tempfile-TF":        ("tempfile.TemporaryFile().write(b'x')", True),
 "tempfile-NTF":       ("tempfile.NamedTemporaryFile().write(b'x')", True),
 "io-FileIO":          ("io.FileIO(P).read()", True),
 "urlopen-file-url":   ("urllib.request.urlopen('file://' + P).read()", True),
 "os-popen":           ("os.popen('true').read()", True),
 "subprocess-pipe":    ("import subprocess\nsubprocess.Popen(['true'], stdout=subprocess.PIPE).stdout.read()", True),
}

def leaks(body, P, G):
    caught = []
    old = sys.unraisablehook
    sys.unraisablehook = lambda u: caught.append(repr(u.exc_value))
    try:
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            exec(compile(PRE + body, "<probe>", "exec"), {"P": P, "G": G})
            gc.collect()
        caught += [str(x.message) for x in w if issubclass(x.category, ResourceWarning)]
    finally:
        sys.unraisablehook = old
    return bool(caught)

d = tempfile.mkdtemp(); P = os.path.join(d, "t.txt"); G = os.path.join(d, "t.gz")
with open(P, "w") as f: f.write("a\nb\n")
import gzip
with gzip.open(G, "wb") as f: f.write(b"x")
blind = []
print(f"{'case':20} {'walk':5} {'census':7} {'leaks':5}")
for name, (body, _exp) in CASES.items():
    src = PRE + body + "\n"
    walk = bool(unbound_openers(src, "x"))
    forms = T.opener_forms(src, "x")
    census = any(f not in T.CLASSIFIED_FORMS for f, _ in forms)
    lk = leaks(body, P, G)
    tag = "  BLIND" if lk and not walk and not census else ""
    if tag: blind.append(name)
    print(f"{name:20} {str(walk):5} {str(census):7} {str(lk):5}{tag}")
print("blind (leak, neither walk nor census):", blind)

# Part B: does the shipped corpus hold any blind opener identity?
needles = {"from-io-alias": "from io import open", "name-alias": "= open\n", "getattr-io": "getattr(io",
           "partial-open": "partial(open", "tempfile-TF": "TemporaryFile(", "tempfile-NTF": "NamedTemporaryFile(",
           "io-FileIO": "FileIO(", "urlopen-file-url": "urlopen(", "os-popen": "popen(", "subprocess-pipe": "Popen("}
files = T.shipped_python()
print(f"PART B corpus files={len(files)}")
for name in blind:
    n = needles.get(name)
    if not n: continue
    sites = []
    for r in files:
        for i, l in enumerate(T._read(r).splitlines(True), 1):
            if n in l and not l.lstrip().startswith("#"): sites.append(f"{r}:{i}: {l.strip()[:100]}")
    print(f"  {name:18} needle={n!r:24} sites={len(sites)}")
    for s in sites: print("     ", s)
