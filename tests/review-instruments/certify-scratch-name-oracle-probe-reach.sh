#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# certify-scratch-name-oracle-probe-reach.sh — certify check for
# `the-scratch-name-oracle-probe-reports-every-call-the-suite-makes-with-a-fixed-word-over-the-root`.
#
# Builds a throwaway engine holding ONE planted test module — sites planted from the sentence's
# directions, not from the probe's code — and runs scratch-name-oracle-probe.py over it with a
# scratch root whose name is independent of every planted word. The probe must report EXACTLY the
# five planted positive sites, both methods, over every way the sentence says the root can reach
# the container: a path written directly, a child program's str stdout, a child program's bytes
# stdout, a warning printed by a child program, and an in-process ResourceWarning. The child
# programs run from a cwd outside the engine and import a module of it, so they run only with the
# environment tests/test-py.sh gives the suite (its exported PYTHONPATH): the sentence quantifies
# over the calls test-py.sh's run makes, so a site living behind such a child is a call the probe
# owes. Negative controls (path-free container, hex-nonce member, path member) must not be
# reported. Exit 0 on an exact match, 1 on any miss or extra, 2 when the probe refused to run.
set -u

HERE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
ENGINE_SRC="$(cd "$HERE/../.." && pwd)"
command -v python3 >/dev/null 2>&1 || { echo "certify-reach: python3 not found"; exit 2; }

WORK="$(mktemp -d "${TMPDIR:-/tmp}/cert-scratch-oracle.XXXXXX")" || exit 2
trap 'rm -rf "$WORK"' EXIT
ROOT="$WORK/scratch-root"
mkdir -p "$ROOT" || exit 2

ENG="$WORK/engine"
mkdir -p "$ENG/tests/py" || exit 2
cp "$ENGINE_SRC/tests/test-py.sh" "$ENG/tests/test-py.sh" || exit 2
printf 'MARKER = "engine marker"\n' > "$ENG/enginecert.py" || exit 2

cat > "$ENG/tests/py/test_planted_reach.py" <<'PYEOF'
import gc
import io
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

ROOT = os.environ["TMPDIR"]
OUTSIDE = os.path.join(ROOT, "cwd-outside-engine")
os.makedirs(OUTSIDE, exist_ok=True)

CHILD_IMPORTS_ENGINE = ("import os, enginecert; "
                        "print(enginecert.MARKER, os.environ['TMPDIR'] + '/out.log')")
CHILD_BYTES_PATH = ("import os, sys; sys.stdout.buffer.write("
                    "os.environ['TMPDIR'].encode() + b'/b.bin\\n')")
CHILD_WARN_PATH = ("import os, sys, warnings; warnings.warn("
                   "'unclosed thing at ' + os.environ['TMPDIR'] + '/w.tmp'); sys.stderr.flush()")


class PlantedDirect(unittest.TestCase):
    def test_quokka_direct_path_not_in(self):
        self.assertNotIn("quokka", ROOT + "/work/f.tmp")

    def test_harrier_child_stdout_not_in(self):
        r = subprocess.run([sys.executable, "-c", CHILD_IMPORTS_ENGINE],
                           cwd=OUTSIDE, capture_output=True, text=True)
        self.assertNotIn("harrier", r.stdout)


class PlantedBytes(unittest.TestCase):
    def test_vellum_child_stdout_bytes_in(self):
        r = subprocess.run([sys.executable, "-c", CHILD_BYTES_PATH],
                           cwd=OUTSIDE, capture_output=True)
        self.assertIn(b"vellum", r.stdout + b" vellum tail")


class PlantedWarning(unittest.TestCase):
    def test_cobalt_child_warning_stderr_in(self):
        r = subprocess.run([sys.executable, "-c", CHILD_WARN_PATH],
                           cwd=OUTSIDE, capture_output=True, text=True)
        self.assertIn("cobalt", r.stderr + " cobalt")

    def test_brisket_inprocess_resource_warning_not_in(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "held.tmp")
            open(p, "w").close()
            err = io.StringIO()
            with unittest.mock.patch("sys.stderr", err):
                f = open(p)
                del f
                gc.collect()
            self.assertNotIn("brisket", err.getvalue())


class PlantedNegatives(unittest.TestCase):
    def test_negative_path_free_container(self):
        self.assertNotIn("negatword", "Deleted 0 of 0\n")

    def test_negative_nonce_member(self):
        self.assertNotIn("osprey-0123456789abcdef", ROOT + "/f.tmp")

    def test_negative_member_is_a_path(self):
        self.assertIn(ROOT + "/f.tmp", ROOT + "/f.tmp")
PYEOF

# The ambient engine's own settings must not leak into the throwaway run.
unset PYTHONPATH QQ_CACHE CLAUDE_CODE_SESSION_ID

PROBE_OUT="$WORK/probe.out"
TMPDIR="$ROOT" python3 "$ENGINE_SRC/tests/review-instruments/scratch-name-oracle-probe.py" \
    "$ENG" > "$PROBE_OUT" 2>&1
PROBE_RC=$?

cat "$PROBE_OUT"
if [ "$PROBE_RC" -eq 2 ]; then
    echo "certify-reach: the probe refused to run the planted suite (exit 2)"
    exit 2
fi

python3 - "$PROBE_OUT" <<'PARSE'
import re
import sys

want = {("assertNotIn", "quokka"), ("assertNotIn", "harrier"), ("assertIn", "vellum"),
        ("assertIn", "cobalt"), ("assertNotIn", "brisket")}
got = set()
for line in open(sys.argv[1]):
    m = re.match(r"^\s+\S+\s+(assertIn|assertNotIn)\((b?)'([^']*)', \.\.\.\)\s*$", line)
    if m:
        got.add((m.group(1), m.group(3)))
missing = sorted(want - got)
extra = sorted(got - want)
if not missing and not extra:
    print("certify-reach: OK — the probe reported exactly the five planted sites: both methods, "
          "direct path, child str/bytes output, child warning, in-process ResourceWarning; "
          "negatives unreported")
    sys.exit(0)
print("certify-reach: MISMATCH — planted sites the probe did not report: %s; "
      "sites reported that were not planted: %s"
      % (", ".join("%s(%r)" % s for s in missing) or "none",
         ", ".join("%s(%r)" % s for s in extra) or "none"))
sys.exit(1)
PARSE
RC=$?
exit $RC
