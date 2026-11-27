# Invariants — quintessence

One sentence per invariant, the rule that derives every site it binds, and the test that
quantifies over that derivation. A fix diff is judged against this register before it is
priced. The marker line below the title declares this file an append-only register: when two branches have each added an entry and the second is brought to the tip, the landing keeps both additions instead of stopping on the conflict (the old queue's merge-queue.sh and the new queue's rebase both read this exact line, in the file's first 40 lines); a branch that rewrites or removes lines of the file is still stopped.

Entries are keyed by **subject**, not by a running integer: a number read off the tail
collides the moment a branch is a second writer, and this repo is worked on branches. Cite
an entry by its slug from commit messages and review notes.

## `the-store-face-defines-no-write-verb`

**`qq-remote-mcp` serves exactly `search_continuity`, `ask_continuity` and `resume_brief`, and
never grows a fourth.** Its safety argument is structural rather than configural — "a file that
never DEFINES those tools cannot serve them, whatever the config says" — and that argument is
retired the moment any write verb is added beside them, however carefully guarded.

*Instance that earned it:* a hosted feature needed a write verb (2026-08-27). Adding it here
would have falsified nine claims across four files, including the `instructions` string a
hosted session actually reads. A second process was ruled for instead, which is why this
entry exists to say what that ruling bought.

- Site derivation: the `@mcp.tool()` decorations in `qq-remote-mcp`, read by AST rather than by
  grep — `from quintessence import (a, b)` split over lines is the form these scripts use and
  the form a grep misses.
- Pin: `TestEnumeratedVerbNoLocalLeakage.test_all_verbs_both_profiles` in
  `tests/py/test_remote_mcp_policy_wiring.py`, which asserts the REGISTERED verb set equals the
  three exactly under both profiles; a non-empty expected set is its own positive control.

## `a-named-endpoint-is-certified-against-what-it-says-it-serves`

**An endpoint whose request will name a model passes its probe only when that model is in the
list the endpoint itself publishes; a process answering is not by itself a certification.**
The question a probe answers is whether the request the ladder is about to send will succeed
there, so what it checks is whatever the server makes that request depend on: a server that
answers with whatever it loaded (llama-server) needs only to be up and past loading, while a
server that selects by name (ollama) needs to hold the name, and a name it does not hold is a
404 on the completion.

*Instance that earned it:* the probe returned on the HTTP status alone, so `QQ_ASK_MODELS`
could name a model the endpoint had never pulled and that rung passed its probe every time.
The model name landed in config at `8bec28e` (2026-08-18) without anything validating it,
and the rung's 404 was reported as "healthy but the completion failed".

- Site derivation: the arms of `Ask.probe_endpoint`, one per request shape, enumerated from
  `Ask._model_for` — the same reading `Ask._complete` builds the request body from, so a third
  request shape added tomorrow has one place to answer for and not two.
- Pin: `tests/py/test_endpoint_model_certification.py` (landed by `e326a63`; certify `20260902T030532Z`).

## `a-rung-that-fails-to-complete-falls-to-the-next`

**Every configured endpoint is asked in turn until one answers: a rung that certifies and then
fails to complete is followed by the next rung, raw retrieval is what a question gets only when
every rung has failed, and the rung that answered is named on a surface a person or a check can
read.** A ladder is configured because rungs differ — a fast tier and a slower one that can
still answer — so one rung's timeout is a fact about that rung, not the ladder's verdict; and
an answer from the third rung reads exactly like an answer from the first unless the rung is
named. Which surface is a property of the face: the CLI and the local MCP tool are told in the
rendered answer, the remote face is told in its own audit line, because there the endpoint is
an internal address it carries none of.

*Instance that earned it:* `ask()` picked one endpoint and any exception from that single
completion call returned raw retrieval with the rest of the ladder untried, under a message
("no completion endpoint healthy") that named the wrong thing. Measured 2026-07-13: a CPU
endpoint spent 114s in prefill and was cancelled, and the user was sent to look for a dead
server.

- Site derivation: `Ask.certified_endpoints`, which is the one enumeration of the ladder that
  both `Ask.ask` and `Ask.pick_endpoint` read, over the whole of `Ask.endpoints`; and every
  return path out of `ask()`'s ladder loop. For the naming clause, every face that turns an
  `ask()` result into something read — enumerated from the callers of `quintessence.ask.render`,
  which is the one renderer.
- Pin: `tests/py/test_ask_rung_ladder.py` (landed by `06c112c`; certify `20260902T030532Z`).

## `a-test-that-needs-a-user-bus-skips-and-says-so`

**No test's verdict may depend on whether the process that invoked it has a user D-Bus: a test
whose question only a live systemd *user manager* can answer declares that dependency and skips
when nothing answers it — and still runs, and may still fail, when something does.**

*Instance that earned it:* `TestUnitDriver.test_nonexistent_unit_is_missing` asked the real unit
driver about a unit that does not exist. `_fp_unit_bases` probes both scopes and treats a scope
that answers anything other than the absence diagnostic as an error — correctly, since a unit it
cannot read must not be reported absent, and absence is the loud path — so on a host with
`systemctl` installed and no session bus the whole suite came back red for the environment of the
invoker, not for the tree. Measured at `ed478f5`:
`env -u XDG_RUNTIME_DIR -u DBUS_SESSION_BUS_ADDRESS bash tests/run.sh` →
`Ran 1112 tests ... FAILED (errors=1, skipped=2)`, and green again on the spot with
`XDG_RUNTIME_DIR=/run/user/$UID DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$UID/bus`. An earlier
review had recorded this as an open "environment-dependent gate" (its note being that this
suite's guards were *hand-added per environment*), and it is not a disclosure that stays
cosmetic, because it is the standing shape of an unattended run started as a system unit: no
such unit has a user bus unless its unit file sets either variable. The bash half of the suite
already answered this way — `tests/test-tsk.sh` prints `SKIP: no systemd user manager on this
host` and ran it in the same measurement — and this row is that precedent, derived instead of
hand-added. And a merge gate that takes ABSOLUTE GREEN over this repository's own `tests/run.sh`
would make the environment of whoever runs the suite a landing condition: measured at `ed478f5`,
the same stripped environment makes `python3 -m pytest tests/py -q` come back
`1 failed, 1109 passed, 2 skipped`.

- Site derivation: `_systemctl_surface()` in `tests/py/test_refs.py` — every function in
  `quintessence/refs.py` that passes a literal `systemctl` argv to a subprocess entry point, plus
  exactly two layers of callers within that module (`_fp_unit_bases` → `_fp_unit` →
  `_fingerprint`), read from refs.py's own AST; crossed with
  `_unmocked_surface_callers()`, which walks every `tests/py/test_*.py` and keeps the test methods
  that call a member outside a `with` block installing a double (`mock.patch`/`patch.object`, or
  this repo's `fake_*` convention). Measured at this commit: surface
  `['_fingerprint', '_fp_unit', '_fp_unit_bases']`; eight surface calls across `tests/py`, seven of
  them inside test methods — six under a double and correctly excluded, the seventh
  (`TestUnitDriver`) unmocked and guarded — and the eighth in the helper
  `TestUnitEnablementFold._fp`, which is outside the walk by construction.
  **Bound of the derivation, stated rather than assumed:** it reaches functions that shell out to
  `systemctl` *unconditionally*, reached *directly from a test method*. Two shapes sit outside it:
  a test that arrived at a unit fingerprint through `bind_write` with unit prose and no double
  (including `bind_write` would flag every bind test in the file, almost none of which names a
  unit), and a driver call hidden behind a test-local helper — the `_fp` helper above is exactly
  that shape and is safe only because the helper installs its own double, so a helper that
  installed nothing would be invisible to this pin. Reopening condition: one observed test of
  either shape.
- Pin: `TestUserManagerGuard.*` (the predicate both ways on doubles — the refusal text captured
  verbatim, the older `Failed to connect to bus:` spelling, an answering manager, a manager that
  answers *and disagrees* which must NOT skip, and an exploding `systemctl`) and
  `TestBusGuardCoversEveryUnmockedDriverSite` (quantifies over the derivation).
  **Mutations, each run separately and confirmed on disk:** reverting the guard leaves the suite
  `FAILED (failures=1, errors=1)` without a bus — the original error plus the pin naming the
  site — and the pin fails on its own *with* a bus present; forcing the predicate to
  always-answer gives `failures=2, errors=1`; forcing it to always-refuse gives `failures=2` with
  the guarded test skipping on a host that HAS a manager, which is the vacuous-skip shape `tests/test-tsk.sh`'s
  header names and the reason the predicate is pinned in both directions rather than one.
- **Residual, not covered:** the guard asks only about the USER scope. A host where `systemctl` is
  installed but systemd is not PID 1 could refuse in the *system* scope too, and the driver would
  raise there with this guard satisfied. Not claimed either way — every host this was measured on
  answered the system scope from disk without a bus. Reopening condition: one observed run where
  `systemctl cat -- <absent>` does not print the absence diagnostic.

## `a-per-endpoint-directive-is-sent-only-where-config-names-a-well-formed-one`

**Every per-endpoint directive `Ask._complete` merges into the completion body is sent only for
an endpoint whose configuration names a well-formed value for it, and is otherwise left out of
the body entirely — never sent as a placeholder, a default, a zero, or the raw text the config
line happened to carry.** A directive is an instruction to the SERVER about how to serve this
particular request, so a wrong one is not a slightly worse answer, it is a refused request: a
404 for a model name the endpoint does not hold, a rejection for a slot it does not have. `ask`
reads any such refusal as "this rung failed" and steps down its ladder, so a single malformed
character in a config line silently costs the answer a healthy tier — and the answer that
eventually comes back from a slower rung looks exactly like an ordinary one.

*Instance that earned it:* `qq ask` had no way to name a slot at all. On a resident multi-slot
llama-server that left the server to place the request, which on an idle server means slot 0 —
the slot HA voice is pinned to, and the only slot `ha-model-router` asks about when deciding
the backend is busy (`ha-model-router/tests/INVARIANTS.md` I2). A `qq ask` landing there makes a
voice question wait behind a 200,000-character evidence pack or be sent to the 4B ollama floor
with the 125B loaded and idle: measured 2026-09-10, a trivial voice question answered after 32s
behind another client's generation. The fix is a slot number read from configuration — which is
exactly where a malformed one would come from, so both halves of the rule are the same change.

- Site derivation: `Ask._BODY_DIRECTIVES` — the one table naming each directive and the
  accessor that derives it, which `_complete` BUILDS the body by walking rather than consulting
  alongside a hand-written sequence of `if`s. A directive added later is held to the rule by
  the existing pin without amending it, because the pin quantifies over the table.
- Pin: `TestPerEndpointDirectives` in `tests/py/test_ask.py` (quantifies over the derivation:
  every directive's accessor exists, and with nothing configured for an endpoint no directive
  key reaches the body) and `TestSlotPinning.*` (the `id_slot` instance in both directions —
  sent for an endpoint that names a slot, an int on the wire and not a string, slot 0 sent
  rather than dropped as falsy, absent for an endpoint that names none, absent for each of
  seven malformed values, and that endpoint's budget/model lookups and `/health` probe left
  untouched).
  **Mutations, each run separately and confirmed on disk:** removing the `id_slot` row from
  `_BODY_DIRECTIVES` — the fix itself — leaves `3 failed` (sent, int-on-the-wire, slot 0), and
  no other test in the file notices, which is the measure of how narrow the old behaviour was;
  testing the directive for truthiness instead of `is not None` leaves `1 failed`, slot 0 alone,
  the whole reason that test exists; passing the config text through unparsed leaves `12 failed`
  — the three malformed subtests that can only fail this way, plus the budget assertions
  (`'8000' != 8000`), which is the shared parser proving it is shared; dropping the
  non-negative guard leaves exactly the `-1` subtest failing; and writing the guard as
  `isdigit()` then `int()` — the shape the budgets parser used before this change — leaves the
  `²` subtest failing with `ValueError` raised out of `Ask.__init__`, i.e. `qq ask` dying at
  construction rather than ignoring one bad line.
- **Residual, not covered:** no test here reaches a real llama-server, so what this pins is the
  REQUEST — that a well-formed slot goes out as `id_slot` and nothing goes out otherwise. That
  the server then honours it, and refuses a slot it does not have, is llama-server's behaviour
  and is taken from its own documentation and from the sibling implementation that already
  sends the field (`ha-model-router`, which pins voice the same way). Reopening condition: one
  observed run where a request carrying a valid `id_slot` is served on a different slot.

## `a-url-int-config-value-is-read-only-when-spelled-in-plain-ascii-digits`

**A `url=<whole number>` config entry is read only when its value is spelled in plain ASCII
digits, and every other spelling — a digit separator (`1_0`), a sign (`+1`), a Unicode decimal
digit — is ignored exactly like any other malformed entry, leaving the endpoint unconfigured —
because `int()`'s wider grammar reads those as numbers, and a config line whose value only a
Python cast recognises has not named a whole number, so honouring it sends the server a value
the operator never wrote.**

*Instance that earned it:* the shared `_url_int_entries` parser (QQ_ASK_SLOTS, QQ_ASK_BUDGETS)
recognised whole numbers with `int()` inside a `try`, so `QQ_ASK_SLOTS=http://127.0.0.1:8090=1_0`
— a hand-typo of `1` — was read as slot 10, contradicting CONFIG.md's documented "an entry whose
value is not a whole number is IGNORED": the mistyped pin went on the wire, llama-server refused
the request for a slot it does not have, and `ask` read the refusal as the rung being down and
stepped past the 125B tier to a slower one, with only the answering endpoint changed.

- Site derivation: `_WHOLE_NUMBER_RE.fullmatch` in `_url_int_entries` — the one recognition
  point for both keys shaped `url=<whole number>` (`QQ_ASK_SLOTS` and `QQ_ASK_BUDGETS`), so a
  third key of this shape added later inherits the grammar without a new site.
- Conversion clause: the grammar does not make `int()` total — CPython refuses a
  digit string over 4300 digits with `ValueError`. Every `QQ_ASK_SLOTS`/`QQ_ASK_BUDGETS` entry
  either converts or is skipped; none raises out of Ask construction. Site: the `try`/`except
  ValueError` around `int(value)` in `_url_int_entries`.
- Pin: `tests/py/test_ask.py::TestWholeNumberValueSpellings` (landed by `9b42d10`; certify `20260929T003639Z`);
  the conversion clause by `test_a_value_int_cannot_convert_is_skipped_not_fatal` (5000 digits,
  both keys; red at `cdb6c53^`, 3 failures) with `test_control_a_long_value_int_can_convert_is_still_read`.

## `a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only`

**Every typed numeric config key has one stated grammar per type, signed or unsigned as its KeyDef declares; a value the reader refuses is refused as a `ConfigError` naming the key, the layer that supplied the value and the reason, and no value a key's reader gives a meaning to is refused.** **A value any qq reader refuses is refused at `qq config set`, reported by `qq doctor` naming the key (exit 1), and ends every entry point that reads it with one stderr line naming the key, value, layer and reason and exit 3 (the layer is the config file for a file value a bash loader exported into a child's environment, and the environment once a caller overrides it) — never a traceback, never silence; the Stop hook records a `qq check --write` that could not run as a pending finding; and the bash readers of a numeric key read it through `_qq_int_key`, which accepts exactly the spellings python accepts.** (The anchor keeps its first wording so citations still resolve; amended 2026-11-16 for the config-grammar series part 1 and 2026-11-23 for part 2, including the layer clause after review 20261123T094301Z-10ca4ff3.)

*Instance that earned it:* `Config._coerce`'s int branch was a bare `int(raw)`, so `QQ_LOCK_WAIT=1_000`, `+7`, ` 5` or Arabic-Indic digits were accepted as numbers the operator may not have written. The first repair (`d0b955d`) hand-listed one signed key, so `QQ_CACHE_GC_DAYS=-1`, which `search.py` reads as "sweep disabled", began to break search and recall. It called `-1` "not a number" without saying where it came from, let a 4300+ digit string out as a bare `ValueError`, and left the float branch on bare `float(raw)`, which read `QQ_SEARCH_MIN_SIM=0_35` as 35.0 and `nan` as nan, so recall returned nothing. A malformed `url=` entry (`ask._url_int_entries`) is *ignored*, not refused: same digits grammar, a different response, because there a malformed entry falls back to "unconfigured".

- Site derivation: `Config._coerce` → `_coerce_number` (`_UNSIGNED_GRAMMAR` / `_NUMBER_RE` in `quintessence/config.py`), reached by every registered `int` and `float` key via `get` and `get_noenv`, which pass the layer from `raw_source`. Signedness is `KeyDef.signed`. The keys declared signed are those whose reader gives a negative a meaning: the readers that compare the value with 0 (`QQ_CACHE_GC_DAYS` `<= 0`, `QQ_SEARCH_MIN_SIM` `> 0`), found by an AST walk over every tracked `.py` outside `tests/`, plus `QQ_EMBED_NUM_GPU` (passed through to Ollama) and the cosine and day-difference thresholds `QQ_ASK_MIN_SIM`, `QQ_XREF_SIM` and `QQ_XREF_DAYS`, which are compared with signed quantities. `QQ_LOCK_WAIT` and the size, count and limit keys stay unsigned: a negative there behaves as 0 at best, and `flock -w -1` refuses it.
- Sites of the part-2 clause (2026-11-23): `Config.validate_set` runs `_coerce` on the value as the file will hold it (`_dotenv_value`: trimmed, unquoted), so `qq config set QQ_LOCK_WAIT +7` exits 2 and writes nothing while `" 5"` is stored, because the reader reads `5`. `pipeexit.run` is the one handler every entry point passes through (`tests/py/test_pipeexit.py` derives them), so a `ConfigError` escaping any `main` becomes `config.refusal_line` and `CONFIG_REFUSED_EXIT` (3). It looks the config module up in `sys.modules`, because not every face imports it. A broad `except Exception` over a call that reads a numeric key re-raises `ConfigError` first: `qq check`'s xref leg (it used to read a refusal as "xref skipped"), `write._append_activity_log` and `refsresolve.sweep`. `qq doctor` resolves every KEYS entry through `get` and `get_noenv` (`admin.config_refusals`), shows each refusal as an ✗ and exits 1, and names a refusal raised while building `SearchIndex`/`Ask` instead of "could not import". `qq config get` still prints a refused file value but names the refusal on stderr and exits 3. `finalize-check.sh` reads the status of `qq check --write` (and a snapshot `finalize` that exits 3). On failure it prints the last stderr line and writes a `[T1 check-failed]` line into its own `CHECKRUN` section of pending-findings.md. The section is cleared by any `qq check --write` that runs to its write (`checks.persist_findings`), not only by a Stop's own check, so a fixed cause plus a manual `qq check --write` leaves no `[T1 check-failed]` line (`TestACompletedCheckWriteClearsAnEarlierCheckFailure`, red at the base; reverting the clear goes red); a Stop's own check rewrites it too; a Stop that only snapshotted adds its own lines and clears nothing (reviews of 19bdb34: a second Stop of the session emptied it while the check still failed). `consistency-audit.sh` and `fidelity-audit.sh` read `findings_set_section`'s status: a write it refuses (a `QQ_LOCK_WAIT` the reader refuses, exit 3) or a lock it could not get fails the run with that status, keeps the baseline and leaves the agent's findings file in place, never "done". A write verb reads `QQ_COMPACT_SOFT_*` before it writes (`write._compact_soft_limits`), so a refusal there leaves the store as it was and a re-run after the fix lands the line once. In bash, `_qq_int_key KEY DEFAULT` (`qq-config.sh`) is python's unsigned-int grammar: same reasons in the same order, status 3. Its "surrounding whitespace" is `str.strip()`'s set (`_qq_pystrip`, bytes under `LC_ALL=C`), which `_qq_config_pairs` and the csvpath split use too, so a value `qq config set` stores and python reads is read the same by bash and by a python child of a sourcing shell. It shows the value as python's `repr` does (`_qq_shown`), so its line is python's byte for byte and a control character is visible, not acted on. `qq-lib.sh`'s `qq_lock_acquire`, `findings.sh`'s `findings_with_state_lock` and `idle-autosave.sh`'s DELAY/POLL read through it. The Stop hook is the one entry point that does not end with exit 3: it gives `_qq_int_key`'s line as the reason it cannot honour its settings (every-idle-autosave-setting-fires-as-configured-or-is-refused-where-the-operator-sees-it), so the Stop exits 2 at once and wakes the session with it, `--required-timeout` exits 1 and `setup.sh --wire-claude` prints it. Its range checks on a number `_qq_int_key` accepted (POLL of at least 1, at most 9 digits, the fit against the timeout) are the hook's alone, and name the layer through the same `_qq_key_layer`. They test the number `_qq_int_key` read and show the value as written (`'000'`, not `'0'`). `qq-lib.sh`'s raw COMPACT/BODY defaults, which no shell file read, are removed. Layer attribution across the bash→child seam: `_qq_load_config` exports `_QQ_FROM_FILE`, the keys it took from the file, and a reader names the file for such a key only while the value is still the file's own bytes (`_qq_int_key` compares with `_qq_file_value`; python's `Config._refusal_source` with `_file_values`), so a hook that sources `qq-config.sh` and runs `qq` names the file, and `KEY=5 qq ...` names the environment. `raw_source` itself is unchanged (storepath's pin test reads it). Both loaders' parse is one function each (`_qq_config_pairs` in bash).
- Recall-hook clause (26 Nov 2026): `resume-match.sh` (UserPromptSubmit) used to discard qq-search's stderr and status, so a refused value (`QQ_EMBED_NUM_GPU=+1`) left recall off with only the prime note shown. It now captures the status: on exit 3 (`CONFIG_REFUSED_EXIT`) it adds to `additionalContext`, once per session (sentinel `.cfg-refused-<sid>`, tidied with the other sentinels), that recall is off, with qq-search's refusal line; every other qq-search failure stays silent, and the hook still exits 0 and never blocks. Pin: `tests/py/test_recall_hook_refusal.py`, red at 9c1588f; reverting the status capture goes red.
- Spelling clause (26 Nov 2026): after a successful `qq config set KEY VALUE` every reader reads VALUE for KEY, whatever spelling of the key's line the file held (indented, a space before `=`, a CRLF end), and `qq config get` reports the line the readers take. `admin._line_key` reads a line as `Config._parse_dotenv` and `_qq_config_pairs` do (trimmed, key trimmed), and `config_get` and `config_set` both find the key's line through it, where each had used `startswith(f"{key}=")`. `set` drops every such line and appends one; a commented line stays. Pin: `tests/py/test_config_set_spelling.py`, red at `1ffed27` for five spellings; reverting `_line_key` use in `config_set` or in `config_get` goes red.
- Line-separator clause (26 Nov 2026): no `qq config set` leaves the file holding a line it was not asked to write. `set` still refuses only LF and CR, because those are the readers' line ends (`Config._parse_dotenv` splits on `\n`, bash reads to LF); what changed is how the file is split. `admin._config_file_lines` used `str.splitlines()`, which also splits on `\x0b`, `\x0c`, `\x1c`-`\x1e`, `\x85`, `\u2028` and `\u2029`, so a value holding one (say for `QQ_CORPUS_NAME`) became two lines on the *next* set, one of them `QQ_LOCK_WAIT=+7`, a refused value no check had seen (or a `QUINTESSENCE_DIR` or gate-key line the guards never saw). It now reads with `newline=""` and splits on `\n` alone. Refusing the separators at set was not chosen, since a value the readers accept would be refused for no reader's sake. Pin: `tests/py/test_config_set_one_line.py`, red at the base for eight separators; reverting the split goes red.
- Sweep: other `int(`/`float(` sites take regex-derived or non-config text (`ask._url_int_entries` is grammar-guarded; refs/findings/cli parse regex groups or `--ref` text). In shell, no tracked file outside `tests/` expands a numeric key except through `_qq_int_key`, derived by walking every `.sh` and bash-shebang file, so "none reads raw config text" now holds for bash too. Only `ConfigError` is raised by a typed read (the bool, csv and path coercions never refuse), so the broad catches that matter are those over numeric reads. The walk finds those one call level deep, by name: functions that read directly and classes whose `__init__` does. Known limit: a reader two calls deep. A `PYTHONINTMAXSTRDIGITS` the two processes see differently also moves the int limit apart.
- Pin: `tests/py/test_config.py::TestTypedNumberGrammar`; `test_every_key_whose_reader_gives_non_positive_a_meaning_is_signed` holds the AST walk, with GC_DAYS and SEARCH_MIN_SIM as its positive control. Each of nine mutations goes red: GC_DAYS or SEARCH_MIN_SIM unsigned, a generic reason, the negative reason, the layer dropped in `get` or `get_noenv`, bare `float()`, the int-limit catch removed, the finiteness check removed. Part 2: `tests/py/test_config_refusal_surfaces.py`, where the oracle is `Config.get` over the bytes `set` would write and the keys, verbs, shell files and catches are all derived. Red at `ba4946a` in every class. Each of these mutations goes red: the set check off, set checking the unparsed value, `config get`'s file-value check off, the pipeexit handler off, the xref, activity-log and sweep re-raises off, doctor's key sweep off, doctor's SearchIndex branch off, finalize-check's CHECKRUN write off, `findings.sh` back on raw `$QQ_LOCK_WAIT`, `_qq_int_key` accepting '+', and a call-site default that differs from the registry. After review 20261123T094301Z-10ca4ff3, five more, each red: python ignoring `_QQ_FROM_FILE`, python dropping the equality check, bash not exporting the marker, bash dropping the equality check, and doctor's sweep without `get_noenv` (`test_a_bad_file_value_masked_by_a_good_environment_value_is_still_named`). After the reviews of 19bdb34, each red with its fix reverted: `TestBashRefusalLineIsPythons`, `TestAValueConfigSetAcceptsReadsTheSameEverywhere` and `test_config_parity.py::test_every_character_str_strip_trims_is_trimmed_on_both_sides` (qq-config.sh), `TestAStopThatOnlySnapshotsKeepsACheckFailure` (finalize-check.sh), `TestAuditsDoNotReportAFindingsWriteThatFailed` (each audit runner), `TestARefusalNeverFollowsALandedWrite` (write.py) and `TestIdleAutosaveRangeChecksShowTheValueAsWritten` (idle-autosave.sh).

## `a-hook-never-decides-permission`

**A quintessence hook that injects context emits `additionalContext` only; no hook in this tree
ever emits a `permissionDecision`.** The PreToolUse hooks were written as "never block" and
spelled that as `permissionDecision: "allow"`, which in Claude Code means "skip the prompt": a
privileged shell command that happened to match the recall regex and score a hit ran unprompted
(posture review 2026-10-08, H1). Silence is the hook's only verdict.

- Site derivation: every `*.sh` under the repo root and `hooks/` that prints a
  `hookSpecificOutput` object — enumerated by grep in the pin, not hand-listed.
- Pin: `tests/test-trust-edges.sh` (`no-permission-decision`).

## `the-unattended-audit-holds-only-the-tools-its-runbook-names`

**The scheduled audit agent is launched with a tool allowlist scoped to the verbs the runbook
asks of it and the one file it writes; a bare `Bash` or `Write` grant is a defect.** The agent
reads store text any session can write, so its grant is the blast radius of a planted
instruction (H2). The baseline file it reads is parsed as `key=value`, never sourced.

- Site derivation: the `--allowedTools` argument in `consistency-audit.sh`; the `. "$BASELINE"`
  idiom (grep for `\. "\$BASELINE"` must be empty).
- Pin: `tests/test-trust-edges.sh` (`audit-tools-scoped`, `audit-baseline-parsed`).

## `the-mcp-passthrough-cannot-reach-a-shell`

**The stdio MCP `qq` tool runs only verbs on its allowlist, refuses a `probe:` reference in any
flag position, never forwards `config`/`init`, and every subprocess it starts gets
`stdin=DEVNULL`; `update_head` passes `--` before the text so prose can never parse as a flag.**
Without this, allowlisting the "notes" MCP tool granted persistent shell execution through
`--ref probe:<cmd>` (M1), and prose starting with `--` either errored or read the JSON-RPC
transport as the HEAD text (M8).

- Site derivation: `quintessence.mcpedge.check_passthrough` is the single gate; the pin execs
  the real `qq-search-mcp` body and drives its tool functions.
- Pin: `tests/py/test_trust_boundaries.py::TestMcpEdge`.

## `config-set-writes-one-line-of-one-registered-shape`

**`qq config set` accepts a key matching `^[A-Z][A-Z0-9_]*$` and a value with no CR/LF, so one
call changes exactly one line; `qq-config.sh` exports only `QQ_*` and `QUINTESSENCE_DIR` into
the hooks' environment.** A value with an embedded newline appended further lines and bypassed
the relocation guard (M2, reproduced); exporting arbitrary identifiers reached `PATH`,
`PYTHONPATH`, `BASH_ENV`.

- Site derivation: `admin.config_set` (the only writer); `_qq_load_config` (the only exporter). Besides the file's own keys it exports `_QQ_FROM_FILE`, the names of the keys it took from the file (attribution for a refusal's layer, `a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only`); it carries no file value.
- Pin: `tests/py/test_trust_boundaries.py::TestConfigSet`,
  `tests/test-trust-edges.sh` (`config-export-filter`).

## `the-authoring-gate-reads-its-policy-from-the-file`

**The authoring gate's own keys (`QQ_AUTHOR_GATE`, `QQ_AUTHOR_GATE_SLUGS`,
`QQ_SAFE_MODEL_PREFIX`, `QQ_WRITE_TRUSTED_MODEL`, `QQ_MODEL_TRANSCRIPT`) resolve from
constructor overrides, the config file and the registry default — never from the environment —
and `qq config set` changes them only from an interactive terminal.** An env prefix on the gated
verb switched the gate off or borrowed trust (M3). Residual, stated in the module docstring: the
gate is structural, not adversarial — a session holding a shell can still edit the file or point
`QQ_CONFIG` elsewhere.

