#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Fix-review 20261110T170729Z instrument: an opener derivation independent of d27d128's 17-module list.
Usage: python3 -I stdlib-opener-sweep.py <engine-root>
Imports every module in sys.stdlib_module_names (and their public submodules one level down) and
lists (A) every public io.IOBase subclass and (B) every public function/class whose name contains
open/file/popen, that is neither in OPENER_NAMES nor in NOT_OPENERS. The candidates are then judged by hand."""
import importlib, inspect, io, os, pkgutil, sys, warnings
root = os.path.abspath(sys.argv[1]); sys.path[:0] = [os.path.join(root, "tests/py"), root]
from test_no_unbound_file_object import OPENER_NAMES, NOT_OPENERS
warnings.simplefilter("ignore")
SKIP = {"antigravity", "this", "idlelib", "turtledemo", "tkinter", "turtle", "__phello__", "_tkinter"}
mods = set()
for m in sorted(sys.stdlib_module_names):
    if m.startswith("_") or m in SKIP: continue
    try: mod = importlib.import_module(m)
    except Exception: continue
    mods.add(m)
    for sub in pkgutil.iter_modules(getattr(mod, "__path__", []) or []):
        if sub.name.startswith("_") or "test" in sub.name: continue
        try: importlib.import_module(f"{m}.{sub.name}"); mods.add(f"{m}.{sub.name}")
        except Exception: pass
cand = []
for m in sorted(mods):
    mod = sys.modules[m]
    for n, v in list(vars(mod).items()):
        if n.startswith("_") or n in OPENER_NAMES or f"{m}.{n}" in NOT_OPENERS: continue
        own = getattr(v, "__module__", m) or m
        if not own.startswith(m.split(".")[0]) and not own.startswith("_"): continue  # re-exports
        if inspect.isclass(v) and issubclass(v, io.IOBase):
            cand.append(("A-iobase", f"{m}.{n}"))
        elif callable(v) and any(k in n.lower() for k in ("open", "file", "popen")):
            cand.append(("B-name", f"{m}.{n}"))
print(f"modules imported: {len(mods)}; candidates: {len(cand)}")
for k, n in cand: print(k, n)
