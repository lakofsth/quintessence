#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# Stop hook (async, asyncRewake) — idle-checkpoint autosave.
#
# Purpose: a session that has gone quiet is about to lose its context twice over: Claude Code's
# idle compaction (lossy, ex-post) and the prompt-cache TTL going cold. Wake THIS session
# (asyncRewake, exit 2) shortly before either, so it captures its own synthesis into a quintessence
# HEAD while the full context is still in view and the cache is still warm. A HEAD written at peak
# context is the real save; compaction is salvage.
#
# Trigger = STABILISATION, not size. asyncRewake backgrounds this process; it polls the transcript
# and fires only once the transcript has been CONTINUOUSLY QUIET for DELAY seconds — any transcript
# write resets the clock.
#
# Fire GATE = genuine NEW activity since the last checkpoint, counted (not sized): the number of
# user-type records that are prompts — NOT tool results (Claude Code records every tool's result as
# a user-type record), NOT asyncRewake deliveries (wrapped as "Stop hook feedback") and NOT
# slash-command scaffolding. There is deliberately NO byte/size threshold — size is a poor proxy
# for importance; the woken session decides what (if anything) is worth saving. Counting records
# (atomic lines) is immune to transcript-flush timing, and a woken turn adds no prompt — its
# delivery is excluded and so are the results of whatever it reads before declining — so the count
# cannot advance on our own wakes: no wake-loop, with no magic number.
#
# DELAY default 3000 s, not 3300: Claude Code's idle compaction fires at 54m19s–55m24s of quiet
# (24 of 24 measured records, 2026-10-23), and its transcript write resets this clock, so at 3300
# the autosave lost the race 22 of 24 times. Fire first, while the full context is still in view.
#
# THE HOOK ENTRY'S TIMEOUT. Claude Code kills this process TIMEOUT s after the Stop, so the entry
# tells the hook its own timeout: `idle-autosave.sh --timeout N`, written beside `"timeout": N` by
# setup.sh --wire-claude and by hooks/hooks.json (an entry without it is a legacy one, wired with
# 3600). setup.sh writes N = DELAY + POLL + HEADROOM (`--required-timeout` prints it, for the
# configured DELAY/POLL), keeping a larger N the operator set; the plugin's hooks.json is fixed at
# 3600, the required timeout at the defaults. Then:
#   - a DELAY+POLL the timeout cannot hold (DELAY + POLL + margin > N) is REFUSED at the Stop;
#   - the hook's own DEADLINE is N - margin after its start, and a transcript write that would
#     push the full-quiet fire past it cannot: at the deadline the timer fires (at least DELAY
#     after the Stop), unless a turn has begun since the arm (a new user-type record), whose own
#     Stop re-arms. Claude Code's kill never lands on a timer that had not yet decided.
# INVARIANTS.md: every-idle-autosave-setting-fires-as-configured-or-is-refused-where-the-operator-sees-it.
#
# Config (QQ_* keys; env > config file > default — see CONFIG.md):
#   QQ_IDLE_AUTOSAVE_DELAY   s of continuous quiet before firing (default 3000)
#   QQ_IDLE_AUTOSAVE_POLL    s between transcript checks (default 60, at least 1)
#   QQ_IDLE_AUTOSAVE_STATE   per-session state dir (default $QQ_STATE_DIR/idle-autosave)
#   QQ_IDLE_AUTOSAVE_DISABLE 1 to no-op
# DELAY and POLL are read through qq-config.sh's _qq_int_key: config.py's `int` grammar (ASCII
# digits 0-9, unsigned) and its reasons, in its words. A value it refuses, a POLL of 0, a value of
# more than 9 digits, or a DELAY+POLL the timeout cannot hold is REFUSED where the operator sees it:
# the Stop exits 2 at once with the reason, so the session is woken once to say so, and nothing is
# armed. Silent and fail-open on every other error path except the one deliberate fire.
set -u
START=$(date +%s)                 # Claude Code's timeout counts from here (the Stop)
ENGINE="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# Whether the ENVIRONMENT (not the config file) set the disable key, read before the file fills it:
# an env value is fixed for this process, a file value can change while the waiter below is armed.
DISABLE_FROM_ENV="${QQ_IDLE_AUTOSAVE_DISABLE+x}"
. "$ENGINE/qq-config.sh"