- Site derivation: every `config.get*` call in `quintessence/authgate.py` (AST walk in the pin).
- Pin: `tests/py/test_trust_boundaries.py::TestAuthgateEnvBlind`, `tests/test-authgate.sh`.

## `a-write-lands-inside-the-store-after-resolving`

**Every HEAD write resolves its target (and the target's parent) with symlinks followed and
refuses unless the result is inside the store; a symlink is never written through.** The
`update` verb trusted the lexical path, so `qq update X.md` with `X.md -> ~/.bashrc` inserted an
update-line into the shell rc (M4, reproduced). Topic strings carry no control characters
(L2/M9): a newline in a topic split the line-oriented findings file.

- Site derivation: `write._execute_write` (the single file-I/O site for HEAD writes);
  `Store._within_qdir` / `Store.memory_path` for the read verbs and `qq fact` (L1).
- Pin: `tests/py/test_trust_boundaries.py::TestWriteTargets`.

## `a-project-store-is-one-this-operator-scaffolded`

**Walk-up discovery accepts a `.quintessence/` only when it carries the scaffold
`qq init --project` writes (a `.git` directory whose pre-commit hook is the write-lock backstop,
and no `hooksPath`/`fsmonitor` in its config); when `QQ_PROJECT_STORES` is set, the project
root must also be listed. Corpus walks never follow a symlink out of their root.** A cloned
third-party repo shipping `.quintessence/` became the write target, the recall source and a
git repo the Stop hook committed into (M5).

- Site derivation: `storepath._find_project_store._accept` (the single acceptance point);
  the two `os.walk(..., followlinks=True)` sites in `search.py`.
- Pin: `tests/py/test_trust_boundaries.py::TestProjectStoreTrust`, `tests/py/test_storepath.py`.

## `store-text-leaves-only-for-the-endpoint-named`

**Every HTTP call that carries store text (embedding, endpoint probe, completion) goes through
an opener with no proxy handler, so `http_proxy` in the environment never receives it.** urllib
honours `http_proxy` for loopback unless `no_proxy` says otherwise (M6, verified).

- Site derivation: `urllib.request.urlopen` must not appear in `quintessence/*.py` outside
  `httpdirect.py` (grep in the pin).
- Pin: `tests/py/test_trust_boundaries.py::TestDirectHttp`.

## `the-remote-face-names-only-what-policy-allows`

**The hosted MCP face strips "Did you mean" name hints from a brief, clamps `k` to `[1, 50]`,
and its ASGI gate passes only `lifespan` and authenticated `http` scopes — a websocket or any
other scope is closed, not forwarded.** A near-miss topic leaked withheld slugs (M7); `k` was
unbounded (L5); non-HTTP scopes bypassed the bearer check (L4).

- Site derivation: `remoteauth.auth_wrapper`; the `resume_brief`/`search_continuity`/
  `ask_continuity` tools in `qq-remote-mcp`.
- Pin: `tests/py/test_trust_boundaries.py::TestRemoteFace`.

## `a-ready-command-comes-from-the-template`

**`qq findings next` offers as a ready command only a `qq <verb> <slug…>` of the shape the
producers' own templates emit; a backticked span inside an LLM-written or proposed text is
never promoted.** PROPOSED-write and AUDIT lines embed untrusted text verbatim (M9).

- Site derivation: every `qq` command `cli.render_findings_next` emits — the T2-stale `waveoff`, the T1-size `compact`/`brief`, the PROPOSED-write `qq {verb} {head}` and the generic backtick extraction — all pass through `cli._ready` (`_READY_CMD_RE.fullmatch`). The generic backtick extraction is reached only by a line that is NOT a PROPOSED write: the branch is chosen by the line's `[PROPOSED write]` class marker, not by whether the structured parse succeeded, so a PROPOSED line whose parse fails (e.g. a model name with a space) offers no command and says so (before, it fell through to the generic branch).
- Pin: `tests/py/test_trust_boundaries.py::TestReadyCommands`; `tests/py/test_ready_command_template.py::TestReadyCommandFromTemplate::test_proposed_unparseable_line_does_not_promote_backticks_in_text` (the unparseable-PROPOSED case).

## `a-ready-proposed-verb-is-a-gated-verb`

**Every verb `write._gate_divert` can queue as a PROPOSED write is offered by `qq findings next` for a slug-safe head — as a ready command, or, for a verb whose named channel has no stdin, as its argv form (see `a-bare-ratify-command-is-ready-only-on-a-stdin-channel`); the allowed set is `authgate.GATED_VERBS`, not a hand-written list.**

- Site derivation: the `_gate_divert` call sites in `write.py` (update/new/rewrite/essence) and `cli._READY_CMD_RE`, built from `authgate.GATED_VERBS`; the PROPOSED branch of `cli.render_findings_next` offers a parsed line's verb only when it is in `authgate.GATED_VERBS` (before, it offered any verb of the ready vocabulary, e.g. `show` or `finalize`).
- Check: `tests/py/test_cert_ready_proposed_verb.py` (landed by `ffa7082`). Unit pins: `TestReadyCommands.test_proposed_write_offers_every_gated_verb`; `tests/py/test_ready_command_template.py::TestReadyCommandFromTemplate::test_proposed_branch_offers_only_a_gated_verb` (the allowed set, with a ready-shaped non-gated verb as its control).

## `a-ratification-never-drops-the-proposed-text`

**Every command qq offers as ready for ratifying a proposal carries the proposal's text by the channel that command reads; a command given its text only on a channel it does not read refuses with a non-zero exit (stdin into `qq new` once it has arrived, see Limit), and argv text a command does not read is refused whatever stdin carries, so a ratification never succeeds with the proposed text dropped.**

- Offered as printed: running each command `qq findings next` offers for a queued PROPOSED write of a gated verb, exactly as printed with empty stdin, exits non-zero (or no bare command is offered: for a verb whose named channel has no stdin, `new` and `essence`, the argv form is printed as a `run:` line, see `a-bare-ratify-command-is-ready-only-on-a-stdin-channel`). Check: `tests/py/test_cert_offered_ready_empty_stdin.py` (landed by `838be61`; red at `5385949`, green at `530e88c`). Unit pin: `tests/py/test_ratify_channel.py::OfferedCommandIsRunAsPrinted`.
- Site derivation: the verbs are `authgate.GATED_VERBS` (the verbs `queue_proposal` is called
  with); the channel each one reads is the one the PROPOSED line itself names, read back off a
  line `queue_proposal` wrote; a text can arrive on argv or on stdin.
- Check: `tests/py/test_ratify_channel.py` — every named channel lands the text through the
  real `qq` script; every (verb, channel) pair either lands it or exits non-zero; argv text,
  alone or with data on stdin together, is landed or refused by every verb; and planted
  commands that drop stdin, or drop the argv text while stdin carries data, are caught by the
  same checker (Rule 3 controls).
- Argv and stdin together: argv text is always addressed to the command, so a verb that does
  not read argv refuses it whatever stdin carries (`qq rewrite <topic> <text>` exits 2; before,
  it wrote stdin and dropped the argv, exit 0). A verb that reads argv (`update`, `new`,
  `essence`) lands the argv text and does not read stdin, and does not refuse it either: stdin
  beside argv text may be inherited rather than given (a `while read` loop calling
  `qq update t "$line"` holds the loop's own input on fd 0), so refusing it would break that
  loop in normal use. For `update`, which reads both, argv wins.
- Limit: `qq new` (argv only) refuses stdin data that has ARRIVED, after a short grace for a
  pipe whose writer has not written yet; a writer slower than that is not seen. The line names
  argv for `new`, which has no such window.
  Pin: `NewStdinGrace` in the same file. A pipe writer 0.15 s after spawn is refused (the grace
  starts only after qq's own startup, so 0.15 s is inside it on any load); one 1.5 s after spawn
  gets exit 0 and the placeholder essence. The tests above cannot see the window, because
  `subprocess.run(input=)` writes before qq has started.
  **Mutations, each run separately and confirmed on disk:** grace 0.2 → 0.0 (the first-contact
  review's M3, all tests green before this pin) turns the 0.15 s test red, 3 of 3 runs at load
  ~5.5; grace 0.2 → 2.0 turns the 1.5 s test red. Neither delay is a measured boundary: the
  review measured refusals at ≤0.19 s and placeholders at ≥0.25 s.
- Inherited stdin: `while read t; do qq new "$t"; done < topics` hands each `qq new` the loop's
  own input, so every line but the last is refused (exit 2, no HEAD, no text lost). The refusal
  names the remedy, `qq new <topic> </dev/null`; pinned by
  `NewStdinGrace.test_refusal_names_dev_null_for_inherited_stdin`.

## `a-bare-ratify-command-is-ready-only-on-a-stdin-channel`

**`qq findings next` offers the bare `qq <verb> <head>` as a ready command for a PROPOSED write only when the text channel the line names includes stdin; for every other gated verb it offers no ready command and prints that verb's argv form instead.**

- Site derivation: the PROPOSED branch of `cli.render_findings_next`; the channel is read off the line by `cli._proposed_channel` (before the line's first `; text: `, falling back to `findings.RATIFY_CHANNEL`), never from the verb's name. Before (`c3639bc`) the special case was `verb == "new"`, so `qq essence <head>` was still offered as ready and could only exit 2 with a usage error.
- Check: none yet — certify pending.

## `a-printed-argv-ratification-passes-the-text-whole`

**The argv form `qq findings next` prints for a PROPOSED write (its `run:` line), run by bash exactly as printed, passes the proposed text to the verb as one argv element equal to the text, so the verb lands it or refuses with a non-zero exit.**

- Site derivation: the argv-only arm of `cli.render_findings_next`, quoting through `cli._bash_quote` (a `$'...'` word: `\` and `'` escaped, every non-printable character spelled as its UTF-8 bytes) after `--`. Before, the line was the template `qq new <head> '<the proposed text, decoded>'`, and a text with an apostrophe filled into it landed with its apostrophes gone, exit 0. A text holding a NUL cannot go on argv, and no `run:` line is printed for it.
- Check: none yet — certify pending.

## `an-empty-argv-text-is-refused`

**A write verb that reads argv (`update`, `new`, `essence`) refuses, with a non-zero exit and nothing written, argv text that is given but is empty or whitespace-only once joined.**

- Site derivation: `qq`'s `_blank_argv_text`, called by `_cmd_update`, `_cmd_essence` and `_cmd_new` after their flags and `--` are consumed; `rewrite` already refuses any argv text. Leaving the text off (`qq new <topic>`, `… | qq update <topic>`) is a different form and is unaffected. Before, `qq essence t ''` blanked the HEAD's essence with exit 0, and `qq new t ''` and `qq update t ''` wrote an empty essence or update-line, each dropping any text on stdin.
- Check: none yet — certify pending.

## `scaffold-never-replaces-a-foreign-hook`

**`qq init` writes its pre-commit/pre-push hooks only into an empty slot or over an earlier
copy of its own hook (recognised by the `QQ_WRITE_TXN` marker); a foreign hook is refused with
its path named.** (L6)

- Pin: `tests/py/test_trust_boundaries.py::TestInitHooks`.

## `durable-writes-reach-the-platter-before-the-rename`

**`atomicio` flushes and `fsync`s the temp before `os.replace`.** (L3)

- Pin: `tests/py/test_trust_boundaries.py::TestAtomicFsync`.

## `a-generated-doc-is-replaced-whole-or-not-at-all`

**`tools/gen_config_docs.py --write` replaces its target by a same-directory temp, `fsync` and
`os.replace`; a write that fails part-way (full disk, file-size
limit) leaves the original byte-intact and no temp behind.**

- Pin: `tests/py/test_config_docs.py::TestWriteIsAtomic`.

## `generated-shell-quotes-every-interpolated-path`

**A path interpolated into generated shell (`tsk`'s runner script, `setup.sh`'s hook command)
is `%q`/`shlex.quote`d at the interpolation.** (L7, L8)

- Pin: `tests/test-trust-edges.sh` (`tsk-state-quoted`, `setup-hook-quoted`).

## `an-installer-path-override-means-what-the-shell-would-have-meant`

**Every path override `setup.sh` reads (`BIN_DIR`, `QUINTESSENCE_DIR`, `QQ_MEMDIR`,
`CLAUDE_SETTINGS`, `SKILLS_DIR`) has a leading `~` or `~/` expanded against `$HOME` before
any path is built from it, and a `~user` form is refused loudly; no override ever produces a
literal `~` directory under the working directory.** (A quoted
`CLAUDE_SETTINGS='~/.claude/settings.json'` used to wire `./~/.claude/settings.json` and say
"Done." with the real settings untouched.)

- Site derivation: the `# Env overrides:` header line of `setup.sh`, the same list
  `tests/test-setup-wire.sh` derives its isolation pin from.
- Pin: `tests/test-setup-wire.sh`, the literal-tilde case (every override at once, under the
  suite's `env -i` allowlist).
- Not reached: `QQ_CONFIG` and `XDG_CONFIG_HOME` are read by `qq-config.sh`, not by
  `setup.sh`, and are not expanded by this rule.

## `a-failed-tsk-restore-is-said-not-swallowed`

**`tsk`'s `stash_back` checks both restore `mv`s and, when either fails, names the stranded
`:prev` file on stderr and returns non-zero, instead of returning 0 with the previous result
left where `status`, `rc` and `wait` do not look.** (The mirror of the CHECKED forward stash.)

- Site derivation: the two `mv`s in `stash_back`; its callers (`install_failed`, `run`'s EXIT
  and INT/TERM traps) keep their own exit status.
- Pin: `tests/test-tsk.sh` H7 (hermetic, before the manager gate).

## `the-printed-ask-answer-names-the-rung-that-answered`

**The text `qq ask` prints (`ask.render()`) names the rung that actually answered — the same
value as `result["endpoint"]` — on every path that prints an answer, including a step-down
after a failed rung, and never the rung the ladder started at.** (A review residual: the
`answered by` line could be deleted with the suite green.)

- Site derivation: the `answered by` line in `render()`, fed by the `endpoint` that `ask()`
  returns from the rung it stopped at.
- Pin: `tests/py/test_ask_rung_ladder.py`, `TestThePrintedAnswerNamesTheRungThatAnswered`
  (stepped-down ladder, plus the first-rung-answers control); red with the line deleted and red
  with it printing the first-picked rung.

## `the-count-tool-writes-what-the-gate-reads-or-nothing`

**RETIRED 22 Nov 2026 (the maintainer's ruling: drop the test counts from ASSURANCE.md rather than
regenerate them).** ASSURANCE.md no longer states a python test count or a shell-suite count, so
there is no figure for a tool to write or a gate to read: `tools/sync_assurance_counts.py`, the
count gate (`tests/py/test_assurance_counts.py`'s two count classes) and their eight test files
were removed in the same commit. The figure was the commonest conflict between concurrent
branches, since every test-adding branch edited the same line. The text below is the record of
what held until then.

**`tools/sync_assurance_counts.py` either leaves ASSURANCE.md stating exactly the python count
and the shell-suite count the count gate (`tests/py/test_assurance_counts.py`) checks, or exits
non-zero naming the cause and leaves ASSURANCE.md byte-identical — it never writes a figure
taken from a failed collection.**

*Instance that earned it:* the figures were hand-typed, so every commit that added a python test
was red on `test_python_test_count_matches_collection` until a follow-up commit fixed the number
— six count-only mainline commits between 1 and 18 October 2026, and 92cb076 needed a hand
landing because the commit before it was red. The gate stays exactly as strict; the tool is the
author's same-commit route to making it true, and the gate's failure message names it.

- Site derivation: the gate and the tool share one definition of what is counted and where it is
  read (`COLLECT_ARGV`, `COLLECTED`, `PYTHON_ROW`, `SHELL_ROW` in the tool, imported by the gate),
  so there is one collection and no second copy to drift.
- Pin: `tests/py/test_sync_assurance_counts_certify.py` (landed by `18b65ff`; certify `20261022T015228Z`, red end by mutation: the earlier certify `20261018T223105Z` was parked because the tool does not exist at its pre_fix).

**Amendment, 21 Oct 2026 (the clean-checkout clause): the count the tool writes and the gate
checks is the count a clean checkout of the commit gives — the gate fails, naming the cause, on
every collection the tool refuses (a non-zero pytest exit, or a summary reporting an error), a
`tests/py` test file or `tests/test-*.sh` suite that git does not track (untracked or ignored)
is left out of both counts, and pytest's singular `1 test collected` is read as 1.**

*Instance that earned it:* the round-1 review of 0b27e7d (a private review record, N2/N3/N5) measured all three: pytest printed
`1197 tests collected, 1 error` and the gate passed on 1197 while the tool refused; one
untracked probe test made the tool write 1198 and the gate pass in that tree while a clean
checkout was red; and a one-test collection would be refused as a failed collection.

- Site derivation (supersedes the bullet above): the gate calls the tool's
  `collect_python_count` and `count_shell_suites` and catches its `Refused`, so the gate
  refuses exactly what the tool refuses and counts exactly what it counts. "Not tracked" is
  `git ls-files --others` under the engine's own `.git`; an engine with no `.git` of its own
  (an unpacked release) has nothing untracked and is counted whole.
- Not reached (closed by the index clause below): a TRACKED test file's uncommitted edits are
  still counted, so a figure written from an unstaged added test function in an existing file
  can still be red in a clean checkout. Closing that means collecting the index, not the
  working tree.
- Checks: `tests/py/test_assurance_counts.py` `TestTheGateJudgesWhatACleanCheckoutCollects`
  (the gate on fixture engines, the clean-checkout claim on a fresh clone with a control) and
  `tests/py/test_sync_assurance_counts.py` (the tool, `read_collected`).
- Pin (amendment): `tests/py/test_count_gate_clean_checkout.py` (landed by `0af2c12`; certify `20261020T231632Z`).

**Amendment, 21 Oct 2026 (the index clause, amending the clean-checkout clause): the tool and
the gate count what a clean checkout of the commit gives by counting the index — collection
runs over a temporary checkout of the engine's index, and the suites are the index's
`tests/test-*.sh` — so an unstaged edit to a tracked test file, a tracked file deleted only from
the working tree, and an untracked or ignored file change neither count, while a staged file
counts in both, being part of the commit about to be made; and every git call either makes runs
with `GIT_*` stripped from its environment, so a `GIT_INDEX_FILE` or `GIT_DIR` set by a hook
cannot name another index.**

*Instance that earned it:* the clean-checkout clause above disclosed that an author who adds a
test function to an existing tracked file and runs the tool before staging writes a figure a
clean checkout of the commit cannot reproduce, so the gate goes red at the landing; and the
`GIT_*` stripping that clause relied on was pinned by nothing (certify 20261020T230413Z, notes[0],
notes[1]).

- Choice: collect a checkout of the index, not refuse a dirty tree. The gate shares the tool's
  collection, so a refusal on dirty tracked test files would redden the whole suite whenever an
  author is mid-edit; the tool instead names each left-out file on stderr ("has unstaged
  changes", "git does not track it"), so an edit meant for this commit is `git add`ed and the
  tool run again. In a clean checkout — the landing — the index is the commit, so the gate
  judges the commit; before a commit it judges the commit being made, the same tree the tool
  counted, and the two cannot disagree. An engine with no `.git` of its own has no index and is
  counted as it stands.
- Site derivation: `counted_tree` (`git checkout-index --all --prefix=<tmp>/`) feeds
  `collect_python_count`; `count_shell_suites` reads `git ls-files`; `untracked_tests` and
  `unstaged_tests` name what is left out; all four go through the tool's one `_git`, which
  strips `GIT_*`.
- Not reached (closed by the summary-line clause below): the ASSURANCE.md the gate reads is the
  working-tree copy, not the index's, so a
  figure the tool wrote and the author did not stage still passes the gate before the commit;
  the commit itself is then red, which the gate reports at the landing.
- Checks: `tests/py/test_count_gate_index.py` (black-box on copies of the engine: an unstaged
  added test function, with the tool's figure green in a fresh clone and a control; a tracked
  test and suite deleted from the working tree; a staged new test file; a committed
  `.gitignore` rule, and a file force-added past it; `GIT_INDEX_FILE` naming another index).
- Pin (index clause): `tests/py/test_count_gate_counts_the_index.py` (landed by `00f56e1`; certify `20261024T041355Z`). Not covered by the check: `GIT_WORK_TREE` and other `GIT_*` variables beyond `GIT_INDEX_FILE` and `GIT_DIR`, and a staged deletion of a tracked test file whose working-tree copy is restored.

**Amendment, 21 Oct 2026 (the unresolved-index clause, amending the index clause): the tool and
the gate refuse, naming the files and writing nothing, while the index holds an intent-to-add
(`git add -N`) or an unmerged (conflict stage 1 to 3) entry for a `tests/py` test file or a
`tests/test-*.sh` suite — never a figure that counts such a file in one count and not the
other.**

*Instance that earned it:* the round-3 review of 3b1dac0 (a private review record): with a new suite
and a new 2-test file added with `-N`, the tool wrote 25 suites and 1228 tests, which no commit
holds (`ls-files` counts an intent-to-add entry, `checkout-index` writes it empty); and with a
test file unmerged mid-rebase, `checkout-index` skipped it and the tool wrote a figure leaving
out the whole file, saying it was "counted as staged".

- Site derivation: every read of the index in the tool goes through `counted_tree` or
  `count_shell_suites`, and both call `refuse_unresolved_index` first; `unstaged_tests` is
  de-duplicated.
- Pin (unresolved-index clause): the intent-to-add and unmerged cases of `tests/py/test_count_gate_index.py` (landed by `b9c2ffd`; certify `20261021T062026Z`, which ran them red at `ce71167` and green at `5374ebe` and added no check of its own).

**Amendment, 26 Oct 2026 (the index-read clause, amending the unresolved-index clause): the tool
finds an intent-to-add entry by reading the index itself — what `ls-files` lists under tests/
and a tree written from the same index does not record — so an intent-to-add entry is refused
whatever the working tree holds for it, one a rename pairs with a deleted tracked file and one
whose working-tree copy is deleted included.**

*Instance that earned it:* the first-contact review of the units landed since round 4
(a private review record): the clause above found intent-to-add entries as
`git diff --diff-filter=A`, a working-tree view. `mv` a suite and `git add -N` the new name, and
`diff` reports a rename, the filter lists nothing, and the tool wrote 25 suites where both a
plain commit and `commit -a` hold 24; `git add -N` a new suite and `rm` it, and `diff` reports a
deletion, and `--check` said "stale" instead of refusing.

- Site derivation: `_intent_to_add` is the one read of intent-to-add, and
  `refuse_unresolved_index` its only caller (after unmerged entries, which `write-tree` refuses).
  `write-tree` runs on a copy of the index into a scratch object directory, so the engine's index
  and objects are untouched. The other working-tree `diff` of tests/, `unstaged_tests`, pins
  `--no-renames`, so a renamed file's old path is named as left out.
- Pin (index-read clause): `tests/py/test_count_tool_ita_index_read_certify.py` (landed by the commit that carries it; certify `20261026T015652Z`, red at `4d3b8fd` 4 of 7, green at `e07141c` 7 of 7).

**Amendment, 21 Oct 2026 (the summary-line clause, amending the index clause): the tool and the
gate read the collected count only from pytest's final summary line, matched whole — a node id
or any other line of the output that contains "N tests collected" never supplies the figure, and
output whose last line is not a summary is refused — and they refuse, naming it, a summary that
says tests were deselected (`S/N tests collected (D deselected)`), an error in that shape
included; and the figures the counts are held to are read from the same index as the counts, so
the gate and the tool's `--check` fail on a figure written and not staged, and name
ASSURANCE.md's unstaged copy.**

*Instance that earned it:* the round-2 review of 409b0c5 (a private review record, N1, N7): one tracked test parametrized with the id
`7 tests collected` made the tool write 7 and the gate pass while pytest's summary read 1223,
because the pattern took its first match anywhere in output that lists every node id above the
summary; and the deselected shape was read as its total with the error group missed. The index
clause above disclosed the other half: a figure the tool wrote and the author did not stage
passed the gate before the commit and was red at the landing.

- Site derivation: `read_collected` is the one reader of pytest's output (the gate reaches it
  through `collect_python_count`); it matches `COLLECTED` whole against the last non-empty line
  of stdout. `COLLECT_ARGV` passes `--color=no`, so a forced colour cannot make the summary
  unreadable. The gate's `_documented` reads `stated_doc` (the index's ASSURANCE.md, `git show
  :ASSURANCE.md`; the file itself outside a checkout), as does the tool's `--check`; the tool's
  write still edits the working-tree file, and says so when the result is unstaged. Class sweep
  (21 Oct 2026): no other reader of pytest's summary in `tools/`, `tests/` or the author's promote script,
  which reads pytest's exit code only; `tests/run.sh` reads suite exit codes.
- Checks: `tests/py/test_sync_assurance_counts.py` (a fixture engine with the id
  `[7 tests collected]`; `read_collected` over output shapes, by subTest so no sample becomes an
  id; the deselected shape, unit and by a deselecting conftest; `--check` on an unstaged figure)
  and `tests/py/test_assurance_counts.py` `TestTheGateJudgesWhatACleanCheckoutCollects` (the
  same three on the gate).
- Pin (summary-line clause): `tests/py/test_count_summary_line_certify.py` (landed by `bee7f97`; certify `20261021T064715Z`).

## `an-idle-session-is-woken-once-per-stretch-of-new-work-and-never-by-its-own-checkpoint`

**`idle-autosave.sh` wakes a session (exit 2, message on stderr) only after
`QQ_IDLE_AUTOSAVE_DELAY` seconds of uninterrupted transcript quiet AND only when the session said
something new — a user prompt, never a tool result, a rewake delivery or slash-command scaffolding —
since its own last checkpoint, where every way the session can checkpoint counts as one (a `qq`
write verb, as the CLI's own dispatcher derives them, run in any command position bash gives it,
or an MCP `update_head` / `qq` call whose structured verb is one) and nothing else does, a baseline
lost from the state dir being recovered from the session's own transcript rather than reset to 0;
and a newer arm of the same session stands the older one down by its stored PID alone, signalling
it only when that PID is the timer that wrote the pid file.** (Amended 2026-11-23 for the idle-autosave series part 2,
items 3a10cd1-12 and -14.)

*Instance that earned it:* the hook's two measured failures in use:
at a 3300 s delay Claude Code's idle compaction (54m19s–55m24s of quiet, 24 of 24 records,
2026-10-23) wrote the transcript first and reset the quiet clock, so the autosave lost the race 22
of 24 times; and a bare `/clear` injected scaffolding records that were counted as activity, so a
cleared session woke hourly only to decline. Then the idle-autosave series (2026-11-14, second brief comparison
on `3a10cd1`): a woken turn that READ its HEAD before declining added a tool_result record that
was counted, so an idle session was woken about hourly for nothing ("cannot loop" was false); an
MCP read whose topic held a write-verb word (`renewal`) counted as a checkpoint and suppressed the
wake for real work; `QUINTESSENCE_DIR=x qq update`, `~/bin/qq update`, a write after `if`/`then`,
and `qq essence`/`save`/`compact`/`delete`/`rm` were not seen as checkpoints; and a kill during the
rebaseline left an empty baseline read as 0. Its part 2: the 2-day tidy deleted `act-<sid>` and
`armstamp-<sid>`, so a session resumed after more than two days took the first-arm path at baseline
0 and was woken once with nothing new (A1 N3); and the supersede signalled any live PID whose
cmdline held `idle-autosave`, so a stale pid file whose PID was reused by another session's timer
or a `vim idle-autosave.sh` killed that process (D2 finding 4, probe `p3-supersede.sh`).

- Site derivation: the fire is the single `exit 2` after the poll loop in `idle-autosave.sh`; the
  gate is `cur > base` over `actcount` (one boolean per user-type record; a record whose content
  is only `tool_result` blocks is false); the rebaseline is `own_checkpoint_since`, which reads the
  session's own transcript: Bash commands through `quote-mask.py` (the bash-aware,
  length-preserving mask) with `qq <write-verb>` anchored to command position (after a separator
  or `(`, any run of reserved words, prefix commands and `NAME=value` assignments, the binary bare
  or path-qualified), MCP calls by tool name `mcp__<server>__update_head` / `mcp__<server>__qq`
  and the latter's `args[0]`; the write verbs are the one `WRITE_VERBS` list both matchers read.
  Every state-file write goes through `put` (temp + rename), the activity count taken before it.
  A missing `act-<sid>` or `armstamp-<sid>` (first arm, the tidy, a moved state dir) takes
  `recovered_baseline`: `actcount` up to the later of the session's last own checkpoint
  (`own_checkpoints`, the same matcher) and its last own wake delivery (a user record holding
  `WAKE_MARK`, the fire message's own words). Supersede reads `timer-<sid>.pid` and signals only a
  live PID whose `/proc/<pid>/cmdline` names idle-autosave AND whose start (`/proc/<pid>/stat`
  starttime + `/proc/stat` btime) is no later than the pid file's mtime: the timer writes that file
  itself while alive, and two live processes never share a PID, so such a process is the writer.
  Class sweep: the hook signals no process by name or pattern anywhere; its one `kill` is this one.
- Checks: `tests/test-idle-autosave.sh` cases (a)–(h) (fixture transcript, DELAY=1/POLL=1; the
  clock-reset case runs DELAY=4); `tests/test-idle-autosave-checkpoint-recognition.sh` (1)–(5)
  (producer-shaped tool_result and MCP tool_use records; the reads that are not checkpoints and
  the write forms that are; a kill inside the rebaseline's count); `tests/py/test_idle_autosave_write_verbs.py`
  derives the CLI's write verbs from `qq`'s dispatcher (a verb whose handler calls
  `quintessence.write`, less `reindex`/`check`, named with the reason) and fails when
  `WRITE_VERBS` differs; `tests/test-setup-wire.sh` pins that `--wire-claude` emits
  `async`/`asyncRewake`/`timeout`/`rewakeMessage` and is idempotent;
  `tests/test-idle-autosave-timer-settings.sh` (4) (no state: the last record a checkpoint, or a
  delivery built from the text a real fire writes, gives no wake; a prompt after either wakes; end
  to end through the 2-day tidy) and (5) (a live idle-autosave-named PID that started after the pid
  file was written survives; the session's own older timer is still superseded).
- Not covered: the rewake delivery's literal text (`Stop hook feedback`) and the MCP record shape
  are taken from the producer's documented form, not from a captured transcript of this product's
  server; `put`'s rename (as against the count-before-write ordering, which (5) pins) closes a
  window of one `printf` and has no test. The start-time check is whole seconds (btime is), so a
  PID reused within about a second of the pid file's write would still be signalled; the timer
  lives at least POLL after writing it, so that needs a kill from outside inside that second. Where
  `/proc` cannot be read nothing is signalled, and the older timer stands down at its next poll.

## `every-idle-autosave-setting-fires-as-configured-or-is-refused-where-the-operator-sees-it`

**Every `QQ_IDLE_AUTOSAVE_DELAY`/`QQ_IDLE_AUTOSAVE_POLL` setting `idle-autosave.sh` accepts fires as
configured before the hook entry's timeout can kill it — at DELAY of continuous quiet, or, when
transcript writes that are not a turn keep restarting that clock, at the hook's own deadline,
which is at least DELAY after the Stop — and every setting it cannot honour (outside config.py's
`int` grammar as `_qq_int_key` reads it, a POLL of 0, more than 9 digits, a DELAY + POLL the timeout
cannot hold) is refused where the operator
sees it: the Stop arms nothing and exits 2 at once naming the key, the value, the layer and the
reason, once per session per reason, and `setup.sh --wire-claude` prints the same refusal; the
timeout setup.sh writes follows the configured DELAY/POLL, and the hook is told it.**

*Instance that earned it:* the idle-autosave series (2026-11-14, second brief comparison on `3a10cd1`): the hook
entry's timeout was a fixed 3600 that `setup.sh` wrote back over a raised one on every run, so a
DELAY near 3600 was killed silently and CONFIG.md's "keep the timeout above this" could not be kept
(3a10cd1-7; D1 5, D2 6: entry 7200 + DELAY 5000 → reset to 3600); the timeout ran from the Stop
while the quiet clock restarted on any write, so a non-turn write late in the stretch let the
timeout kill the timer first (-8; D1 6, `timeout 3.6` with a touch at 1.2 s: rc 124); `3000s` /
`50m` made the `[ -ge ]` test error on every poll and the hook never fired, saying nothing (-9);
and POLL=0 spun a core for the whole delay while POLL=x wrote 3685 `sleep` errors (-10; D2 5).

- Site derivation: the settings reach the hook at one place, the `DELAY=`/`POLL=` reads through
  `_qq_int_key` after `qq-config.sh` is sourced (a refusal there is kept as the key's reason, not
  read as a number), and are used in three: the poll loop's `sleep`, its quiet test and its
  deadline. All three sit after the REFUSE block, the hook's only path to the ARM block, so the
  grammar/range check (`settings_refusal`, which `--required-timeout` also runs) and the fit check
  bind every use. The timeout reaches the hook from the entry's command (`--timeout N`, legacy
  3600 when absent); its writers are `setup.sh`'s `_idle_timeout` (from `--required-timeout`) and
  `hooks/hooks.json`. The kill it guards against is Claude Code's, counted from the Stop, so
  `deadline = START + TIMEOUT - MARGIN` with `START` taken first thing.
- Checks: `tests/test-idle-autosave-timer-settings.sh` (1) (`3000s`, `50m`, file-sourced `3s`
  naming the config file, POLL `0` and `x`, empty, `-5`: exit 2 at once, a few lines, nothing
  armed; the same refusal silent at the next Stop, a different one said; `02`/`01` and `08`/`09`
  read as decimal and fire), (2) (DELAY 20 under `--timeout 10` and DELAY 3600 with no `--timeout`
  refused; a fitting DELAY fires; `--required-timeout` prints 5600 for 5000/60 and 3600 at the
  defaults and refuses POLL 0; hooks.json's `--timeout` equals its `timeout`), (3) (writes every
  2 s under `--timeout 10`, DELAY 4: fires at the deadline, rc 2 within 9 s, where the base was
  killed, rc 124; a user record appended since the arm: stands down, rc 0, pid file removed);
  `tests/test-setup-wire.sh` idle cases (DELAY 5000 → 5600; a 7200 kept, said, and a no-op re-run;
  a legacy 3600 raised to 5600 and said; `3000s` printed as `✗ idle-autosave: …` with the default
  timeout written; each run in a scratch HOME and config file).
- Not covered: Claude Code's own handling of `timeout` on an async hook (that it kills at the
  entry's `timeout` counted from the Stop) is taken from the reviewers' probes, which stood in
  `timeout(1)` for it, not from a capture. At the deadline a turn is recognised by any user-type
  record past the arm's last line; a turn that began and whose Stop hook failed leaves this timer
  standing down with no successor. A refusal is seen by the session (exit 2) and by setup.sh.
  `qq doctor` and `qq config set` apply the number grammar to these keys
  (a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only); the hook's range checks
  (POLL of at least 1, the 9-digit cap, the fit against the timeout) are the hook's alone, so
  `qq config set QQ_IDLE_AUTOSAVE_POLL 0` is accepted there and refused at the next Stop.

## `the-quote-mask-reads-heredoc-bodies-as-bash-reads-them`

**`quote-mask.py` masks a command the way bash lexes it, heredoc bodies included — a `qq` write-verb
inside a body never reaches command position in the mask and a quote inside a body never masks code
after the terminator — and a scan whose output is not its input's length raises `MaskMismatch`, the
CLI printing nothing for such a command so the caller reads no match and errs toward waking once
more rather than toward suppressing a wake.**

*Instance that earned it:* the 3a10cd1 port predated the 2026-10-26 heredoc reader of the quote mask it was ported from, so
a `cat > f <<'EOF'` body with a line starting `qq update` folded to `;qq update …`, matched the
command-position grep, and absorbed the session's genuine activity at the next Stop (and an
apostrophe in a body masked a real write after the `EOF`).

- Site derivation: the single scanner in `quote-mask.py` (`_scan` and `_bodies`), reached only from
  the CLI `main()` and its one grep consumer `own_checkpoint_since` in `idle-autosave.sh`; the
  length check is in `_run`, the refusal in `main()`.
- Check: none yet — certify pending.

## `switching-off-the-idle-autosave-stands-down-the-armed-waiter`

**A Stop run with `QQ_IDLE_AUTOSAVE_DISABLE=1` performs the stored-PID supersede for its session
(cmdline-verified, never by pattern) before exiting 0, so turning the autosave off mid-session never
leaves the waiter armed by the previous Stop to wake the session later.**

*Instance that earned it:* the disable exit was the hook's first act, ahead of the supersede block,
so the user RELEASE-NOTES tells to set `QQ_IDLE_AUTOSAVE_DISABLE=1` to turn it off was still woken
once more, up to ~50 minutes later, by the waiter armed before the config edit.

- Site derivation: the one path from sourcing `qq-config.sh` to the disable exit in
  `idle-autosave.sh`; the supersede is read-only on state, so a disabled hook still creates no
  state dir (pinned by `tests/test-idle-autosave.sh` (g), which this sentence does not re-pin).
- Check: none yet — certify pending.

## `an-armed-idle-waiter-stands-down-when-the-autosave-is-switched-off`

**An armed idle-autosave waiter re-reads `QQ_IDLE_AUTOSAVE_DISABLE` (environment over config file,
the file through `qq-config.sh`'s own parser) after every poll, so it never exits 2 once the key
it would resolve at that moment is `1`, whether or not another Stop runs in its session.**

*Instance that earned it:* eb06838 moved the supersede ahead of the disable exit, which stands an
armed waiter down only when a LATER Stop runs; the waiter's poll loop never read the key again, so
a user who set `QQ_IDLE_AUTOSAVE_DISABLE=1` in the config file while a session was already idle was
still woken once more, up to ~50 minutes later (review round 2, probe-disable-r2.sh P3: rc 2).

- Site derivation: every path in `idle-autosave.sh` from arming (`echo "$$" > "$pidf"`) to the
  `exit 2` passes through one of the poll loop's two `break`s (quiet for DELAY, or the deadline;
  amended for the idle-autosave series part 2), both after the loop body's check that follows each `sleep`, so that
  check is the one site; the start-of-hook disable exit uses the same `disabled_now`. The refusal
  `exit 2` (a setting the hook cannot honour) comes after the start-of-hook disable exit.
- Check: none yet — certify pending.

## `digest-order-is-the-same-on-every-host`

**What `qq` prints, and what a test of it concludes, does not depend on which coreutils or which
locale the host has: no ordering qq shows and no verdict a test reaches is left to a host
program's unspecified behaviour — `sort`'s tie order, how much `head` reads before it exits.**

*Instance that earned it:* the 7cc174e release went red on GitHub on 23 Oct 2026 when
`ubuntu-latest` became ubuntu-26.04, whose coreutils package is `9.5-1ubuntu2+0.0.0~ubuntu25`
— uutils, by inference from that version string; rust-coreutils 0.0.30 reproduces both here.
`_rank_by_epoch` shelled out to `sort -t$'\t' -k1,1nr` to copy the bash engine's tie order, which
is `sort`'s last-resort whole-line compare: GNU sort in en_US.UTF-8 lists `extra10` before
`extra1`, GNU sort in a C locale and uutils sort in any locale list it after. And
`test_menu_piped_into_a_closing_reader_dies_quietly_like_bash` piped into `head -1`: GNU head
exits with qq still blocked at 73 KB, uutils head reads all 112 KB first, so qq never meets a
closed pipe and exits 0.
The full suite run with uutils first on PATH found a third, latent one that CI's runner did not
show: `test-idle-autosave.sh` (d) made its bystander with `exec -a idle-autosave-bystander sleep`,
and multicall uutils picks its tool from argv[0], so that bystander exited at once and read as
killed by the hook.

- Site derivation: every `subprocess` call in `quintessence/` and `qq` (all are git, systemctl,
  ss, ssh or bash probes of the host itself, none a text filter qq's output passes through), and
  every external program a test's verdict passes through (found by running the whole suite with
  uutils first on PATH, not by a hand-list). Ties now break by slug in-process
  (`sorted(rows, key=lambda r: (-r[0], r[1]))`); the pipe test's reader takes one byte and exits,
  and the test asserts the menu outgrows the pipe (`F_GETPIPE_SZ`) rather than assuming it.
- Not covered, on purpose: `store._locale_sort_key` orders menu and list output by the process's
  own LC_COLLATE. That is deterministic for a given locale and is the documented behaviour, not an
  implementation's accident.
- Checks: `tests/py/test_cli.py` `TestDigestOrderIsTheSameOnEveryHost` (subtests for LC_ALL
  en_US.UTF-8, C.UTF-8 and C, and for a reversing `sort` first on PATH; red at the base under
  en_US.UTF-8 and the stub); `digest-over-max-quirk.golden` regenerated for slug order;
  `tests/py/test_dispatcher.py` `test_menu_piped_into_a_closing_reader_dies_quietly_like_bash`
  (red with the `except BrokenPipeError` handler mutated away, green 50 of 50 runs, green with
  uutils head first on PATH); `tests/test-idle-autosave.sh` (d) precondition, which asserts the
  bystander is alive with a cmdline naming idle-autosave before the kill check reads it (red with
  the renamed-`sleep` bystander under uutils, green under GNU and uutils). Whole-suite sweep:
  `tests/run.sh` with `/usr/lib/cargo/bin/coreutils` (rust-coreutils 0.0.30) first on PATH, under
  the en_US.UTF-8 that `run.sh` pins (the digest subtests cover the other locales). The one
  remaining uutils-only red, test-tsk `stop after lost race left no marker`, is a timing race in
  that test's start, not this class: the loser renames its `.run` into place before the live
  unit's bash has opened its own, so the live unit runs `true`; waiting for the live job's start
  line before racing turns it 0 of 5 red from 2 of 3.

## `the-shell-and-python-loaders-name-the-same-config-file`

**For every value of `HOME`, `QQ_CONFIG`, `XDG_CONFIG_HOME` and `QQ_REDACT_FILE`, every shell
function that builds a path of the config-file family names the same file the python `Config`
resolves for it, a leading `~` or `~/` expanded against `HOME` on both sides.**

*Instance that earned it:* 34d19e1 taught `Config._bootstrap_config_path` to expand a literal
`~` and said "the shell side expands it too", which was false. With `QQ_CONFIG='~/qq.conf'`
reaching hooks unexpanded (a settings.json `env` value, a systemd `Environment=` line), `qq config
set QQ_IDLE_AUTOSAVE_DISABLE 1` wrote `$HOME/qq.conf` and reported success while every bash entry
point read `./~/qq.conf` under its cwd, so the armed idle waiter still exited 2 (fix-review
qq-idle-autosave-2026-10 second leg, `tests/review-instruments/idle-autosave-switch-off-routes-probe.sh`
R5: rc 2 after 8 s; rc 0 after 1 s with the fix) and every other key in that file was ignored by bash.

- Site derivation: `derived_shell_sites()` in `tests/py/test_config_path_parity.py` — every
  function in a `git ls-files` shell file outside `tests/` (`*.sh` or an `sh`/`bash` shebang) whose
  non-comment lines expand `QQ_CONFIG`, `XDG_CONFIG_HOME` or `QQ_REDACT_FILE`; today
  `qq-config.sh:_qq_config_file` and `qq-redact.sh:_qq_redact_file`, both through `_qq_untilde`.
- Check: `tests/py/test_config_path_parity.py` (site set equals the parity table; 768-case matrix
  of bash vs `Config.config_path` / `get_path("QQ_REDACT_FILE")`; a `~/` QQ_CONFIG key reaches
  bash), red at ce958e0 (481 failed with both loaders reverted, 240 with `qq-redact.sh` alone).
  The matrix walks every family variable at `""` (pinned by
  `test_every_family_variable_is_walked_empty`), and
  `test_an_empty_qq_redact_file_switches_shell_withholding_off` asks `qq_redact_active` /
  `qq_slug_redacted` with a populated default list on disk; `tests/test-config-family-path-parity.sh`
  (the certifier's check, 42 cases) asks the same both ways. Red at 0f35e8c: 97 failed (96 matrix
  cells with `QQ_REDACT_FILE=""`, plus the empty-case behaviour subtest), and the shell check 41/1,
  because `_qq_redact_file` read `${QQ_REDACT_FILE:-…}` and named the default list where `Config`
  names no file. The fix reads `${QQ_REDACT_FILE-…}`; `QQ_CONFIG` and `XDG_CONFIG_HOME` keep `:-`
  because `Config` reads their empty value as unset too.
- Not covered, on purpose: `~user` forms, on which `config.py` is itself split
  (`_bootstrap_config_path` keeps them literal, `_expanduser` expands them); bash keeps them literal.
  Nor path keys other than these three that bash reads raw (e.g. `QUINTESSENCE_DIR` in `qq-lib.sh`)
  — SUPERSEDED: those are now held by `every-shell-site-of-a-path-key-names-the-path-config-resolves`.

## `every-shell-site-of-a-path-key-names-the-path-config-resolves`

**For every `path` or `csvpath` key in the `KEYS` registry, and for the XDG bases `config.py`
expands into a path default, every shell site outside `tests/` that reads the key names the path
`Config.get` resolves for the same environment and config file, a leading `~` or `~/` expanded
against `HOME` on both sides.**

*Instance that earned it:* the sibling of `the-shell-and-python-loaders-name-the-same-config-file`,
whose "Not covered" line named it. With `QUINTESSENCE_DIR=~/notes` in the config file (`QQ_ALLOW_RELOCATE=1
qq config set QUINTESSENCE_DIR '~/notes'` wrote it and returned 0) or in an unexpanded settings.json
`env` / systemd `Environment=` value, python used `$HOME/notes` while `qq-lib.sh`'s `QDIR`,
`memory-commit.sh`'s `QQ_MEMDIR` and every `QQ_STATE_DIR` reader named `./~/notes` under the hook's
cwd (fix-review qq-idle-autosave-2026-10 first-contact, `path-key-tilde-sibling-probe.sh`). The
repair is one normalisation, `_qq_untilde_path_keys` in `qq-config.sh`, over both layers; and
`prime-primary-sources.sh`, the one site that never sourced `qq-config.sh`, now does.

- Site derivation: `derived_sites()` in `tests/py/test_path_key_tilde_parity.py` — every non-comment
  line of a `git ls-files` shell file outside `tests/` (`*.sh` or an `sh`/`bash` shebang) that expands
  a key of `KEYS` with type `path`/`csvpath` or an XDG base matched by `resolve_raw("XDG_…")` in
  `quintessence/config.py`; the normalised key lists are compared with the same registry.
- Check: `tests/py/test_path_key_tilde_parity.py` — the key lists equal the registry; every key, at
  seven value shapes (five csv shapes for `csvpath`), in the env and the config-file layer, under two
  spellings of `HOME`, reaches bash as `Config.get` resolves it; every derived `${KEY:-…}`/`${KEY:=…}`
  site expression evaluated by bash equals `Config.get(KEY)`; and every site file sources
  `qq-config.sh` before its first site, or is sourced only by files that do. `setup.sh` is held to
  this like every other file. This bullet first exempted it, on the strength of its own `_untilde`
  loop; the second instance below is what that exemption let through, and e4a3aae removed it from
  the test. Red at d61c812: 490 failed of 4 tests and 824
  subtests. Mutations, each red alone: the normalisation call removed (488), `prime-primary-sources.sh`'s
  source removed (1), one key dropped from the list (21), the csvpath list emptied (33), the XDG bases
  dropped (53).
- Not covered, on purpose: `~user` forms (python defers them to the stdlib, which expands only an
  existing user; bash keeps them literal), and the EMPTY value, on which the engines split on
  defaulting rather than on `~` (`Config` returns `''` for an empty `QUINTESSENCE_DIR`; bash's `:-`
  takes `$HOME/quintessence`).

- *Second instance, from the layer this row's first check exempted:* `setup.sh` read
  `QUINTESSENCE_DIR` and `QQ_MEMDIR` from the environment alone, and the check above let it, on the
  strength of its own `_untilde` loop. A store moved with `qq config set QUINTESSENCE_DIR …` was then
  named `$HOME/quintessence` by a re-run of the installer, and `qq init` made a fresh empty store
  there (certify 20261101T185146Z, not held at 6ec8def3, 6 of 1173 red). `setup.sh` now sources
  `qq-config.sh` after taking its explicit-in-the-environment flags, so it is held to the same rule
  as every other site, and the exemption is gone.
- Site derivation (second check): `tests/test-shell-path-site-parity.sh`, step 1. The keys come from
  `KEYS` (type `path`/`csvpath`), the XDG bases from `re.findall(r"\bXDG_[A-Z_]+\b")` over
  `quintessence/config.py`, and the shell files from `git ls-files` outside `tests/` (`*.sh` or a
  bash/sh shebang). A site is any non-comment line that reads one of those names through a value
  expansion. A presence test (`${K+x}`) reads no value and is not a site, in this check and in
  `derived_sites()` above.
- Check (second): `tests/test-shell-path-site-parity.sh`, the certifier's own check, carried as it
  was written. It runs each site in its script's own context (loaders sourced, earlier assignments
  replayed, functions called) under `env -i` with a throwaway HOME, and compares it with
  `Config().get` over 51 environment/config-file cases. Red at 7aed6ca, with the `setup.sh` fix
  reverted: 6 failed of 1173, all of them `setup.sh:22`/`:23` with the key in the config file.
  Red at d61c812: 123 failed. Mutation of the fix alone (`setup.sh`'s `. "$HERE/qq-config.sh"`
  replaced by `:`): this check 6 failed, and
  `test_every_site_file_normalises_before_its_first_site` red on `setup.sh`.
- Check (third): `tests/test-certify-path-key-shell-sites.sh`, which runs
  `tests/review-instruments/certify-path-key-shell-sites.py`. That certify used to skip `setup.sh` in
  the config-file layer, on the ground that the installer defers to the file through `qq config get`.
  A scratch-HOME install at 7aed6ca refuted the ground, and the skip kept the certify green under the
  mutation above. The skip is gone. Under that mutation the certify now reports 10 disagreements, all
  at `setup.sh:29`/`:30` with the key in the config file; at the tip it reports 2178 agreements and 0
  disagreements.
- What the config file holds after an install. The row is about which path a site NAMES, and it
  does not promise that the file keeps the user's spelling. A file holding
  `QUINTESSENCE_DIR=~/my-store` comes out of `setup.sh` holding `$HOME/my-store` written out in full,
  plus a `QQ_MEMDIR=$HOME/.quintessence-memory` line. The writer is `qq init`, which `setup.sh` calls
  in step 2 (`quintessence/admin.py` `init`). It records `config.get_path("QUINTESSENCE_DIR")`,
  the resolved path, and records `QQ_MEMDIR` because `setup.sh` exports that default into its
  environment. `setup.sh`'s own `_cfg_pref` finds both keys set and writes nothing. Bare `qq init`
  rewrites a `~` value in the same way. Both spellings name the same directory under one `HOME`; a
  config file shared across homes loses the `~`.

## `a-tsk-unit-executes-the-runner-its-own-start-wrote`

**A unit `tsk run` starts executes the runner script that same start wrote, and the job's
`.run`/`.cmd` records describe that start, whatever any other start of the same name does: no
file a start writes before `systemd-run` has created its unit is one another start's unit reads
or another start's records hold.**

*Instance that earned it:* a start that lost the deep duplicate-start
race (a manager mis-reporting the live unit as inactive) renamed its runner onto the shared
`$STATE/<name>.run` the live unit executes, inside the winner's fork-to-first-open gap, and wrote
`.cmd` over the winner's: the refused caller's command ran under the winner's name. Test 4k's
end-to-end marker went red only when the loser won the open (1/200 under the stub, more under
load), and the stress lane counted the substitution and left it out of its exit status.

- Site derivation: the files the unit reads are named by `tsk run`'s `systemd-run` argv (the
  runner, which writes `.log`/`.rc`/`.done` itself); the files a start writes before
  `systemd-run` are the redirect and `mv` targets above that call in `tsk`'s `run` branch —
  at this fix `$tmp` (`<name>:run.tmp.<pid>`), `$cmdtmp` (`<name>:cmd.tmp.<pid>`) and `$runner`
  (`<name>:runner.<pid>.<EPOCHREALTIME>`), all in the `:` namespace no job name can reach;
  `.cmd` and `.run` are written only after `systemd-run` returns.
- Check: `tests/test-tsk.sh` 4k — after the lied-manager race, the file the live unit's
  `ExecStart` names (read from `systemctl --user show`, not from tsk's own record) still holds
  the winner's command, `.cmd` still names it, the `.run` record's inode is unchanged, and the
  stop marker reads 143. Red at 736270e (3 of 76: the unit's runner and `.cmd` held the loser's
  `true`, the `.run` inode moved), deterministically, where the end-to-end marker had passed.
  Mutations, each red alone: the unique runner path reverted to `$STATE/<name>.run` with the
  `.run` record write removed (the unit's runner holds the loser's command; with the new
  `install_failed` cleanup the loser also removes the shared `.run`, 4 failed); `.cmd` written
  directly before `systemd-run` (1 failed). `tests/stress/stress-lied-manager-race.sh` now fails
  on a substitution (ceiling 0): 200 iterations at load average ~21 on 2026-11-02, 1 substitution
  (red) with main's `tsk` at 736270e and 0 with the fix.
- Not covered, on purpose: a start SIGKILLed after writing its runner and before `systemd-run`
  leaves that runner until the next successful start of the name (or `tsk clean`) removes it;
  no age sweep touches runners, since a live job's runner is as old as the job.

## `a-test-oracle-over-paths-does-not-read-the-scratch-directory-name`

**No assertIn or assertNotIn in `tests/py` has a verdict that depends on the name of the
ambient scratch directory: a word or phrase asserted present in, or absent from, a path or an
output that names paths under TMPDIR is read with the fixture's root taken out (a basename, a
name relative to the fixture base, the output with the root replaced), or is a nonce that cannot
occur in TMPDIR, never a fixed word searched for anywhere in the full text.**

*Instance that earned it:* `test_long_lived_instance_sees_a_head_written_after_first_call`
asserted that `"late"` occurred in no full hit path, so it was red at b1130d8 under any TMPDIR
containing `late` (a worker scratch named `...later-round...`) and green under a neutral one.

*Second instance, which widened the sentence from hit paths to any output naming paths:*
fix-review 20261102T222427Z F1. `test_a_directory_wearing_a_temp_name_is_not_listed_as_litter`
asserted `"refused"` absent from a report that lists absolute fixture paths, so it was red under
any TMPDIR holding `refused`, and the grep below could not see an `assertNotIn(word, output)`.

*Third instance, which was in the derivation and not in a test:* fix-review 20261106T104358Z F1.
The probe named below, as committed at bfc2d41, reported 0 sites, exit 0, at a tip where the class
had 85 members by the certify's count. It ran the suite through a bare `TextTestRunner`, which applies no warnings
filter, so `test_search.py`'s `assertNotIn("produced 0 chunks", err.getvalue())`, whose stderr
holds the root only through a ResourceWarning, never reached it, though that test is red under
`python3 -m unittest` with `TMPDIR=.../x-produced 0 chunks-x`. And it reported a call only
when renaming the root two ways changed the answer, which for an `assertIn` happens only on a run
where the assertion has already failed, so the "asserted present in" half was invisible.

- Site derivation (since the third instance): `python3 tests/review-instruments/scratch-name-oracle-probe.py`
  — it runs the whole python suite through `unittest.main` with the argv of `tests/test-py.sh`'s
  `python3 -m unittest discover -s tests/py -p 'test_*.py' -v`, so discovery and the warnings
  setup are that program's, with `assertIn`/`assertNotIn` wrapped. A call is a site when its
  container is a str or bytes holding the scratch root (as given or as its realpath) and its
  member is a fixed word: no `/`, no newline, not the root, and no run of 12+ hex digits (taken
  as a per-run nonce). With the root renamed to carry such a member the membership is true
  whatever else the text says, so an `assertNotIn` site goes red under that name and an
  `assertIn` site cannot fail there, and both are reported on a passing run. At 4c66777, on the
  author's host (1342 tests, 3 skipped): 65 sites in 20 files, 64 `assertIn` and one
  `assertNotIn` (`test_search.py:1509`). The certify's two-root rerun
  (`certify-scratch-name-oracle.py`, on the unlanded branch of fix round 20261106T111005Z) reported
  85 rows at the same tip, keyed by test id, over 68 distinct call sites. Those are the probe's
  65 plus three whose member carries a newline (`test_authgate.py:333`, `:334`,
  `test_refsresolve.py:280`).
- Check (since the third instance): `python3 tests/review-instruments/scratch-name-oracle-probe.py --self-test`,
  which runs its planted cases through the same `unittest.main` path. It must report exactly an
  `assertNotIn` and two passing `assertIn`s of fixed words over a root path, and an `assertNotIn`
  over a captured stderr that holds the root only through a ResourceWarning, and not a path-free
  container or a nonce member. Red at bfc2d41 with each mechanism of the fix reverted alone: the
  bfc2d41 runner (discover plus a bare `TextTestRunner`) misses the warning case, and the bfc2d41
  two-renamings decision misses both `assertIn` cases. The whole probe at 4c66777 is exit 0 with 0
  sites as committed at bfc2d41, and exit 1 with the 65 sites above after the change. Those sites
  were the class, unfixed on this mainline until the fix below.
- Fix and gate (fix round 20261106T111005Z, certify 20261106T103903Z NOT HELD at bfc2d41): each
  site's container is read through `unrooted()` in `tests/py/_scratchroot.py`, which replaces every
  spelling of TMPDIR, and the `mkdtemp` name directly under it, with `<scratch>/<fixture>`. The
  sites were rewritten by an AST pass over the certify's VIOLATION lines, not from a hand-list.
  The gate is `bash tests/test-certify-scratch-name-oracle.sh`, which drives
  `tests/review-instruments/certify-scratch-name-oracle.py`: it wraps `assertIn`/`assertNotIn`
  (record only), runs `tests/py` under one scratch root, then re-runs the recorded tests under a
  second root; a site is a call whose container (a string, or a collection of strings) still
  carries the root and whose needle is the same in both runs. It is a `tests/test-*.sh` suite, so
  `tests/run.sh` runs it. Red at bfc2d41 (85 violations, the check carried with the fix not
  applied). The fix round's own landing gate found four more sites in `test_ask.py`'s
  recency-signal tests (`newest-update:` and the update line, over evidence text that names the
  fixture path), which its rewrite had not reached, and a fifth in
  `test_sync_assurance_counts_certify.py:184` (`assurance`, over a refusal naming the fixture
  path), a test that reached main after the fix round was cut; they read through `unrooted()` too,
  and the gate exits 0 after the change. `tests/py/test_scratchroot.py` pins the helper: replacing nothing
  fails 4 of its tests, and keeping the fixture name fails 3.
- Site derivation (second instance, superseded by the one above): the same probe as committed at 8e93495
  — it ran the python suite with `assertIn`/`assertNotIn`
  wrapped, and at every call whose container holds the scratch root it evaluated the membership
  twice: with the root replaced by a neutral name, and by a name carrying the member. A call
  whose two answers differed was a site. It quantified over the calls the suite executes (1342
  tests, 3 skipped, on the author's host at 8e93495), so a skipped test's sites are not seen, and it
  exempted a member carrying 12+ hex digits as a per-run nonce. At 8e93495 it reported nine
  sites: `test_reclaim_legacy_temps.py` (`refused`, `Is a directory`, `Nothing to do`),
  `test_dispatcher.py` (`LEGACY-CALLED`, three calls), `test_admin.py` (`git author identity not
  configured`), `test_atomicio.py` (`temp-name room`), `test_remote_policy_startup.py` (`not
  found`). The reclaim, admin, atomicio and remote-policy sites now read the output with the
  fixture root replaced; the dispatcher's tripwire word carries a per-run `uuid4` nonce.
- Check (second instance): the probe then, exit 1 and nine sites red at 8e93495, exit 0
  after the change (a 0 the third instance shows was blind to `assertIn` and to warning-carried
  text); its `--self-test` then reported a planted path site and not a path-free one or a
  nonce. And each of the five files run under a TMPDIR named after each of the seven words: red
  at 8e93495 for every word (the `LEGACY-CALLED` directory: 3 failed; each other: 1 failed),
  green after the change. Mutations, each red with the change: the reclaim tool listing a
  directory again (`is_dir` filter's `continue` made `pass`, with the test's earlier asserts
  removed) fails the `refused` oracle; `qq reindex` calling the `qq-legacy` stub fails two
  tripwire tests.
- Site derivation (first instance): the assertions in `tests/py/` that apply `in` to a hit path or to a set of them,
  found with `grep -nE 'in (p|h\["path"\]) for' tests/py/*.py` at 61e15ec. That found six
  assertions: `test_search.py` (the `late` pair above, plus the two `secret-topic` assertions in
  `TestRedaction`) and `test_searchcompose.py` (`ptopic` and `u.md` in
  `test_results_carry_the_correct_store_label`, which a TMPDIR containing either word made
  vacuously green). Each now compares `os.path.basename` against the fixture's own file name.
  The redaction tests also use `_nonce_slug`, because the product's matcher
  (`SearchIndex._slug_redacted`) matches a redact entry as a substring of the whole path, so a
  fixed slug under a TMPDIR of the same name redacts every hit, the public fixture included.
- Check (first instance): running the two files under a TMPDIR whose name holds the word. Red at 61e15ec with
  `TMPDIR=<scratch>/scratch-later-round` (1 failed, the `late` test) and with
  `TMPDIR=<scratch>/secret-topic-x` (2 failed, both redaction tests); green after the change
  under those two, under `ptopic-u.md-x`, and under a neutral name (89 passed each time).
  Mutations, each red alone: the test writes `early.md` instead of `late.md` (1 failed, so the
  basename oracle still sees the file's absence); the redact file lists a slug other than the
  nonce (2 failed).
- Gate HOME layouts (ledger N2): `tests/test-certify-scratch-name-oracle.sh` runs the instrument twice,
  once as the host has it and once with `HOME=/nonexistent-qq-scratch-oracle-home-<pid>` (a path
  that shares no leading directory with TMPDIR and is never created; `QQ_CHECK_HOME` overrides it).
  On a host where HOME and TMPDIR share a leading directory, reverting `a2f64ea` read green in the
  first run; it is red in the second, on `test_ask.py` (the recency-signal assertions).
  Runtime cost: the gate now runs the python suite four times in all (two per layout); measured
  on a loaded host, the one-layout gate took 527 s (8m47) and the two-layout gate 675 s (11m15).
  Controls: at main both layouts read 0 sites; a planted `assertIn('fixture', <tmpdir path>)` test is
  red in both. Under the distinct HOME a few unrelated python tests (the export recipe's, and
  two recency-signal ones) fail in the instrument's own suite run; the verdict does not read the
  suite's exit, and they fail identically at main.
- Not covered, on purpose: the gate above takes about 3.5 minutes per layout, because it runs the python
  suite again; the probe is still re-run by hand. Neither layout sees a root that reaches the text
  re-encoded (case-folded, shell-quoted, JSON-escaped), nor one spelled relative to another
  directory the check does not vary (only TMPDIR and HOME are varied), nor a
  call in a skipped test. `unrooted()` keeps every name below the fixture directory, because those
  names are the test's own and fixed, not ambient. (Superseded: "no gate enforces the shape" held
  until the fix above.) The probe
  does not see a plain `word in text` outside an assert call, a membership wrapped in
  `assertTrue`, or a container naming the root by a symlinked spelling it did not resolve. It
  exempts a member carrying a newline or a `/`, which a directory name built for normal use does
  not hold; the certify's rerun counts the three newline members. It reads only str/bytes
  containers, because `in` over a collection is equality and a member with no `/` cannot equal an
  element naming the root. It sees text that `tests/test-py.sh` produces under `unittest.main`'s
  warnings setup, and none that a `-W` or `PYTHONWARNINGS` given to only one of the two would
  produce. In
  `test_reclaim_legacy_temps.py` the `Is a directory` assertion in the `--dir` test does not go
  red when the tool lists a directory again (the directory has no sibling there, so `--delete`
  does not claim it); that weakness predates this change and is not this sentence's. In production the redaction matcher's substring rule is applied to a HOME-relative
  path, and whether it should stay a substring rule is the open redaction-scope question in
  `_filter_redacted`'s docstring, not something this test change decides.

## `the-scratch-name-oracle-probe-reports-every-call-the-suite-makes-with-a-fixed-word-over-the-root`

**Run over `tests/py`, `tests/review-instruments/scratch-name-oracle-probe.py` reports every
assertIn or assertNotIn call that `tests/test-py.sh`'s run of the suite makes with a fixed word
as its member and a str or bytes container holding the scratch root, whichever of the two
methods it is, and whether the root reached that text through a program's output or through a
warning.**

*Instance that earned it:* fix-review 20261106T104358Z F1, told in full as the third instance of
`a-test-oracle-over-paths-does-not-read-the-scratch-directory-name` above. The probe as
committed at bfc2d41 was that row's derivation and reported 0 sites, exit 0, at 4c66777, where
there were 65.

- Site derivation: the calls themselves, derived by a second instrument that shares none of the
  probe's runner or decision code: fix round 20261106T111005Z's
  `certify-scratch-name-oracle.py` two-root rerun, as kept on that round's unlanded branch. At
  4c66777 it found 68 distinct call sites, which are the probe's 65 and three whose member holds
  a newline. Those three are outside "a fixed word" (the probe's stated exemption above).
- Check: `python3 tests/review-instruments/scratch-name-oracle-probe.py --self-test`. It is red at
  bfc2d41 with each mechanism reverted alone: the bare-`TextTestRunner` runner misses the
  warning-carried case, and the two-renamings decision misses both passing `assertIn` cases.
  It is green after the change.
- Not covered: the self-test plants cases and does not run `tests/py`. The whole-suite agreement
  with the second instrument was seen once, by hand, at 4c66777. No gate runs either instrument.

- Fix round 20261106T140215Z: certify 20261106T133501Z found this sentence NOT HELD at 2b8422fd
  (8 of 24 planted sites missed: those whose child program imports the engine from a cwd outside
  it). Its class is the row below; its check, `tests/test-certify-scratch-name-oracle-probe.sh`,
  is carried and is green after that fix.

## `the-scratch-name-oracle-probe-runs-the-suite-in-the-environment-test-py-sh-gives-it`

**`tests/review-instruments/scratch-name-oracle-probe.py` runs the suite by running
`tests/test-py.sh` itself, so every test it observes, and every child process that test spawns,
sees the cwd and environment test-py.sh gives the suite, and no copy of those settings is kept in
the probe.**

*Instance that earned it:* certify 20261106T133501Z of the row above. At 2b8422fd the probe
re-created test-py.sh's settings by hand (cwd, scratch `QQ_CACHE`, unset
`CLAUDE_CODE_SESSION_ID`) and missed `PYTHONPATH=$ENGINE`, which test-py.sh exports to every
child. A test whose child imported the engine from a cwd outside it failed under the probe, so
its sites were never reported. Latent over the real `tests/py` (1342 tests, 137 calls, 65 sites
with or without the fix, measured at 2b8422fd and again after it).

- Site derivation: `grep -nE '^\s*(export|unset|cd|: "\$\{)|[A-Z_]+=.*python3' tests/test-py.sh`
  lists the settings test-py.sh makes. The probe binds all of them, and any added later, by
  construction: it puts a `python3` shim first on PATH, runs `bash tests/test-py.sh`, and runs the
  suite inside the process test-py.sh's own `python3 -m unittest` call starts. The shim leaves
  PATH before any test runs. A test-py.sh whose python3 call is not `-m unittest` is refused
  (exit 2), and so is one that never calls python3.
- Check: `tests/test-certify-scratch-name-oracle-probe.sh` (the certifier's 24-site fixture)
  and case (6) of `python3 tests/review-instruments/scratch-name-oracle-probe.py --self-test`
  (a child importing a throwaway engine, under a copy of this tree's test-py.sh). Both are red at
  05a24c4, which is the check carried with no fix. Case (6) is also red with only the outer mode
  reverted to the in-process run. Both are green after the fix.
- Not covered: interpreter flags on test-py.sh's python3 call other than `-m unittest` are refused
  rather than honoured. A TESTNAME run swaps test-py.sh's discover arguments for the names, in
  the same environment.

## `a-reader-that-closes-early-ends-every-entry-point-with-141-and-no-message`

**Every Python entry point in this tree ends through `quintessence.pipeexit.run`, so when the
reader of its stdout closes early it exits 141 with nothing on stderr, on Python 3.13 and 3.14
alike, whichever way its `main` ends — return, `sys.exit`, or an exception.**

*Instance that earned it:* CI on GitHub's ubuntu-26.04 runner (system Python 3.14), run
`41907305771` at the published 883712f: `test_menu_piped_into_a_closing_reader_dies_quietly_like_bash`
read exit 120, and `qq menu | <closing reader>` printed `Exception ignored while flushing
sys.stdout: BrokenPipeError`. A write the pipe cannot take whole returns once its tail fits stdout's
buffer, and 3.14 raised `io.DEFAULT_BUFFER_SIZE` from 8 KiB to 128 KiB: the menu's one ~112 KB
write returned, `main()` returned 0, and the EPIPE surfaced in the interpreter's shutdown flush,
outside every handler. On 3.13 the same write raised inside `main()`, where `qq`'s `except
BrokenPipeError` caught it, so the suite was green on the author's host — but 3.13 has the same
hole for a write a few hundred bytes past the pipe (66,000 bytes into a 64 KiB pipe returns on
both). `qq` was the only entry point that handled EPIPE at all, and none flushed inside a handler.

- Site derivation: every git-tracked file outside `tests/` that parses with `ast` and whose module
  body holds an `if __name__ == "__main__":` block, whatever its name or shebang (`entry_points()`
  in the check; a `.py` file that does not parse is an error, not a skip). Until 2026-11-05 the
  derivation kept an extensionless file only with `python` in its shebang, so the MCP servers
  (`#!/usr/bin/env -S uv run --script`) fell outside it and it derived fewer than this line said
  (fix-review 20261105T123503Z, N1). At this tree that is 14 files: the repo-root scripts, the
  two `qq-*-mcp` servers and `tools/*.py`. The number is held to the derivation by
  `test_the_register_states_the_derived_count`, so adding or losing an entry point moves both.
- Check: `tests/py/test_pipeexit.py`. `TestEveryEntryPointEndsThroughPipeexit` derives the entry
  points through `tests/py/_treefiles.py` and requires each `__main__` block to end in
  `pipeexit.run(...)` with only imports and `sys.path` calls before it (its control refuses
  `sys.exit(main())`, a bare `main()`, work before the call, an `else:` and a different `run`).
  `TestRunUnderAClosedReader` runs `pipeexit.run` under a reader that takes one byte, for a write
  just past the pipe (returns, `sys.exit(3)`, raises) and four pipes (one write, many prints):
  141 and empty stderr each time, and with a reader that drains everything the main's own exit
  (0, 3, 1 with its traceback). Run it under every supported Python; 3.13.5 (system) and 3.14.6
  (uv) both pass. Red at 7499986 in a plain copy on both Pythons: the derivation test names the
  entry points, and on 3.14 `test_dispatcher`'s menu test reads 120. Mutations, each red alone
  on both Pythons unless noted: the flush in `run`'s `finally` removed (the three near-pipe
  cases; on 3.14 also the menu test); the repoint to `/dev/null` removed (the near-pipe cases;
  on 3.14 also many-prints and the menu test); `qq`'s block back to `sys.exit(_main_guarded())`
  (the derivation test and the menu test).
- Not covered, on purpose: inline Python a shell script runs. `qq-redact.sh`'s `python3 -c` writes into a
  command substitution, which reads to EOF, so no reader closes early; `setup.sh`'s `python3 - <<'PY'`
  writes a few lines to the installer's own stdout, where bash takes the SIGPIPE first. And
  `refs-resolve.py`'s "never fail the caller" now means exit 0 except 141 under a closed reader;
  its one caller, `memory-commit.sh`, sends its stdout to /dev/null.

## `the-suite-derives-the-same-files-with-or-without-git`

**A test that derives its sites from the engine tree lists the tree through
`tests/py/_treefiles.engine_files`, which names the same files in a git checkout (`git ls-files`)
and in a plain copy such as an export or a tarball (a walk that leaves out `.git` and what the
top-level `.gitignore` names).**

*Instance that earned it:* the release gate of 2026-11-04 ran `tests/run.sh` in the gated export,
before its `git init`: `test_config_path_parity.py` and `test_path_key_tilde_parity.py` called
`git ls-files`, which exited 128, and `test-py.sh` failed with 3 errors on a tree that was correct.

- Site derivation: `grep -rn 'ls-files' tests/py/*.py` — at this change the two parity tests
  (now through `engine_files`), the count-gate tests (which build their own checkout fixtures and
  ask git about an index on purpose) and `test_refsresolve.py` (which runs git in a fixture repo).
  `tests/test-shell-path-site-parity.sh` already walks the tree when git lists nothing.
- Check: `tests/py/test_treefiles.py`. In a checkout the walk equals git's tracked-and-on-disk
  files plus its untracked-not-ignored ones; the listing holds `qq`, `qq-config.sh` and
  `quintessence/cli.py` and no `__pycache__` or `.git/` path; a fixture's `.gitignore` drops
  `*.log`, `*.pyc` and a non-`.pyc` file inside `__pycache__/`. Red at 7499986: the two parity
  tests in a plain copy (3 errors, `ls-files` exit 128). Mutation: the walk applies no
  directory pattern (the fixture test, red).
- Not covered, on purpose: (superseded by
  `the-export-walk-leaves-out-what-every-gitignore-of-the-tree-leaves-out`, which now carries
  nested `.gitignore` files, negation, anchored and `**` patterns.) What git reads besides the
  tree, `.git/info/exclude` and global excludes, which an export does not carry.

## `the-export-walk-leaves-out-what-every-gitignore-of-the-tree-leaves-out`

**`tests/py/_treefiles.walk_files` names exactly the files on disk that the tree's own
`.gitignore` files at every depth leave in — what git names as tracked files on disk plus
untracked ones that `git ls-files --others --exclude-per-directory=.gitignore` lists, wherever no
tracked file is covered by an ignore file (`no-tracked-file-is-covered-by-an-ignore-file`, below)
— whatever ignore file a tool has written below the top.**

*Narrowed 6 Nov 2026:* the blind certify `20261105T134920Z` read the earlier sentence
("tracked files on disk", unconditionally) as not held: a file force-added under a nested `*`
ignore is named by git and dropped by the walk, and a filesystem walk cannot know a file is
tracked. None existed at `889f248` (`git ls-files -ci` empty). The tracked-file clause is scoped
to the tree the pin keeps, and the pin is its own invariant. The certify's other seven
directions are its check `tests/py/test_treefiles_nested_gitignore_certify.py`, green at
`889f248` and red at `7c39c67`; its eighth now asserts the walk drops such a file and the pin's
instrument names it.

*Instance that earned it:* fix-review 20261105T123503Z (finding 1, at 85c8eab): the walk read only
the top-level `.gitignore` while `test_the_walk_names_what_git_does_not_ignore` built its expected
set with `--exclude-standard`, so after one `python3 -m pytest tests/py -q` the
`.pytest_cache/.gitignore` of `*` that pytest writes put 9 extra paths in the walk and the test was
red on a correct tree — the state of the author's development checkout then; a `.venv/.gitignore`
from `uv venv` did the same, and in an export holding a `.venv` would have pulled site-packages
`__main__` files into `test_pipeexit.entry_points()`.

- Site derivation: `grep -rln '_treefiles\.' tests/py/*.py` — every caller of the walk, directly or
  through `engine_files` in a plain copy: `test_config_path_parity.py`,
  `test_path_key_tilde_parity.py`, `test_pipeexit.py` and `test_treefiles.py` (the grep also lists `_treefiles.py` itself). The rules bind every
  `.gitignore` the walk enters, which `os.walk` derives.
- Check: `tests/py/test_treefiles.py`. `test_the_walk_honours_every_gitignore_the_tree_carries`
  compares the walk with git on a fixture repo holding `.pytest_cache/.gitignore` and
  `.venv/.gitignore` (`*`) and a nested `pkg/.gitignore` with an anchored pattern, an inner-slash
  pattern, `**`, a directory-only rule beside a file of that name, a negation and an escaped `#`;
  `test_the_walk_names_what_git_does_not_ignore` compares it on this checkout, against the same
  `--exclude-per-directory=.gitignore` listing (like with like: an export carries no
  `.git/info/exclude` and no global excludes). Red at 7c39c67 (the fixture test: the nested files'
  paths listed). Mutations, each red alone on the fixture test: nested files not read; negation
  read as exclusion; anchoring off; `**` matching one level only; directory-only rules applied to
  files; the leading-`\` escape not stripped. The top-level `.gitignore` also names
  `.pytest_cache/` and `.venv/`.
- Not covered, on purpose: `.git/info/exclude`, `core.excludesFile` and a `.gitignore` inside a
  directory git leaves out (git does not read one either); an escaped trailing space keeps its
  backslash.
- Not covered, stated (round 2's notes N1 and N2;
  "exactly" holds only for the syntax claimed above): bracket negation `[^...]`, POSIX character
  classes, an inner backslash escape, a byte-order mark (it drops the first rule), and a non-UTF-8
  `.gitignore` (the walk raises) — reopen when any `.gitignore` in the repo or written by a tool
  uses one, or the walk is reused on a tree not authored here; and an untracked symlink to a
  directory, or a nested repository or worktree inside a checkout, where walk and git disagree —
  reopen when a workflow creates either inside a checkout or an export.

## `no-tracked-file-is-covered-by-an-ignore-file`

**No file git tracks in this tree is covered by one of the tree's own `.gitignore` files:
`git ls-files -c -i --exclude-per-directory=.gitignore` lists nothing.**

*Instance that earned it:* the blind certify `20261105T134920Z` of the export walk: a file
force-added under a nested `*` ignore (`gen/pinned.txt`) is tracked, so it ships in a
`git archive` export, but the walk an export runs drops it, so every test that derives its sites
from the walk would skip it silently. None exists at `889f248`; this keeps it so.

- Site derivation: `git ls-files -c -i --exclude-per-directory=.gitignore` — git's own listing
  over every tracked path, which `_treefiles.tracked_under_ignore` runs.
- Check: `tests/py/test_no_tracked_file_under_ignore.py`: this checkout lists none (skipped in an
  export, which has no index to ask); on a scratch repo with a force-added file under `gen/*`
  the instrument names exactly it (the negative's control). Red at: no commit — no tracked file
  under an ignore has existed (`git ls-files -ci` empty at 889f248 and at 5bf872b, where this
  landed); the checkout row is shown red by the `-i` mutation below. Mutations: the instrument returns
  nothing (its control and the certify's eighth row go red); the `-i` filter dropped (this
  checkout's row goes red, listing every tracked file).
- Not covered: `.git/info/exclude` and `core.excludesFile`, for the walk's reason.

## `no-file-object-the-package-opens-is-left-without-a-name-to-close-it`

**No file object the `quintessence/` package opens — the result of any call that returns one
(builtin `open`, any `.open` but `os.open`, `io.FileIO`, `io.open_code`, `os.fdopen`, `os.popen`,
`tempfile.TemporaryFile` / `NamedTemporaryFile` / `SpooledTemporaryFile`, `GzipFile` / `BZ2File` /
`LZMAFile`, `urlopen`, `.makefile`, a called `partial` of an opener, a name the file binds to an
opener) or the pipe attribute of a `subprocess.Popen(...)` call — is the receiver of a method call,
an argument of another call, the iterable of a `for` or comprehension, or a bare expression
statement.**

*Relies on:* the form census of `no-file-object-any-shipped-python-file-opens-is-left-without-a-name-to-close-it`
(`CLASSIFIED_FORMS` in `tests/py/test_no_unbound_file_object_shipped_python.py`), whose corpus
holds every package file. The walk above reads only the positions this sentence names; an opener
in any other position (`yield from open(p)`, `print(*open(p))`, `[*open(p)]`) is red there and
not here (first-contact review 20261109T050553Z note 1). Removing that census as redundant with
this row would leave those positions unguarded.

*Instance that earned it:* fix-review 20261108T080709Z (finding 1): `qq doctor` read CONTRACT.md
as `open(cf, ...).read()` in `admin.doctor`, the same shape 1b43d57 fixed in `search.py`. The
handle is closed only when the interpreter collects it, so a user running `qq doctor` under
`python -X dev` or `-W error::ResourceWarning`, or on a non-refcounting interpreter, met an
unclosed-file warning or a held descriptor from the shipped command.

- Site derivation: `unbound_openers` in `tests/py/test_no_unbound_file_object.py`, an AST walk of
  every `quintessence/*.py` that names each file-opening call that is the `.value` of an
  `ast.Attribute` or a positional or keyword argument of an `ast.Call`. At 8a42d89 it named
  `admin.py:163` and nothing else; at 1b43d57^ it also names `search.py:404`. A `with`-guarded
  open, a named one and a returned one are out of the class, because a caller can close each.
  The sentence is scoped to the package: the same walk names `tools/topology_scan.py:268`, which
  is outside it.
- Check: `tests/py/test_no_unbound_file_object.py`. The walk over the package names nothing; a
  planted `open(p).read()`, `json.load(open(p))` and `os.fdopen(fd).read()` are named while a
  `with`-guarded, a named and an `os.fdopen(os.open(...))` open are not; `admin.doctor` over a
  scratch CONTRACT.md reports the version and raises no ResourceWarning naming CONTRACT.md on the
  warning or the unraisable channel. Red at 8a42d89, with the fix in `admin.py` reverted: the walk
  names `quintessence/admin.py:163` and the doctor case records `unclosed file ... CONTRACT.md`,
  under pytest and unittest alike.
- *Amendment 2026-11-09 (widening, directions above unchanged):* the same walk also names an
  opening call that is the iterable of a `for` statement or of a comprehension / generator
  expression (`for ln in open(p)`, `[l for l in open(p)]`) and one that is a bare expression
  statement (`open(p)`). Fix-review 20261108T105748Z note 1 recorded these three shapes as passing
  the check. The test's parametrised cases plant each (red before the walk change: 9 positive cases
  fail); the walk over the tree names nothing.
- *Amendment 2026-11-10 (widening; the bold sentence now states the 2026-11-09 positions and the
  opener set):* fix-review 20261109T110743Z notes 1-2 measured eight leaking opener forms passing
  both this walk and the census (`opener-identity-probe.py`, retained in that run's deliverables).
  The opener set is now `OPENER_NAMES` in `tests/py/test_no_unbound_file_object.py`, derived from
  the stdlib namespace and not from the corpus: every public `io.IOBase` subclass and every public
  function named `*open*`/`*file*`/`*popen*` of io, os, tempfile, codecs, tokenize, gzip, bz2, lzma,
  tarfile, zipfile, socket, pty, webbrowser, shelve, dbm, wave and urllib.request is either in it or
  in `NOT_OPENERS` with its reason, and `test_opener_set_decides_the_stdlib_namespace` re-enumerates
  them. A whole-stdlib sweep (`stdlib-file-object-openers.py`, 272 importable modules, python
  3.13.5; retained with its output in the deliverables of the run that authored this) found no other
  public opener: its other hits are private modules, platform log streams, and functions that take or
  name a file rather than return one. Beyond the set, `opener_aliases` reads `op = open`,
  `rd = functools.partial(open, p)` and `from io import open as iopen`, a called
  `partial(<opener>, ...)` is an opener, and `Popen(...).stdout` / `.stdin` / `.stderr` is a file
  object. Planted fixtures: 25 openers x 7 positions named, x 2 closable shapes not named. Red with
  the walk reverted to 236c600's predicate: 161 walk subtests (23 openers x 7 positions; the builtin
  `open` and `os.fdopen` rows stay green, the seen-form controls) and 23 census subtests. Each
  mechanism mutated alone reds its own rows: the name set cut to `open`/`fdopen`, the alias pass,
  the partial rule, the Popen-pipe rule. The walk over the tree still names nothing.

## `no-file-object-any-shipped-python-file-opens-is-left-without-a-name-to-close-it`

**No file object that any shipped python file (the `quintessence/` package, `tools/`, or an
extensionless entry point) opens — the result of any call that returns one (builtin `open`, any
`.open` but `os.open`, `io.FileIO`, `io.open_code`, `os.fdopen`, `os.popen`,
`tempfile.TemporaryFile` / `NamedTemporaryFile` / `SpooledTemporaryFile`, `GzipFile` / `BZ2File` /
`LZMAFile`, `urlopen`, `.makefile`, a called `partial` of an opener, a name the file binds to an
opener) or the pipe attribute of a `subprocess.Popen(...)` call — sits anywhere but as the item of a
`with`, the value of an assignment, or a return value.**

*Instance that earned it:* the walk that earned the package-scoped row, run over the shipped tree
outside `quintessence/` at 8a42d89, named exactly one site: `tools/topology_scan.py:268`, where
`main()` read every file of the store as `txt = open(path, ...).read()` inside its per-file
`try:`/`except OSError` block. The package row named that line in its own site derivation and
could not reach it, because its sentence stops at the package boundary — which is the shape of the
miss this row exists to close. The handle is closed only when the interpreter collects it, and
this loop runs once per store file: a `topology_scan` run under `python -X dev` prints one
ResourceWarning per file, and on a non-refcounting interpreter it holds one descriptor per file
until collection, which on a large store is an `OSError: [Errno 24] Too many open files` from the
middle of a scan the user asked for a picture of.

*Why a new row and not a widened sentence:* `no-file-object-the-package-opens-is-left-without-a-name-to-close-it`
quotes the narrow scope in its own text ("the sentence is scoped to the package"), and a certify for
it was already queued against that sentence at the time of writing (`pre_fix` 8a42d89, `post_fix`
21bafcb). Widening a sentence a pending certify quotes verbatim would have that certify certify
words nobody wrote. Widening is the right move when an instance arrives with nothing in flight
(`a-test-oracle-over-paths-does-not-read-the-scratch-directory-name` grew from hit paths to any
output naming paths the same way, above);
here the two sentences stand together, the wider one subsuming the narrower, and the check below
asserts the subset relation so no file can fall between them.

- Site derivation: `shipped_python()` in
  `tests/py/test_no_unbound_file_object_shipped_python.py` — `_treefiles.engine_files` (the tracked
  set in a checkout, the ignore-aware walk in an export) minus `tests/`, filtered by
  `test_assurance_counts._is_python_source` (extension OR shebang, so `qq`, `qq-ask`, `qq-search`,
  `qq-search-mcp` and `qq-remote-mcp` are in and `qq-lib.sh` is not) — walked with the package row's
  own `unbound_openers`. 47 files at fd16978 (30 of them the package), one hit
  (`tools/topology_scan.py:268`), nothing unparseable. A second walk classifies the parent node of
  every opening call in the corpus: at fd16978, 69 `with`-guarded, one named (`atomicio.py:413`,
  `fh = os.fdopen(fd, ...)` with the close in a `finally`), one returned (`httpdirect.py:25`, whose
  docstring says the caller gets a context manager) and the one bare temporary — so the corpus
  contains no form the check has not looked at.
- Check: `tests/py/test_no_unbound_file_object_shipped_python.py`. The corpus is the corpus (entry
  points named, `tests/` and non-python not); the package row's population is a subset of it; every
  opening call sits in a classified form, with a floor of 40 calls so a derivation that stopped
  matching the tree fails instead of going quietly green; the shipped shape (`txt = open(path,
  ...).read()` under a `try:`) is named when planted; and the walk over the corpus names nothing.
  Red at fd16978 with the fix reverted: both the corpus walk and the form census name
  `tools/topology_scan.py:268`, under pytest and unittest alike.
- Not covered, on purpose: `tests/` (a test that plants the shape is what a test of the walk looks
  like — the package row excludes it for the same reason); python written inside a shell here-string
  or a `python -c` argument in `tests/*.sh`, which no AST walk of a `.py` file can see; and anything
  the shared grammar does not call an opener — an alias (`op = open`), `os.open` (an int descriptor,
  excluded deliberately), `tempfile.NamedTemporaryFile`, `getattr(io, "open")`. The same limits the
  package row lives with, now over 47 files instead of 30. *(Superseded 2026-11-10 for the alias and
  `NamedTemporaryFile`, which the opener set now reads; see the amendment below.)*
- *Amendment 2026-11-09 (widening, directions above unchanged):* the corpus walk is the package
  row's `unbound_openers`, so it also names a `for`/comprehension iterable opener and a bare
  `open(p)` statement; `tests/py/test_no_unbound_file_object_shipped_python.py` plants each.
- *Amendment 2026-11-10 (widening; the bold sentence now states what the form census asserts,
  which has always been the stricter of this row's two checks):* the census reads the package walk's
  `is_file_object_expr` with the module's `opener_aliases`, so it counts every opener of the widened
  set (the package row's amendment of this date): 76 opening expressions in the 47-file corpus at
  236c600, 74 `with`-guarded, one named, one returned — the four new ones are `httpdirect.urlopen`
  sites, all `with`-guarded. `test_the_census_sees_every_opener_and_classifies_its_closable_shapes`
  plants a receiver of each of the 25 fixtures (counted `Attribute`, unclassified) and its
  `with`-bound and named-and-closed shapes (classified); red with the walk reverted (23 openers).
- Not covered, on purpose, as of 2026-11-10 (both rows; the walk has no types): `getattr(io,
  "open")` and any other opener reached dynamically; an alias bound other than by a plain `name =`
  or an `import ... as` (`op: Callable = open`, `a, b = open, x`, a default argument); a function of
  this tree that returns an open handle, unless its name is in the set (`httpdirect.urlopen` is, by
  name; a helper `def load(p): return open(p)` called as `load(p).read()` is not); `from os import
  open` used as bare `open` (read as the builtin, the strict side); the stdlib's wrappers of a
  stream the caller already holds (`io.TextIOWrapper`, `io.Buffered*`, `codecs.EncodedFile`), the
  in-memory `BytesIO`/`StringIO`, and every callable `NOT_OPENERS` lists with its reason;
  `HTTPConnection.getresponse()` and `TarFile.extractfile()`, whose result is a view on a handle the
  named connection or archive owns; and a `subprocess.Popen` object itself, which is not a file
  object (`Popen(c).wait()`). Methods are not in the namespace enumeration, so `.open`, `.makefile`
  and the Popen pipe attributes were decided by hand. Kept on the strict side, not exempted: any
  `.open` is an opener, so `webbrowser.open(url)` as a bare statement is named although it returns
  a bool (`test_strict_side_any_dot_open_is_an_opener`); the tree holds none.

## `asks-reason-names-only-what-it-observed`

**qq ask's reason text and result never state a cause the code did not observe, and no single
malformed config entry stops qq ask from starting.** A degraded or stepped-down answer is
read to choose a fix, so a reason that leaves out a rung, quotes a timeout nobody hit, or
drops the failure once a lower rung answers sends the reader to the wrong fix. And `Ask` is
built at import by `qq-ask`, `qq-search-mcp` and `qq-remote-mcp`, so an exception out of
`Ask.__init__` takes all three down over one pasted line.

*Instances that earned it:* the 7ec3e05 reviews: "every rung failed" named only the
rungs that certified and failed, leaving out one that never certified (7ec3e05-2); it ended
"(completion timeout is 120s)" when every failure was an HTTPError (7ec3e05-3); a lower rung's
answer discarded the upper rung's failure (7ec3e05-7); a URL written twice was probed and asked
twice (7ec3e05-8). And `_url_int_entries` let any `[0-9]+` through to an unguarded
`int()`, which CPython refuses over 4300 digits, so one such `QQ_ASK_SLOTS` or `QQ_ASK_BUDGETS`
entry raised `ValueError` out of `Ask.__init__`.

- Site derivation, ladder clause: `Ask._probed_rungs`, the one walk of the ladder (which
  `certified_endpoints`, and so `pick_endpoint`, filters), giving every rung `ask()` passes
  without an answer one failure record (`stage` `probe` or `completion`). Every return out of
  the loop that ran it carries the records (`rung_failures`): the answered return, and the
  all-failed one, whose reason is built from the same records. A completion's cause comes from
  `_completion_cause` and the timeout suffix from `_is_timeout`, both read off the exception
  itself. `render()` prints the records beside an answer (`stepped past …`).
  `qq-remote-mcp`'s `_sanitize_for_remote` drops them, as it drops `endpoint`.
- Site derivation, config clause: every `config.get_list("<KEY>")` in `Ask.__init__`, walked
  from its AST (four keys at this commit: `QQ_ASK_ENDPOINTS`, `QQ_ASK_BUDGETS`, `QQ_ASK_MODELS`,
  `QQ_ASK_SLOTS`).
- Pin: `tests/py/test_ask_failure_reasons.py` (one class per 7ec3e05 probe). The config clause
  is pinned in `tests/py/test_ask.py::TestWholeNumberValueSpellings`: the 5000-digit test
  (with a 30-digit control that is still read) and
  `test_no_single_malformed_list_entry_stops_ask_from_starting`, which quantifies over the
  derivation, with a floor of 4 keys. Also pinned:
  `TestRemoteFaceSanitization.test_a_stepped_down_answer_carries_no_failed_rung_address`.
  Red at 166bdb0 with the tests applied: 14 failed. **Mutations, each run separately and
  confirmed on disk:**
  - not recording a rung that did not certify: 4 failed.
  - an unconditional timeout suffix: 2 failed.
  - HTTPError named by class only: 3 failed.
  - the answered return without `rung_failures`: 4 failed.
  - `render` without the `stepped past` line: 2 failed.
  - no de-duplication: 2 failed.
  - an unguarded `int()`: the 5000-digit test, plus 2 subtests of the quantified test.
  - the remote face: with the pop removed and `render`'s endpoint gate widened, 1 failed. The
    pop alone stays green, because `render` prints the records only beside an endpoint, which
    the remote face already sets to None. The guard is double, and the test holds the outer
    edge.
- **Residual, not covered:** the config clause is pinned for the list entries `Ask` parses
  itself. It is not pinned for typed scalar keys, which `Config` coerces, and two of them break
  the sentence today:
  - `QQ_ASK_MIN_SIM=abc` raises a raw `ValueError` out of `Ask.__init__`.
  - A typed-integer key read on the same startup path (`QQ_CACHE_GC_DAYS` and
    `QQ_EMBED_NUM_GPU` in `SearchIndex.__init__`) refuses a malformed spelling with
    `ConfigError`, by design (`a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only`).
    Over 4300 digits it escapes as a raw `ValueError` (`Config._coerce`, `return int(raw)`).

  Whether a scalar is refused or defaulted is a separate ruling's to make, not this row's.
  Reopening condition: that ruling. Also not covered: `_slot_for` matches endpoints by exact
  string, as does the de-duplication above, so `http://h:1` and `http://h:1/` are two rungs
  (undecided).

## `an-unreadable-head-is-reported-not-raised`

**A HEAD that exists but is not readable by the calling user (a 0600 HEAD withheld from the
worker uid) is reported like a missing one — a line saying it exists but is not readable by
this user, distinct from `no HEAD for`, the missing case's exit status, no traceback — and is
never a reason to widen a mode or to persist a view built from fewer HEADs than exist (INDEX.md
is not cached from a partial read).**

- Site derivation: by call shape, not name — every file READ (`.read_head(`, `.read_text(`,
  `.read_bytes(`, `shutil.copy*`, `open()` for read) in `quintessence/*.py` outside `store.py`,
  found by AST walk, sits in a `try` catching `HeadUnreadable`/`OSError`/`PermissionError`/
  `Exception`, or is in the test's `NOT_A_HEAD` table with its reason; plus every verb in `qq`'s
  `NATIVE_VERBS` is run against a sealed HEAD. Write verbs refuse up front (`_refuse_unreadable`)
  with the status their missing-HEAD refusal has (update 2, the rest 1); `Store.read_head` and
  `write._read_head_file` raise `HeadUnreadable`; `qq`'s `_main_guarded` is the backstop (exit 1).
- Pin: `tests/py/test_unreadable_head.py` (`EveryReadOfAHeadIsGuarded`,
  `EveryNativeVerbOnASealedHead`, `RefusalStatus`, `UnreadableHead.*`).

**Amendment, 22 Nov 2026 (the check clause; the maintainer's ruling after review 20261118T152447Z-35e987a4):
`qq check` prints the 'not readable' line for every HEAD it skipped; an absent INDEX.md is
reported whatever this user can read (only the staleness comparison, which needs every row, is
skipped); and `qq check --write` keeps every finding already recorded about a withheld HEAD
instead of replacing it.** Checks: `tests/py/test_unreadable_head.py` `CheckOnASealedHead`
(three rows, red at a00c9397) and `FindingsNextOnASealedHead`; the verb sweep compares a store
snapshot around each sealed run and requires each refusing verb's own refusal wording.

## `a-write-error-is-rendered-never-raised`

**A `WriteError` reaching `qq` from any verb — including `qq check --write`, whose index
auto-fix and findings commit write to git — is printed as its message on stderr with its own
exit status, never as a traceback.**

- Site derivation: `_main_guarded` is the backstop for every verb; per-verb handlers remain.
- Pin: `tests/py/test_check_write_identity.py` (red at f8c9336: traceback). Not covered here: the
  Stop hook (`finalize-check.sh`) takes the LAST stderr line of a failed check, which for the
  no-identity message is its hint, not its cause; that hook line is out of this tree's reach
  (the `[T1 check-failed]` producer is not on this branch).

## `a-store-file-is-closed-to-other-accounts-and-a-withheld-one-to-the-group`

**No file under the store is readable by the other class, and a withheld topic's file — and
every file under the store's `.git`, which holds every topic's history — has no group or other
bits, whatever umask or prior mode it was written under; `qq modes` lists every store file that
drifts from this and exits 1.**

Met 25 Nov 2026 on the author's host: the store sat at umask 0002 behind a directory with
`other::r-x`, so a second local account listed it and `cat` a HEAD, and two withheld topics
were 0664 — a rewrite kept a file's existing mode, so they stayed 0664, and a `cat` never
consults the redact list. The same account could also `git cat-file` any withheld
topic out of `.git/objects` (0444), which no working-file mode reaches; hence `.git` is closed
as a whole. "Withheld" is `QQ_REDACT_FILE` read with the read side's own matcher
(`remotepolicy.slug_matches`) over the store-relative path, so `journal/<topic>/…` is its
topic's; an unreadable list closes every topic. The directories' modes, and the group or ACL
that grants reading accounts their access, are the deploy step's, not this rule's.

- Mechanisms: (1) `storemode.write_bytes`/`write_text`/`copy_file` — every HEAD, INDEX.md and
  journal write in `write.py` and `cli.py` — set the mode on the open descriptor before the
  first byte (0600 if closed, else the current or create mode less the other bits; create mode
  0660); (2) every `git` child qq runs in the store has `umask=STORE_GIT_UMASK` (0077), and
  `qq init` sets `core.sharedRepository=0600` (unless already set) so any other git writer in the
  store does the same; (3) `.qq.lock` is created 0600; init's hooks are 0700.
- Site derivation: dynamically, every file a `qq init`-made store holds after every write verb
  (new/update/essence/rewrite/finalize/compact/reindex/delete) runs under umask 0002, checked by
  an oracle written from this sentence, not from `storemode`; and by AST, every
  `subprocess.run(["git", …])` in `write.py`/`admin.py` passes the umask. Doctor's
  `[*git_cfg_cmd, "user.name"]` reads write nothing and are outside it.
- Pin: `tests/py/test_store_modes.py`. Its 15 rows are all red at f8c93364 under umask 0002:
  0664 HEADs and snapshots, 0664 `.git` files, `unknown command 'modes'`, and no `storemode`
  module for `CreateModeHoldsWhereChmodIsRefused`. Each mechanism above, reverted on its own,
  turns at least one row red.

## `a-shell-read-of-the-config-file-is-the-same-with-sigpipe-ignored`

**A bash read of the config file gives the same output, status and stderr whether SIGPIPE is at
its default or ignored by the parent.**

A systemd unit, and a python or node parent that does not reset it, hand their children SIGPIPE
ignored. A reader that stops before the parse feeding it has finished then makes the parse's
`printf` say "write error: Broken pipe" on stderr once for every line left, where with the default
disposition the parse died unseen.

*Instance that earned it:* `_qq_file_value` (added with the layer clause of
a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only) returned at its first match.
Under the landing gate, whose suite wrapper is a python process, setup's `✗ idle-autosave:` line
began with that stderr line and not with the refusal, and `tests/test-setup-wire.sh` went red there
twice (26 Nov 2026) while passing in every hand run.

- Site derivation: every function of `qq-config.sh` that reads `_qq_config_pairs` through a
  process substitution, found by reading the file (`_qq_file_value`, `_qq_load_config`); no other
  tracked shell file outside `tests/` names the parse. `_qq_file_value` reads to the end and keeps
  the first match.
- Pin: `tests/py/test_config_refusal_surfaces.py::TestAShellConfigReadIsTheSameWithSigpipeIgnored`,
  red at ea0000e in three of its five tests (the direct read, the refusal naming the file, the hook
  setup asks). Its control shows the harness reports an early stop under the ignored arm. The
  fixture's file is larger than a pipe holds, so the parse is still writing at the match. Mutation:
  `_qq_file_value` returning at its first match goes red.
- Not covered here: early stops that predate this entry and read other producers, where nothing
  captures the stderr line into a message: `qq-redact.sh` (`_qq_redact_entries` read to a first
  match, and piped to `grep -q`), `prederive-recall.sh` and `setup.sh` (`printf … | grep -q`).

## `qq-search-ranks-as-the-reference-reads-the-store-unparsed-and-writes-it-only-on-change`

**`qq search` ranks exactly as the pure-Python reference does on a fixed query set. It reads the
vector store without parsing it as text, and writes the store only when an entry was added,
changed or reaped.**

"The reference" is the base commit's `SearchIndex.cosine` and `sorted(..., key=-score)` over the
original float64 vectors: dot over the shorter vector (`zip`), divided by both full norms, 0.0
where either is zero, equal scores in index order. "Writes" covers every file in the cache
directory, so the orphan-ages sidecar beside the store counts, and so does the store itself.

*Instance that earned it:* `qq search` took 14 to 49 s a call on the author's host on
2026-11-26. An agent benchmark task that searched the store spent 414 to 464 s of its 600 s
limit inside 22 to 27 searches, and timed out three times in four. In the profile (25.2 s), 11.8 s was `json.load` of the 750 MB
cache, loaded twice, and 11.4 s was pure-Python `cosine` over 35,022 vectors. The first reading put
5.8 s on a rewrite in `_final_save_locked`, but in that profile those 5.8 s were the span's
second `json.load`. Against an unchanged corpus the base rewrote only the orphan-ages sidecar.
It rewrote the whole cache after a concurrent builder's save, or after checkpoints that had
already saved every new vector.

- Site derivation: every reader and writer of the cache file is a caller of
  `SearchIndex._load_cache` / `_save_cache` or of `quintessence.vecstore.read` / `save`, or a
  reader of the index rows `build_index` returns. Re-derive with `grep -nE
  "_load_cache\(|_save_cache\(|vecstore\.(read|save)\(|\.cache_path|json_cache_path"` over the
  shipped python files (the package, `tools/`, the extensionless entry points). At this
  revision that finds `quintessence/search.py`, `tools/topology_scan.py` (load/save as a
  mapping) and `tools/reclaim_legacy_temps.py`, which names only pre-atomicio names and so not
  the store. The index rows are read by `quintessence/xref.py` (`pair_sims`). `qq-search`,
  `qq-search-mcp`, `qq-remote-mcp`, `qq-ask` and `quintessence/searchcompose.py` reach the cache
  only through `SearchIndex`.
- Check: `tests/py/test_search_vector_store.py`. `TestNoWriteWithoutChange` spies on `os.replace`,
  where every atomic write ends, across an unchanged-corpus search, a fully checkpointed build, a
  span after a concurrent save, and a positive control that does add an entry.
  `TestLoadParsesNoVectorAsText` spies on `json.load` / `json.loads` with a planted vector value,
  and has a positive control. `TestRankingMatchesTheReference` uses 27 entries and 10 queries,
  with a source filter, a zero vector, a three-way tie and query vectors 5 longer and 5 shorter.
  It checks ids and order, and scores to 1e-6 against the reference and to 1e-12 against the
  stored float32 values, both with numpy and with numpy disabled. `TestOneTimeMigrationFromJson`
  covers the identity JSON cache becoming the store with zero embeds, mode 0600 and orphan ages
  carried, the JSON left, and the JSON protected from the GC until the store exists.
- Red at 4291518 (the base), with the test file copied there: the three no-write rows, the
  no-parse row and both migration rows fail on their own assertions. The ranking rows cannot
  run, because `_vector_scores` did not exist.
- Mutations: thirteen, one per named mechanism, each turning its own rows red.
  `deliverables/mutations.py` of run 20261126T085254Z re-runs them, and its output is beside
  it. Restoring the base's save condition reds the checkpoint and concurrent-save rows.
  Rewriting the sidecar on every reap reds the unchanged-corpus row. Loading the payload with
  `json` reds the no-parse row. Norms, the zero-norm guard, tie order, `zip` truncation, the
  float64 accumulation and the stdlib row slice each red a ranking row.
- Live, on the author's host, as a second account (its view of the corpus: 34,418 entries,
  32,378 vectors), against a reflinked copy of the owner's cache: warm `qq-search -g "modprobe
  initramfs"` took 14.3 to 14.9 s at the base and 0.65 to 0.82 s at this revision, with the
  same hits in the same order. Max |score − reference| over every entry, for five queries, was
  1.7e-15 (a differential script run against the live cache). The store is 135 MB, where the JSON was 738 MB.

## `a-url-keyed-ask-entry-names-an-endpoint-ask-will-call`

**Every `url=<whole number>` entry of `QQ_ASK_SLOTS` and `QQ_ASK_BUDGETS` whose url is not exactly
one of the endpoints in `QQ_ASK_ENDPOINTS` is named by `qq doctor`, with the configured endpoint
it most likely meant when it differs only by a trailing slash, scheme/host case, or
`localhost` vs `127.0.0.1`.**

`Ask._slot_for` and `_budget_for` look the map up by exact string, so a mis-spelt entry leaves its
endpoint unpinned (the outcome the key exists to prevent) or on the default budget, with no
message. Request matching and routing are unchanged; doctor only reports. The report
itself is total and true: a malformed value (unbalanced IPv6 bracket) in an entry or in
`QQ_ASK_ENDPOINTS` is reported, never raised on; and "stays unpinned" is claimed only for an
endpoint the key does not also name exactly (Ask uses that exact entry; the slash entry is ignored).

- Site derivation: the two keys are the `KEYS` entries whose reader is `_url_int_entries`
  (`QQ_ASK_SLOTS`, `QQ_ASK_BUDGETS`); both are walked by `ask.unmatched_url_entries`, which doctor calls.
- Pin: `tests/py/test_admin.py::TestDoctorNamesUnmatchedAskEntries`, red at the base (doctor silent
  on `http://127.0.0.1:8090/=1` against endpoint `http://127.0.0.1:8090`). Mutation: dropping the
  doctor call, or making the helper skip either key, goes red.

## `every-idle-autosave-transcript-reader-applies-one-record-kind-predicate`

**Every reader of the session transcript in `idle-autosave.sh` that classifies a record by its
content applies the same record-kind predicate `actcount` applies, so text inside a tool_result is
never taken for a prompt, a checkpoint or a wake delivery.**

*Instance that earned it* (ledger D1633, fix-review 20261127T081439Z finding 1, probe P12m, ported
from a sibling hook): `recovered_baseline` counted any user-type record whose content held `WAKE_MARK`
as a wake delivery. A tool_result is a user-type record, and a `cat`/`grep`/Read of the hook or its
tests quotes the wake sentence, so a first turn that read them armed with baseline equal to its
prompt count and was never woken to checkpoint. `actcount` already excluded tool_result records;
the matcher did not. This narrows the wake clause of
`an-idle-session-is-woken-once-per-stretch-of-new-work-and-never-by-its-own-checkpoint`'s site
derivation ("a user record holding `WAKE_MARK`"), which this append-only register leaves as written:
read it as "a user record whose prompt parts hold `WAKE_MARK`".

- Site derivation: the predicate is `RECORD_KIND`'s jq `def parts`, a record's string content or its
  top-level blocks that are not `tool_result`. Its readers are every jq program in the hook that
  reads record content: `actcount` (a prompt has a part, and its parts hold no delivery/scaffolding
  wrapper), `own_checkpoints` (a `tool_use` among the parts) and `recovered_baseline`'s wake matcher
  (a user record whose parts hold `WAKE_MARK`). `.message.content` is read only inside the def. Out
  of the class: the deadline's turn-begun test (`any(inputs; .type? == "user")`) reads the record
  type only, deliberately: any user record past the arm, a tool_result included, is a turn whose
  Stop re-arms. `mtime`/`wc -l` read no content, and the stdin `jq` reads the hook's input, not the
  transcript.
- Checks: `tests/test-idle-autosave-wake-recovery-record-kind.sh`. (Q) a tool_result quoting the
  wake text (the hook's own source, string or text-block content, the `Stop hook feedback` wrapper
  too) does not recover the baseline, on a first arm and after a checkpoint. (M) a prompt beside a
  tool_result quoting the wake or wrapper text is a prompt. (C) controls: a real delivery (string or
  text-block content), a delivery followed by the woken turn's reads, and a real checkpoint still
  recover it, and a prompt after a delivery still wakes. (D) the derivation itself: a walk over the
  hook's jq programs, which must find at least three content readers, all through `RECORD_KIND`, and
  no raw `.message.content` elsewhere. At c626156, (Q), (M) and (D) are red (7 rows). These
  mutations each go red: the matcher reading whole content, recovery ignoring every wake, `parts`
  keeping tool_result blocks, the actcount wrapper test reading whole content, `own_checkpoints` or
  any reader leaving the predicate (only (D) catches `own_checkpoints`: its old form was
  behaviour-equivalent, a top-level `tool_use` is never inside a tool_result block), and a reader
  dropping the def.
- Not covered: mixed tool_result+text user records have not been observed in real transcripts
  (ledger N6), so (M) is built from the documented shape. A delivery is still recognised by its
  words, not by the asyncRewake wrapper, so a user who pastes the wake sentence into a prompt
  recovers the baseline there (as before).

## `every-tests-py-module-runs-under-plain-unittest`

**Every `tests/py/test_*.py` module imports under a python with no pytest, and every test in it is a
`unittest.TestCase` method that `unittest discover` collects.**

`tests/test-py.sh` runs the directory with `python3 -m unittest discover`. That makes it the runner
for `tests/run.sh`, the cold install's self-check, and CI's `test` and `cold-install` jobs, none
of which installs pytest. A module that imports pytest fails to import there. A module-level
`def test_*` imports, is never collected, and its checks pass by not running. Both were met at
the 0.17.0 release (27 Nov 2026): `test_file_object_named_certify.py` imported pytest and held only
module-level tests. GitHub CI went red on the import, and on a box with pytest installed the module
ran 0 tests while every gate read green. Only CI's `python-tests` job (pytest) ran it.

- Site derivation: every `test_*.py` in `tests/py`, by glob, parsed with `ast`. `conftest.py` is
  pytest's own file and is out of the class.
- Pin: `tests/py/test_suite_runs_under_unittest.py`, red at e5850b6 (one pytest import and four
  module-level tests in `test_file_object_named_certify.py`). Its detector is pinned on known
  shapes. Mutation: after the conversion to `TestCase`, making `_is_file_opener` blind to a bare
  `open` turns 6 subtests red under unittest, where before the conversion it would have run 0.
