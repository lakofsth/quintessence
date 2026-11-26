#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# Fix-review 20261110T170729Z instrument: mutate each mechanism d27d128 names, alone, in a throwaway
# worktree of the given repo at the given revision, and count the failing tests/subtests of the two
# widened checks. Usage: mutate-opener-mechanisms.sh <repo> <rev>
set -u
repo=$1 rev=$2
wt=$(mktemp -d "${TMPDIR:-/tmp}/opener-mut.XXXXXX")/wt
git -C "$repo" worktree add -q --detach "$wt" "$rev" || exit 2
trap 'git -C "$repo" worktree remove --force "$wt"' EXIT
f="$wt/tests/py/test_no_unbound_file_object.py"
cp "$f" "$f.orig"
run() {  # label python-mutation
  cp "$f.orig" "$f"
  python3 - "$f" "$2" <<'PY'
import sys; p, mut = sys.argv[1], sys.argv[2]
s = open(p).read()
pairs = {
 "names":   [('def _callee_name(f):', 'OPENER_NAMES = frozenset({"open", "fdopen"})\n\n\ndef _callee_name(f):')],
 "aliases": [('def opener_aliases(tree) -> frozenset:', 'def opener_aliases(tree) -> frozenset:\n    return frozenset()\n\ndef _unused_aliases(tree):')],
 "partial": [('def _is_partial_of_opener(node, aliases=frozenset()) -> bool:', 'def _is_partial_of_opener(node, aliases=frozenset()) -> bool:\n    return False')],
 "pipe":    [('    return (isinstance(node, ast.Attribute) and node.attr in PIPE_ATTRS', '    return False and (isinstance(node, ast.Attribute) and node.attr in PIPE_ATTRS')],
 "revert":  [('def is_file_object_expr(node, aliases=frozenset()) -> bool:',
              'def _old(call):\n    f = call.func\n    if isinstance(f, ast.Name):\n        return f.id == "open"\n    if isinstance(f, ast.Attribute):\n        if f.attr == "fdopen":\n            return True\n        if f.attr == "open":\n            return not (isinstance(f.value, ast.Name) and f.value.id == "os")\n    return False\n\n\ndef is_file_object_expr(node, aliases=frozenset()) -> bool:\n    return isinstance(node, ast.Call) and _old(node)')],
 "none": [],
}[mut]
for a, b in pairs:
    assert s.count(a) == 1, (mut, a); s = s.replace(a, b)
open(p, "w").write(s)
PY
  grep -q . "$f" || { echo "$1: mutation did not reach disk"; return; }
  cmp -s "$f" "$f.orig" && [ "$2" != none ] && { echo "$1: file unchanged"; return; }
  out=$(cd "$wt" && python3 -m pytest -q -p no:cacheprovider tests/py/test_no_unbound_file_object.py tests/py/test_no_unbound_file_object_shipped_python.py 2>&1 | tail -1)
  echo "$1: $out"
}
run baseline none
for m in names aliases partial pipe revert; do run "$m" "$m"; done
