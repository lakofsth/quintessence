#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# test-scratch-name-oracle-probe-runs-test-py.sh — certify check for the sentence:
#
#   `tests/review-instruments/scratch-name-oracle-probe.py` runs the suite by running
#   `tests/test-py.sh` itself, so every test it observes, and every child process that test
#   spawns, sees the cwd and environment test-py.sh gives the suite, and no copy of those
#   settings is kept in the probe.
#
# The instrument is tests/review-instruments/scratch-name-oracle-probe-runs-test-py.py; its
# docstring lists the directions walked (static: the probe execs test-py.sh; static: the probe
# keeps no copy of QQ_CACHE / CLAUDE_CODE_SESSION_ID / PYTHONPATH; observable: a child process
# spawned by a planted test, under a probe run whose own environment has PYTHONPATH stripped
# and a sentinel QQ_CACHE and agent-session id set, sees test-py.sh's environment and cwd) and
# the ones not pinned. The planted tests/py module is written and removed by the instrument.
set -u
ENGINE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
command -v python3 >/dev/null 2>&1 || { echo "test-scratch-name-oracle-probe-runs-test-py.sh: python3 not found — skipping (treated as pass)"; exit 0; }
if python3 "$ENGINE/tests/review-instruments/scratch-name-oracle-probe-runs-test-py.py" "$ENGINE"; then
  echo "PASS test-scratch-name-oracle-probe-runs-test-py.sh"
  exit 0
fi
echo "FAIL test-scratch-name-oracle-probe-runs-test-py.sh"
exit 1