STATE="${QQ_IDLE_AUTOSAVE_STATE:-${QQ_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/quintessence}/idle-autosave}"
# Read through _qq_int_key, python's grammar: it prints the number (decimal, no leading zeros, as
# python reads 08) or its one refusal line on stderr with status 3. The subshell's `2>&1` keeps that
# line, and a refused key's line becomes its *_WHY, which settings_refusal gives as the reason this
# hook cannot honour its settings. A refused value is never read as some other number.
DELAY_WHY=""; POLL_WHY=""
DELAY=$( (_qq_int_key QQ_IDLE_AUTOSAVE_DELAY 3000) 2>&1) || { DELAY_WHY=$DELAY; DELAY=""; }
POLL=$( (_qq_int_key QQ_IDLE_AUTOSAVE_POLL 60) 2>&1) || { POLL_WHY=$POLL; POLL=""; }

HEADROOM=540          # setup.sh's timeout = DELAY + POLL + HEADROOM: 3600 at the defaults
LEGACY_TIMEOUT=3600   # what an entry wired without --timeout carries (every wiring before the idle-autosave series)
TIMEOUT=$LEGACY_TIMEOUT; REQUIRED_MODE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --timeout) [[ "${2:-}" =~ ^[0-9]{1,9}$ ]] && TIMEOUT=$((10#$2)); shift ;;
    --required-timeout) REQUIRED_MODE=1 ;;
  esac
  shift
done
# the least room kept between the hook's last decision and the kill: the fire's own count over the
# transcript. A 60th of the timeout (60 s at 3600), at least 1 s, so a test's 10 s timeout scales.
MARGIN=$(( TIMEOUT / 60 )); [ "$MARGIN" -ge 1 ] || MARGIN=1

# settings_refusal — why DELAY/POLL cannot be honoured, or nothing: _qq_int_key's refusal of the
# number, then this hook's own range checks on a number it accepted (at most 9 digits, POLL at
# least 1), naming the layer as _qq_int_key does (_qq_key_layer). A range check tests the number
# _qq_int_key read but shows the value as the operator wrote it (`000`, not `0`), spelled as
# _qq_int_key spells a value (_qq_key_shown). The fit against the timeout is checked where the
# timeout is known (at the arm).
settings_refusal(){
  local k v w
  for k in DELAY POLL; do
    w="${k}_WHY"; [ -z "${!w}" ] || { printf '%s\n' "${!w}"; return; }
    v=${!k}; w="QQ_IDLE_AUTOSAVE_$k"
    if [ "${#v}" -gt 9 ]; then echo "$w: $(_qq_key_shown "$w") from $(_qq_key_layer "$w"): more seconds than any hook timeout can hold"; return; fi
  done
  [ "$POLL" -ge 1 ] || { echo "QQ_IDLE_AUTOSAVE_POLL: $(_qq_key_shown QQ_IDLE_AUTOSAVE_POLL) from $(_qq_key_layer QQ_IDLE_AUTOSAVE_POLL): 0 would poll continuously and burn a CPU core for the whole delay (want 1 or more)"; return; }
}

if [ "$REQUIRED_MODE" = 1 ]; then             # setup.sh asks what timeout to write; reads no stdin
  why=$(settings_refusal); [ -z "$why" ] || { printf '%s\n' "$why" >&2; exit 1; }
  echo $(( DELAY + POLL + HEADROOM )); exit 0
fi

inp=$(cat 2>/dev/null)
sid=$(printf '%s' "$inp"   | jq -r '.session_id // empty'      2>/dev/null)
tpath=$(printf '%s' "$inp" | jq -r '.transcript_path // empty' 2>/dev/null)
[ -n "$sid" ] || exit 0

pidf="$STATE/timer-$sid.pid"

# is the autosave switched off NOW? env > config file, as at start: an env value cannot change under
# us, so only a file-sourced value is re-read — through the same parser, in a subshell, with the key
# unset so the file's current line (or its absence) decides.
disabled_now(){
  [ -n "$DISABLE_FROM_ENV" ] && { [ "${QQ_IDLE_AUTOSAVE_DISABLE:-0}" = "1" ]; return; }
  [ "$(unset QQ_IDLE_AUTOSAVE_DISABLE; _qq_load_config; printf '%s' "${QQ_IDLE_AUTOSAVE_DISABLE:-0}")" = "1" ]
}

# --- SUPERSEDE: kill this session's previous idle-timer (by stored PID; verify cmdline; never pkill -f) ---
# Runs BEFORE the disable exit: a user who switches the autosave off mid-session (config file, which
# every Stop re-reads) must also stand down the waiter the PREVIOUS Stop armed, or that waiter still
# wakes the session once, up to DELAY later. Read-only on state — a disabled hook creates nothing.
# THIS SESSION's timer, not merely a live PID: the pid file goes stale whenever a timer is killed
# from outside (session exit), and a reused PID — another session's timer, a `vim idle-autosave.sh`
# — passes a cmdline check. The timer wrote the file itself, while alive, so a process holding that
# PID which STARTED no later than the file's mtime is the writer (two live processes never share a
# PID); one that started after it is a reuse and is left alone. Start time is /proc/<pid>/stat's
# starttime (clock ticks since boot) + /proc/stat's btime, whole seconds. Where it cannot be read
# nothing is signalled: the old timer stands down anyway at its next poll, when the pid file no
# longer names it.
proc_start(){ # PID -> epoch second the process started, or nothing
  local st bt tck
  st=$(sed 's/.*) //' "/proc/$1/stat" 2>/dev/null | cut -d' ' -f20)
  bt=$(sed -n 's/^btime //p' /proc/stat 2>/dev/null); tck=$(getconf CLK_TCK 2>/dev/null)
  [[ "$st" =~ ^[0-9]+$ && "$bt" =~ ^[0-9]+$ && "$tck" =~ ^[1-9][0-9]*$ ]] && echo $(( bt + st / tck ))
}
if [ -f "$pidf" ]; then
  oldpid=$(cat "$pidf" 2>/dev/null || true); pmt=$(stat -c %Y "$pidf" 2>/dev/null)
  if [[ "${oldpid:-}" =~ ^[0-9]+$ ]] && [ "$oldpid" != "$$" ] && kill -0 "$oldpid" 2>/dev/null \
     && grep -qa 'idle-autosave' "/proc/$oldpid/cmdline" 2>/dev/null; then
    ost=$(proc_start "$oldpid")
    if [ -n "$ost" ] && [[ "$pmt" =~ ^[0-9]+$ ]] && [ "$ost" -le "$pmt" ]; then
      kill "$oldpid" 2>/dev/null || true
    fi
  fi
fi

disabled_now && exit 0

mkdir -p "$STATE" 2>/dev/null || exit 0
# tidy stale per-session state. A live session rewrites its armstamp-/timer- every turn, so what
# ages past +2 days belongs to a dead session — or to one that will be RESUMED (same session_id)
# after the gap. Deleting the resumable one's baseline is safe because a missing baseline is
# recovered from the session's own transcript (recovered_baseline, below), not reset to 0.
find "$STATE" -maxdepth 1 -type f \( -name 'act-*' -o -name 'armstamp-*' -o -name 'timer-*' -o -name 'refused-*' \) -mtime +2 -delete 2>/dev/null

# put FILE VALUE — write a state file by temp + rename, so a kill mid-write leaves the previous value,
# never an empty file (an empty baseline reads as 0 and wakes the session for its whole history).
# The temp is named FILE.*, inside the same 2-day tidy pattern as FILE itself. (A multi-line
# function here closes with `}` in column 0: tests/test-shell-path-site-parity.sh reads functions so.)
put(){ local t; t=$(mktemp "$1.XXXXXX" 2>/dev/null) || return 0
  printf '%s\n' "$2" > "$t" && mv -f "$t" "$1" || rm -f "$t"
}

# --- REFUSE: a DELAY/POLL this hook cannot honour is said where the operator sees it. Exit 2 wakes
# the session with the reason, ONCE per session per reason (refused-<sid> holds the reason's
# checksum), so a bad setting never becomes a wake loop and never a silent never-fire. Nothing is
# armed. After the supersede (an armed waiter from a good setting stands down) and the disable exit.
why=$(settings_refusal)
if [ -z "$why" ] && [ $(( DELAY + POLL + MARGIN )) -gt "$TIMEOUT" ]; then
  why="QQ_IDLE_AUTOSAVE_DELAY $DELAY + QQ_IDLE_AUTOSAVE_POLL $POLL does not fit this hook entry's timeout of $TIMEOUT s (a fire needs DELAY + POLL + $MARGIN s): Claude Code would kill the timer before it fires. Re-run \`bash setup.sh --wire-claude\`, which sets the timeout to DELAY + POLL + $HEADROOM; under the plugin (timeout 3600) keep DELAY + POLL at most $(( TIMEOUT - MARGIN ))."
fi
if [ -n "$why" ]; then
  rf="$STATE/refused-$sid"; ck=$(printf '%s' "$why" | cksum | cut -d' ' -f1)
  [ "$(cat "$rf" 2>/dev/null)" = "$ck" ] && exit 0
  put "$rf" "$ck"
  cat >&2 <<MSG
The idle-checkpoint autosave is OFF for this session: it cannot honour its settings, so it will
not wake this session to checkpoint before idle compaction.

  $why

Tell the user this in one or two lines, with the fix it names (\`qq config set <KEY> <seconds>\`
for a bad value). Do nothing else, save nothing, and end the turn.
MSG
  exit 2
fi

[ -n "$tpath" ] && [ -f "$tpath" ] || exit 0

actf="$STATE/act-$sid"          # genuine-activity count as of the last fire/checkpoint
stampf="$STATE/armstamp-$sid"   # epoch of last arm (to detect checkpoints since)

# genuine user turns = user-type records that are NOT asyncRewake deliveries ("Stop hook feedback")
# and NOT slash-command scaffolding (<command-name>/<command-message>/<local-command-caveat>). The
# latter matters because a bare /clear injects such records; counting them as "new activity" made
# a cleared-then-idle session wake hourly only to decline. Commands that DO save still register
# via their qq writes -> own_checkpoint_since, so they are unaffected.
# A TOOL RESULT is not activity either: Claude Code writes each tool's result as a user-type record
# whose content is an array of `tool_result` blocks, so counting it let a woken turn that only READ
# (`qq brief`, resume_brief) and declined re-arm the wake every idle stretch. A record counts only
# when its content is a string or holds a block that is not a tool_result (a prompt sent with an
# attachment is an array with a `text` block, and is activity).
# One boolean PER RECORD (not per line): rewake content is multi-line, so a line-based grep would
# miscount it as many genuine turns. contains() tests the record's prompt parts at once.
# RECORD KIND, ONE PREDICATE: every reader below that classifies a transcript record by its content
# reads it through RECORD_KIND's parts() — the content's string, or its top-level blocks that are
# not tool_result — so text a tool QUOTED (a `cat` or `grep` of this hook prints the wake sentence,
# the wrappers and `qq update`) is never taken for a prompt, a checkpoint or a wake delivery.
# A record is a prompt when it has a part (actcount); a wake is a user record whose parts hold the
# wake text (recovered_baseline); a checkpoint is a tool_use among the parts (own_checkpoints).
# INVARIANTS.md: every-idle-autosave-transcript-reader-applies-one-record-kind-predicate.
RECORD_KIND='def parts: (.message.content // null) as $c
  | if ($c|type)=="string" then [$c]
    elif ($c|type)=="array" then [$c[] | select((.type? // "") != "tool_result")]
    else [] end;'
# actcount [UNTIL] — with an epoch, only records stamped at or before it count (a record with no
# readable timestamp does not: the recovered baseline then errs low, toward one wake more).
actcount(){ jq -r --argjson until "${1:-null}" "$RECORD_KIND"'select(.type=="user")
  | select($until == null or ((((.timestamp // "") | sub("\\.[0-9]+Z$";"Z") | fromdateiso8601?) // null) as $e | $e != null and $e <= $until))
  | parts as $p
  | ($p | length > 0)
    and (($p|tostring) | (contains("Stop hook feedback") or contains("<command-name>") or contains("<command-message>") or contains("<local-command-caveat>")) | not)' "$tpath" 2>/dev/null | grep -c '^true$'; }
mtime(){ stat -c %Y "$tpath" 2>/dev/null || echo 0; }

# own_checkpoints SINCE — the epochs of THIS SESSION's checkpoints (qq writes in ITS OWN transcript)
# stamped after SINCE, one per line; own_checkpoint_since SINCE echoes "yes" when there is one.
# MULTI-SESSION SAFE: keyed on this session's transcript, NOT the shared store journal — which every
# concurrent session writes to, spuriously rebaselining every other session's activity baseline and
# suppressing its fire. A /wrap, a manual qq finalize, or our own woken checkpoint all surface here
# as a qq-write tool_use.
# The verbs the qq CLI writes a HEAD with. tests/py/test_idle_autosave_write_verbs.py derives the
# CLI's write verbs from its dispatcher and fails when this list differs from them.
WRITE_VERBS='update essence new rewrite finalize save checkpoint compact delete rm'
own_checkpoints(){
  # WRITE = a Bash `qq <write-verb>` run in COMMAND position, an update_head MCP call (always a
  # write), or the generic qq MCP tool whose VERB (args[0], the element the CLI dispatches on) is a
  # write verb. MCP calls are matched by their structured fields, never by a grep over the
  # serialised input, so a read whose topic or query holds a write-verb word ("renewal",
  # "checkpoint-design") is a read. The tool is `mcp__<server>__<tool>` with the server named by
  # the operator (ONBOARDING.md registers `qq-search`; a plugin install namespaces it), so the tool
  # part is matched and the server part is not. Reads (qq show/brief/search/ask, show_head/
  # resume_brief/…) do NOT count — nor does a command that merely mentions a write verb in a quoted
  # arg / grep pattern / heredoc (why qq is anchored to command position, not a bare substring).
  local WV="(${WRITE_VERBS// /|})" out
  out=$(jq -r --argjson since "$1" --arg wv "$WRITE_VERBS" "$RECORD_KIND"'
    ($wv | split(" ")) as $W
    | ((.timestamp // "") | (sub("\\.[0-9]+Z$";"Z")) | fromdateiso8601?) as $e
    | select($e != null and $e > $since)
    | parts[] | objects
    | select(.type? == "tool_use")
    | (.name // "") as $n
    | if $n=="Bash" then "B\t" + (($e|tostring) + ";" + (.input.command // "") | tojson)
      elif ($n|test("^mcp__.+__update_head$")) then "M\t" + ($e|tostring)
      elif ($n|test("^mcp__.+__qq$")) and ((.input.args? | type) == "array")
           and (.input.args[0] as $v | any($W[]; . == $v)) then "M\t" + ($e|tostring)
      else empty end
  ' "$tpath" 2>/dev/null)
  # The command arrives as one JSON string per line. quote-mask.py masks quoted spans, heredoc
  # bodies and comments of the WHOLE command as bash lexes it, THEN folds newlines to ";" — folding
  # first would turn a `# don't …` comment line into a comment swallowing the next line's real
  # `qq update`. The mask is length-preserving and bash-aware (an apostrophe inside "…" is a letter;
  # a heredoc body is read to its terminator, so a mention inside one is data and a quote inside one
  # cannot mask code after it), so a qq-write inside a printf argument, a heredoc body or a
  # grep-pattern argument is removed while a real unquoted `echo x | qq update` survives. Anything
  # the mask cannot read — it cannot run (no python3), or it refuses a command whose scan is not its
  # input's length — yields no match: no rebaseline, which errs toward waking once more rather than
  # toward suppressing a wake.
  # Each command is prefixed `<epoch>;` before the mask: a separator, so the command's own start is
  # still a command position (and a leading `#` still a comment), and the match's line says when.
  # COMMAND POSITION, as bash gives it: after the start, a `|`/`;`/`&` or a `(` (subshell, `$(`),
  # then any run of words that keep the next word in command position — the reserved words
  # quote-mask.py names (_KEEPS_CMDPOS: if then do else elif while until ! { time), the prefix
  # commands sudo/env/command/exec/nohup, and `NAME=value` assignments (a quoted value is masked to
  # spaces, so `X="a b" qq` reads `X=     qq`) — then the qq binary, bare or path-qualified (`./qq`,
  # `~/bin/qq`, `/abs/qq`; the path holds no `=`, so `X=/a/qq update` is the command `update`).
  local KW='(if|then|do|else|elif|while|until|!|\{|time|sudo|env|command|exec|nohup)'
  local AS='[A-Za-z_][A-Za-z0-9_]*=[^[:space:];|&()]*'
  printf '%s\n' "$out" | sed -n 's/^B\t//p' \
    | python3 "$ENGINE/quote-mask.py" 2>/dev/null \
    | grep -E "(^|[|;&(])[[:space:]]*(($KW|$AS)[[:space:]]+)*([^[:space:];|&()<>=]*/)?qq[[:space:]]+$WV([[:space:]]|$)" \
    | sed -n 's/^\([0-9][0-9]*\);.*/\1/p'
  printf '%s\n' "$out" | sed -n 's/^M\t//p'
}
own_checkpoint_since(){ [ -n "$(own_checkpoints "$1")" ] && echo yes; }

# The words this hook's own wake message (FIRE, below) carries; a user-type record whose prompt
# parts (RECORD_KIND) hold them is the delivery of one of its wakes — a tool_result quoting them
# (a read of this file) is not. tests/test-idle-autosave-timer-settings.sh (4) builds its
# delivery records from the text a real fire writes, so a reworded message turns it red.
WAKE_MARK='You were auto-woken because this session has gone quiet'
# recovered_baseline — the activity count as of this session's last own checkpoint or own wake
# delivery, read from its transcript: what act-<sid> would hold had it not been lost (the 2-day
# tidy, a moved state dir). 0 when there is neither, as at a first arm: all activity is new.
recovered_baseline(){
  local b n
  b=$( { own_checkpoints 0
         jq -r --arg m "$WAKE_MARK" "$RECORD_KIND"'select(.type=="user") | select(parts | tostring | contains($m))
           | ((.timestamp // "") | sub("\\.[0-9]+Z$";"Z") | fromdateiso8601?) // empty' "$tpath" 2>/dev/null
       } | grep -E '^[0-9]+$' | sort -n | tail -1)
  [ -n "$b" ] || { echo 0; return; }
  n=$(actcount "$b"); [[ "$n" =~ ^[0-9]+$ ]] || n=0
  echo "$n"
}

# --- REBASELINE: if THIS SESSION saved its own work since last arm (its own fire, /wrap, or a manual
#     qq finalize — detected in this session's transcript), absorb the current activity count so we
#     don't re-checkpoint work that's already saved ---
now=$(date +%s)
if [ -f "$stampf" ] && [ -f "$actf" ]; then
  laststamp=$(cat "$stampf" 2>/dev/null || echo 0)
  [[ "$laststamp" =~ ^[0-9]+$ ]] || laststamp=0
  if [ "$(own_checkpoint_since "$laststamp")" = "yes" ]; then
    put "$actf" "$(actcount)"             # count first, then rename: a kill leaves the old baseline
  fi
else
  # first arm, or the baseline was lost (tidied after 2 days, then the session resumed): rebuild it
  # from the transcript rather than reset it to 0, which woke a resumed session for nothing new.
  put "$actf" "$(recovered_baseline)"
fi
put "$stampf" "$now"

# --- ARM: become the timer. Poll the transcript; fire after DELAY of CONTINUOUS quiet, or at the
#     DEADLINE if writes kept restarting the clock (see THE HOOK ENTRY'S TIMEOUT, at the top). ---
put "$pidf" "$$"
deadline=$(( START + TIMEOUT - MARGIN ))   # >= START + DELAY + POLL, by the fit refusal above
arml=$(wc -l < "$tpath" 2>/dev/null); [[ "$arml" =~ ^[0-9]+$ ]] || arml=0
stand_down(){ [ "$(cat "$pidf" 2>/dev/null)" = "$$" ] && rm -f "$pidf"; exit 0; }
last=$(mtime); qstart=$(date +%s)
while :; do
  nap=$(( deadline - $(date +%s) )); [ "$nap" -le "$POLL" ] || nap=$POLL
  [ "$nap" -gt 0 ] && sleep "$nap"
  [ "$(cat "$pidf" 2>/dev/null || echo)" = "$$" ] || exit 0          # superseded by a newer arm → stand down
  # switched off while armed (config file edited, no later Stop to supersede us) → stand down. Every
  # iteration, so the breaks below — the only ways to the fire — are always preceded by this check.
  disabled_now && exit 0
  m=$(mtime); nowp=$(date +%s)
  if [ "$m" != "$last" ]; then last=$m; qstart=$nowp                 # transcript moved → reset
  elif [ $(( nowp - qstart )) -ge "$DELAY" ]; then break; fi        # settled + quiet to the cache edge
  if [ "$nowp" -ge "$deadline" ]; then
    # Writes kept restarting the clock and the timeout is near. A turn begun since the arm (any
    # user-type record past the arm's last line: a prompt, a notification, a delivery) ends in a Stop
    # that re-arms, so this timer stands down; otherwise the writes were not a turn, the Stop was at
    # least DELAY ago, and this timer fires now rather than be killed undecided.
    tail -n +"$(( arml + 1 ))" "$tpath" 2>/dev/null | jq -e -n 'any(inputs; .type? == "user")' >/dev/null 2>&1 && stand_down
    break
  fi
done

# reached after DELAY of uninterrupted quiet, or at the deadline with no turn begun since the arm
cur=$(actcount); base=$(cat "$actf" 2>/dev/null || echo 0)
: "${cur:=0}"; : "${base:=0}"
put "$actf" "$cur"; rm -f "$pidf"        # rebaseline to now regardless (a woken turn adds no genuine record → no loop)

[ "$cur" -gt "$base" ] || exit 0          # no NEW genuine activity since last checkpoint → don't wake

# --- FIRE: exit 2 wakes the idle session; stderr becomes the system-reminder the session acts on ---
cat >&2 <<'MSG'
You were auto-woken because this session has gone quiet and its prompt cache is about to expire —
a chance to preserve synthesis cheaply while your context is still warm. Do a LIGHT checkpoint ONLY:

- If this session holds a reasoning thread, decision-state, or open loops worth keeping, capture
  the current synthesis to the right quintessence HEAD via `qq update` / `qq finalize` (create it
  with `qq new` if needed) — concise: just what a future session would need to resume.
- If nothing is worth saving, do nothing.

Do NOT begin or continue substantive work. Use only `qq`. Then end the turn.
MSG
exit 2
