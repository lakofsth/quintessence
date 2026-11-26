#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
# qq-config.sh — shared per-install config loader. SOURCED by every bash entry point (qq-lib.sh
# and the standalone hook/audit scripts) so an install is DEFINED in one durable file, not
# reconstructed from the ambient shell environment each run (which plugin hooks can't rely on).
#
# Format: a dotenv KEY=value file. Search order:  $QQ_CONFIG  →  ${XDG_CONFIG_HOME:-~/.config}/quintessence/config
# (a leading ~ or ~/ in either is expanded against $HOME, as the python Config does — _qq_untilde).
# Precedence: environment variable > config file > each script's built-in default. (The file never
# replaces a value already in the environment; it only fills in what the environment didn't set.
# One rewrite IS made in place, to env and file values alike, after loading: _qq_untilde_path_keys
# below expands a leading `~` / `~/` of every path key against $HOME, and re-joins a csvpath key
# holding a `~` member by member, trimmed, empties dropped. The meaning is Config.get's own; the
# bytes a child process inherits are the resolved ones, not the ones the user wrote.)
# The file is PARSED line-by-line, never `source`d — so a config file can't execute arbitrary code.

# A leading `~` or `~/` expanded against $HOME, exactly as quintessence/config.py's
# _bootstrap_config_path (`_tilde`) and _expanduser do; anything else is printed as given. A path
# that reaches a hook UNEXPANDED (a settings.json "env" value, a systemd Environment= line: neither
# expands `~`) was otherwise read as ./~/... under the hook's cwd, so `qq config set` (python)
# wrote $HOME/... and reported success while every bash entry point read no file at all.
# INVARIANTS.md: the-shell-and-python-loaders-name-the-same-config-file.
_qq_untilde() {   # PATH
  case "$1" in
    "~")   printf '%s' "$HOME" ;;
    "~/"*) printf '%s' "${HOME%/}/${1#\~/}" ;;
    *)     printf '%s' "$1" ;;
  esac
}

_qq_config_file() {
  if [ -n "${QQ_CONFIG:-}" ]; then _qq_untilde "$QQ_CONFIG"; return 0; fi
  _qq_untilde "${XDG_CONFIG_HOME:-$HOME/.config}/quintessence/config"
}

# _qq_pystrip VAR — trim, in place, exactly the characters python's str.strip() trims from the
# ends of VAR's value: \t \n \v \f \r, space, \x1c-\x1f, and (as UTF-8) U+0085, U+00A0, U+1680,
# U+2000-U+200A, U+2028, U+2029, U+202F, U+205F, U+3000. It works on bytes, under LC_ALL=C, so
# the answer does not depend on the caller's locale. `[[:space:]]` is a smaller set, and a
# locale-dependent one: the difference let `qq config set QQ_LOCK_WAIT $'5\x1c'` (or 5 and a
# U+00A0) store a value python read as 5 and every bash reader refused (reviews of 19bdb34).
# Shared by the dotenv parse below, the csvpath split and _qq_int_key's "surrounding whitespace"
# reason. tests/py/test_config_parity.py pins the set against str.strip() itself.
_qq_pystrip() {   # VAR
  local LC_ALL=C __qq_s="${!1}" __qq_n
  while :; do
    case "$__qq_s" in
      [$' \t\n\v\f\r\x1c\x1d\x1e\x1f']*) __qq_n=1 ;;
      $'\xc2\x85'*|$'\xc2\xa0'*) __qq_n=2 ;;
      $'\xe1\x9a\x80'*|$'\xe2\x81\x9f'*|$'\xe3\x80\x80'*) __qq_n=3 ;;
      $'\xe2\x80'[$'\x80\x81\x82\x83\x84\x85\x86\x87\x88\x89\x8a\xa8\xa9\xaf']*) __qq_n=3 ;;
      *) break ;;
    esac
    __qq_s="${__qq_s:__qq_n}"
  done
  while :; do
    case "$__qq_s" in
      *[$' \t\n\v\f\r\x1c\x1d\x1e\x1f']) __qq_n=1 ;;
      *$'\xc2\x85'|*$'\xc2\xa0') __qq_n=2 ;;
      *$'\xe1\x9a\x80'|*$'\xe2\x81\x9f'|*$'\xe3\x80\x80') __qq_n=3 ;;
      *$'\xe2\x80'[$'\x80\x81\x82\x83\x84\x85\x86\x87\x88\x89\x8a\xa8\xa9\xaf']) __qq_n=3 ;;
      *) break ;;
    esac
    __qq_s="${__qq_s:0:${#__qq_s}-__qq_n}"
  done
  printf -v "$1" '%s' "$__qq_s"
}

