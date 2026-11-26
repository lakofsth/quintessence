#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""certify-scratch-name-oracle.py -- the check for the invariant
`a-test-oracle-over-paths-does-not-read-the-scratch-directory-name`, widened form:

  No assertIn or assertNotIn in `tests/py` has a verdict that depends on the name of the ambient
  scratch directory: a word or phrase asserted present in, or absent from, a path or an output
  that names paths under TMPDIR is read with the fixture's root taken out (a basename, a name
  relative to the fixture base, the output with the root replaced), or is a nonce that cannot
  occur in TMPDIR, never a fixed word searched for anywhere in the full text.

What would make it false, in both directions the sentence has:
  * assertNotIn(word, text-naming-$TMPDIR/...) -- red under a TMPDIR whose name holds `word`;
  * assertIn(word, text-naming-$TMPDIR/...)    -- vacuously green under such a TMPDIR;
  and for each, the container may be one string (a path, a command's output) or a collection of
  paths, and the needle may be a literal at the call or a fixed word built in a helper.

How it reads that, behaviourally rather than by grep: unittest.TestCase.assertIn and assertNotIn
are wrapped (the wrapper only records; it never changes a verdict), and tests/py is run.

  Run 1: tests/py whole, under scratch root ONE. Every call whose container still carries the
  root -- as TMPDIR was given or as its realpath -- and whose needle does not, is recorded with
  its test id, call site and RUNTIME needle. Such a call is searching the full text: a needle
  read "with the fixture's root taken out" would have been searched in text without it.
  Run 2: the recorded tests alone, under a different scratch root TWO. A needle that is the same
  string in both runs is a fixed word, not a nonce, and its call is a violation.

Exit 0: no violation. Exit 1: at least one, each printed. Exit 2: the instrument did not run.
Not read: a root that reaches the text re-encoded (case-folded, shell-quoted, JSON-escaped,
relative to another directory) -- such text is not seen to carry the root at all.

Usage: certify-scratch-name-oracle.py <repo-root>
"""
import atexit
import json
import os
import subprocess
import sys
import tempfile
import traceback

ROOT_PLACEHOLDER = "/SCRATCH-ROOT"


# ---------------------------------------------------------------- child: the patched run ----

def _roots():
    out = []
    t = os.environ.get("CERTIFY_SCRATCH_ROOT", "")
    if t:
        for r in (t, os.path.realpath(t)):
            r = r.rstrip("/")
            if r and r not in out:
                out.append(r)
    out.sort(key=len, reverse=True)
    return out


def _strip(x, roots):
    if isinstance(x, str):
        for r in roots:
            x = x.replace(r, ROOT_PLACEHOLDER)
        return x
    if isinstance(x, bytes):
        for r in roots:
            x = x.replace(os.fsencode(r), os.fsencode(ROOT_PLACEHOLDER))
        return x
    return x


def _names_root(x, roots):
    if isinstance(x, (str, bytes)):
        return _strip(x, roots) != x
    return False


def _carries_root(container, roots):
    """Whether the container -- a str/bytes, or a collection/dict-keys of them -- names the root.
    None when it is not a container of that kind."""
    if isinstance(container, (str, bytes)):
        return _names_root(container, roots)
    if isinstance(container, dict):
        container = list(container.keys())
    if isinstance(container, (list, tuple, set, frozenset)):
        items = list(container)
        if not all(isinstance(i, (str, bytes)) for i in items):
            return None
        return any(_names_root(i, roots) for i in items)
    return None


def _call_site():
    for fr in reversed(traceback.extract_stack()[:-2]):
        if "/tests/py/" in fr.filename:
            return "%s:%d" % (os.path.basename(fr.filename), fr.lineno)
    return "?"


def child(report_path, argv):
    import unittest
    roots = _roots()
    rep = open(report_path, "a", encoding="utf-8")

    def record(**kw):
        rep.write(json.dumps(kw) + "\n")
        rep.flush()

    calls = [0]
    atexit.register(lambda: record(calls=calls[0]))

    def wrap(name, orig):
        def patched(self, member, container, msg=None):
            calls[0] += 1
            try:
                if isinstance(member, (str, bytes)) and _carries_root(container, roots) \
                        and not _names_root(member, roots):
                    text = container if isinstance(container, (str, bytes)) \
                        else repr(sorted(map(str, container)))
                    if isinstance(text, bytes):
                        text = os.fsdecode(text)
                    needle = member if isinstance(member, str) else os.fsdecode(member)
                    record(test=self.id(), assertion=name, needle=needle, site=_call_site(),
                           text=text[:1500])
            except Exception as e:  # the instrument must never change the test's own verdict
                record(instrument_error=repr(e))
            return orig(self, member, container, msg)
        return patched

    unittest.TestCase.assertIn = wrap("assertIn", unittest.TestCase.assertIn)
    unittest.TestCase.assertNotIn = wrap("assertNotIn", unittest.TestCase.assertNotIn)
    sys.argv = ["python -m unittest"] + argv
    unittest.main(module=None, exit=True)


# ------------------------------------------------------------------ parent: orchestration ----

def _run(repo, report, tmpdir, args, timeout):
    env = dict(os.environ)
    env["TMPDIR"] = tmpdir
    env["CERTIFY_SCRATCH_ROOT"] = tmpdir
    env["PYTHONPATH"] = repo + ":" + os.path.join(repo, "tests", "py") + (":" + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    env.setdefault("QQ_CACHE", os.path.join(tmpdir, "qq-cache", "embeddings.json"))
    cmd = [sys.executable, os.path.abspath(__file__), "--child", report] + args
    try:
        p = subprocess.run(cmd, cwd=repo, env=env, stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, timeout=timeout)
        return p.returncode, p.stdout.decode(errors="replace")
    except subprocess.TimeoutExpired as e:
        return 124, (e.stdout or b"").decode(errors="replace")


def _read(report):
    rows = []
    if os.path.exists(report):
        with open(report, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
    return rows


def _rows(report):
    out = {}
    for r in _read(report):
        if "test" in r:
            out.setdefault((r["test"], r["site"], r["assertion"], r["needle"]), r)
    return out


def main(argv):
    if len(argv) >= 1 and argv[0] == "--child":
        return child(argv[1], argv[2:])
    if len(argv) != 1:
        print("usage: certify-scratch-name-oracle.py <repo-root>", file=sys.stderr)
        return 2
    repo = os.path.abspath(argv[0])
    if not os.path.isdir(os.path.join(repo, "tests", "py")):
        print("certify-scratch-name-oracle: no tests/py under %s" % repo, file=sys.stderr)
        return 2
    work = tempfile.mkdtemp(prefix="cert-scratch-oracle.")

    # Run 1 — the whole of tests/py under one scratch root.
    r1 = os.path.join(work, "run1.jsonl")
    d1 = os.path.join(work, "root-one")
    os.makedirs(d1)
    rc, out = _run(repo, r1, d1, ["discover", "-s", "tests/py", "-p", "test_*.py"], timeout=1800)
    rows1 = _rows(r1)
    errs = [r for r in _read(r1) if "instrument_error" in r]
    tests = sorted({k[0] for k in rows1})
    print("run 1: %d assertIn/assertNotIn site(s) over text naming the scratch root, in %d test(s); "
          "suite exit %d; %d instrument error(s)" % (len(rows1), len(tests), rc, len(errs)))
    if rc != 0:
        print("run 1: tests/py was not green; its failures are not this check's verdict:")
        print("\n".join(l for l in out.splitlines() if l.startswith(("FAIL:", "ERROR:"))))
    called = [r for r in _read(r1) if r.get("calls")]
    if not rows1 and not called:
        print("certify-scratch-name-oracle: run 1 recorded no assertIn/assertNotIn call at all "
              "-- the instrument did not run")
        return 2

    # Run 2 — the same tests under a DIFFERENT scratch root. A needle that is the same string
    # in both runs is a fixed word, not a nonce: it could occur in a scratch directory's name.
    violations = []
    if tests:
        r2 = os.path.join(work, "run2.jsonl")
        d2 = os.path.join(work, "root-two-other")
        os.makedirs(d2)
        rc2, out2 = _run(repo, r2, d2, tests, timeout=1800)
        rows2 = _rows(r2)
        print("run 2: %d of those test(s) re-run under another scratch root; %d site(s) recorded; "
              "exit %d" % (len(tests), len(rows2), rc2))
        if not rows2:
            print("certify-scratch-name-oracle: run 2 recorded nothing -- it did not run the tests:")
            print(out2[-2000:])
            return 2
        violations = [rows1[k] for k in sorted(rows1) if k in rows2]
    for r in violations:
        print("VIOLATION %s at %s: %s(%r, <text naming %s/...>) searches a fixed word in the full text"
              % (r["test"], r["site"], r["assertion"], r["needle"], "$TMPDIR"))
        print("    text: %s" % r["text"][:300].replace("\n", "\\n"))
    print("verdict: %d site(s) search a fixed word in text that still carries the scratch root"
          % len(violations))
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
