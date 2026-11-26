#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""scratch-name-oracle-probe-runs-test-py.py -- certification check for the sentence:

  `tests/review-instruments/scratch-name-oracle-probe.py` runs the suite by running
  `tests/test-py.sh` itself, so every test it observes, and every child process that test
  spawns, sees the cwd and environment test-py.sh gives the suite, and no copy of those
  settings is kept in the probe.

Directions walked, one per way the sentence can be false:

  1. the probe does not run `tests/test-py.sh` itself -- it reconstructs the run (its own
     unittest invocation, its own argv). STATIC: the probe's own code (docstrings excluded)
     must pass a path naming `test-py.sh` to a real execution call (subprocess.*, os.system,
     os.exec*/spawn*/posix_spawn) -- constants and simple string-valued variables/joins are
     both followed.
  2. the probe keeps copies of those settings. STATIC: the probe's own code must not write
     QQ_CACHE, CLAUDE_CODE_SESSION_ID or PYTHONPATH into os.environ (assignment, setdefault,
     pop, update, putenv) -- test-py.sh is then the one source of those settings.
  3. OBSERVABLE: a child process spawned by a test does not see the environment test-py.sh
     gives the suite. The probe is run as a subprocess with a known environment -- PYTHONPATH
     and QQ_CACHE stripped from ITS environment, CLAUDE_CODE_SESSION_ID set to a sentinel --
     and it is asked to run one planted test which spawns a grandchild that dumps its own
     environment and cwd. The dump is then asserted to hold test-py.sh's environment:
     PYTHONPATH carrying the engine root (test-py.sh exports it; a probe that runs the suite
     any other way leaves the child with no PYTHONPATH at all), no CLAUDE_CODE_SESSION_ID
     (test-py.sh unsets it), a QQ_CACHE (test-py.sh exports a scratch one), the caller's
     QQ_CACHE passed through unchanged (test-py.sh honours a caller's value; a probe holding
     its own copy overwrites the sentinel), and cwd = the engine root (test-py.sh cds there).

The planted test is written into tests/py under a name the suite's discovery does not match
(`_certify_*`, not `test_*.py`) and removed again; it skips when CERTIFY_ENV_OUT is unset, so
it is inert outside this check -- including under a whole-suite run of the probe.

