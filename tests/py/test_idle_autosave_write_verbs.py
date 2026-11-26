# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""The idle-autosave hook's checkpoint verbs are the CLI's write verbs (3a10cd1-6).

Invariant `an-idle-session-is-woken-once-per-stretch-of-new-work-and-never-by-its-own-checkpoint`
(tests/INVARIANTS.md): every way the session can checkpoint counts as one. `idle-autosave.sh`
holds its own list (`WRITE_VERBS=`), read by both its Bash and its MCP matcher; it drifted once
(essence/save/compact/delete/rm missing). This test derives the CLI's write verbs from the
dispatcher itself, so a verb the CLI gains is red here until the hook knows it:

  a write verb = a verb `main()` in `qq` dispatches (`if cmd == V` / `if cmd in (...)`, whose body
  returns `_cmd_X(...)`) to a handler that calls into `quintessence.write` (`writemod.<fn>`,
  the CLI's one write path: lock, authorship, stamp).

Write verbs that save no synthesis are excluded by name, with the reason, and the exclusion must
itself stay a subset of the derived set (a stale exclusion is red too).
"""
import ast
import os
import re
import unittest

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
QQ = os.path.join(ENGINE, "qq")
HOOK = os.path.join(ENGINE, "idle-autosave.sh")

# Write-path verbs that are not a checkpoint of the session's synthesis.
NOT_A_CHECKPOINT = {
    "reindex": "rebuilds the search index from the HEADs already on disk; records nothing new",
    "check": "`--write` applies the index auto-fix only; records nothing the session said",
}


def _verbs_of(test):
    """Verbs an `if` test selects on `cmd`: `cmd == "v"` or `cmd in ("a", "b")`; else None."""
    if not (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
            and test.left.id == "cmd" and len(test.ops) == 1):
        return None
    op, right = test.ops[0], test.comparators[0]
    if isinstance(op, ast.Eq) and isinstance(right, ast.Constant):
        return {right.value}
    if isinstance(op, ast.In) and isinstance(right, (ast.Tuple, ast.Set, ast.List)):
        return {e.value for e in right.elts if isinstance(e, ast.Constant)}
    return None


def _returned_handler(body):
    """Name of the `_cmd_*` function a block returns the call of, at any depth; else None."""
    for node in body:
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Return) and isinstance(sub.value, ast.Call)
                    and isinstance(sub.value.func, ast.Name)
                    and sub.value.func.id.startswith("_cmd_")):
                return sub.value.func.id
    return None


def derive_cli():
    """(dispatch: verb -> handler name, write_handlers: set of handler names)."""
    tree = ast.parse(open(QQ, encoding="utf-8").read(), QQ)
    funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    dispatch = {}
    for node in ast.walk(funcs["main"]):
        if isinstance(node, ast.If):
            verbs = _verbs_of(node.test)
            handler = _returned_handler(node.body) if verbs else None
            if handler:
                for v in verbs:
                    dispatch.setdefault(v, handler)
    writes = set()
    for name, fn in funcs.items():
        if name.startswith("_cmd_") and any(
                isinstance(s, ast.Call) and isinstance(s.func, ast.Attribute)
                and isinstance(s.func.value, ast.Name) and s.func.value.id == "writemod"
                for s in ast.walk(fn)):
            writes.add(name)
    return dispatch, writes


def hook_write_verbs():
    text = open(HOOK, encoding="utf-8").read()
    m = re.findall(r"^\s*(?:local\s+)?WRITE_VERBS='([^']*)'", text, re.M)
    return m


class HookWriteVerbsAreTheCliWriteVerbs(unittest.TestCase):

    def test_derivation_sees_the_dispatcher(self):
        # Rule 3: the derivation must be able to show a positive before its set is trusted.
        dispatch, writes = derive_cli()
        self.assertEqual(dispatch.get("update"), "_cmd_update")
        self.assertEqual(dispatch.get("save"), "_cmd_finalize")
        self.assertIn("_cmd_update", writes)
        self.assertNotIn(dispatch.get("waveoff"), writes)   # a handler that does not write
        self.assertGreaterEqual(len(dispatch), 10)

    def test_hook_lists_every_cli_write_verb_and_nothing_else(self):
        dispatch, writes = derive_cli()
        cli = {v for v, h in dispatch.items() if h in writes}
        self.assertTrue(set(NOT_A_CHECKPOINT) <= cli,
                        f"stale exclusion(s), no longer CLI write verbs: "
                        f"{sorted(set(NOT_A_CHECKPOINT) - cli)}")
        found = hook_write_verbs()
        self.assertEqual(len(found), 1, f"idle-autosave.sh must define WRITE_VERBS='...' once: {found}")
        hook = set(found[0].split())
        want = cli - set(NOT_A_CHECKPOINT)
        self.assertEqual(hook, want,
                         f"idle-autosave.sh WRITE_VERBS lacks {sorted(want - hook)}, "
                         f"has extra {sorted(hook - want)}")


if __name__ == "__main__":
    unittest.main()
