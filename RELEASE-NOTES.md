<!-- SPDX-License-Identifier: AGPL-3.0-or-later
     Copyright (C) 2026 Thomas Lakofski -->

# Release notes

Changes that ask something of you, newest first. Everything else is in the commit log; this file
is for the things you would want to know before or just after pulling. Each section is dated by
the day it reached `main`. From 0.16.0 on, a release also carries a version and a `vX.Y.Z` tag.

## 0.17.1 — 2026-11-27 — an idle session is woken even after reading the hook, and a suite that runs where CI runs it

### What changed

- **The idle-autosave hook no longer mistakes a quoted wake for a real one.** When a session
  first arms, the hook looks back through the transcript for its last wake delivery, and it took
  any user-type record holding the wake sentence for one. A tool result is a user-type record, so
  a session whose first turn read `idle-autosave.sh` or its tests (a `cat`, a `grep`) armed as if
  it had just been woken, and was never woken to checkpoint. Every transcript reader in the hook
  now reads record content through one predicate that skips tool results. Real deliveries and
  checkpoints still recover the baseline as before.
- **The test suite runs under plain `unittest`, where `tests/run.sh` and CI run it.** One module
  added in 0.17.0 imported pytest. On a python without pytest that was an import error, which
  turned 0.17.0's CI red. Where pytest was installed, the module imported but ran no tests, because
  they were module-level functions `unittest` does not collect. Its tests are now `TestCase`
  methods, and a new check refuses any `tests/py` module that imports pytest or holds tests
  `unittest` would not collect.
- **One idle-autosave waiter check no longer depends on a fast runner.** It held a setting for a
  single poll interval, and a slow runner could miss that poll. It now holds it for three.

### What it asks of you

Nothing. Pull, or update the plugin.

## 0.17.0 — 2026-11-26 — `qq search` in under a second, store files closed to other accounts, config refusals that say why

### What changed

- **`qq search` reads a binary vector store, in under a second.** The embedding cache was one JSON object of every vector
  (`embeddings.<identity>.json`, 750 MB on a 35,000-chunk corpus), parsed twice and scored in pure
  Python on every `qq search`: 14 to 49 seconds a call. It is now `embeddings.<identity>.vec`
  beside it, a float32 matrix that is memory-mapped rather than parsed, about a fifth of the size.
  Measured on that corpus, a warm `qq search` went from 14.3 s to 0.7 s.
- **A search writes the cache only when something changed**: a chunk embedded, or a vector
  reaped. Before, every search rewrote the orphan-ages sidecar, and a search that followed a
  concurrent build, or whose new vectors a checkpoint had already saved, rewrote the whole cache.
- **numpy is optional, and makes it fast.** With numpy importable, `qq search` scores the store
  with one matrix-vector product. Without it, the core stays stdlib-only, as before: the store is
  read through `mmap`, and scored by the same pure-Python cosine, with the same ranking (3.5 s on
  that corpus).
- **Store files are closed to other accounts.** Every HEAD, `INDEX.md` and journal write now sets
  the file's mode before its first byte: no store file is readable by other accounts, and a
  topic on the `QQ_REDACT_FILE` list (its HEAD and its journal snapshots), `.git` and the write
  lock are owner-only (0600). Before, a write kept whatever mode the file had and the umask gave,
  so under a umask of 0002 another local account could read every HEAD, and a withheld topic's
  text out of `.git/objects`. `qq init` now sets `core.sharedRepository=0600` (unless already
  set) and installs its hooks at 0700. The new verb **`qq modes`** lists every store file whose
  mode breaks the rule and exits 1 if there is any.
- **A configuration value qq refuses is refused everywhere, with the reason.** Each numeric key
  has one stated grammar (ASCII decimal; a `-` only on the keys whose reader gives a negative a
  meaning, marked in CONFIG.md). A refused value is named with its key, the layer it came from
  (the environment, the config file, the default) and what is wrong with it. `qq config set`
  refuses it and writes nothing (exit 2). `qq doctor` lists it under Config and exits 1. Any
  other verb that reads it prints one line on stderr and exits 3, where before it could raise a
  traceback or, in a few places, quietly read it as "skipped". The shell helpers read numeric
  keys with the same grammar as python.