Not pinned, and said so: the exact argv the probe passes on (the sentence pins the environment
and cwd, not the argument list); what a test sees IN THE PROBE'S OWN process (the sentence's
observable is the child processes, and the probe's in-process view is not a child's); the
warnings-filter plumbing (that is the other probe sentence's ground).
"""
import ast
import json
import os
import subprocess
import sys
import tempfile

PLANTED_SRC = '''"""_certify_probe_env_plant.py -- planted by
tests/review-instruments/scratch-name-oracle-probe-runs-test-py.py; skips when CERTIFY_ENV_OUT
is unset, so it is inert outside that check."""
import json
import os
import subprocess
import sys
import unittest

ENGINE = os.path.realpath(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


class CertifyProbeEnvPlant(unittest.TestCase):
    def test_child_env_dump(self):
        out = os.environ.get("CERTIFY_ENV_OUT")
        if not out:
            self.skipTest("CERTIFY_ENV_OUT unset -- planted probe-env check not running")
        subprocess.run([sys.executable, "-c",
                        "import json,os,sys;"
                        "f=open(os.environ[\\"CERTIFY_ENV_OUT\\"],\\"w\\");"
                        "json.dump({\\"env\\":dict(os.environ),\\"cwd\\":os.getcwd(),"
                        "\\"pp\\":sys.path,\\"exe\\":sys.executable},f)"],
                       check=True)


if __name__ == "__main__":
    unittest.main()
'''

ENV_KEYS = ("QQ_CACHE", "CLAUDE_CODE_SESSION_ID", "PYTHONPATH")
EXEC_FUNCS = {"run", "Popen", "call", "check_call", "check_output", "system", "popen",
              "posix_spawn"}
ENV_WRITE_METHODS = {"setdefault", "pop", "update", "putenv"}


def _env_obj(node):
    # os.environ / os.environb / a bare `environ` name (from os import environ)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and node.value.id == "os" and node.attr in ("environ", "environb"):
        return True
    return isinstance(node, ast.Name) and node.id in ("environ", "environb")


def _key_at(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _const_str(node, scope):
    # A string value: a constant, a name bound to one in `scope`, or a call (os.path.join)
    # or list/tuple whose parts resolve -- enough to follow `test_py = os.path.join(
    # engine, "tests", "test-py.sh")` into the execution call. Unknown parts drop out;
    # the result is only ever asked for the substring "test-py.sh".
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.Name):
        return scope.get(node.id)
    if isinstance(node, (ast.Call, ast.List, ast.Tuple)):
        args = node.args if isinstance(node, ast.Call) else node.elts
        got = [v for v in (_const_str(a, scope) for a in args) if v is not None]
        return "".join(got) if got else None
    return None


def _string_scope(tree):
    # name -> string, for simple module-level and in-function one-assignment string binds
    scope = {}
    for _ in range(3):  # settle short chains (a = join(..., b); b = "test-py.sh")
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                v = _const_str(n.value, scope)
                if v is not None:
                    scope.setdefault(n.targets[0].id, v)
    return scope


def _names_test_py(node, scope):
    # a string naming test-py.sh, at any depth of this argument subtree, names resolved
    v = _const_str(node, scope)
    if v is not None:
        return "test-py.sh" in v
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return "test-py.sh" in node.value
    return any(_names_test_py(c, scope) for c in ast.iter_child_nodes(node))


def static_directions(probe_path):
    with open(probe_path, encoding="utf-8") as fh:
        src = fh.read()
    tree = ast.parse(src, filename=probe_path)
    scope = _string_scope(tree)
    failures = []

    runs = False
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        f = n.func
        fname = f.attr if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else None)
        if fname not in EXEC_FUNCS:
            continue
        if any(_names_test_py(a, scope) for a in n.args) or any(
                _names_test_py(kw.value, scope) for kw in n.keywords):
            runs = True
    if not runs:
        failures.append(
            "the probe's code never passes a path naming tests/test-py.sh to an execution call "
            "(subprocess.*/os.system/os.exec*) -- it does not run test-py.sh itself")

    copies = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Subscript) and _env_obj(t.value):
                    k = _key_at(t.slice)
                    if k in ENV_KEYS:
                        copies.append("%s[%r] = ..." % ("os.environ", k))
        elif isinstance(n, (ast.AugAssign, ast.AnnAssign)):
            t = n.target
            if isinstance(t, ast.Subscript) and _env_obj(t.value):
                k = _key_at(t.slice)
                if k in ENV_KEYS:
                    copies.append("os.environ[%r] modified" % (k,))
        elif isinstance(n, ast.Delete):
            for t in n.targets:
                if isinstance(t, ast.Subscript) and _env_obj(t.value):
                    k = _key_at(t.slice)
                    if k in ENV_KEYS:
                        copies.append("del os.environ[%r]" % (k,))
        elif isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Attribute) and _env_obj(f.value) \
                    and f.attr in ENV_WRITE_METHODS:
                keys = [_key_at(a) for a in n.args]
                keys += [kw.arg for kw in n.keywords if kw.arg in ENV_KEYS]
                if any(k in ENV_KEYS for k in keys):
                    copies.append("os.environ.%s(...)" % f.attr)
            elif isinstance(f, ast.Name) and f.id == "putenv" and n.args:
                k = _key_at(n.args[0])
                if k in ENV_KEYS:
                    copies.append("os.putenv(%r, ...)" % (k,))
    if copies:
        failures.append(
            "the probe keeps copies of test-py.sh's settings -- it writes them into "
            "os.environ itself: %s" % "; ".join(sorted(set(copies))))

    return failures


def behavioural_direction(engine, tmp):
    probe = os.path.join(engine, "tests", "review-instruments", "scratch-name-oracle-probe.py")
    planted = os.path.join(engine, "tests", "py", "_certify_probe_env_plant.py")
    dump = os.path.join(tmp, "child-env.json")
    with open(planted, "w", encoding="utf-8") as fh:
        fh.write(PLANTED_SRC)
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env["QQ_CACHE"] = "/nonexistent/certify-sentinel-cache/embeddings.json"
    env["CLAUDE_CODE_SESSION_ID"] = "sw-certify-sentinel-session"
    env["CERTIFY_ENV_OUT"] = dump
    proc = subprocess.run([sys.executable, probe, engine, "_certify_probe_env_plant"],
                          env=env, cwd=engine, capture_output=True, text=True)
    if not os.path.exists(dump):
        return ["the probe ran no planted test that could dump a child environment "
                "(probe exit %d; no dump written -- probe stdout tail: %r stderr tail: %r)"
                % (proc.returncode, proc.stdout[-400:], proc.stderr[-400:])]
    with open(dump, encoding="utf-8") as fh:
        got = json.load(fh)
    child = got["env"]
    failures = []
    pparts = [os.path.realpath(p) for p in child.get("PYTHONPATH", "").split(os.pathsep) if p]
    if os.path.realpath(engine) not in pparts:
        failures.append(
            "the child of a test saw no PYTHONPATH carrying the engine root -- test-py.sh "
            "exports PYTHONPATH=\"$ENGINE...\" for the suite it runs, so a probe that runs the "
            "suite through test-py.sh hands that to every child; the child saw PYTHONPATH=%r"
            % (child.get("PYTHONPATH"),))
    if "CLAUDE_CODE_SESSION_ID" in child:
        failures.append(
            "the child of a test still saw CLAUDE_CODE_SESSION_ID (%r) -- test-py.sh unsets it "
            "for the suite, so through test-py.sh no child can see one"
            % (child["CLAUDE_CODE_SESSION_ID"],))
    if "QQ_CACHE" not in child:
        failures.append(
            "the child of a test saw no QQ_CACHE -- test-py.sh exports a scratch QQ_CACHE for "
            "the suite it runs, so through test-py.sh every child sees one")
    elif child["QQ_CACHE"] != "/nonexistent/certify-sentinel-cache/embeddings.json":
        failures.append(
            "the caller's QQ_CACHE was overwritten before the child saw it (child saw %r) -- "
            "test-py.sh honours a caller's QQ_CACHE (\":\\${QQ_CACHE:=...}\"), so a probe that "
            "runs the suite through test-py.sh passes the sentinel through; a probe holding its "
            "own copy of that setting replaces it" % (child["QQ_CACHE"],))
    if os.path.realpath(got["cwd"]) != os.path.realpath(engine):
        failures.append(
            "the child of a test ran with cwd %r, not the engine root %r -- test-py.sh cds to "
            "the engine before running the suite" % (got["cwd"], engine))
    return failures


def main(argv):
    engine = argv[0] if argv else os.path.abspath(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    probe = os.path.join(engine, "tests", "review-instruments", "scratch-name-oracle-probe.py")
    if not os.path.exists(probe):
        print("FAIL scratch-name-oracle-probe-runs-test-py: no probe at %s" % probe)
        return 1
    tmp = tempfile.mkdtemp(prefix="sw-cert-probe-env.")
    try:
        failures = static_directions(probe)
        failures += behavioural_direction(engine, tmp)
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
        planted = os.path.join(engine, "tests", "py", "_certify_probe_env_plant.py")
        if os.path.exists(planted):
            os.remove(planted)
    if failures:
        for f in failures:
            print("FAIL scratch-name-oracle-probe-runs-test-py: %s" % f)
        return 1
    print("scratch-name-oracle-probe-runs-test-py: OK -- the probe runs tests/test-py.sh itself, "
          "keeps no copy of its settings, and a test's child process sees test-py.sh's "
          "environment (PYTHONPATH over the engine, no agent-session id, a QQ_CACHE, the "
          "caller's QQ_CACHE passed through) and cwd (the engine root)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