# _qq_config_pairs FILE — the file's accepted lines as KEY=VALUE, one per line, in file order: the
# one dotenv parse, shared by the loader and _qq_file_value (a line-based file cannot put a newline
# in a value, so the output is unambiguous).
_qq_config_pairs() {   # FILE
  local line key val
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in ''|'#'*) continue ;; esac      # skip blank + comment lines
    case "$line" in *=*) ;; *) continue ;; esac     # must be KEY=VALUE
    key="${line%%=*}"; val="${line#*=}"
    # trim surrounding whitespace (incl. a trailing CR from CRLF files) from BOTH, in python's
    # str.strip() set (_qq_pystrip): it must match Config._parse_dotenv byte-for-byte, else the
    # bash CLIs and the python readers resolve a key (e.g. QUINTESSENCE_DIR) to different values.
    _qq_pystrip key; _qq_pystrip val
    # key must be a valid identifier — skip a malformed key, never silently mangle it
    case "$key" in ''|[0-9]*|*[!A-Za-z0-9_]*) continue ;; esac
    # and one of OURS: only QQ_*, QUINTESSENCE_DIR and XDG_* are exported (the python parser,
    # Config._parse_dotenv, keeps the same allowlist — parity). Every hook execs python and
    # bash with this environment, so exporting any identifier the file held reached PYTHONPATH,
    # BASH_ENV, LD_PRELOAD, PATH (posture review 2026-10-08, M2) — the comment above about a
    # config file not executing code was true of this loader and false of what it exported.
    # INVARIANTS.md: config-set-writes-one-line-of-one-registered-shape.
    case "$key" in QQ_*|QUINTESSENCE_DIR|XDG_*) ;; *) continue ;; esac
    case "$val" in                                   # strip one layer of surrounding quotes
      \"*\") val="${val#\"}"; val="${val%\"}" ;;
      \'*\') val="${val#\'}"; val="${val%\'}" ;;
    esac
    printf '%s=%s\n' "$key" "$val"
  done < "$1"
  return 0
}

# _qq_file_value KEY — the config file's value for KEY (its FIRST line wins, as the loader and
# Config._parse_dotenv take it); status 1 when the file does not set it.
_qq_file_value() {   # KEY
  local f kv found="" val=""
  f="$(_qq_config_file)"
  [ -r "$f" ] || return 1
  # Read the parse to its end even after the match. Stopping at the match closes the pipe under
  # _qq_config_pairs while it is still writing, and where SIGPIPE is ignored (a systemd unit, a
  # python parent) its printf then says "write error: Broken pipe" on stderr for every line left,
  # ahead of the refusal line a caller captured. INVARIANTS.md:
  # a-shell-read-of-the-config-file-is-the-same-with-sigpipe-ignored.
  while IFS= read -r kv; do
    if [ -z "$found" ] && [ "${kv%%=*}" = "$1" ]; then val="${kv#*=}"; found=1; fi
  done < <(_qq_config_pairs "$f")
  [ -n "$found" ] || return 1
  printf '%s' "$val"
}

_qq_load_config() {
  local f kv key val
  f="$(_qq_config_file)"
  [ -r "$f" ] || return 0
  while IFS= read -r kv; do
    key="${kv%%=*}"; val="${kv#*=}"
    if [ -z "${!key+x}" ]; then                         # env wins: set only if not already set
      export "$key=$val"
      _QQ_FROM_FILE="$_QQ_FROM_FILE $key "              # provenance, for a refusal's layer
    fi
  done < <(_qq_config_pairs "$f")
  return 0                                            # never let a sourcing script's set -e trip on us
}

# The keys this loader (or a parent shell's) exported FROM the file. Exported, because a child —
# a hook running `qq`, a script sourcing this file again — sees those keys as environment, and its
# refusal named "the environment" for a value only the file holds (review 20261123T094301Z-
# 10ca4ff3). A reader names the file only while the value is still the file's own (_qq_int_key
# here, Config._refusal_source in python): a caller's `KEY=5 child` over it is the environment's.
# Attribution only — no reader resolves a value differently because of it.
export _QQ_FROM_FILE="${_QQ_FROM_FILE:-}"
_qq_load_config

