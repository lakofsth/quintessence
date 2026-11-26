#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""shell-embedded-python-walk.py <engine-root> — extract python written inside shipped (non-tests/)
shell files (`python3 - <<'TAG' ... TAG` heredocs and single-quoted `python3 -c '...'` arguments)
and run the row's own unbound_openers and form census over each block. These blocks ship and run,
and no AST walk of a .py file sees them."""
import os, re, subprocess, sys
root = os.path.abspath(sys.argv[1]); sys.path[:0] = [root, os.path.join(root, "tests/py")]
import test_no_unbound_file_object_shipped_python as T
from test_no_unbound_file_object import unbound_openers
files = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True, text=True).stdout.split()
HD = re.compile(r"python3?\b[^\n]*<<-?\s*'?(\w+)'?\n(.*?)\n\s*\1\n", re.S)
DC = re.compile(r"python3?\s+-c\s+'(.*?)'", re.S)
for rel in files:
    if rel.startswith("tests/") or rel.endswith((".py", ".md")): continue
    p = os.path.join(root, rel)
    if not os.path.isfile(p): continue
    try:
        with open(p, encoding="utf-8", errors="replace") as fh: s = fh.read()
    except OSError: continue
    if not s.startswith("#!") or "python" in s.split("\n", 1)[0]: continue
    for m in list(HD.finditer(s)) + list(DC.finditer(s)):
        src = m.group(2) if m.re is HD else m.group(1)
        line = s[:m.start()].count("\n") + 1
        try:
            hits = unbound_openers(src, rel); forms = T.opener_forms(src, rel)
        except SyntaxError as e:
            print(f"{rel}:{line} UNPARSEABLE ({e.msg})"); continue
        print(f"{rel}:{line} block lines={src.count(chr(10))+1} openers={[f for f,_ in forms]} walk_hits={hits}")
