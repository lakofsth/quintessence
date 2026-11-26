#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""scratch-name-oracle-probe.py -- derives, by running them, every assertIn / assertNotIn in
tests/py whose verdict depends on the NAME of the ambient scratch directory (the register row
`a-test-oracle-over-paths-does-not-read-the-scratch-directory-name`).

Usage:  python3 tests/review-instruments/scratch-name-oracle-probe.py [ENGINE] [TESTNAME ...]
        python3 tests/review-instruments/scratch-name-oracle-probe.py --self-test
        (ENGINE defaults to the repo this file sits in; with no TESTNAME it discovers every
        tests/py/test_*.py, and a TESTNAME is a dotted name importable from tests/py)

How it runs the suite: BY RUNNING tests/test-py.sh ITSELF. The probe puts a `python3` shim first
on PATH and runs `bash ENGINE/tests/test-py.sh`; the shim turns test-py.sh's own `python3 -m
unittest ...` into this file's inner mode, in the process test-py.sh started, so the suite runs in
exactly the environment test-py.sh gives it -- its cwd, its PYTHONPATH (exported to every child a
test spawns), its scratch QQ_CACHE, its unset CLAUDE_CODE_SESSION_ID, and whatever it sets after
this was written -- with no list of those settings kept here to fall behind. Before 2026-11-06
the probe re-created them by hand and missed PYTHONPATH, so a test whose child imported the engine
from a cwd outside it failed under the probe and its sites went unreported (certify
20261106T133501Z). The inner mode removes the shim from PATH before any test runs, so a child that
calls python3 gets the real one, and it refuses (exit 2) a test-py.sh whose python3 call is not
`-m unittest ...`. Inside, it runs through unittest.main, as `python3 -m unittest` does, so the
two share one code path for discovery and for the WARNINGS SETUP -- unittest.main turns warnings
on ('default') unless -W/PYTHONWARNINGS says otherwise, and its runner applies that filter while
each test runs. A bare TextTestRunner applies none, so a ResourceWarning that writes a scratch
path into a test's captured stderr (tests/py/test_search.py's zero-chunk test) never reached the
probe's wrapper before 2026-11-06. The runner's stream goes to a buffer. With TESTNAMEs, the
inner mode runs those names instead of test-py.sh's discover arguments, in the same environment.

How it decides, without guessing a word: TestCase.assertIn/assertNotIn are wrapped (the wrapper
records; it never changes a verdict). A call is a SITE when its member is a str (or bytes) that is
a fixed word or phrase -- it holds no '/', no newline, not the scratch root, and no run of 12+
hex digits (the probe's one judgement: such a run is taken as a per-run nonce, the shape of
uuid4().hex and of test_search.py's _nonce_slug) -- and its container is a str (or bytes) holding
the scratch root, as TMPDIR was given or as its realpath. Such a call searches a fixed word in
the full text, and its verdict is decided by the root's name: with the root renamed to carry the
member, `member in container` is true whatever the rest of the text says. So an assertNotIn site
goes red under a scratch directory named after its word, and an assertIn site can no longer
fail there -- it is vacuously green, which is why an assertIn site is reported on a PASSING run
(the bfc2d41 probe asked whether two renamings disagreed, and for an assertIn that could happen
only when the real run had already failed). A container that is a collection is not read: its
`in` is equality, and a member with no '/' cannot equal an element naming the root.

It quantifies over the calls the suite EXECUTES, not over the source text, so a site the suite
skips on this host is not seen; that count is printed. Exit 1 when any site is reported, 0 when
none, 2 when the suite itself could not be run. Not a gate: tests/run.sh does not run it.

Positive control (--self-test), run through the same unittest.main path as the suite:
reported must be exactly (1) assertNotIn("refused", <a path under the scratch root>), (2)
assertIn("refused", <a path under the scratch root>) on a passing run, and (3) assertNotIn of a
word in a captured stderr that holds the root ONLY through a ResourceWarning, which a runner
without unittest.main's warnings setup does not print; and not (4) a path-free container or (5)
a member carrying a 16-hex nonce. Then (6), through the test-py.sh route: over a throwaway engine
holding a copy of ENGINE's tests/test-py.sh and one test whose child program imports a module of
that engine from a cwd outside it (so it runs only with the environment test-py.sh gives), the
probe must report that test's assertNotIn site.
"""
import gc
import io
import re
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import traceback
import types
import unittest
import unittest.mock

HERE = os.path.dirname(os.path.abspath(__file__))


def scratch_roots():
    roots = set()
    for t in (os.environ.get("TMPDIR"), tempfile.gettempdir()):
        if t:
            roots.add(t.rstrip("/"))
            roots.add(os.path.realpath(t).rstrip("/"))
    roots.discard("")
    return sorted(roots, key=len, reverse=True)


ROOTS = scratch_roots()
NONCE = re.compile(r"[0-9a-f]{12,}")
HITS = {}       # site -> (method, member)
SEEN = [0]      # calls whose container held the scratch root


def _site():
    for fr in reversed(traceback.extract_stack()[:-3]):
        if os.sep + "tests" + os.sep + "py" + os.sep in fr.filename or "selftest" in fr.name:
            return "%s:%d" % (os.path.relpath(fr.filename), fr.lineno)
    return "?"


def _check(method, member, container):
    if not isinstance(member, (str, bytes)) or type(member) is not type(container):
        return
    enc = (lambda s: s.encode()) if isinstance(container, bytes) else (lambda s: s)
    if not any(enc(r) in container for r in ROOTS):
        return
    SEEN[0] += 1
    # A member that names the scratch root itself compares a whole fixture path, root included,
    # and the root is the same bytes on both sides. A member holding a '/' or a newline cannot be
    # (part of) one directory name, so no scratch directory can be called after it.
    if any(enc(r) in member for r in ROOTS) or enc("/") in member or enc("\n") in member:
        return
    if NONCE.search(member if isinstance(member, str) else member.decode("latin-1")):
        return
    HITS.setdefault(_site(), (method, member))


_orig_in, _orig_not_in = unittest.TestCase.assertIn, unittest.TestCase.assertNotIn


def _assert_in(self, member, container, msg=None):
    _check("assertIn", member, container)
    return _orig_in(self, member, container, msg)


def _assert_not_in(self, member, container, msg=None):
    _check("assertNotIn", member, container)
    return _orig_not_in(self, member, container, msg)


unittest.TestCase.assertIn = _assert_in
unittest.TestCase.assertNotIn = _assert_not_in


class _QuietRunner(unittest.TextTestRunner):
    """unittest.main builds its runner from a CLASS with its own verbosity and warnings; an
    instance would be used as given, and its warnings setting would not be main's."""

    def __init__(self, **kw):
        kw["stream"] = io.StringIO()
        super().__init__(**kw)


def run_like_test_py(argv_tail, module=None):
    """Run tests as `python3 -m unittest <argv_tail>` would, in this process."""
    prog = unittest.main(module=module, argv=["python -m unittest"] + argv_tail,
                         testRunner=_QuietRunner, exit=False)
    return prog.result


def self_test():
    root = ROOTS[0]

    class P(unittest.TestCase):
        def test_selftest_not_in_path(self):
            try:
                self.assertNotIn("refused", os.path.join(root, "f.tmp"))
            except AssertionError:
                pass

        def test_selftest_in_path(self):
            self.assertIn("f", os.path.join(root, "refused-f.tmp"))
            self.assertIn("refused", "refused " + os.path.join(root, "f.tmp"))

        def test_selftest_warning_stderr(self):
            # The root reaches the container only as a ResourceWarning's text, which is printed
            # only under the warnings filter unittest.main installs for the run.
            with tempfile.TemporaryDirectory() as d:
                p = os.path.join(d, "unclosed")
                open(p, "w").close()
                err = io.StringIO()
                with unittest.mock.patch("sys.stderr", err):
                    f = open(p)
                    del f
                    gc.collect()
                self.assertNotIn("zzwarnword", err.getvalue())

        def test_selftest_clean(self):
            self.assertNotIn("refused", "Deleted 0 of 0\n")

        def test_selftest_nonce(self):
            self.assertNotIn("CALLED-0123456789abcdef", os.path.join(root, "f.tmp"))

    mod = types.ModuleType("scratch_name_oracle_selftest")
    mod.P = P
    run_like_test_py([], module=mod)
    got = sorted(HITS.values())
    want = sorted([("assertNotIn", "refused"), ("assertIn", "f"), ("assertIn", "refused"),
                   ("assertNotIn", "zzwarnword")])
    ok = got == want
    print("self-test:", "OK (path, assertIn and warning-carried sites reported; path-free and "
          "nonce sites not)" if ok else "FAILED: reported %r, wanted %r" % (got, want))
    return 0 if ok else 1


# The inner mode's flag and the environment the outer mode hands it, through the shim.
INNER = "--as-test-py-python"
ENV_SHIM, ENV_NAMES, ENV_RAN = ("SCRATCH_NAME_PROBE_SHIM", "SCRATCH_NAME_PROBE_NAMES",
                                "SCRATCH_NAME_PROBE_RAN")


def report(res):
    print("scratch roots: %s" % ", ".join(ROOTS))
    print("tests run: %d (failures %d, errors %d, skipped %d)" % (
        res.testsRun, len(res.failures), len(res.errors), len(res.skipped)))
    print("assertIn/assertNotIn calls whose container held the scratch root: %d" % SEEN[0])
    print("sites whose verdict depends on the scratch directory's name: %d" % len(HITS))
    for site, (m, w) in sorted(HITS.items()):
        print("  %s  %s(%r, ...)" % (site, m, w))
    if res.testsRun == 0:
        return 2
    return 1 if HITS else 0


def inner(pyargs):
    """Run as the `python3` tests/test-py.sh invokes, in the environment it built."""
    shim = os.environ.pop(ENV_SHIM, "")
    names = [n for n in os.environ.pop(ENV_NAMES, "").split("\n") if n]
    ran = os.environ.pop(ENV_RAN, "")
    # A child a test spawns must reach the real python3, not this shim.
    os.environ["PATH"] = os.pathsep.join(
        d for d in os.environ.get("PATH", "").split(os.pathsep) if d != shim)
    if pyargs[:2] != ["-m", "unittest"]:
        print("scratch-name-oracle-probe: tests/test-py.sh ran python3 %s, not `-m unittest ...`; "
              "the probe can run only a unittest suite" % " ".join(pyargs))
        return 2
    if ran:
        open(ran, "w").close()
    # `python3 -m` puts the cwd first on sys.path; a script run puts the script's directory.
    sys.path[0] = os.getcwd()
    if names:
        sys.path.insert(0, os.path.join(os.getcwd(), "tests", "py"))
        tail = ["-v"] + names
    else:
        tail = pyargs[2:]
    return report(run_like_test_py(tail))


def run_through_test_py(engine, names):
    """Run ENGINE's tests/test-py.sh with its python3 replaced by this file's inner mode."""
    test_py = os.path.join(engine, "tests", "test-py.sh")
    real = shutil.which("python3")
    if not os.path.isfile(test_py) or not real:
        print("scratch-name-oracle-probe: no %s or no python3 on PATH" % test_py)
        return 2
    work = tempfile.mkdtemp(prefix="scratch-name-probe-")
    try:
        shim = os.path.join(work, "bin")
        os.mkdir(shim)
        with open(os.path.join(shim, "python3"), "w") as f:
            f.write("#!/bin/sh\nexec %s %s %s \"$@\"\n" % (
                shlex.quote(real), shlex.quote(os.path.abspath(__file__)), INNER))
        os.chmod(os.path.join(shim, "python3"), 0o755)
        ran = os.path.join(work, "ran")
        env = dict(os.environ)
        env["PATH"] = shim + os.pathsep + env.get("PATH", "")
        env[ENV_SHIM], env[ENV_NAMES], env[ENV_RAN] = shim, "\n".join(names), ran
        sys.stdout.flush()
        rc = subprocess.run(["bash", test_py], env=env, cwd=engine).returncode
        if not os.path.exists(ran):
            print("scratch-name-oracle-probe: %s never ran python3 -m unittest (exit %d)"
                  % (test_py, rc))
            return 2
        return rc if rc in (0, 1, 2) else 2
    finally:
        shutil.rmtree(work, ignore_errors=True)


ENGINE_CHILD_TEST = """import os, subprocess, sys, tempfile, unittest


class T(unittest.TestCase):
    def test_engine_child(self):
        d = tempfile.mkdtemp()
        out = subprocess.run([sys.executable, "-c", "import sys, probe_fixture_pkg as m; m.show(sys.argv[1])",
                              os.path.join(d, "f.tmp")], capture_output=True, text=True, cwd=d).stdout
        self.assertNotIn("zzenginechild", out)
"""


def self_test_through_test_py():
    """(6): a site reached only in test-py.sh's environment is reported."""
    real_engine = os.path.dirname(os.path.dirname(HERE))
    base = tempfile.mkdtemp(prefix="scratch-name-probe-selftest-")
    try:
        eng = os.path.join(base, "engine")
        os.makedirs(os.path.join(eng, "tests", "py"))
        os.makedirs(os.path.join(eng, "probe_fixture_pkg"))
        shutil.copy(os.path.join(real_engine, "tests", "test-py.sh"),
                    os.path.join(eng, "tests", "test-py.sh"))
        with open(os.path.join(eng, "probe_fixture_pkg", "__init__.py"), "w") as f:
            f.write("def show(p):\n    print(p)\n")
        with open(os.path.join(eng, "tests", "py", "test_engine_child.py"), "w") as f:
            f.write(ENGINE_CHILD_TEST)
        r = subprocess.run([sys.executable, os.path.abspath(__file__), eng],
                           capture_output=True, text=True, cwd=base)
        ok = r.returncode == 1 and re.search(
            r"test_engine_child\.py:\d+\s+assertNotIn\('zzenginechild'", r.stdout) is not None
        print("self-test (test-py.sh route):", "OK (site of a child importing the engine "
              "reported)" if ok else "FAILED: rc %d\n%s%s" % (r.returncode, r.stdout, r.stderr[-2000:]))
        return 0 if ok else 1
    finally:
        shutil.rmtree(base, ignore_errors=True)


def main(argv):
    if argv[:1] == ["--self-test"]:
        rc = self_test()
        return self_test_through_test_py() or rc
    if argv[:1] == [INNER]:
        return inner(argv[1:])
    engine = os.path.abspath(argv[0]) if argv else os.path.dirname(os.path.dirname(HERE))
    return run_through_test_py(engine, argv[1:])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
