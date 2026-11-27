#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# test-idle-autosave-wake-recovery-record-kind.sh — text inside a tool_result is never taken for a
# prompt, a checkpoint or a wake delivery by any reader of the transcript in idle-autosave.sh.
# INVARIANTS.md: every-idle-autosave-transcript-reader-applies-one-record-kind-predicate.
#
# A tool_result is a user-type record whose content can quote any text: a turn that ran `cat` or
# `grep` over idle-autosave.sh puts the wake sentence into one. recovered_baseline (the first arm's
# baseline) took such a record for a real wake delivery, so the first turn armed with baseline equal
# to its prompt count and was never woken (ledger D1633, probe P12m).
#   (Q) the quoted copy: a tool_result holding the wake text (string content, text-block content,
#       the "Stop hook feedback" wrapper too) is not a wake delivery: the session still wakes.
#   (M) a mixed record: a prompt's text block beside a tool_result that quotes the scaffolding or
#       delivery wrappers is a prompt (actcount reads only the prompt parts).
#   (C) CONTROLS: a real delivery (a user prompt record carrying the wake text, string or text-block
#       content) still recovers the baseline (no wake), so a fix that ignores every wake is caught;
#       and a real checkpoint still recovers it.
# Hermetic: fixture transcripts in a temp dir, closed environment, DELAY=POLL=1.
set -u
ENGINE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
HOOK="${HOOK_UNDER_TEST:-$ENGINE/idle-autosave.sh}"
TMP="$(mktemp -d)"
trap 'jobs -p | xargs -r kill 2>/dev/null; rm -rf "$TMP"' EXIT
command -v jq >/dev/null || { echo "SKIP: jq not installed"; exit 0; }
pass=0; fail=0
ok(){ pass=$((pass+1)); printf 'ok   %s\n' "$1"; }
no(){ fail=$((fail+1)); printf 'FAIL %s\n' "$1"; }

mkdir -p "$TMP/home"
SESSION_N=0
fresh() { SESSION_N=$((SESSION_N+1)); SID="r$SESSION_N"; TR="$TMP/t$SESSION_N.jsonl"; : > "$TR"; }
ts()    { date -u -d "$1" +%Y-%m-%dT%H:%M:%S.123Z; }
user_at() { jq -cn --arg c "$1" --arg t "$(ts "$2")" '{type:"user",timestamp:$t,message:{role:"user",content:$c}}' >> "$TR"; }
# a prompt sent as an array with a text block (as a prompt with an attachment is)
usertext_at() { jq -cn --arg c "$1" --arg t "$(ts "$2")" \
  '{type:"user",timestamp:$t,message:{role:"user",content:[{type:"text",text:$c}]}}' >> "$TR"; }
bash_at() { jq -cn --arg c "$1" --arg t "$(ts "$2")" \
  '{type:"assistant",timestamp:$t,message:{role:"assistant",content:[{type:"tool_use",id:"tu1",name:"Bash",input:{command:$c}}]}}' >> "$TR"; }
# a tool result, as Claude Code records one: a user-type record whose content is tool_result blocks.
# SHAPE string: the block's content is a string; SHAPE blocks: an array of text blocks.
result_at() { jq -cn --arg c "$1" --arg t "$(ts "$2")" --arg s "${3:-string}" \
  '{type:"user",timestamp:$t,message:{role:"user",content:[{type:"tool_result",tool_use_id:"tu1",
     content:(if $s=="blocks" then [{type:"text",text:$c}] else $c end)}]}}' >> "$TR"; }
# a mixed record: a tool_result block quoting QUOTE beside a prompt's text block PROMPT
mixed_at() { jq -cn --arg q "$1" --arg p "$2" --arg t "$(ts "$3")" \
  '{type:"user",timestamp:$t,message:{role:"user",content:[{type:"tool_result",tool_use_id:"tu1",content:$q},{type:"text",text:$p}]}}' >> "$TR"; }

run_hook() {
  ERR="$TMP/err.$RANDOM"
  printf '{"session_id":"%s","transcript_path":"%s"}' "$SID" "$TR" \
    | env -i PATH="$PATH" HOME="$TMP/home" QQ_CONFIG="$TMP/none" QQ_IDLE_AUTOSAVE_STATE="$TMP/state" \
        QQ_IDLE_AUTOSAVE_DELAY=1 QQ_IDLE_AUTOSAVE_POLL=1 timeout 15 bash "$HOOK" 2>"$ERR" >/dev/null
  RC=$?
}
# case LABEL EXPECTED_RC — the caller built the transcript; no state for SID (a first arm)
case_() {
  rm -f "$TMP/state/"*"-$SID" "$TMP/state/"*"-$SID".*
  run_hook
  if [ "$RC" -eq "$2" ]; then ok "$1 (rc=$RC)"; else no "$1 (rc=$RC, wanted $2)"; fi
}

# The real wake text, as this hook writes it, and a quoted copy as `cat idle-autosave.sh` prints it.
fresh; user_at "hello" '-1 hour'; run_hook; WAKE_TEXT="$(cat "$ERR")"
[ "$RC" -eq 2 ] && [ -n "$WAKE_TEXT" ] && ok "precondition: captured the hook's own wake text" \
  || no "precondition: no wake text (rc=$RC)"
