#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# test-idle-autosave-checkpoint-recognition.sh — pins the invariant
# `an-idle-session-is-woken-once-per-stretch-of-new-work-and-never-by-its-own-checkpoint`
# (tests/INVARIANTS.md) on its two readers of the session's own transcript: what counts as the
# session saying something new (actcount), and what counts as its own checkpoint
# (own_checkpoint_since). Each section names the idle-autosave series item it pins and the revert that turns it red.
#
# Fixture shapes are the producer's: Claude Code records a tool's result as a `type:"user"` record
# whose content is an ARRAY of `tool_result` blocks (each with tool_use_id and content), a prompt
# as a `type:"user"` record with string content (or an array holding a `text` block), and a tool
# call as an assistant record whose content array holds a `tool_use` block {name, input}. An MCP
# tool is named `mcp__<server>__<tool>`; the server name is the operator's (ONBOARDING.md registers
# it as `qq-search`, a plugin install namespaces it), so the tool part is what is matched.
# Hermetic: synthetic transcripts in a temp dir, DELAY=1/POLL=1, closed environment.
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
run_hook() { # SID TRANSCRIPT [VAR=VAL...] -> rc in $RC
  local sid=$1 tr=$2; shift 2
  printf '{"session_id":"%s","transcript_path":"%s"}' "$sid" "$tr" \
    | env -i PATH="$PATH" HOME="$TMP/home" QQ_CONFIG="$TMP/none" \
        QQ_IDLE_AUTOSAVE_STATE="$TMP/state" QQ_IDLE_AUTOSAVE_DELAY=1 QQ_IDLE_AUTOSAVE_POLL=1 "$@" \
        bash "$HOOK" >/dev/null 2>&1
  RC=$?
}
fresh() { SESSION_N=$((SESSION_N+1)); SID="s$SESSION_N"; TR="$TMP/t$SESSION_N.jsonl"; : > "$TR"; }
later() { date -u -d '+1 hour' +%Y-%m-%dT%H:%M:%SZ; }   # postdates every arm in this run
user()  { jq -cn --arg c "$1" '{type:"user",message:{role:"user",content:$c}}' >> "$TR"; }
user_blocks() { # a prompt sent with an attachment: array content holding a text block
  jq -cn --arg c "$1" '{type:"user",message:{role:"user",content:[{type:"text",text:$c},{type:"image",source:{type:"base64",media_type:"image/png",data:"AA=="}}]}}' >> "$TR"
}
N=0
tool_use() { # NAME INPUT_JSON — an assistant tool call
  N=$((N+1))
  jq -cn --arg n "$1" --argjson i "$2" --arg ts "$(later)" --arg id "toolu_$N" \
    '{type:"assistant",timestamp:$ts,message:{role:"assistant",content:[{type:"tool_use",id:$id,name:$n,input:$i}]}}' >> "$TR"
}
tool_result() { # TEXT — the user-type record carrying the last call's result
  jq -cn --arg c "$1" --arg ts "$(later)" --arg id "toolu_$N" \
    '{type:"user",timestamp:$ts,message:{role:"user",content:[{type:"tool_result",tool_use_id:$id,content:$c}]},toolUseResult:{stdout:$c}}' >> "$TR"
}
bash_call() { tool_use Bash "$(jq -cn --arg c "$1" '{command:$c}')"; tool_result "ok"; }
delivery()  { user 'Stop hook feedback: Idle-checkpoint (auto): You were auto-woken because this session has gone quiet'; }

# ---------------------------------------------------------------------------------------------
# (1) 3a10cd1-1: a tool result is not the session saying something new. A woken turn that
# only READS (a Bash `qq brief`, an MCP resume_brief) and declines does not re-arm the wake.
# Red under: actcount's tool_result exclusion removed (every idle stretch fires again: rc 2,2).
fresh; user "real work"
run_hook "$SID" "$TR"
[ "$RC" -eq 2 ] && ok "(1) precondition: genuine work wakes the session once" || no "(1) precondition: first idle stretch rc=$RC, wanted 2"
delivery; bash_call 'qq brief topic'
run_hook "$SID" "$TR"
[ "$RC" -eq 0 ] && ok "(1) a woken turn that reads with Bash \`qq brief\` and declines is not woken again" \
  || no "(1) woken read-only turn re-armed the wake (rc=$RC, wanted 0)"
delivery; tool_use mcp__quintessence__resume_brief '{"topic":"topic"}'; tool_result "HEAD text"
run_hook "$SID" "$TR"
[ "$RC" -eq 0 ] && ok "(1) a second woken turn reading through MCP resume_brief is not woken again either" \
  || no "(1) the second woken read-only turn re-armed the wake (rc=$RC, wanted 0)"