- **A HEAD you cannot read is reported, not raised.** `brief`, `show`, `menu`, `digest`,
  `check`, `findings` and `compact` say the HEAD "exists but is not readable by this user"
  (distinct from "no HEAD for"), and the write verbs refuse it the same way, without a
  traceback.
- **The idle-checkpoint hook wakes only for new work, and refuses settings it cannot honour.**
  A turn that only read tool results is no longer activity, so a woken session that declines
  is not woken again; every checkpoint form (CLI, MCP, a path-qualified or prefixed `qq`) counts
  as one. The hook entry now passes its own timeout (`--timeout 3600`), and a
  `QQ_IDLE_AUTOSAVE_DELAY` + `QQ_IDLE_AUTOSAVE_POLL` that the timeout cannot hold, or a POLL of
  0, is refused aloud at the Stop, once per session, rather than never firing.
- **`qq doctor` checks the URL-keyed ask entries.** A `QQ_ASK_SLOTS` or `QQ_ASK_BUDGETS` entry whose
  url is not exactly an endpoint `qq ask` calls (a trailing `/`, `localhost` for `127.0.0.1`) was silently
  ignored, leaving that endpoint on the default. Doctor now names each such entry and the endpoint
  it likely meant, or reports a malformed url; matching and routing are unchanged.
- **The recall hook says when a config value stops it.** If `qq search` refuses a config value
  (exit 3), the auto-recall hook tells the session once, in its additional context, instead of
  recalling nothing in silence. Other failures stay silent, as before.
- **`qq ask`'s step-down reports what it saw.** "Every rung failed" names every endpoint and its
  cause, the timeout note appears only after a timeout, an answer from a later endpoint says
  which earlier ones it stepped past (also in `--json`, as `rung_failures`), and a duplicated
  `QQ_ASK_ENDPOINTS` entry is tried once.
- **The stop-hook check records a check that could not run.** If `qq check --write` fails, the
  Stop hook writes a `[T1 check-failed]` pending finding naming the cause, and the next check that
  completes clears it. `qq check --write` with no git identity now prints the error, not a
  traceback.
- **ASSURANCE.md no longer states test or suite counts.** Run the gates to see them; the
  count tool is removed.
### What it asks of you

- Nothing, to keep working. The first search after you pull converts your JSON cache to the new
  store once, with no re-embedding: a few seconds, and a line on stderr naming both files. The
  JSON file is left where it was, because a qq from before this change may still be reading it.
  The cache directory's sweep removes it once `QQ_CACHE_GC_DAYS` pass without a write. Delete it
  sooner if you want the space back and nothing older runs.
- For the speed, install numpy for the python3 that runs qq (`python3 -m pip install numpy`, or
  your distribution's `python3-numpy`).
- Anything that copies the cache by name, such as a sandbox or an eval launcher, should copy
  `SearchIndex(Config()).cache_path`, which now names the `.vec` file.
- **Run `qq modes` once on an existing store.** New writes get the right mode, but a file nobody
  has written since keeps the mode it had. `qq modes` lists each one; tighten them with `chmod`
  (`o-rwx` for every file, `go-rwx` under `.git` and for a withheld topic), and run
  `git config core.sharedRepository 0600` in the store so git's own writes follow. A store made
  by this `qq init` starts that way.
- **Run `qq doctor` after you pull.** A config value the old readers took but that breaks its
  key's stated grammar (a leading `+`, a `_` digit separator, padding, a negative on an unsigned
  key) now stops the verbs that read it with exit 3. `qq doctor` lists every such value with its
  key and layer; fix it with `qq config set`.
