# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# qq-lib.sh — shared write-path plumbing for quintessence. SOURCED, not executed.
#
# The single concurrency primitive. Multiple Claude sessions share ONE working tree /
# index / branch / mirror set with no coordination, which races: a session committing
# another's mid-edit, lost HEAD updates, push races (git's index.lock stops corruption,
# not these). This funnels every shared-state mutation through ONE kernel flock so the
# discrete write-ops serialize (B waits a beat); long-lived sessions still share freely.
# flock auto-releases when the fd closes (process exit) => crash-safe, no stale-lock /
# heartbeat / session-scope bookkeeping.
#
# Two invariants make it correct:
#   1. PATH-SCOPED commits — we stage and commit ONLY the named paths (never `-A`/bare
#      `git commit`), so a concurrent session's dirty/staged scratch is never swept into
#      our commit. This is the direct fix for the observed "committed another's mid-edit".
#   2. IN-LOCK MARKER — we export QQ_WRITE_TXN before touching git; the pre-commit/pre-push
#      hooks reject anything without it, so nothing reaches shared/mirror state except
#      under the lock (a raw-Bash bypass write just stays local-scratch until a proper
#      write reconciles it).

# load the per-install config file (env > file > default) before applying any default below
. "$(dirname "${BASH_SOURCE[0]}")/qq-config.sh"

: "${QUINTESSENCE_DIR:=$HOME/quintessence}"
QDIR="$QUINTESSENCE_DIR"
QLOCK="$QDIR/.qq.lock"
# QQ_LOCK_WAIT (seconds to block for the lock before giving up) is read in qq_lock_acquire, through
# qq-config.sh's _qq_int_key, so bash takes exactly the spellings python's Config takes.

# The compaction and body thresholds (QQ_COMPACT_{SOFT,HARD}_{BYTES,LINES}, QQ_BODY_HARD_BYTES)
# were defaulted here until 2026-11-23, raw, for a bash write path that no longer exists: no shell
# file reads them, and python's KEYS registry (quintessence/config.py) holds their defaults and
# grammar. A raw default here was a second reader of the same keys (config-grammar series, item d0b955d-7).

# (ul_region_bytes lived here until 2026-08-09: an awk re-implementation of "which lines are
# the update-line region". The engine's own measurement is quintessence.heads
# `update_line_region_bytes`, nothing else called the awk, and a second implementation of the
# reader's grammar is exactly what the reader-unification ruling removes — so it was deleted
# rather than kept as a drift surface.)

# Operational-contract version. CONTRACT.md (the small text injected into a session to teach the
# write-path) carries a matching "qq-contract vN" marker. Bump BOTH when the write-path verbs or
# rules change; `qq doctor` compares them so a drifted/stale injected contract gets flagged
# (confidently-wrong instructions are worse than none).
QQ_CONTRACT_VERSION=4

# Runtime state (activity log, findings queue, prederive cache) — kept OUT of the engine/repo
# dir (and out of an ephemeral plugin dir) so it survives updates and never pollutes a tracked
# tree. Override with QQ_STATE_DIR.
QQ_STATE_DIR="${QQ_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/quintessence}"
mkdir -p "$QQ_STATE_DIR" 2>/dev/null || true

# qq_lock_acquire — open fd 9 on the lock and block (bounded). The fd stays open for the
# life of the process, so the lock is held until exit (then auto-released by the kernel).
# Sets the in-lock marker the git hooks require.
qq_lock_acquire() {
  local wait
  wait="$(_qq_int_key QQ_LOCK_WAIT 30)" || return 3   # the refusal line is already on stderr
  exec 9>"$QLOCK" || { echo "qq: cannot open lock $QLOCK" >&2; return 1; }
  flock -w "$wait" 9 || { echo "qq: timed out after ${wait}s waiting for the qq lock (another session is writing)" >&2; return 1; }
  export QQ_WRITE_TXN="$$"
}

# Mirror/remote pushes do NOT happen here. If you mirror this repo to a remote, do it from a
# single post-commit hook and let that be the SOLE pusher: pushing again from here would launch
# two concurrent background pushes that can race a remote's manifest read-modify-write (a real
# failure mode with encrypted remotes). Note a post-commit hook runs after the commit returns,
# outside this lock — so the qq lock is NOT held across a slow off-site push (acceptable: the
# commit is already durable locally).

# qq_commit_push "<msg>" <path>...  — stage + commit ONLY the named paths (pathspec commit
# ignores any other staged/dirty files); the post-commit hook mirrors the commit. Idempotent:
# a no-op when the named paths have no changes. MUST be called with the lock held
# (qq_lock_acquire). Paths are relative to $QDIR.
qq_commit_push() {
  local msg="$1"; shift
  [ -n "$(git -C "$QDIR" status --porcelain -- "$@" 2>/dev/null)" ] || { echo "qq: no changes to commit for $*"; return 0; }
  git -C "$QDIR" add -- "$@"
  # pathspec commit: commits the working-tree content of THESE paths only, leaving any
  # unrelated staged changes (a concurrent session's) untouched.
  git -C "$QDIR" commit --quiet -m "$msg" -- "$@"
}
