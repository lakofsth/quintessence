#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# test-idle-autosave-timer-settings.sh — every DELAY/POLL setting idle-autosave.sh accepts fires as
# configured inside the hook entry's timeout, and every setting it cannot honour is refused where
# the operator sees it (idle-autosave series part 2). INVARIANTS.md:
# every-idle-autosave-setting-fires-as-configured-or-is-refused-where-the-operator-sees-it.
#
#   (1) grammar: DELAY/POLL are read in config.py's `int` grammar (ASCII digits 0-9). `3000s`,
#       `50m`, an empty value and POLL=0 are refused AT ONCE: exit 2 with the key, the value, the
#       layer and the reason on stderr (the session is woken with it), once per session; nothing is
#       armed. A leading zero is decimal, as python reads it (bash would read `08` as bad octal).
#   (2) fit: a DELAY+POLL the entry's timeout (`--timeout N`, 3600 when absent) cannot hold is
#       refused the same way; `--required-timeout` prints the timeout setup.sh writes.
#   (3) a transcript write late in the stretch, with no new Stop, cannot let the timeout kill the
#       timer before it fires: it fires at its own deadline instead; a turn begun since the arm
#       (a new user record) stands it down instead, since that turn's Stop re-arms.
#   (4) a resumed session whose state was tidied away recovers its baseline from its own
#       transcript (last own checkpoint or own wake delivery): no wake with nothing new.
#   (5) the supersede kill verifies the stored PID started no later than the pid file was
#       written: a reused PID, even one whose cmdline names idle-autosave, is not signalled.
# Hermetic: fixture transcripts in a temp dir, closed environment, short DELAY/POLL.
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
fresh() { SESSION_N=$((SESSION_N+1)); SID="s$SESSION_N"; TR="$TMP/t$SESSION_N.jsonl"; : > "$TR"; }
user()  { jq -cn --arg c "$1" '{type:"user",message:{role:"user",content:$c}}' >> "$TR"; }
ts()    { date -u -d "$1" +%Y-%m-%dT%H:%M:%S.123Z; }
user_at() { jq -cn --arg c "$1" --arg t "$(ts "$2")" '{type:"user",timestamp:$t,message:{role:"user",content:$c}}' >> "$TR"; }
bash_at() { jq -cn --arg c "$1" --arg t "$(ts "$2")" \
  '{type:"assistant",timestamp:$t,message:{role:"assistant",content:[{type:"tool_use",name:"Bash",input:{command:$c}}]}}' >> "$TR"; }
BASE=(QQ_IDLE_AUTOSAVE_DELAY=1 QQ_IDLE_AUTOSAVE_POLL=1)   # a case's own VAR=VAL, later on the env line, wins
# run_hook SID TRANSCRIPT ARGS -- [VAR=VAL...] -> rc $RC, stderr $ERR, wall seconds $EL. Bounded by
# an outer `timeout` standing in for Claude Code's (OUTER, default 15 s).
run_hook() {
  local sid=$1 tr=$2 t0; shift 2
  local -a args=(); while [ $# -gt 0 ] && [ "$1" != "--" ]; do args+=("$1"); shift; done; [ $# -gt 0 ] && shift
  ERR="$TMP/err.$RANDOM"; t0=$(date +%s)
  printf '{"session_id":"%s","transcript_path":"%s"}' "$sid" "$tr" \
    | env -i PATH="$PATH" HOME="$TMP/home" QQ_CONFIG="${CFG:-$TMP/none}" \
        QQ_IDLE_AUTOSAVE_STATE="$TMP/state" "${BASE[@]}" "$@" \
        timeout "${OUTER:-15}" bash "$HOOK" "${args[@]}" 2>"$ERR" >/dev/null
  RC=$?; EL=$(( $(date +%s) - t0 ))
}

# ---- (1) grammar --------------------------------------------------------------------------------
refused_case() { # LABEL KEY VALUE [layer: env|file]
  local label=$1 key=$2 val=$3 layer=${4:-env}
  fresh; user "hello"
  if [ "$layer" = file ]; then CFG="$TMP/cfg.$SESSION_N"; printf '%s=%s\n' "$key" "$val" > "$CFG"
    local -a keep=("${BASE[@]}") b=(); local e
    for e in "${BASE[@]}"; do case "$e" in "$key="*) ;; *) b+=("$e") ;; esac; done
    BASE=("${b[@]}")                                     # the env leaves the key unset: the file decides
    run_hook "$SID" "$TR"; BASE=("${keep[@]}"); unset CFG
  else run_hook "$SID" "$TR" -- "$key=$val"; fi
  if [ "$RC" -eq 2 ] && [ "$EL" -le 3 ] && grep -qF "$key" "$ERR" && grep -qF "'$val'" "$ERR" \
     && grep -q "idle-checkpoint autosave is OFF" "$ERR"; then
    ok "(1) $label: refused at once (exit 2 in ${EL}s) naming the key and the value"
  else no "(1) $label: rc=$RC after ${EL}s, stderr: $(head -c 300 "$ERR" | tr '\n' ' ')"; fi
  [ "$(wc -l < "$ERR")" -le 12 ] && ok "(1) $label: the refusal is a few lines, not an error per poll" \
    || no "(1) $label: $(wc -l < "$ERR") stderr lines"
  [ -e "$TMP/state/timer-$SID.pid" ] && no "(1) $label: a timer was armed anyway" || ok "(1) $label: nothing is armed"
}
refused_case "DELAY=3000s (a unit suffix)" QQ_IDLE_AUTOSAVE_DELAY 3000s
refused_case "DELAY=50m" QQ_IDLE_AUTOSAVE_DELAY 50m
refused_case "DELAY=3s from the config file" QQ_IDLE_AUTOSAVE_DELAY 3s file
grep -qF "the config file $TMP/cfg." "$ERR" && ok "(1) a file-sourced refusal names the config file" \
  || no "(1) the file-sourced refusal does not name the config file: $(head -c 300 "$ERR")"
