#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# Stop-hook SILENT housekeeping for quintessence. TWO once-per-session jobs, NEVER any nag/re-wake:
#   1) autosnapshot — if a HEAD has changes not yet in the journal, quietly snapshot it (exit 0).
#   2) Tier-1 consistency check — refresh the pending-findings queue so drift surfaces at the
#      NEXT SessionStart digest (deterministic + fast → fine at Stop; the heavy LLM audit does NOT
#      run here — see consistency-audit.sh / HEAD continuity-consistency).
# Reads hook JSON on stdin (.session_id). Keep it dumb. finalize = STATE completion, not thread.
ENGINE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
. "$ENGINE/qq-config.sh"
qd="${QUINTESSENCE_DIR:-$HOME/quintessence}"
[ -d "$qd" ] || exit 0
# -H: dereference the starting point. `[ -d "$qd" ]` above follows a symlink, so a symlinked
# store passes the guard and then find's default -P silently refuses to descend it, tidying
# nothing forever. Same defect as tsk's orphan sweep.
find -H "$qd" -maxdepth 1 -name '.rewake-*'  -mtime +1 -delete 2>/dev/null   # tidy old sentinels
find -H "$qd" -maxdepth 1 -name '.checked-*' -mtime +1 -delete 2>/dev/null
sid=$(jq -r '.session_id // "nosession"' 2>/dev/null) || sid="nosession"
failed=(); ran=""; checked=""
_last_line() { local l; l="$(printf '%s\n' "$1" | grep -v '^[[:space:]]*$' | tail -n 1)"; printf '%s' "${l:-no message}"; }

# 1) silent autosnapshot of any unfinalized HEAD (once/session, only if something is actually stale)
rsentinel="$qd/.rewake-$sid"
if [ ! -f "$rsentinel" ]; then
  stale=()
  for f in "$qd"/*.md; do
    [ -e "$f" ] || continue
    b=$(basename "$f" .md)
    case "$b" in RUBRIC|INDEX) continue;; esac
    newest=$(ls -t "$qd/journal/$b"/*.md 2>/dev/null | head -1)
    if [ -z "$newest" ] || [ "$f" -nt "$newest" ]; then stale+=("$b"); fi
  done
  if [ "${#stale[@]}" -gt 0 ]; then
    touch "$rsentinel"
    for b in "${stale[@]}"; do
      ferr="$(QQ_LOCK_WAIT=5 "$ENGINE/qq" finalize "$b" 2>&1 >/dev/null)"; frc=$?
      # 3 = a config value the reader refuses (config.CONFIG_REFUSED_EXIT): not a per-HEAD
      # hiccup but a broken install, so it is recorded with the check's own failure below.
      [ "$frc" -eq 3 ] && failed+=("[T1 check-failed] the session-end snapshot of '$b' could not run: $(_last_line "$ferr")")
    done
    ran=1
  fi
fi

# 2) Tier-1 consistency check → write findings to the queue for next SessionStart (once/session)
# A check that could not run is NOT a clean one. Its status is read: on failure the last line of
# its stderr (a refused config value names the key there, as one line) goes to this hook's stderr
# and into a CHECKRUN section of pending-findings.md, so the next SessionStart digest says the
# queue is stale and why, instead of an empty queue reading as healthy. The next check that runs
# clears the section. stdout (the summary) stays discarded: silence on success is the contract.
# INVARIANTS.md: a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only.
csentinel="$qd/.checked-$sid"
if [ ! -f "$csentinel" ]; then
  touch "$csentinel"
  cerr="$(QQ_LOCK_WAIT=5 "$ENGINE/qq" check --write 2>&1 >/dev/null)"; crc=$?
  if [ "$crc" -ne 0 ]; then
    failed+=("[T1 check-failed] qq check --write could not run at session end (exit $crc), so the other findings are from an earlier run: $(_last_line "$cerr")")
  fi
  ran=1; checked=1
fi

# The CHECKRUN section is this hook's own. It is REWRITTEN only by a Stop that ran the check
# (job 2), so a fixed cause clears it at the next session end and an unfixed one re-presents
# (findings.sh's auto-resolve). A Stop that only snapshotted (job 1) has not re-checked anything:
# it adds its own failure lines to the section and clears nothing, or a check that failed earlier
# in this session would read as healthy at the next SessionStart while `qq check` still fails.
if [ -n "$ran" ]; then
  . "$ENGINE/findings.sh"
  for l in "${failed[@]}"; do printf 'finalize-check: %s\n' "$l" >&2; done
  if [ -n "$checked" ]; then
    if [ "${#failed[@]}" -gt 0 ]; then
      printf '%s\n' "${failed[@]}" | QQ_LOCK_WAIT=5 findings_set_section CHECKRUN
    elif [ -n "$(findings_get_section CHECKRUN)" ]; then
      QQ_LOCK_WAIT=5 findings_set_section CHECKRUN < /dev/null
    fi
  elif [ "${#failed[@]}" -gt 0 ]; then
    { findings_get_section CHECKRUN; printf '%s\n' "${failed[@]}"; } | awk 'NF && !seen[$0]++' \
      | QQ_LOCK_WAIT=5 findings_set_section CHECKRUN
  fi
fi
exit 0