# _qq_key_layer KEY — the layer that supplied KEY's current value, in config.py's words: the config
# file while the value is still the file's own bytes, otherwise the environment. _qq_int_key's
# refusals name it, and so does a hook's own range check on a value _qq_int_key accepted
# (idle-autosave.sh), so both say the same layer for the same key.
_qq_key_layer() {   # KEY
  case "$_QQ_FROM_FILE" in
    *" $1 "*) if [ "$(_qq_file_value "$1")" = "${!1-}" ]; then
                printf 'the config file %s' "$(_qq_config_file)"; return 0
              fi ;;
  esac
  printf 'the environment'
}

# _qq_shown VALUE — VALUE as python's refusal shows it (config.py's _coerce_number): repr(VALUE)
# up to 40 characters, else the repr of its first 20 and its length. repr escapes what a terminal
# would act on or hide (ESC, CR, a newline, \x1c, U+00A0), so the refusal stays one line and shows
# the character that is wrong; printed raw, `5\x1c` read as a valid-looking '5' (reviews of
# 19bdb34). Printable ASCII with no quote or backslash is spelled the same by both and is written
# here; anything else is handed to python itself, so the two readers show one value one way.
# Without a python3, a byte outside printable ASCII, the backslash and the quote are written \xhh.
_qq_shown() {   # VALUE
  local LC_ALL=C v="$1" py out="" i c
  case "$v" in
    *[![:print:]]*|*\'*|*\\*) ;;
    *) if [ "${#v}" -le 40 ]; then printf "'%s'" "$v"
       else printf "'%s'... (%s characters)" "${v:0:20}" "${#v}"; fi
       return 0 ;;
  esac
  py="$(command -v python3 2>/dev/null)"
  if [ -n "$py" ] && "$py" -I -c 'import sys
r = sys.argv[1]
sys.stdout.write(repr(r) if len(r) <= 40 else f"{r[:20]!r}... ({len(r)} characters)")' "$v" 2>/dev/null
  then
    return 0
  fi
  for (( i = 0; i < ${#v}; i++ )); do
    c="${v:i:1}"
    case "$c" in
      \'|\\|[![:print:]]) out+="$(printf '\\x%02x' "'$c")" ;;
      *) out+="$c" ;;
    esac
  done
  printf "'%s'" "$out"
}

# _qq_key_shown KEY — KEY's value as set, spelled by _qq_shown: what a hook's own range check on a
# number _qq_int_key accepted shows (idle-autosave.sh), so the line quotes the bytes the operator
# wrote (`'000'`) and not the number read from them (`'0'`).
_qq_key_shown() {   # KEY
  _qq_shown "${!1-}"
}

# _qq_int_key KEY DEFAULT — print KEY's value as python's Config.get reads an UNSIGNED int key, or
# refuse it the same way: one stderr line naming the key, the value, the layer that supplied it
# and the reason, and status 3 (config.CONFIG_REFUSED_EXIT). Unset prints DEFAULT, which each
# call site keeps equal to the KEYS registry default (pinned). Set-but-empty is refused, as python
# refuses it. The grammar is quintessence/config.py's _UNSIGNED_GRAMMAR["int"] — ASCII digits
# only, no sign, no '_', no padding — and the reasons are _number_refusal_reason's, in its order;
# a digit string longer than python's int-string limit is refused too. Before this, bash passed
# the raw text to `flock -w`, which takes `+7` and ` 5`, so bash writers took the lock python
# writers refused (config-grammar series, item d0b955d-7). Every shell read of a numeric key goes through here
# (tests/py/test_config_refusal_surfaces.py walks every tracked shell file for a raw one).
# INVARIANTS.md: a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only.
_qq_int_key() {   # KEY DEFAULT
  local key="$1" v reason layer body limit stripped LC_ALL=C
  if [ -z "${!key+x}" ]; then printf '%s' "$2"; return 0; fi
  v="${!key}"
  limit="${PYTHONINTMAXSTRDIGITS:-4300}"
  case "$v" in
    *[!0123456789]*|'') ;;
    *)
      if [ "$limit" = 0 ] || [ "${#v}" -le "$limit" ]; then
        v="${v#"${v%%[!0]*}"}"; printf '%s' "${v:-0}"; return 0
      fi
      reason="${#v} digits is over Python's limit for an integer string" ;;
  esac
  if [ -z "${reason:-}" ]; then
    body="${v#-}"
    if [ -z "$v" ]; then reason="empty value"
    elif stripped="$v" && _qq_pystrip stripped && [ "$v" != "$stripped" ]; then
      reason="surrounding whitespace not accepted"
    elif [[ "$v" == *[!$'\x01'-$'\x7f']* ]]; then
      reason="non-ASCII characters not accepted (digits must be ASCII 0-9)"
    elif [[ "$v" == *_* ]]; then reason="'_' digit separators not accepted"
    elif [[ "$v" == +* ]]; then reason="a leading '+' not accepted"
    else
      case "$(printf '%s' "$body" | tr '[:upper:]' '[:lower:]')" in
        nan|inf|infinity) reason="not a finite number" ;;
      esac
      if [ -z "${reason:-}" ]; then
        if [[ "$v" == -* ]] && [[ "$body" =~ ^[0-9]+$ ]]; then
          reason="negative not allowed for this key"
        elif [[ "$body" =~ ^([0-9]+(\.[0-9]*)?|\.[0-9]+)([eE][-+]?[0-9]+)?$ ]]; then
          reason="not a whole number"
        else
          reason="not a number in the accepted form"
        fi
      fi
    fi
  fi
  layer="$(_qq_key_layer "$key")"
  printf "qq: config value refused: %s: %s from %s: %s (want ASCII digits 0-9)\n" \
    "$key" "$(_qq_shown "$v")" "$layer" "$reason" >&2
  return 3
}