- If you wired the hooks by hand (`setup.sh --wire-claude`) rather than through the plugin,
  re-run `setup.sh --wire-claude` so the idle-checkpoint entry passes `--timeout`. A timeout you
  set higher is kept. Under the plugin, `QQ_IDLE_AUTOSAVE_DELAY` + `QQ_IDLE_AUTOSAVE_POLL` must
  stay at or below 3540 seconds.
- If you installed through the plugin marketplace, update the plugin and check that it reports
  `0.17.0`.

## 0.16.0 — 2026-11-06 — a plugin version that moves, release tags, contract v4

### What changed

- **The plugin manifest carries a real version.** `.claude-plugin/plugin.json` and
  `marketplace.json` said `0.1.0` through every release before this one; they now say `0.16.0`
  and move with each release.
- **Releases are tagged.** This one is `v0.16.0`. SECURITY.md's supported version is the latest
  tag.
- **`CONTRACT.md` is `qq-contract v4`.** It now says that under an agent harness `qq update` and
  `qq new` stamp the writing model and session into the update-line, so a session should not type
  that marker itself. `qq doctor` compares the header with the version `qq` expects.
- **The documentation caught up with the last several releases:** the MCP passthrough's verb
  allowlist, project-store discovery that ignores a `.quintessence/` this install did not make,
  every `setup.sh` override, the idle-autosave hook's wake and its switch, where each write verb
  takes its text from, and `qq ask`'s step-down to later endpoints.

### What it asks of you

- If you installed through the plugin marketplace, update the plugin and check that it reports
  `0.16.0`; an install that decides on the version alone may not have taken earlier releases.
- If you inject a copy of `CONTRACT.md` from somewhere other than this checkout, re-sync it:
  `qq doctor` reports `CONTRACT.md v3 ≠ qq expects v4` until you do.

## 2026-11-05 — config paths resolve the same in the shell scripts and in `qq`

### What changed

- **`~` in a config path now means your home in the shell scripts too.** Every hook and script that
  reads a path key (`QUINTESSENCE_DIR`, `QQ_STATE_DIR`, `QQ_CONFIG`, `XDG_CONFIG_HOME` and the
  rest; CONFIG.md marks them) expands a leading `~` or `~/` against `$HOME`, as `qq` itself always
  did, and in each member of a comma-separated path list. Before, a value that reached a hook
  unexpanded — from `qq config set`, a settings.json `"env"` block or a systemd `Environment=`
  line, none of which expand `~` — named `./~/…` under the hook's working directory, so hooks read
  and wrote somewhere other than the store `qq` used. `~user` is still left as written.
- **`setup.sh` reads your config file before choosing the store.** A store or memory directory set
  with `qq config set QUINTESSENCE_DIR …` (or `QQ_MEMDIR`) is now what a re-run of the installer
  initialises and wires. Before, a re-run looked only at the environment, created an empty store
  at `~/quintessence`, and pointed the engines at it.
- **An empty `QQ_REDACT_FILE` turns redaction off in the shell scripts too.** CONFIG.md has always
  said "Empty or absent means the filtering is off", and `qq` honoured it; the shell side read an
  empty value as unset and kept withholding the topics in the default list.
- **Every Python entry point now exits 141, quietly, when the reader of its output closes early**
  (`qq menu | head -1`, say), on Python 3.14 as on 3.13, including `refs-resolve.py`, which used
  to exit 0 always; its own caller, `memory-commit.sh`, discards its output.
- **Empty text given as an argument is refused.** `qq update`, `qq essence` and `qq new` exit 2
  and write nothing when the text argument is empty or only whitespace.
- **The idle-autosave switch reaches a timer already armed.** Setting
  `QQ_IDLE_AUTOSAVE_DISABLE=1` in the config file now also stands down the timer an earlier turn
  armed (it re-reads the setting on every poll), so the session is not woken one last time.

### What it asks of you

- If you set a path with a literal `~` and things worked anyway, something was compensating —
  most often a store at `./~/…` under a hook's working directory. Look for a directory literally
  named `~` there; anything written into it since belongs in your real store.
