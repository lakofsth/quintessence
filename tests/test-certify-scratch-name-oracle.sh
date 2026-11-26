#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# test-certify-scratch-name-oracle.sh — no assertIn or assertNotIn in tests/py searches a fixed word
# in a path, or an output naming paths, that still carries the ambient scratch root (TMPDIR): the
# text is read with the root taken out, or the word is a nonce that cannot occur in TMPDIR
# (invariant `a-test-oracle-over-paths-does-not-read-the-scratch-directory-name`, widened form).
#
# The instrument is tests/review-instruments/certify-scratch-name-oracle.py; its docstring lists the
# directions read and the one not read. It wraps the two assertions (recording only), runs tests/py
# under one scratch root, and re-runs the tests it saw under a second: a needle that is the same in
# both runs over text carrying the root is a fixed word searched in the full text.
set -u
ENGINE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
command -v python3 >/dev/null 2>&1 || { echo "test-certify-scratch-name-oracle.sh: python3 not found — skipping (treated as pass)"; exit 0; }
# The instrument is run twice: once as the host has it, and once with a HOME that shares no leading
# directory with TMPDIR. On a host where HOME and TMPDIR share a prefix, a fixture path that spells
# the root against HOME is the same text either way and a regression of a2f64ea reads green; under a
# HOME elsewhere, test_ask.py's recency-signal assertions go red. The second HOME is never a real one
# and is never created (QQ_CHECK_HOME overrides it, for the planted control).
rc=0
python3 "$ENGINE/tests/review-instruments/certify-scratch-name-oracle.py" "$ENGINE" || rc=1
DISTINCT_HOME="${QQ_CHECK_HOME:-/nonexistent-qq-scratch-oracle-home-$$}"
echo "-- second run: HOME=$DISTINCT_HOME"
HOME="$DISTINCT_HOME" python3 "$ENGINE/tests/review-instruments/certify-scratch-name-oracle.py" "$ENGINE" || rc=1
if [ "$rc" -eq 0 ]; then
  echo "PASS test-certify-scratch-name-oracle.sh"
  exit 0
fi
echo "FAIL test-certify-scratch-name-oracle.sh"
exit 1