user "the user comes back with a new prompt"
run_hook "$SID" "$TR"
[ "$RC" -eq 2 ] && ok "(1) control: a new prompt after the woken turns does wake" || no "(1) control: a new prompt did not wake (rc=$RC)"
# the exclusion is by block type, not by array shape: a prompt with an attachment is activity
fresh; user_blocks "look at this screenshot"
run_hook "$SID" "$TR"
[ "$RC" -eq 2 ] && ok "(1) a prompt whose content is an array with a text block is genuine activity" \
  || no "(1) an array-content prompt was not counted (rc=$RC, wanted 2)"

# ---------------------------------------------------------------------------------------------
# checkpoint_case NAME EXPECTED_RC CALL... — after a fire (baseline 1) and a second genuine prompt,
# the session makes CALL(s); rc 0 = taken as its own checkpoint (rebaselined), 2 = woken.
checkpoint_case() {
  local name=$1 want=$2; shift 2
  fresh; user "hello"; run_hook "$SID" "$TR"
  user "second genuine turn"; "$@"
  run_hook "$SID" "$TR"
  if [ "$RC" -eq "$want" ]; then ok "$name"; else no "$name (rc=$RC, wanted $want)"; fi
}
mcp() { tool_use "$1" "$2"; tool_result "ok"; }

# (2) 3a10cd1-3: an MCP call is a checkpoint by its structured verb/tool, never by a word in
# its arguments. Red under: the MCP branch reverted to grepping the serialised input.
checkpoint_case "(2) MCP qq read of a topic containing 'new' (renewal) is not a checkpoint" 2 \
  mcp mcp__quintessence__qq '{"args":["show","renewal"]}'
checkpoint_case "(2) MCP qq brief of 'checkpoint-design' is not a checkpoint" 2 \
  mcp mcp__quintessence__qq '{"args":["brief","checkpoint-design"]}'
checkpoint_case "(2) MCP qq read whose later argument is a write verb is not a checkpoint" 2 \
  mcp mcp__quintessence__qq '{"args":["show","update"]}'
checkpoint_case "(2) MCP search_continuity whose query names update_head is not a checkpoint" 2 \
  mcp mcp__quintessence__search_continuity '{"query":"how does update_head stamp a new update"}'
checkpoint_case "(2) MCP resume_brief of a topic named 'update-head' is not a checkpoint" 2 \
  mcp mcp__quintessence__resume_brief '{"topic":"update-head"}'
checkpoint_case "(2) MCP update_head is a checkpoint" 0 \
  mcp mcp__quintessence__update_head '{"topic":"t","text":"progress"}'
checkpoint_case "(2) MCP qq essence is a checkpoint" 0 \
  mcp mcp__quintessence__qq '{"args":["essence","t","one line"]}'
checkpoint_case "(2) MCP qq new is a checkpoint" 0 \
  mcp mcp__quintessence__qq '{"args":["new","t","one line"]}'
checkpoint_case "(2) MCP update_head under the server name ONBOARDING.md registers (qq-search) is a checkpoint" 0 \
  mcp mcp__qq-search__update_head '{"topic":"t","text":"progress"}'
checkpoint_case "(2) MCP qq save under a plugin-namespaced server is a checkpoint" 0 \
  mcp mcp__plugin_quintessence_quintessence__qq '{"args":["save","t"]}'
checkpoint_case "(2) a non-MCP tool merely named like a write verb is not a checkpoint" 2 \
  mcp update_head '{"topic":"t","text":"x"}'

# (3) 3a10cd1-5: a real Bash qq write in any command position bash gives it counts.
# Red under: the command-position grep reverted to `(^|[|;&])\s*(sudo\s+)?qq\s+VERB`.
checkpoint_case "(3) an env-assignment prefix (QUINTESSENCE_DIR=x qq update) is a checkpoint" 0 \
  bash_call 'QUINTESSENCE_DIR=/tmp/x qq update t body'
checkpoint_case "(3) a quoted env-assignment prefix is a checkpoint" 0 \
  bash_call 'QUINTESSENCE_DIR="/tmp/a b" QQ_LOCK_WAIT=5 qq update t body'
checkpoint_case "(3) a path-qualified binary (~/bin/qq update) is a checkpoint" 0 \
  bash_call '~/bin/qq update t body'
checkpoint_case "(3) an absolute-path binary is a checkpoint" 0 \
  bash_call '/opt/quintessence/qq finalize t'
checkpoint_case "(3) ./qq is a checkpoint" 0 \
  bash_call './qq update t body'