SRC="$(cat "$HOOK")"
grep -qF 'You were auto-woken because this session has gone quiet' <<<"$SRC" \
  && ok "precondition: the hook's source quotes the wake sentence (what a cat of it returns)" \
  || no "precondition: the hook's source no longer holds the wake sentence; the (Q) rows prove nothing"

# ---- (Q) a quoted copy inside a tool_result is not a delivery ------------------------------------
fresh; user_at "look at idle-autosave.sh" '-15 min'; bash_at 'cat idle-autosave.sh' '-14 min'; result_at "$SRC" '-14 min'
case_ "(Q) first arm, the only prompt's turn cat'd the hook (tool_result string holds the wake text): wakes" 2
fresh; user_at "look at idle-autosave.sh" '-15 min'; bash_at 'cat idle-autosave.sh' '-14 min'; result_at "$SRC" '-14 min' blocks
case_ "(Q) the same, the tool_result's content an array of text blocks: wakes" 2
fresh; user_at "first" '-20 min'; user_at "now grep the test" '-15 min'; bash_at 'grep -rn auto-woken tests/' '-14 min'
result_at "tests/x.sh:1: user_at \"Stop hook feedback: $WAKE_TEXT\" '-2 hours'" '-14 min'
case_ "(Q) first arm, 2 prompts, the 2nd turn grepped a test quoting the wrapped delivery: wakes" 2
# a resume after the tidy: a real checkpoint, then new work whose turn read the hook
fresh; user_at "write the plan" '-3 hours'; bash_at 'qq update plan "the plan"' '-2 hours'
user_at "now read the hook" '-1 hour'; bash_at 'cat idle-autosave.sh' '-59 min'; result_at "$SRC" '-59 min'
case_ "(Q) no state, a checkpoint, then a prompt whose turn read the hook: wakes" 2

# ---- (M) a mixed record is a prompt by its prompt parts only -------------------------------------
fresh; mixed_at "$WAKE_TEXT" "and now do the next thing" '-15 min'
case_ "(M) first arm, a prompt beside a tool_result quoting the wake text: wakes" 2
fresh; mixed_at "Stop hook feedback: <command-name>/clear</command-name>" "and now do the next thing" '-15 min'
case_ "(M) first arm, a prompt beside a tool_result quoting the delivery/scaffolding wrappers: wakes" 2

# ---- (C) controls: real deliveries and checkpoints still recover the baseline ---------------------
fresh; user_at "write the plan" '-3 hours'; user_at "Stop hook feedback: $WAKE_TEXT" '-2 hours'
case_ "(C) no state, the last record is a real wake delivery (string content): no wake" 0
fresh; user_at "write the plan" '-3 hours'; usertext_at "Stop hook feedback: $WAKE_TEXT" '-2 hours'
case_ "(C) no state, the last record is a real wake delivery (text-block content): no wake" 0
fresh; user_at "write the plan" '-3 hours'; user_at "Stop hook feedback: $WAKE_TEXT" '-2 hours'
bash_at 'cat idle-autosave.sh' '-110 min'; result_at "$SRC" '-110 min'
case_ "(C) a real delivery, then the woken turn read the hook (no prompt since): no wake" 0
fresh; user_at "write the plan" '-3 hours'; bash_at 'qq update plan "the plan"' '-2 hours'
case_ "(C) no state, the last record is a real checkpoint: no wake" 0
fresh; user_at "write the plan" '-3 hours'; user_at "Stop hook feedback: $WAKE_TEXT" '-2 hours'; user_at "and then" '-1 hour'
case_ "(C) a prompt after a real delivery: wakes" 2

# ---- (D) the class, derived from the hook's code: every jq program that reads record content does
# so through RECORD_KIND, and the raw content is read nowhere else. A program is a `jq` word to its
# stderr redirect, comment lines dropped; one that names `content` or RECORD_KIND's `parts` is a
# content reader. At the base all three read `.message.content` raw (red).
if command -v python3 >/dev/null; then
  DER=$(python3 -I - "$HOOK" <<'PY'
import re, sys
src = open(sys.argv[1]).read()
code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
spans = re.findall(r"\bjq\b.*?(?:2>/dev/null|2>&1)", code, re.S)
readers = [s for s in spans if re.search(r"content|\bparts\b", s)]
bad = [s.splitlines()[0][:80] for s in readers if '"$RECORD_KIND"' not in s]
raw = [l.strip()[:80] for l in code.splitlines() if ".message.content" in l and not l.startswith("RECORD_KIND=")]
print(len(spans), len(readers), len(bad), len(raw))
for b in bad + raw: print("  " + b)
PY
)
  read -r nspans nread nbad nraw <<<"$(head -1 <<<"$DER")"
  [ "${nread:-0}" -ge 3 ] && ok "(D) derivation found $nread content readers among $nspans jq programs (actcount, own_checkpoints, recovered_baseline at least)" \
    || no "(D) derivation found ${nread:-0} content readers: the walk is blind, the row below proves nothing"
  [ "${nbad:-1}" -eq 0 ] && [ "${nraw:-1}" -eq 0 ] && ok "(D) every content reader goes through RECORD_KIND; .message.content is read only in its def" \
    || no "(D) a content reader bypasses RECORD_KIND: $(tail -n +2 <<<"$DER" | tr '\n' ' ')"
else no "(D) python3 missing: the derivation row cannot run"; fi

printf -- '----- %d passed, %d failed -----\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
