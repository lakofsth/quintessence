#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# test-certify-scratch-name-oracle-probe.sh — run over a tests/py, the scratch-name oracle probe
# reports every assertIn or assertNotIn call that tests/test-py.sh's run of the suite makes with a
# fixed word as member and a str or bytes container holding the scratch root, for both methods,
# and whether the root reached that text through a program's output or through a warning.
#
# The instrument is tests/review-instruments/certify-scratch-name-oracle-probe.py; its docstring
# lists the directions planted (method x container type x route) and the ones not pinned.
set -u
ENGINE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
command -v python3 >/dev/null 2>&1 || { echo "test-certify-scratch-name-oracle-probe.sh: python3 not found — skipping (treated as pass)"; exit 0; }
if python3 "$ENGINE/tests/review-instruments/certify-scratch-name-oracle-probe.py" "$ENGINE"; then
  echo "PASS test-certify-scratch-name-oracle-probe.sh"
  exit 0
fi
echo "FAIL test-certify-scratch-name-oracle-probe.sh"
exit 1
