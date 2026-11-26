# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""A store file is never readable by the other class, and a withheld topic's file (and every
file under the store's .git, which holds every topic's history) has no group or other bits,
whatever umask or prior mode it was written under; `qq modes` lists every path that drifts and
exits 1. Invariant: `a-store-file-is-closed-to-other-accounts-and-a-withheld-one-to-the-group`
(tests/INVARIANTS.md).

Every run here is a REAL `qq` subprocess under umask 0002 (the umask the live host runs at, under
which a plain create is 0664), against a store `qq init` made, with a redact list naming one
topic. The oracle is `_violations` below, written from the sentence and NOT from
quintessence.storemode, so the check verb is not its own judge.
"""
import ast
import os
import stat
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scratchroot import unrooted  # noqa: E402  (tests/INVARIANTS.md a-test-oracle-over-paths-does-not-read-the-scratch-directory-name)

QQ = os.path.join(ROOT, "qq")
WITHHELD = "sealed"
UMASK = 0o002


def _violations(q):
    """Every regular file under `q` that breaks the sentence: other bits anywhere; group or
    other bits on a withheld topic's file or on anything under .git."""
    bad = []
    for dirpath, dirnames, filenames in os.walk(q):
        for name in filenames:
            p = os.path.join(dirpath, name)
            st = os.lstat(p)
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = os.path.relpath(p, q)
            m = stat.S_IMODE(st.st_mode)
            closed = WITHHELD in rel or rel.split(os.sep)[0] == ".git"
            if m & 0o007 or (closed and m & 0o070):
                bad.append(f"{m:o} {rel}")
    return sorted(bad)