refused_case "POLL=0 (would busy-loop)" QQ_IDLE_AUTOSAVE_POLL 0
refused_case "POLL=x (sleep would fail every poll)" QQ_IDLE_AUTOSAVE_POLL x
refused_case "DELAY= (empty, which config.py refuses)" QQ_IDLE_AUTOSAVE_DELAY ''
refused_case "DELAY=-5 (unsigned key)" QQ_IDLE_AUTOSAVE_DELAY -5

# The refusal is said once per session, not at every Stop: a second Stop with the same setting is
# silent. A different refusal in the same session is said again.
run_hook "$SID" "$TR" -- QQ_IDLE_AUTOSAVE_DELAY=-5
[ "$RC" -eq 0 ] && [ ! -s "$ERR" ] && ok "(1) the same refusal at the session's next Stop is silent (no wake loop)" \
  || no "(1) the refusal repeated at the next Stop (rc=$RC)"
run_hook "$SID" "$TR" -- QQ_IDLE_AUTOSAVE_DELAY=7x
[ "$RC" -eq 2 ] && grep -qF "'7x'" "$ERR" && ok "(1) a different refused value in the same session is said again" \
  || no "(1) a new refusal was swallowed (rc=$RC)"

# A leading zero is decimal: python reads 08 as 8, and bash arithmetic would call it bad octal.
fresh; user "hello"
run_hook "$SID" "$TR" -- QQ_IDLE_AUTOSAVE_DELAY=02 QQ_IDLE_AUTOSAVE_POLL=01
[ "$RC" -eq 2 ] && grep -q 'auto-woken' "$ERR" && ! grep -q 'OFF' "$ERR" \
  && ok "(1) DELAY=02 POLL=01 is accepted and fires (${EL}s)" || no "(1) DELAY=02 POLL=01: rc=$RC $(head -c 200 "$ERR")"
fresh; user "hello"
run_hook "$SID" "$TR" -- QQ_IDLE_AUTOSAVE_DELAY=08 QQ_IDLE_AUTOSAVE_POLL=09
if [ "$RC" -eq 2 ] && grep -q 'auto-woken' "$ERR" && ! grep -q 'value too great' "$ERR"; then ok "(1) DELAY=08 POLL=09 is read as decimal and fires (${EL}s)"
else no "(1) DELAY=08 POLL=09: rc=$RC $(head -c 200 "$ERR")"; fi

# ---- (2) fit against the entry's timeout ----------------------------------------------------------
fresh; user "hello"
run_hook "$SID" "$TR" --timeout 10 -- QQ_IDLE_AUTOSAVE_DELAY=20
if [ "$RC" -eq 2 ] && [ "$EL" -le 3 ] && grep -q 'timeout' "$ERR" && grep -qF 'QQ_IDLE_AUTOSAVE_DELAY' "$ERR"; then
  ok "(2) DELAY 20 under a 10 s hook timeout is refused at once, naming the timeout"
else no "(2) DELAY 20 / --timeout 10: rc=$RC after ${EL}s $(head -c 200 "$ERR")"; fi
fresh; user "hello"
run_hook "$SID" "$TR" -- QQ_IDLE_AUTOSAVE_DELAY=3600
[ "$RC" -eq 2 ] && [ "$EL" -le 3 ] && grep -q '3600' "$ERR" \
  && ok "(2) with no --timeout (a legacy entry: 3600) DELAY 3600 is refused at once" \
  || no "(2) DELAY 3600 with the legacy timeout: rc=$RC after ${EL}s"
