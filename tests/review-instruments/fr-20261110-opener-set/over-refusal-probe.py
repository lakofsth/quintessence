#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Fix-review 20261110T170729Z instrument: over-refusal and under-reach probe of the widened
no-file-object walk (`unbound_openers`) and census (`opener_forms` vs CLASSIFIED_FORMS).
Usage: python3 -I over-refusal-probe.py <engine-root>
Each row is a snippet with its expected verdict: CLEAN (a caller closes the handle) or LEAK.
Prints walk/census verdicts; a CLEAN row either flags is OVER-REFUSED, a LEAK row neither flags is BLIND."""
import os, sys
root = os.path.abspath(sys.argv[1]); sys.path[:0] = [os.path.join(root, "tests/py"), root]
import test_no_unbound_file_object_shipped_python as T
from test_no_unbound_file_object import unbound_openers
CASES = {
 # legitimate shapes (CLEAN)
 "httpdirect with":       ("from quintessence import httpdirect\nwith httpdirect.urlopen(u, timeout=4) as r:\n    r.read()", "CLEAN"),
 "Popen with, pipe named":("import subprocess\nwith subprocess.Popen(c, stdout=subprocess.PIPE) as pr:\n    pr.stdout.read()", "CLEAN"),
 "Popen communicate":     ("import subprocess\nout, _ = subprocess.Popen(c, stdout=subprocess.PIPE).communicate()", "CLEAN"),
 "run().stdout":          ("import subprocess\nsubprocess.run(c, capture_output=True).stdout.decode()", "CLEAN"),
 "TemporaryFile with":    ("import tempfile\nwith tempfile.TemporaryFile() as t:\n    t.write(b'x')", "CLEAN"),
 "closing(urlopen) with": ("import contextlib, urllib.request\nwith contextlib.closing(urllib.request.urlopen(u)) as r:\n    r.read()", "CLEAN"),
 "ExitStack.enter_context":("import contextlib\nwith contextlib.ExitStack() as st:\n    f = st.enter_context(open(p))", "CLEAN"),
 "annotated assignment":  ("import io\nh: io.TextIOWrapper = open(p)\ntry:\n    h.read()\nfinally:\n    h.close()", "CLEAN"),
 "attribute assignment":  ("class C:\n    def __init__(s, p):\n        s.fh = tempfile.TemporaryFile()", "CLEAN"),
 "conditional assign":    ("h = open(p) if p else None\nif h:\n    h.close()", "CLEAN"),
 "yield a handle":        ("def g(p):\n    yield open(p)", "CLEAN"),
 "TextIOWrapper(pipe) with":("import io, subprocess\npr = subprocess.Popen(c, stdout=subprocess.PIPE)\nwith io.TextIOWrapper(pr.stdout) as t:\n    t.read()", "CLEAN"),
 "webbrowser.open bound": ("import webbrowser\n_ = webbrowser.open(u)", "CLEAN"),
 # leaking shapes the derivation found outside the commit's list (LEAK)
 "importlib.resources.open_text": ("import importlib.resources\nimportlib.resources.open_text('json', '__init__.py').read()", "LEAK"),
 "importlib.resources.open_binary": ("from importlib.resources import open_binary\nopen_binary('json', '__init__.py').read()", "LEAK"),
 "argparse.FileType()()": ("import argparse\nargparse.FileType('r')(p).read()", "LEAK"),
 "tarfile.TarFile ctor":  ("import tarfile\ntarfile.TarFile(p).getnames()", "LEAK"),
}
print(f"{'case':34} {'expect':6} walk   census   verdict")
for name, (src, want) in CASES.items():
    w = bool(unbound_openers(src + "\n", "x"))
    forms = T.opener_forms(src + "\n", "x")
    c = any(f not in T.CLASSIFIED_FORMS for f, _ in forms)
    v = ("OVER-REFUSED" if (w or c) else "ok") if want == "CLEAN" else ("ok" if (w or c) else "BLIND")
    print(f"{name:34} {want:6} {str(w):6} {str(c):8} {v}")