- If you moved your store with `qq config set` and later re-ran `setup.sh`, check for an empty
  `~/quintessence` the installer may have created, and re-run `bash setup.sh` so it wires the
  store your config names.
- If you set `QQ_REDACT_FILE=` (empty) expecting the default list to keep applying, it no longer
  does: point it at the list explicitly.
- A script that passes `qq update`/`qq essence`/`qq new` a possibly-empty variable now gets exit 2
  and nothing is written; check the value before calling.

## 2026-10-24 — `qq digest` orders same-day HEADs the same on every host

### What changed

- **`qq digest` lists same-day HEADs in topic-name order** on every host. Before, ties were broken
  by the system `sort`, which differs by locale and between GNU and uutils coreutils.

### What it asks of you

- If anything reads `qq digest` output positionally, same-day entries may now come in a
  different order.

## 2026-10-23 — idle-checkpoint autosave hook

### What changed

A new async Stop hook, `idle-autosave.sh`, wakes a session that has gone quiet so it can capture its
synthesis into a HEAD while its context is still in view and the prompt cache is still warm — before
Claude Code's idle compaction (lossy) and the cache edge. It fires only after
`QQ_IDLE_AUTOSAVE_DELAY` seconds (default 3000) of continuous transcript quiet, only when the
session had genuine new activity since its last checkpoint, and never on its own wake. See
[INSTALL.md](INSTALL.md#idle-checkpoint-autosave).

### What it asks of you

- **Plugin installs get it automatically** (a seventh bundled hook). It is silent unless it fires;
  when it does, the session sees a short "auto-woken" instruction and is told to checkpoint lightly
  or do nothing. Set `QQ_IDLE_AUTOSAVE_DISABLE=1` to turn it off.
- **Option B installs:** re-run `bash setup.sh --wire-claude`; it now manages five hooks and adds
  this one with `async`, `asyncRewake`, `timeout` 3600 and `rewakeMessage`. The timeout must stay
  above the delay. If you wired a hand-written copy, the installer repoints it and adds any of
  those fields it lacks, keeping the rest of your entry.
- Four new config keys (`QQ_IDLE_AUTOSAVE_DELAY/POLL/STATE/DISABLE`, see CONFIG.md). The state
  directory defaults to `$QQ_STATE_DIR/idle-autosave`.
- Needs `jq` (and `python3` for the quoted-mention check). Without `jq` the hook exits silently.
- Do not raise the delay toward 3600: idle compaction fires at 54–55 minutes of quiet and its
  transcript write resets the hook's clock.

## 2026-10-23 — `qq ask` endpoints, stricter text channels, installer paths

### What changed

- **`qq ask` endpoints.** `QQ_ASK_ENDPOINTS` are tried in the order written, and an endpoint that
  passes its probe but then fails to complete (a timeout, a context overflow, an empty answer)
  now steps down to the next one instead of ending the ask. Two new per-endpoint keys, both
  `url=value` lists: `QQ_ASK_MODELS` names the model for a server that selects by name (ollama),
  and `QQ_ASK_SLOTS` pins a slot on a resident multi-slot llama-server shared with other clients.
  An endpoint with a named model passes its probe only if it actually lists that model.
- **Text is landed or refused, never dropped.** `qq new` with no text argument and data waiting
  on stdin exits 2 instead of creating the HEAD with a placeholder essence; `qq new` and
  `qq essence` read their text from arguments only. `qq rewrite` given text as an argument exits 2;
  its text comes on stdin. `qq update` with both takes the argument and does not read stdin.
- **Installer path overrides.** `setup.sh` expands a leading `~` or `~/` in `BIN_DIR`,
  `QUINTESSENCE_DIR`, `QQ_MEMDIR`, `SKILLS_DIR` and `CLAUDE_SETTINGS`; a quoted `~` used to build
  a literal `./~` directory under the working directory. `~user` is refused, naming the variable.

### What it asks of you

- An `ask` rung naming a model its server has not pulled now fails its probe and is skipped,
  where it used to pass the probe and fail every completion. `qq doctor` names the endpoint
  `ask` will use; each answer ends with the one that answered.
- Scripts that pipe text into `qq new`, or pass `qq rewrite` its text as an argument, now get
  exit 2: pass `qq new` its text as an argument and pipe `qq rewrite` its text.

## 2026-08-10 — update-lines say which agent wrote them

### What changed

`qq update` and `qq new` now put the writing session's identity into the update-line they compose,
between the timestamp and your text:

    > updated: 2026-08-09T06:42:13Z [claude-opus-5, session abcd1234] what changed and why

The model is read from that session's own transcript and the id from the harness environment.
Nothing is typed, which is the point: a marker an agent writes by hand is a claim, and the field a
model is least reliable about is its own identifier.

**Off-harness nothing is inserted.** With no agent session in the environment — a human at a
terminal, cron, a script — the line is byte-for-byte what it always was. There is no setting to
turn this on or off; the presence of an agent is the switch.

### What it asks of you

- **Stop typing `[Opus 5, ...]` markers into update-lines** if that was your convention; you will
  get two. Existing lines are untouched — nothing rewrites history.
- If you assert on update-line text in your own tooling, note that the marker sits *after* the
  timestamp. The stamp still leads the line, so anything keyed on it (the refs view's join, the
  digest's age ranking) is unaffected.
- If your test suite runs under an agent session and pins update-line bytes, neutralize
  `CLAUDE_CODE_SESSION_ID` for the run, or the same suite gives different answers depending on who
  invoked it. This package's own harness does exactly that (`tests/run.sh`).

A commit can carry the same identity as a git trailer, which lets a line's attribution be
cross-checked with `git log --format='%(trailers:key=Agent,valueonly=true)'` — but that needs a
`prepare-commit-msg` hook, and **no such hook ships with this package**. Without one, expect no
trailer and read the line on its own. Note also that where a subagent makes the write, the two can
legitimately disagree: the update-line names the subagent's model, while a trailer written by a
parent-session hook names the parent's.

## 2026-08-05 — the crash-litter sweep no longer touches a bare `<target>.tmp`

**If you cloned on or around 2026-08-02, read the last section — you may have one file to look
at.**

### What changed

Every whole-file write in this package goes through one atomic primitive
(`quintessence/atomicio.py`): write a sibling temp, then rename it over the target, so a reader
sees the whole old file or the whole new one and never a half-written one. Because the temp name
is unique, a process killed mid-write leaves a new temp behind each time rather than reusing one
path — so after each successful write the primitive sweeps its target's directory and removes
stale temps.

That sweep used to recognise **two** names beside a target:

- `<target>.tmp.<12 lowercase hex, at least one of them a letter>` — the name this package
  generates, and
- `<target>.tmp` — the name the *older*, pre-atomicio idiom left behind.

The second is gone. The sweep now removes only names the current writer can actually produce. A
bare `<target>.tmp` is left alone by this sweep, wherever it is and however old it is. `setup.sh`
open-codes the same sweep for `~/.claude/settings.json` and changed with it, so a bare
`settings.json.tmp` survives there too.

**One directory has a policy of its own, and it moved the other way in this same release.** The
embedding cache's directory is swept by age: a file in it older than `QQ_CACHE_GC_DAYS` (60 days
by default) is removed, barring a `.lock`, a temp of the current write, and the cache files this
install is using. A bare `<target>.tmp` there used to be *skipped outright* by that sweep, which
exempted it from the age policy permanently — it is no longer skipped, so a
`~/.cache/qq-search/config.tmp` you left there goes once it is 60 days old, like anything else in
that directory. Set `QQ_CACHE_GC_DAYS=0` to disable the sweep entirely. Nowhere else in qq
deletes that spelling at any age. `CONFIG.md`'s `QQ_CACHE_GC_DAYS` entry states the rule in full.

### Why

Because the rule could only ever delete a file this package did not write. Today's writer never
produces a bare `<target>.tmp`, so every file that rule could match came from somewhere else —
the old idiom, another tool, or you. And nothing in the name tells those apart: an operator who
keeps a backup with `cp config config.tmp` beside `~/.config/quintessence/config` — which
`qq config set` writes atomically — lost it on the next such write an hour or more later. That
was reproduced end to end before the rule was removed.

It was a real fix for a real problem: a pre-atomicio install whose write was interrupted does
hold litter by that name, in a state directory nothing else sweeps. But a permanent
file-deleting behaviour is the wrong price for a one-time migration. The migration is now a
script you run once, yourself, that shows you the list first.

### What a pre-atomicio install might be holding

The 2026-08-02 publication predates `atomicio`. On that code every durable write was hand-rolled
as *write `<path>.tmp`, rename it over `<path>`* — and on any exception, the rename never
happened and the temp stayed. So if a `qq` command was ever interrupted on that install (a
Ctrl-C, an OOM kill, a full disk, a laptop lid), you may have a leftover file beside your
config, the pending-findings queue, the refs log or the embedding cache, named exactly
`<that file's name>.tmp`. Not beside a note: no durable write into the store ever used that
idiom. It is bounded: at most one stale file per target that was ever interrupted mid-write, and
it is inert — nothing reads it.

If you cloned after 2026-08-04, or if no `qq` write was ever interrupted, you have none of this
and there is nothing to do.

### The one command

```
python3 tools/reclaim_legacy_temps.py                   # list what is there, with ages. Deletes nothing.
python3 tools/reclaim_legacy_temps.py --delete          # remove the aged ones that have a sibling
python3 tools/reclaim_legacy_temps.py --delete-orphans  # remove the aged ones with no sibling
```

It searches the directories the old idiom actually wrote into, and only those: the config
file's own directory, the state directory and its `refs/` subdirectory, the embedding cache's
directory, `~/.claude`, and the directory holding any path setting you have pointed elsewhere.
Each is one directory, read once — no subtree is walked — and paths are used as you configured
them rather than resolved, because that is where the old idiom put its temp: `open(path +
".tmp", "w")` on a config you version by symlinking into a dotfiles repository created the file
beside the LINK, so the config directory is where the litter is and your repository is not
searched at all.

**It is not looking for `.tmp` files. It is looking for qq's own leftovers.** In each of those
directories it claims only `<target>.tmp` where `<target>` is a file qq writes there — the names
come from your own configuration, the same way the old code derived them. Your `memoir.tmp`
beside your `memoir` is not one of them, and your note store is not searched at all: no write in
the pre-atomicio code ever used the idiom under it. It never lists `<name>.tmp.md`,
`<name>.tmp.bak`, or a live `<name>.tmp.<12 hex>` either.

`--dir PATH` searches a directory you name for ANY `<name>.tmp` in it — outside qq's own
settings there are no target names to go on. That is the one wide search, you ask for it
explicitly, and the run prints which directories carry it.

Findings come in two groups. Most litter has a `<name>` beside it, because the old idiom wrote
its temp next to the file it was replacing; `--delete` handles those. But the idiom did not
require the target to exist — it made the directory, wrote the temp, then renamed — so a write
interrupted the FIRST time it ever ran leaves a `<name>.tmp` with nothing beside it. Those are
listed separately, as *possible orphans*, and removed only under `--delete-orphans`. The
separation is a caution, not a verdict: with no sibling there is nothing corroborating that the
file is ours rather than a scratch copy of your own, so you get to look before anything goes.

**Read the list before passing either flag**: the old idiom's litter and a backup you took by
hand are spelled identically, which is exactly why this is a command you run rather than a rule
the package applies to you.

`ASSURANCE.md` states the surviving deletion rule in full, with the names it takes and the names
it leaves.
