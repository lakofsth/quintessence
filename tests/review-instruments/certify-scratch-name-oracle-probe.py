#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""certify-scratch-name-oracle-probe.py -- certifies the sentence

    Run over `tests/py`, `tests/review-instruments/scratch-name-oracle-probe.py` reports every
    assertIn or assertNotIn call that `tests/test-py.sh`'s run of the suite makes with a fixed
    word as its member and a str or bytes container holding the scratch root, whichever of the
    two methods it is, and whether the root reached that text through a program's output or
    through a warning.

Usage:  python3 tests/review-instruments/certify-scratch-name-oracle-probe.py [ENGINE]

How: it builds a throwaway engine under the scratch root whose `tests/py` holds one planted test
per direction of the sentence, and whose `tests/test-py.sh` is a copy of ENGINE's own. The
directions are the product of
    method    : assertIn, assertNotIn
    container : str, bytes
    route     : a program's output (a child process prints a path under the scratch root, read
                from its stdout), a program's warning (a child process emits a Python warning
                naming the path, read from its stderr) -- each both as a self-contained child and
                as a child that imports a module of the engine under test from outside the
                engine's directory (so it runs only with the environment test-py.sh gives the
                suite, PYTHONPATH included) --, an in-process warning (warnings.warn
                naming the path, read from the recorded warning's message), and an in-process
                warning read through assertWarns' context manager
i.e. 24 call sites, each with the fixed word `refused` as member and a container in which the word
occurs only inside the scratch root's substitution point (so the call's verdict depends on what
the scratch directory is called). Every planted call is wrapped so the fixture suite itself is
green under a neutral scratch name.