fresh; user "hello"
run_hook "$SID" "$TR" --timeout 6 -- QQ_IDLE_AUTOSAVE_DELAY=3 QQ_IDLE_AUTOSAVE_POLL=1
[ "$RC" -eq 2 ] && grep -q 'auto-woken' "$ERR" && ok "(2) DELAY 3 + POLL 1 fits a 6 s timeout and fires (${EL}s)" \
  || no "(2) a fitting DELAY did not fire: rc=$RC $(head -c 200 "$ERR")"
# --required-timeout: what setup.sh writes for the configured DELAY/POLL; refuses what (1) refuses.
rt=$(env -i PATH="$PATH" HOME="$TMP/home" QQ_CONFIG="$TMP/none" QQ_IDLE_AUTOSAVE_DELAY=5000 QQ_IDLE_AUTOSAVE_POLL=60 \
       timeout 5 bash "$HOOK" --required-timeout </dev/null 2>/dev/null); rrc=$?
[ "$rrc" -eq 0 ] && [ "$rt" = 5600 ] && ok "(2) --required-timeout for DELAY 5000 POLL 60 is 5600" \
  || no "(2) --required-timeout printed '$rt' rc=$rrc"
rt=$(env -i PATH="$PATH" HOME="$TMP/home" QQ_CONFIG="$TMP/none" timeout 5 bash "$HOOK" --required-timeout </dev/null 2>/dev/null)
[ "$rt" = 3600 ] && ok "(2) --required-timeout at the defaults is 3600, what hooks.json ships" || no "(2) default required timeout '$rt'"
rt=$(env -i PATH="$PATH" HOME="$TMP/home" QQ_CONFIG="$TMP/none" QQ_IDLE_AUTOSAVE_POLL=0 \
       timeout 5 bash "$HOOK" --required-timeout </dev/null 2>"$TMP/rterr"); rrc=$?
[ "$rrc" -ne 0 ] && [ -z "$rt" ] && grep -qF QQ_IDLE_AUTOSAVE_POLL "$TMP/rterr" \
  && ok "(2) --required-timeout refuses POLL=0 by name" || no "(2) --required-timeout POLL=0: rc=$rrc out='$rt'"
python3 - "$ENGINE" <<'PY' && ok "(2) hooks.json's --timeout argument equals the entry's timeout" || no "(2) hooks.json --timeout argument and timeout disagree"
import json, re, sys
e = sys.argv[1]
hs = [h for g in json.load(open(e + "/hooks/hooks.json"))["hooks"]["Stop"] for h in g["hooks"]
      if "idle-autosave.sh" in h["command"]]
m = re.search(r"--timeout (\d+)$", hs[0]["command"])
assert m and int(m.group(1)) == hs[0]["timeout"] == 3600, hs[0]
PY

# ---- (3) a late write cannot let the timeout kill the timer ----------------------------------------
# --timeout 10, DELAY 4: the deadline is 9 s after the Stop. Writes at ~2, 4, 6 and 8 s (none a
# Stop) keep restarting the quiet clock, which used to push the fire to ~12 s, past the kill at 10.
# OUTER is the stand-in for Claude Code's timeout.
late_writes() { local n; for n in 2 4 6 8; do sleep 2; touch -d "+$((n * 10)) seconds" "$TR"; done; }
fresh; user "hello"
late_writes &
OUTER=10 run_hook "$SID" "$TR" --timeout 10 -- QQ_IDLE_AUTOSAVE_DELAY=4
if [ "$RC" -eq 2 ] && grep -q 'auto-woken' "$ERR" && [ "$EL" -le 9 ]; then ok "(3) a non-turn write late in the stretch: fired at its deadline (${EL}s) before the 10 s timeout"
else no "(3) late write: rc=$RC after ${EL}s (124 = killed by the timeout before firing)"; fi
fresh; user "hello"
( sleep 2; touch -d '+20 seconds' "$TR"; sleep 2; touch -d '+40 seconds' "$TR"; sleep 2; user "a new prompt: a turn has begun" ) &
OUTER=10 run_hook "$SID" "$TR" --timeout 10 -- QQ_IDLE_AUTOSAVE_DELAY=4
if [ "$RC" -eq 0 ] && [ ! -s "$ERR" ] && [ ! -e "$TMP/state/timer-$SID.pid" ]; then
  ok "(3) a turn begun since the arm: stands down at the deadline (rc 0, pid file removed); its Stop re-arms"
else no "(3) turn begun: rc=$RC after ${EL}s, pidf $( [ -e "$TMP/state/timer-$SID.pid" ] && echo left || echo gone)"; fi

