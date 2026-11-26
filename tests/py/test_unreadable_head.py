# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""A HEAD that exists but this user cannot read (a 0600 HEAD withheld from the worker uid) is
treated as a missing one by every reader: no traceback, a line that says so (distinct from the
missing-HEAD line), the missing case's exit status. Invariant:
`an-unreadable-head-is-reported-not-raised` (tests/INVARIANTS.md).

Unreadability is real here (mode 000 on a file the test owns) and the tests skip as root, for
whom no mode restricts a read. Modes are never widened by the code under test.
"""
import ast
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scratchroot import unrooted  # noqa: E402  (tests/INVARIANTS.md a-test-oracle-over-paths-does-not-read-the-scratch-directory-name)

from quintessence import cli, checks, write as writemod
from quintessence.checks import Checks
from quintessence.config import Config
from quintessence.store import CompositeStore, HeadUnreadable, Store
from quintessence.findings import Finding, FindingsFile

HEAD = "# t\n> updated: 2026-11-01 00:00 UTC\n> essence: an essence\n\n## Updates\n- u1\n"
SECRET = "SECRET-BODY-TEXT"


@unittest.skipIf(os.geteuid() == 0, "root can read a mode-000 file")
class UnreadableHead(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.q = os.path.join(self._td.name, "q")
        os.makedirs(self.q)
        for slug, text in (("open", HEAD), ("sealed", HEAD + SECRET + "\n")):
            with open(os.path.join(self.q, f"{slug}.md"), "w") as f:
                f.write(text)
        self.sealed = os.path.join(self.q, "sealed.md")
        os.chmod(self.sealed, 0)
        self.addCleanup(os.chmod, self.sealed, 0o600)
        self.config = Config(env={}, config_file="/nonexistent", overrides={})
        self.store = Store(self.config, qdir=self.q)

    def test_precondition_really_unreadable(self):
        with self.assertRaises(HeadUnreadable):
            self.store.read_head("sealed")
        with self.assertRaises(PermissionError):   # still an OSError for old catchers
            self.store.read_head("sealed")

    def _assert_line(self, out):
        self.assertIn("exists but is not readable by this user", out)
        self.assertNotIn("no HEAD for", out)
        self.assertNotIn(SECRET, out)

    def test_brief_one_and_brief(self):
        self._assert_line(cli.brief_one(self.store, "sealed"))
        out = cli.render_brief(self.store, ["sealed", "open"])
        self._assert_line(out)
        self.assertIn("quintessence: open", out)   # carries on to the next topic

    def test_show(self):
        out = cli.render_show(self.store, ["sealed", "open"])
        self._assert_line(out)
        self.assertIn("quintessence: open", out)

    def test_composite(self):
        comp = CompositeStore([self.store])
        self._assert_line(cli.render_brief(comp, ["sealed"]))
        self._assert_line(cli.render_show(comp, ["sealed"]))

    def test_menu_digest_checks_do_not_raise(self):
        menu = cli.render_menu(self.store)
        self.assertIn("open", menu)
        self.assertIn("exists but is not readable by this user", menu)
        self.assertFalse(self.store.index_path.exists(), "a partial INDEX.md must not be cached")
        dig = cli.render_digest(self.store, self.config)
        self.assertIn("not readable by this user", dig)
        ck = Checks(config=self.config, store=self.store)
        ck.head_meta_findings()
        ck.head_size_findings()
        ck.essence_lag_findings()
        # INDEX.md is absent here: that is reported whatever this user can read (it was
        # suppressed until 22 Nov 2026, review 20261118T152447Z-35e987a4). With an INDEX.md in
        # place, staleness needs every row, so with a withheld HEAD it is not judged.
        self.assertEqual([f.cls for f in ck.index_staleness_finding()], ["T1 index"])
        self.store.index_path.write_text("stale\n", encoding="utf-8")
        self.addCleanup(self.store.index_path.unlink)
        self.assertEqual(ck.index_staleness_finding(), [])

    def test_writers_never_persist_a_partial_index_and_compact_refuses_cleanly(self):
        with self.assertRaises(HeadUnreadable):
            checks.compute_index_text(self.store)
        with self.assertRaises(writemod.WriteError) as cm:
            writemod.compact(self.store, "sealed", 5)
        self.assertIn("not readable by this user", str(cm.exception))

    def _qq(self, *argv):
        env = dict(os.environ, QUINTESSENCE_DIR=self.q, QQ_CONFIG="/nonexistent", QQ_XREF_DISABLE="1",
                   QQ_MEMDIR=os.path.join(self._td.name, "mem"))
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "qq"), *argv],
                              capture_output=True, text=True, env=env, cwd=self._td.name,
                              input="hello\n")

    def test_cli_status_matches_missing_head_and_no_traceback(self):
        for verb in ("brief", "show"):
            missing = self._qq(verb, "nosuch")
            sealed = self._qq(verb, "sealed")
            self.assertNotIn("Traceback", sealed.stderr)
            self.assertEqual(sealed.returncode, missing.returncode, sealed.stderr)
            self._assert_line(sealed.stdout)
        self.assertNotIn("Traceback", self._qq("compact", "sealed").stderr)
        for verb in ("menu", "digest", "check"):
            self.assertNotIn("Traceback", self._qq(verb).stderr)


def _handler_names(try_node):
    out = set()
    for h in try_node.handlers:
        if h.type is not None:
            out |= {x.strip() for x in ast.unparse(h.type).strip("()").split(",")}
    return out


def _is_read_call(n):
    """A call that reads a file's bytes: `.read_head(`, `.read_text(`, `.read_bytes(`,
    `shutil.copy*(` (reads its source), or a bare `open(` in a read mode."""
    if not isinstance(n, ast.Call):
        return None
    f = n.func
    if isinstance(f, ast.Attribute):
        if f.attr in ("read_head", "read_text", "read_bytes"):
            return f.attr
        if f.attr in ("copy", "copyfile", "copy2") and ast.unparse(f.value) == "shutil":
            return "shutil." + f.attr
    if isinstance(f, ast.Name) and f.id == "open":
        mode = n.args[1] if len(n.args) > 1 else next(
            (k.value for k in n.keywords if k.arg == "mode"), None)
        if mode is None or (isinstance(mode, ast.Constant) and str(mode.value).startswith("r")):
            return "open"
    return None


# Reads in the package that are NOT of a HEAD, with the reason. Keyed by (module, receiver text);
# every other file read outside store.py must be guarded or the test names it.
NOT_A_HEAD = {
    ("cli.py", "p"): "a memory fact (memory_path), not a HEAD",
    ("cli.py", "actlog"): "state-dir activity log",
    ("refs.py", "path"): "refs.jsonl in the state dir, guarded by its own checks",
    ("refsresolve.py", "path"): "refs.jsonl in the state dir",
    ("search.py", "self.legacy_cache_path"): "search cache",
    ("cli.py", "mpath"): "a memory fact body (QQ_KB_ROOT/memory), not a HEAD",
    ("search.py", "self.cache_path"): "search cache",
    ("vecstore.py", "path"): "the embedding vector store (search cache)",
    ("write.py", "snap"): "the journal snapshot this verb just wrote (rollback copy)",
}


class EveryReadOfAHeadIsGuarded(unittest.TestCase):
    """Site derivation, by call shape and not by name: every file READ in quintessence/*.py
    outside store.py (read_head, read_text, read_bytes, shutil.copy*, open for read — so a HEAD
    reached through head_path()/qdir/abs_path is covered as well as one reached through
    read_head) sits lexically in the body of a `try` that catches HeadUnreadable, OSError or
    PermissionError, or is listed in NOT_A_HEAD with the reason it is not a HEAD."""

    def test_guarded(self):
        bad, seen = [], set()
        pkg = os.path.join(ROOT, "quintessence")
        for name in sorted(os.listdir(pkg)):
            if not name.endswith(".py") or name == "store.py":
                continue
            with open(os.path.join(pkg, name)) as fh:
                tree = ast.parse(fh.read())
            parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
            for n in ast.walk(tree):
                kind = _is_read_call(n)
                if kind is None:
                    continue
                cur, ok = n, False
                while cur in parents:
                    par = parents[cur]
                    if isinstance(par, ast.Try) and cur in par.body and (
                            _handler_names(par) & {"HeadUnreadable", "OSError", "PermissionError",
                                                  "Exception"}):
                        ok = True
                    cur = par
                recv = (ast.unparse(n.func.value) if isinstance(n.func, ast.Attribute)
                        and kind != "shutil.copy" else ast.unparse(n.args[0]) if n.args else "")
                if kind == "open":
                    recv = ast.unparse(n.args[0]) if n.args else ""
                if not ok and (name, recv) in NOT_A_HEAD:
                    seen.add((name, recv))
                    continue
                if not ok:
                    bad.append(f"{name}:{n.lineno} {kind}({recv})")
        self.assertEqual(bad, [])
        self.assertEqual(seen, set(NOT_A_HEAD) & seen)

    def test_instrument_sees_a_head_path_read(self):
        # negative control: the walk must flag an unguarded read through head_path()/read_text.
        src = "def f(store, t):\n    return store.head_path(t).read_text()\n"
        calls = [n for n in ast.walk(ast.parse(src)) if _is_read_call(n)]
        self.assertEqual(len(calls), 1)


@unittest.skipIf(os.geteuid() == 0, "root can read a mode-000 file")
class EveryNativeVerbOnASealedHead(UnreadableHead):
    """Entry points derived from qq's NATIVE_VERBS: none tracebacks on a sealed HEAD; and every
    verb that refuses a MISSING HEAD (its output on `nosuch` says so) answers the sealed one with
    the 'not readable' line and the missing case's exit status."""

    @staticmethod
    def _verbs():
        tree = ast.parse(open(os.path.join(ROOT, "qq")).read())
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "NATIVE_VERBS" for t in n.targets):
                return sorted(ast.literal_eval(n.value))
        raise AssertionError("NATIVE_VERBS not found in qq")

    def _run(self, verb, topic):
        env = dict(os.environ, QUINTESSENCE_DIR=self.q, QQ_CONFIG="/nonexistent", QQ_XREF_DISABLE="1",
                   QQ_MEMDIR=os.path.join(self._td.name, "mem"))
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "qq"), verb, topic, "hello"],
                              capture_output=True, text=True, env=env, cwd=self._td.name,
                              input="hello\n")

    def test_every_verb(self):
        refusing = []
        for verb in self._verbs():
            if verb in ("init", "config", "doctor", "new"):   # create/diagnose: no HEAD read
                continue
            miss = self._run(verb, "nosuch")
            self._snap = None
            self._git_dirty()                       # snapshot after the miss run
            sealed = self._run(verb, "sealed")
            self.assertNotIn("Traceback", unrooted(sealed.stderr), verb)
            self.assertEqual(self._git_dirty(), "", f"{verb} changed the store answering a sealed HEAD")
            if "no HEAD" in miss.stdout + miss.stderr or "needs an existing" in miss.stderr:
                refusing.append(verb)
                self.assertIn("not readable by this user", sealed.stdout + sealed.stderr, verb)
                self.assertNotIn("no HEAD for 'sealed'", sealed.stdout + sealed.stderr, verb)
                self.assertNotIn("no HEAD '", sealed.stdout + sealed.stderr, verb)
                self.assertEqual(sealed.returncode, miss.returncode, verb)
                if verb in ("update", "essence", "finalize", "delete"):
                    # its own refusal, before any side effect, naming the topic: the
                    # _main_guarded backstop names only the path, so a verb whose refusal was
                    # removed and that reached the backstop instead would pass the line above
                    self.assertIn("HEAD 'sealed' exists but is not readable by this user",
                                  sealed.stdout + sealed.stderr, verb)
        for must in ("update", "essence", "finalize", "delete"):
            self.assertIn(must, refusing)

    def _git_dirty(self):
        """What changed in the store tree since setUp's snapshot: every file's name, mode, size
        and mtime (the sealed HEAD cannot be read, so its bytes are not compared). A refusal
        happens before any side effect, so a verb answering the sealed HEAD leaves this empty.
        It was a stub returning "" until 22 Nov 2026, so a delete that moved the sealed HEAD
        before refusing passed (review 20261118T152447Z-35e987a4)."""
        now = _snapshot(self.q)
        before = getattr(self, "_snap", None)
        if before is None:
            self._snap = now
            return ""
        changed = sorted(set(before.items()) ^ set(now.items()))
        self._snap = now
        return "; ".join(f"{k}" for k, _ in changed)

    def test_rewrite_and_compact(self):
        for argv in (("rewrite", "{}"), ("compact", "{}")):
            miss = self._qq(*[a.format("nosuch") for a in argv])
            sealed = self._qq(*[a.format("sealed") for a in argv])
            self.assertNotIn("Traceback", sealed.stderr, argv)
            self.assertIn("not readable by this user", sealed.stdout + sealed.stderr, argv)
            self.assertEqual(sealed.returncode, miss.returncode, argv)


class RefusalStatus(UnreadableHead):
    """The exit status is part of the guarantee: pin it for the compact refusal and the
    _main_guarded backstop, which the verb sweep above reaches only through the CLI."""

    def test_compact_refusal_status_is_the_missing_status(self):
        with self.assertRaises(writemod.WriteError) as cm:
            writemod.compact(self.store, "sealed", 5)
        with self.assertRaises(writemod.WriteError) as miss:
            writemod.compact(self.store, "nosuch", 5)
        self.assertEqual(cm.exception.exit_code, miss.exception.exit_code)
        self.assertNotEqual(cm.exception.exit_code, 0)

    def test_backstop_status(self):
        import importlib.machinery, importlib.util
        loader = importlib.machinery.SourceFileLoader("qq_cli_mod", os.path.join(ROOT, "qq"))
        spec = importlib.util.spec_from_loader("qq_cli_mod", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        def boom():
            raise HeadUnreadable(13, "Permission denied", "/x/t.md")
        mod.main = boom
        import io, contextlib
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = mod._main_guarded()
        self.assertEqual(rc, 1)
        self.assertIn("not readable by this user", err.getvalue())

    def test_mocked_permission_error_in_direct_reads(self):
        # second-uid-free variant: the read raises PermissionError although access() says yes.
        from unittest import mock
        real = writemod.Path.read_text
        def deny(self, *a, **k):
            if self.name == "open.md":
                raise PermissionError(13, "Permission denied", str(self))
            return real(self, *a, **k)
        with mock.patch.object(writemod.Path, "read_text", deny):
            with self.assertRaises(HeadUnreadable):
                writemod._read_head_file(writemod.Path(self.q) / "open.md")


def _snapshot(root):
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != ".git"]
        for n in files:
            p = os.path.join(d, n)
            st = os.lstat(p)
            out[os.path.relpath(p, root)] = (st.st_mode, st.st_size, st.st_mtime_ns)
    return out


@unittest.skipIf(os.geteuid() == 0, "root can read a mode-000 file")
class _SealedStore(unittest.TestCase):
    """UnreadableHead's fixture without its tests, so a class built on it does not run them again
    (each subclass of UnreadableHead re-runs every one, including a bare `qq check`)."""
    setUp = UnreadableHead.setUp


class CheckOnASealedHead(_SealedStore):
    """`qq check` over a store holding a HEAD this user cannot read (review
    20261118T152447Z-35e987a4): it says which HEAD it skipped, it still reports an absent
    INDEX.md, and `--write` never removes a recorded finding about the HEAD it could not judge."""

    def _check(self, *argv):
        env = dict(os.environ, QUINTESSENCE_DIR=self.q, QQ_CONFIG="/nonexistent", QQ_XREF_DISABLE="1",
                   QQ_MEMDIR=os.path.join(self._td.name, "mem"),
                   QQ_STATE_DIR=os.path.join(self._td.name, "state"))
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "qq"), "check", "--fast", *argv],
                              capture_output=True, text=True, env=env, cwd=self._td.name)

    def test_check_prints_a_skip_line_for_the_sealed_head(self):
        for argv in ((), ("--write",)):
            r = self._check(*argv)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("Traceback", unrooted(r.stderr))
            self.assertIn("HEAD for 'sealed' exists but is not readable by this user",
                          unrooted(r.stdout + r.stderr), argv)
            self.assertNotIn(SECRET, unrooted(r.stdout + r.stderr))

    def test_an_absent_index_is_still_reported(self):
        self.assertFalse(os.path.exists(os.path.join(self.q, "INDEX.md")))
        found = Checks(self.config, self.store, None).index_staleness_finding()
        self.assertEqual([f.cls for f in found], ["T1 index"])
        r = self._check()
        self.assertIn("[T1 index]", r.stdout)

    def test_write_keeps_a_recorded_finding_about_the_sealed_head(self):
        state = os.path.join(self._td.name, "state")
        os.makedirs(state)
        recorded = Finding(cls="T1 size", fields={"head": "sealed", "kind": "body", "kb": 99}).render()
        other = Finding(cls="T1 size", fields={"head": "open", "kind": "body", "kb": 98}).render()
        path = os.path.join(state, "pending-findings.md")
        with open(path, "w") as f:
            f.write(FindingsFile({"TIER1": [recorded, other]}).serialize())
        r = self._check("--write")
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(path) as f:
            text = f.read()
        self.assertIn(recorded, text)        # could not be re-judged: kept
        self.assertNotIn(other, text)        # the readable HEAD was re-judged: replaced


@unittest.skipIf(os.geteuid() == 0, "root can read a mode-000 file")
class FindingsNextOnASealedHead(_SealedStore):
    def test_the_top_finding_naming_a_sealed_head_gives_a_line_not_a_traceback(self):
        line = Finding(cls="T1 size", fields={"head": "sealed", "kind": "body", "kb": 99}).render()
        out = cli.render_findings_next(self.store, self.config, FindingsFile({"TIER1": [line]}))
        self.assertIn("HEAD for 'sealed' exists but is not readable by this user", out)
        self.assertNotIn(SECRET, out)


if __name__ == "__main__":
    unittest.main()