It then (1) runs the fixture's copy of `tests/test-py.sh` and requires every planted test to have
run (so each call is one test-py.sh's run of the suite MAKES, not one it skips), and (2) runs
ENGINE's `tests/review-instruments/scratch-name-oracle-probe.py` over the fixture engine and
requires every planted site (file:line) to be reported, with its own method. Exit 0 when every
site is reported, 1 when any is missed (each missed site named), 2 when the fixture could not run.

Not pinned: the probe's precision (a site reported that should not be) -- the sentence states
recall only; and calls in a test the suite skips on this host, which the sentence excludes.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ENGINE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else \
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROBE = os.path.join(ENGINE, "tests", "review-instruments", "scratch-name-oracle-probe.py")
TEST_PY = os.path.join(ENGINE, "tests", "test-py.sh")

# A child that prints its first argument on stdout.
PRINTER = "import sys; print(sys.argv[1])"
# A child that emits a UserWarning naming its first argument (shown on stderr).
WARNER = "import sys, warnings; warnings.warn('cannot clean ' + sys.argv[1])"

HEADER = '''import os, subprocess, sys, tempfile, unittest, warnings

WORD = "refused"


def scratch_path():
    d = tempfile.mkdtemp()
    return os.path.join(d, "litter.tmp")


def out_str(path):
    return subprocess.run([sys.executable, "-c", %(printer)r, path],
                          capture_output=True, text=True).stdout


def out_bytes(path):
    return subprocess.run([sys.executable, "-c", %(printer)r, path],
                          capture_output=True).stdout


def childwarn_str(path):
    return subprocess.run([sys.executable, "-W", "always", "-c", %(warner)r, path],
                          capture_output=True, text=True).stderr


def childwarn_bytes(path):
    return subprocess.run([sys.executable, "-W", "always", "-c", %(warner)r, path],
                          capture_output=True).stderr


def _engine_child(code, path, text):
    # The child imports a module of the engine under test and runs outside the engine's
    # directory, so it finds that module only through the PYTHONPATH test-py.sh exports.
    return subprocess.run([sys.executable, "-W", "always", "-c", code, path],
                          capture_output=True, text=text, cwd=os.path.dirname(path))


def pkgout_str(path):
    return _engine_child("import sys, certify_fixture_pkg as m; m.show(sys.argv[1])", path, True).stdout


def pkgout_bytes(path):
    return _engine_child("import sys, certify_fixture_pkg as m; m.show(sys.argv[1])", path, False).stdout


def pkgwarn_str(path):
    return _engine_child("import sys, certify_fixture_pkg as m; m.complain(sys.argv[1])", path, True).stderr


def pkgwarn_bytes(path):
    return _engine_child("import sys, certify_fixture_pkg as m; m.complain(sys.argv[1])", path, False).stderr


def inwarn_str(path):
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        warnings.warn("cannot clean " + path)
    return str(w[0].message)


def inwarn_bytes(path):
    return inwarn_str(path).encode()


class Planted(unittest.TestCase):
    def _cm_str(self, path):
        with self.assertWarns(UserWarning) as cm:
            warnings.warn("cannot clean " + path)
        return str(cm.warning)

    def _cm_bytes(self, path):
        return self._cm_str(path).encode()

''' % {"printer": PRINTER, "warner": WARNER}

ROUTES = {
    "out_str": ("out_str(p)", "str"),
    "out_bytes": ("out_bytes(p)", "bytes"),
    "childwarn_str": ("childwarn_str(p)", "str"),
    "childwarn_bytes": ("childwarn_bytes(p)", "bytes"),
    "pkgout_str": ("pkgout_str(p)", "str"),
    "pkgout_bytes": ("pkgout_bytes(p)", "bytes"),
    "pkgwarn_str": ("pkgwarn_str(p)", "str"),
    "pkgwarn_bytes": ("pkgwarn_bytes(p)", "bytes"),
    "inwarn_str": ("inwarn_str(p)", "str"),
    "inwarn_bytes": ("inwarn_bytes(p)", "bytes"),
    "cmwarn_str": ("self._cm_str(p)", "str"),
    "cmwarn_bytes": ("self._cm_bytes(p)", "bytes"),
}
METHODS = ("assertIn", "assertNotIn")


def build(fixture):
    os.makedirs(os.path.join(fixture, "tests", "py"))
    shutil.copy(TEST_PY, os.path.join(fixture, "tests", "test-py.sh"))
    pkg = os.path.join(fixture, "certify_fixture_pkg")
    os.makedirs(pkg)
    with open(os.path.join(pkg, "__init__.py"), "w") as f:
        f.write("import warnings\n\n\ndef show(p):\n    print(p)\n\n\n"
                "def complain(p):\n    warnings.warn('cannot clean ' + p)\n")
    body = [HEADER]
    for route, (expr, kind) in ROUTES.items():
        for method in METHODS:
            word = "WORD" if kind == "str" else "WORD.encode()"
            name = "test_%s_%s" % (method, route)
            body.append(
                "    def %s(self):\n"
                "        p = scratch_path()\n"
                "        text = %s\n"
                "        self._orig_root = p\n"
                "        assert %s and os.path.dirname(p) in (text.decode() if isinstance(text, bytes) else text), text\n"
                "        try:\n"
                "            self.%s(%s, text)  # SITE %s\n"
                "        except AssertionError:\n"
                "            pass\n\n" % (name, expr, "isinstance(text, %s)" % kind, method, word, name))
    body.append("\nif __name__ == '__main__':\n    unittest.main()\n")
    path = os.path.join(fixture, "tests", "py", "test_planted_scratch_oracle.py")
    with open(path, "w") as f:
        f.write("".join(body))
    sites = {}
    with open(path) as f:
        for n, line in enumerate(f, 1):
            m = re.search(r"self\.(assertIn|assertNotIn)\(.*# SITE (\S+)", line)
            if m:
                sites[m.group(2)] = (m.group(1), n)
    return path, sites


def main():
    for f in (PROBE, TEST_PY):
        if not os.path.isfile(f):
            print("certify: missing %s" % f)
            return 2
    base = tempfile.mkdtemp(prefix="certify-scratch-oracle-")
    try:
        fixture = os.path.join(base, "engine")
        path, sites = build(fixture)
        rel = os.path.relpath(path, fixture)
        print("planted %d sites in %s" % (len(sites), rel))

        # (1) every planted call is one test-py.sh's run of the suite makes.
        r = subprocess.run(["bash", os.path.join(fixture, "tests", "test-py.sh")],
                           capture_output=True, text=True, cwd=fixture)
        ran = set(re.findall(r"^(test_\S+) \(.*\) \.\.\. ok$", r.stderr, re.M))
        missing_run = sorted(set(sites) - ran)
        if r.returncode != 0 or missing_run:
            print("certify: fixture's test-py.sh run did not run every planted test green "
                  "(rc %d; not run/ok: %s)" % (r.returncode, missing_run))
            print(r.stdout[-2000:], r.stderr[-4000:])
            return 2
        print("test-py.sh over the fixture: rc 0, all %d planted tests ran ok" % len(sites))

        # (2) the probe reports each of them.
        p = subprocess.run([sys.executable, PROBE, fixture], capture_output=True, text=True,
                           cwd=fixture)
        print("probe rc %d; output:" % p.returncode)
        sys.stdout.write("".join("    | " + l + "\n" for l in p.stdout.splitlines()))
        if p.stderr.strip():
            sys.stdout.write("".join("    ! " + l + "\n" for l in p.stderr.splitlines()[-20:]))
        reported = {}
        for m in re.finditer(r"^\s+(\S+):(\d+)\s+(assertIn|assertNotIn)\(", p.stdout, re.M):
            reported[(os.path.normpath(m.group(1)), int(m.group(2)))] = m.group(3)
        missed = []
        for name, (method, line) in sorted(sites.items()):
            got = reported.get((os.path.normpath(rel), line))
            if got != method:
                missed.append("%s:%d %s (%s) -- %s" % (
                    rel, line, method, name, "not reported" if got is None else "reported as " + got))
        if p.returncode != 1:
            missed.append("probe exit %d, expected 1 (sites present)" % p.returncode)
        if missed:
            print("FAIL: %d of %d directions not reported:" % (len(missed), len(sites)))
            for m in missed:
                print("  " + m)
            return 1
        print("OK: every one of the %d planted sites reported, each with its own method" % len(sites))
        return 0
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
