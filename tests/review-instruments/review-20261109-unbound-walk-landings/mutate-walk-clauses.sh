#!/bin/bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Mutation runner for 83c0a81's widening of unbound_openers. Usage: mutate-walk-clauses.sh <THROWAWAY worktree at 6d462be or later>
# It edits tests/py/test_no_unbound_file_object.py in that tree and restores it with git checkout: never point it at a live tree.
# Each mutation is applied alone, confirmed on disk, run, then restored with git checkout.
set -u; cd "$1"; F=tests/py/test_no_unbound_file_object.py
T="tests/py/test_no_unbound_file_object.py tests/py/test_no_unbound_file_object_shipped_python.py"
run(){ python3 -m pytest -q -p no:cacheprovider $T 2>&1 | grep -E "^SUBFAILED|^FAILED|passed|failed" | sed 's/ tests\/py.*//; s/ - .*//'; }
git checkout -q -- $F
echo "== M1: both widening clauses removed (the pre-83c0a81 walk)"
python3 - "$F" <<'E'
import sys;p=sys.argv[1];s=open(p).read()
a=s.index('        # Widening 2026-11-09: the opener'); b=s.index('        for c in temps:')
open(p,'w').write(s[:a]+s[b:])
E
echo "on disk: node.iter=$(grep -c node.iter $F) ast.Expr=$(grep -c 'node, ast.Expr' $F)"; run; git checkout -q -- $F
echo "== M2: only the for/comprehension clause removed"
sed -i '/ast.comprehension)) and isinstance(node.iter/,+1d' $F
echo "on disk: node.iter=$(grep -c node.iter $F) ast.Expr=$(grep -c 'node, ast.Expr' $F)"; run; git checkout -q -- $F
echo "== M3: only the Expr clause removed"
sed -i '/isinstance(node, ast.Expr) and/,+1d' $F
echo "on disk: node.iter=$(grep -c node.iter $F) ast.Expr=$(grep -c 'node, ast.Expr' $F)"; run; git checkout -q -- $F
echo "== M4: comprehension dropped from the tuple (For/AsyncFor kept)"
sed -i 's/(ast.For, ast.AsyncFor, ast.comprehension)/(ast.For, ast.AsyncFor)/' $F
echo "on disk: comprehension=$(grep -c 'ast.comprehension' $F)"; run; git checkout -q -- $F
echo "== restored"; run; git status --short