@unittest.skipIf(os.geteuid() == 0, "modes are what this pins; root's view of them differs")
class _Fixture(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        base = self._td.name
        self.q = os.path.join(base, "q")
        self.redact = os.path.join(base, "redact-slugs")
        with open(self.redact, "w") as f:
            f.write(f"{WITHHELD}\n")
        self.env = dict(
            os.environ, QUINTESSENCE_DIR=self.q, QQ_CONFIG=os.path.join(base, "config"),
            QQ_REDACT_FILE=self.redact, QQ_XREF_DISABLE="1",
            QQ_MEMDIR=os.path.join(base, "mem"), QQ_STATE_DIR=os.path.join(base, "state"),
            QQ_CACHE=os.path.join(base, "cache.json"),
            GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
            GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        self.env.pop("CLAUDE_CODE_SESSION_ID", None)
        r = self.qq("init", self.q)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def qq(self, *args, stdin=""):
        return subprocess.run([sys.executable, "-I", QQ, *args], capture_output=True, text=True,
                              env=self.env, cwd=self._td.name, input=stdin, umask=UMASK)

    def ok(self, *args, stdin=""):
        r = self.qq(*args, stdin=stdin)
        self.assertEqual(r.returncode, 0, f"qq {' '.join(args)}: {r.stdout}{r.stderr}")
        return r

    def mode(self, rel):
        return stat.S_IMODE(os.stat(os.path.join(self.q, rel)).st_mode)


class WithheldTopicIsOwnerOnly(_Fixture):
    def test_new_withheld_head_is_0600_under_umask_0002(self):
        self.ok("new", WITHHELD, "an essence")
        self.assertEqual(self.mode(f"{WITHHELD}.md"), 0o600)

    def test_a_664_withheld_head_rewritten_comes_out_0600(self):
        self.ok("new", WITHHELD, "an essence")
        os.chmod(os.path.join(self.q, f"{WITHHELD}.md"), 0o664)
        self.ok("update", WITHHELD, "a line")
        self.assertEqual(self.mode(f"{WITHHELD}.md"), 0o600)

    def test_its_journal_snapshot_is_0600(self):
        self.ok("new", WITHHELD, "an essence")
        os.chmod(os.path.join(self.q, f"{WITHHELD}.md"), 0o664)   # shutil.copy carried this
        self.ok("finalize", WITHHELD)
        jd = os.path.join(self.q, "journal", WITHHELD)
        snaps = os.listdir(jd)
        self.assertTrue(snaps)
        for s in snaps:
            self.assertEqual(self.mode(os.path.join("journal", WITHHELD, s)), 0o600, s)


class NoStoreFileHasOtherBits(_Fixture):
    def test_new_head_has_no_other_bits_under_umask_0002(self):
        self.ok("new", "open", "an essence")
        self.assertEqual(self.mode("open.md") & 0o007, 0, oct(self.mode("open.md")))

    def test_a_664_head_rewritten_loses_its_other_bits(self):
        self.ok("new", "open", "an essence")
        os.chmod(os.path.join(self.q, "open.md"), 0o664)
        self.ok("update", "open", "a line")
        self.assertEqual(self.mode("open.md"), 0o660)


class EveryFileAfterEveryWriteVerb(_Fixture):
    """Quantifies over every file the write verbs leave in a store `qq init` made — whatever
    site wrote it, git's own included — rather than over a hand-list of write sites."""

    def test_the_store_satisfies_the_sentence(self):
        for t in ("open", WITHHELD):
            self.ok("new", t, "an essence")
            self.ok("update", t, "line one")
            self.ok("update", t, "line two")
            self.ok("essence", t, "a second essence")
            with open(os.path.join(self.q, f"{t}.md")) as f:
                body = f.read()
            self.ok("rewrite", t, stdin=body + "- a rewritten tail\n")
            self.ok("finalize", t)
        self.qq("compact", "open", "1")
        self.ok("reindex")
        self.ok("delete", WITHHELD)
        self.assertEqual(_violations(self.q), [])


class InitWritesAStoreThatHolds(_Fixture):
    def test_init_output_satisfies_the_sentence(self):
        self.assertEqual(_violations(self.q), [])

    def test_init_sets_owner_only_for_every_git_writer(self):
        r = subprocess.run(["git", "-C", self.q, "config", "--get", "core.sharedRepository"],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "0600")


class ModesVerbReportsDrift(_Fixture):
    def test_clean_store_exits_0(self):
        self.ok("new", "open", "e")
        r = self.qq("modes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_each_kind_of_drift_is_listed_and_exits_1(self):
        self.ok("new", "open", "e")
        self.ok("new", WITHHELD, "e")
        os.chmod(os.path.join(self.q, "open.md"), 0o664)          # other bits
        os.chmod(os.path.join(self.q, f"{WITHHELD}.md"), 0o640)   # withheld, group bit
        cfg = os.path.join(self.q, ".git", "config")
        os.chmod(cfg, 0o640)                                       # .git, group bit
        r = self.qq("modes")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        listed = sorted(ln.split()[1] for ln in r.stdout.splitlines() if ln[:1].isdigit())
        self.assertEqual(listed, sorted([".git/config", "open.md", f"{WITHHELD}.md"]), r.stdout)
        self.assertEqual(sorted(x.split()[1] for x in _violations(self.q)), listed)

    def test_a_group_bit_on_an_open_topic_is_not_drift(self):
        self.ok("new", "open", "e")
        os.chmod(os.path.join(self.q, "open.md"), 0o660)
        self.assertEqual(self.qq("modes").returncode, 0)

    def test_a_directory_it_cannot_list_is_not_reported_clean(self):
        self.ok("new", WITHHELD, "e")
        jd = os.path.join(self.q, "journal")
        os.makedirs(os.path.join(jd, "x"), exist_ok=True)
        os.chmod(os.path.join(jd, "x"), 0)
        self.addCleanup(os.chmod, os.path.join(jd, "x"), 0o700)
        r = self.qq("modes")
        self.assertNotEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("journal/x", unrooted(r.stdout + r.stderr))

    def test_unreadable_redact_list_closes_every_topic(self):
        self.ok("new", "open", "e")
        os.chmod(os.path.join(self.q, "open.md"), 0o640)
        os.chmod(self.redact, 0)
        self.addCleanup(os.chmod, self.redact, 0o600)
        r = self.qq("modes")
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("open.md", r.stdout)


class CreateModeHoldsWhereChmodIsRefused(unittest.TestCase):
    """On a filesystem that refuses chmod, the write is best-effort about the fchmod, so the mode
    the file is CREATED with is all there is: 0660 (0600 if closed), narrowed by the umask."""

    def test_new_file_has_no_other_bits_without_fchmod(self):
        sys.path.insert(0, ROOT)
        from unittest import mock
        from quintessence import storemode
        with tempfile.TemporaryDirectory() as td, \
                mock.patch("quintessence.storemode.os.fchmod", side_effect=OSError(1, "no")):
            old = os.umask(UMASK)
            try:
                storemode.write_bytes(td, os.path.join(td, "open.md"), b"x", [WITHHELD])
                storemode.write_bytes(td, os.path.join(td, f"{WITHHELD}.md"), b"x", [WITHHELD])
            finally:
                os.umask(old)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(td, "open.md")).st_mode), 0o660)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(td, f"{WITHHELD}.md")).st_mode),
                             0o600)


class EveryStoreGitCallRunsOwnerOnly(unittest.TestCase):
    """Site derivation by AST: every `subprocess.run` whose argv literal starts with "git" in the
    modules that run git IN THE STORE (write.py, admin.py) passes `umask=0o077`, so what git
    creates there (COMMIT_EDITMSG, the index, objects, refs, logs) is owner-only whatever this
    process's umask is. refs.py/refsresolve.py run git in OTHER repositories and are out of it."""

    def test_every_git_call_passes_the_umask(self):
        missing, seen = [], 0
        for mod in ("write.py", "admin.py"):
            path = os.path.join(ROOT, "quintessence", mod)
            for n in ast.walk(ast.parse(open(path).read())):
                if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                        and n.func.attr == "run" and n.args and isinstance(n.args[0], ast.List)
                        and n.args[0].elts and isinstance(n.args[0].elts[0], ast.Constant)
                        and n.args[0].elts[0].value == "git"):
                    continue
                seen += 1
                kw = {k.arg: k.value for k in n.keywords}
                u = kw.get("umask")
                good = (isinstance(u, ast.Constant) and u.value == 0o077) or (
                    isinstance(u, ast.Name) and u.id == "STORE_GIT_UMASK")
                if not good:
                    missing.append(f"{mod}:{n.lineno}")
        self.assertGreater(seen, 5)
        self.assertEqual(missing, [])


if __name__ == "__main__":
    unittest.main()