# Every PATH-typed key, normalised once, here, for every script that sources this file: a leading
# `~` or `~/` expanded against $HOME (_qq_untilde), as quintessence/config.py's Config.get_path does
# — and, for a `csvpath` key, member by member, as Config.get does. Before this, bash read these raw:
# `QUINTESSENCE_DIR=~/notes` (which `qq config set` writes and reports success for, and which a
# settings.json "env" or systemd Environment= value carries unexpanded) was $HOME/notes to python
# and ./~/notes under the hook's cwd to qq-lib.sh's QDIR, memory-commit.sh and every QQ_STATE_DIR
# reader, so writes, locks and state landed apart from the store the user reads. Done in place, in
# both layers (env and file), so a child process sees the value python would have resolved anyway.
# The lists are the KEYS registry's `path` / `csvpath` keys plus the XDG bases config.py expands into
# a path default; tests/py/test_path_key_tilde_parity.py fails when they drift from the registry.
# `~user` is left literal (python defers it to the stdlib, which expands only a user that exists).
# INVARIANTS.md: every-shell-site-of-a-path-key-names-the-path-config-resolves.
_QQ_PATH_KEYS=(QUINTESSENCE_DIR QQ_MEMDIR QQ_STATE_DIR QQ_CONFIG QQ_KB_ROOT QQ_CORPUS_CONFIG
  QQ_CACHE QQ_REDACT_FILE QQ_REMOTE_DENY_FILE QQ_IDLE_AUTOSAVE_STATE QQ_MODEL_TRANSCRIPT
  QQ_XREF_CONTENT QQ_XREF_WAVEOFFS QQ_RECONCILE_REGISTRY QQ_RECONCILE_SNAPSHOT QQ_DOCDIR
  QQ_CONTRACT_EXTRA QQ_RECALL_PRIME QQ_QUINTESSENCE_EXTRA QQ_WRAP_DOCS QQ_WRAP_EXTRA
  XDG_STATE_HOME XDG_CONFIG_HOME)
_QQ_CSVPATH_KEYS=(QQ_PROJECT_STORES QQ_BIND_EXCLUDE_ROOTS)

_qq_untilde_path_keys() {
  local key m out
  local -a members
  for key in "${_QQ_PATH_KEYS[@]}"; do
    [ -n "${!key+x}" ] || continue
    case "${!key}" in "~"|"~/"*) printf -v "$key" '%s' "$(_qq_untilde "${!key}")" ;; esac
  done
  for key in "${_QQ_CSVPATH_KEYS[@]}"; do
    [ -n "${!key+x}" ] || continue
    case "${!key}" in *"~"*) ;; *) continue ;; esac
    IFS=, read -r -a members <<< "${!key}"
    out=""
    for m in "${members[@]}"; do      # trimmed and empties dropped, as Config.get splits a csvpath
      _qq_pystrip m
      [ -n "$m" ] || continue
      out="${out:+$out,}$(_qq_untilde "$m")"
    done
    printf -v "$key" '%s' "$out"
  done
  return 0
}

_qq_untilde_path_keys