checkpoint_case "(3) a write after if/then is a checkpoint" 0 \
  bash_call 'if true; then qq update t body; fi'
checkpoint_case "(3) a write after && is a checkpoint" 0 \
  bash_call 'cd /tmp && qq update t body'
checkpoint_case "(3) a write after ; is a checkpoint" 0 \
  bash_call 'cd /tmp; qq update t body'
checkpoint_case "(3) a write in a subshell is a checkpoint" 0 \
  bash_call '(cd /tmp && qq update t body)'
checkpoint_case "(3) a write under env/time is a checkpoint" 0 \
  bash_call 'time env QUINTESSENCE_DIR=/tmp/x qq update t body'
checkpoint_case "(3) a write in a while/do loop body is a checkpoint" 0 \
  bash_call 'for t in a b; do qq finalize "$t"; done'
# the loosened anchor must not take arguments for commands
checkpoint_case "(3) 'echo then qq update' is not a checkpoint (then is an argument there)" 2 \
  bash_call 'echo then qq update later'
checkpoint_case "(3) an assignment whose value ends in /qq, then a command 'update', is not a checkpoint" 2 \
  bash_call 'X=/opt/qq update t'
checkpoint_case "(3) a binary merely ending in qq (myqq update) is not a checkpoint" 2 \
  bash_call 'myqq update t body'
checkpoint_case "(3) qq-search with a write-verb word is not a checkpoint" 2 \
  bash_call 'qq-search update parser'

# (4) 3a10cd1-6: every verb the CLI treats as a HEAD write is a checkpoint. The derived
# check that the hook's list matches the CLI is tests/py/test_idle_autosave_write_verbs.py.
# Red under: WRITE_VERBS reverted to update/finalize/checkpoint/rewrite/new.
for v in essence save compact delete rm; do
  checkpoint_case "(4) Bash \`qq $v\` is a checkpoint" 0 bash_call "qq $v t"
done

# ---------------------------------------------------------------------------------------------
# (5) 3a10cd1-16: a kill during the rebaseline leaves the previous baseline, never an empty
# file. A jq shim stalls actcount's jq inside the rebaseline (the arm after a checkpoint); the hook
# is killed there. Red under: the rebaseline reverted to `actcount > "$actf"` (the file is
# truncated before jq reads, so the kill leaves it empty, which the next fire reads as base 0).
REALJQ=$(command -v jq)
mkdir -p "$TMP/shim"
cat > "$TMP/shim/jq" <<SHIM
#!/usr/bin/env bash
if [ -e "\$STALL" ] && printf '%s' "\$*" | grep -q 'Stop hook feedback'; then
  rm -f "\$STALL"; echo "\$\$" > "\$STALL.hit"; sleep 60
fi
exec "$REALJQ" "\$@"
SHIM
chmod +x "$TMP/shim/jq"
fresh; user "hello"; run_hook "$SID" "$TR"                 # fire: baseline 1
user "second"; bash_call 'qq update t body'                # a checkpoint the next arm rebaselines on
before=$(cat "$TMP/state/act-$SID" 2>/dev/null)
STALL="$TMP/stall.$SID"; : > "$STALL"
printf '{"session_id":"%s","transcript_path":"%s"}' "$SID" "$TR" \
  | env -i PATH="$TMP/shim:$PATH" HOME="$TMP/home" QQ_CONFIG="$TMP/none" STALL="$STALL" \
      QQ_IDLE_AUTOSAVE_STATE="$TMP/state" QQ_IDLE_AUTOSAVE_DELAY=300 QQ_IDLE_AUTOSAVE_POLL=1 \
      bash "$HOOK" >/dev/null 2>&1 &
hpid=$!
for _ in $(seq 1 100); do [ -s "$STALL.hit" ] && break; sleep 0.1; done
if [ -s "$STALL.hit" ]; then
  ok "(5) precondition: the hook is stalled inside the rebaseline's activity count"
  kill -9 "$hpid" 2>/dev/null; wait "$hpid" 2>/dev/null
  kill "$(cat "$STALL.hit")" 2>/dev/null
  after=$(cat "$TMP/state/act-$SID" 2>/dev/null)
  if [ -n "$after" ] && [ "$after" = "$before" ]; then
    ok "(5) a kill mid-rebaseline leaves the previous baseline ($before) in place"
  else no "(5) a kill mid-rebaseline left the baseline as '${after}' (was '$before')"; fi
else
  no "(5) precondition: the stall was never reached — the kill below would prove nothing"
  kill "$hpid" 2>/dev/null
fi

printf -- '----- %d passed, %d failed -----\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