# ---- (4) a tidied or lost baseline is recovered from the session's own transcript ----------------
# The real wake text, as this hook writes it, is what a delivery record carries.
fresh; user "hello"; run_hook "$SID" "$TR"; WAKE_TEXT="$(cat "$ERR")"
[ "$RC" -eq 2 ] && [ -n "$WAKE_TEXT" ] && ok "(4) precondition: captured the hook's own wake text" || no "(4) precondition: no wake text (rc=$RC)"
recover_case() { # LABEL EXPECTED_RC — the transcript is built by the caller; no state for SID
  rm -f "$TMP/state/"*"-$SID" "$TMP/state/"*"-$SID".*
  run_hook "$SID" "$TR"
  if [ "$RC" -eq "$2" ]; then ok "(4) $1 (rc=$RC)"; else no "(4) $1 (rc=$RC, wanted $2)"; fi
}
fresh; user_at "write the plan" '-3 hours'; bash_at 'qq update plan "the plan"' '-2 hours'
recover_case "no state, the last record is the session's own checkpoint: no wake" 0
fresh; user_at "write the plan" '-3 hours'; bash_at 'qq update plan "the plan"' '-2 hours'; user_at "one more thing" '-1 hour'
recover_case "no state, a prompt after the session's own checkpoint: wakes" 2
fresh; user_at "write the plan" '-3 hours'; user_at "Stop hook feedback: $WAKE_TEXT" '-2 hours'
recover_case "no state, the last record is this hook's own wake delivery: no wake" 0
fresh; user_at "write the plan" '-3 hours'; user_at "Stop hook feedback: $WAKE_TEXT" '-2 hours'; user_at "and then" '-1 hour'
recover_case "no state, a prompt after the wake delivery: wakes" 2
fresh; user_at "never saved" '-3 hours'
recover_case "no state, no checkpoint or delivery at all: every prompt is new, wakes" 2
# End to end through the tidy itself: a session resumed after more than two days.
fresh; user_at "write the plan" '-3 days'; bash_at 'qq update plan "the plan"' '-3 days'
run_hook "$SID" "$TR"                                   # arm + fire → state written (rc whatever)
user_at "Stop hook feedback: $WAKE_TEXT" '-3 days'
for f in "$TMP/state/"*"-$SID"; do touch -d '-3 days' "$f"; done
run_hook "$SID" "$TR"                                   # the resume: the tidy deletes the aged state first
if [ "$RC" -eq 0 ] && [ ! -s "$ERR" ]; then ok "(4) resumed after the 2-day tidy with nothing new: no wake"
else no "(4) resumed after the 2-day tidy with nothing new: rc=$RC (woken once for nothing)"; fi

# ---- (5) the supersede kill verifies the stored PID is the timer that wrote the pid file -----------
fresh; user "hello"
bash -c 'exec -a idle-autosave-reused bash -c "sleep 120; :"' & reused=$!
for _ in $(seq 1 50); do tr '\0' ' ' <"/proc/$reused/cmdline" 2>/dev/null | grep -q '^idle-autosave-reused' && break; sleep 0.1; done
mkdir -p "$TMP/state"; echo "$reused" > "$TMP/state/timer-$SID.pid"; touch -d '-1 hour' "$TMP/state/timer-$SID.pid"
if tr '\0' ' ' <"/proc/$reused/cmdline" 2>/dev/null | grep -q 'idle-autosave'; then ok "(5) precondition: the reused-PID process is alive and its cmdline names idle-autosave"
else no "(5) precondition: no live idle-autosave-named process — the check below would prove nothing"; fi
run_hook "$SID" "$TR"
kill -0 "$reused" 2>/dev/null && ok "(5) a PID that started after the pid file was written is not signalled, though its cmdline matches" \
  || no "(5) a reused PID whose cmdline names idle-autosave was killed"
kill "$reused" 2>/dev/null
# control: the same check still lets a real supersede through (the timer that wrote the file).
fresh; user "hello"
printf '{"session_id":"%s","transcript_path":"%s"}' "$SID" "$TR" \
  | env -i PATH="$PATH" HOME="$TMP/home" QQ_CONFIG="$TMP/none" QQ_IDLE_AUTOSAVE_STATE="$TMP/state" \
      QQ_IDLE_AUTOSAVE_DELAY=300 QQ_IDLE_AUTOSAVE_POLL=30 bash "$HOOK" >/dev/null 2>&1 &
old=$!
for _ in $(seq 1 50); do [ "$(cat "$TMP/state/timer-$SID.pid" 2>/dev/null)" = "$old" ] && break; sleep 0.1; done
sleep 1.2                                                # the file's mtime is now strictly before the next arm
run_hook "$SID" "$TR"
sleep 0.5
kill -0 "$old" 2>/dev/null && { no "(5) control: the session's own older timer survived a newer arm"; kill "$old"; } \
  || ok "(5) control: the session's own older timer is still superseded promptly"

printf -- '----- %d passed, %d failed -----\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
