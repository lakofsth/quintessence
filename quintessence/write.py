# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""quintessence.write — L0/L2: the write transaction.

This is qq-write + the qq-legacy `essence`/`new`/`rewrite`/`finalize|save|checkpoint` case
handlers, ported faithfully — "a port, not a redesign". The engine primitive
(`_execute_write`, a line-for-line port of the qq-write script) is what `update`/`new`/`rewrite`
drive; `essence`/`finalize` mirror their OWN qq-legacy case bodies directly (those two never
went through qq-write in bash either — see each function's docstring).

PORTED (this phase): update, essence, new, rewrite, finalize/checkpoint/save, and `qq check
--write`'s INDEX auto-fix (`index_autofix_finding`, wired from the `qq` dispatcher).

PORTED (P9, the release-gate legacy-port phase — this docstring previously deferred these as
"DELIBERATELY NOT PORTED"): `compact`, `delete`/`rm`, and the bare `qq reindex` verb, each
built on the transaction primitives above with the same care budget as update/rewrite; every
departure from the legacy case bodies is flagged inline in its own docstring (see each). `qq
init`/`config`/`doctor` live in quintessence.admin — setup/diagnostics, not L0 write-path.

CARRIED RULINGS implemented here (already ratified, see the P5 brief — not re-litigated):
  - `qq new` is the sole creation entrypoint; `rewrite` on a MISSING topic now REFUSES and
    points at `qq new` (sanctioned behavior CHANGE from legacy's silent-create-unscaffolded
    — see `rewrite()`).
  - A2: `QQ_WRITE_TXN` is scoped to the ACTUAL `git commit` subprocess invocation only (an env
    dict passed to that one subprocess.run call) — never `os.environ[...] = ...`, so it is
    never process-wide and nothing else this process spawns inherits it. This is narrower than
    bash's `export QQ_WRITE_TXN="$$"` (which taints the rest of that bash process's lifetime);
    see `commit_push`.
  - A1 remainder: state-dir mutations the write path performs (the activity log) go under the
    DEDICATED `state_lock` (quintessence.store), not the git-tree `.qq.lock` — a HEAD write and
    a state-dir write never contend. NOTE this is a genuine FIX, not a bug-for-bug port: bash's
    `>> "$ACTLOG"` is itself unlocked today (the exact A1 race class). See `_append_activity_log`.
"""
from __future__ import annotations

import contextlib
import os
import re
import signal
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional

from . import agentid, authgate
from .checks import compute_index_text
from .config import ConfigError
from .findings import Finding
from .heads import (FENCE_CLOSED, UpdateItem, canonical_newlines, count_update_markers,
                    fence_toggle, is_body_header, is_essence_marker, is_update_marker,
                    parse as parse_head, split_stamped, stamp_datetime, stamp_of,
                    update_lines as head_update_lines, update_marker_flags)
from .refs import bind_write
from . import storemode
from .storemode import STORE_GIT_UMASK
from .store import HeadUnreadable, LockTimeout, Store, acquire_flock, state_lock


class WriteError(Exception):
    """A refused/failed write. `exit_code` mirrors qq-write's/qq-legacy's own exit status for
    the equivalent bash refusal, so the `qq` dispatcher can reproduce it exactly."""

    def __init__(self, message: str, exit_code: int = 2):
        super().__init__(message)
        self.exit_code = exit_code


class WriteGateDiverted(WriteError):
    """The AUTHORING GATE (quintessence.authgate) diverted this write: the proposed text was
    queued as a [PROPOSED write] pending-findings entry instead of landing in the HEAD.
    exit_code 0 ON PURPOSE — a diversion is a SUCCESS to the caller (the content is safely
    queued for ratification, nothing failed), and the `qq` dispatcher's existing
    `except WriteError: print to stderr, return exit_code` handler therefore renders it as
    required with no dispatcher change: one-line stderr notice, empty stdout, exit 0."""

    def __init__(self, message: str):
        super().__init__(message, exit_code=0)


# ---- the authoring gate check the write verbs call (see quintessence/authgate.py) -------------
def _gate_divert(store: Store, verb: str, topic: str, content: str, model: str) -> None:
    """Queue the proposal and raise WriteGateDiverted. Called only after the verb's own
    would-refuse guards, so the gate never converts a write that would have FAILED into a
    silent success (error behavior stays identical even for gated slugs). A queue-write
    failure is loud (nonzero WriteError), never a silent drop of the proposed content."""
    assert verb in authgate.GATED_VERBS, verb
    try:
        notice = authgate.queue_proposal(store, verb, topic, content, model)
    except Exception as e:
        raise WriteError(
            f"qq {verb}: AUTHORING GATE – '{topic}' is security-tagged and this session's "
            f"model ({model}) may not author it alone, and queueing the proposal FAILED "
            f"({e!r}). Nothing was written anywhere; retry, or hand the text to a trusted "
            f"session.", 2)
    raise WriteGateDiverted(notice)


def _gate_target_exists(store: Store, target: str) -> bool:
    """Existence pre-check for the gate's update path, via the SAME target normalization the
    engine applies — a normalization refusal here returns False so the engine raises its own
    (identical) error on the normal path instead."""
    try:
        rel = _normalize_target(store, target)
    except WriteError:
        return False
    return (store.qdir / rel).is_file()


# ---- the git-tree transaction lock (the same .qq.lock the bash writer uses) ------------------
@contextlib.contextmanager
def qq_lock(store: Store, wait: Optional[float] = None):
    """flock on `$QUINTESSENCE_DIR/.qq.lock` — the SAME lock file qq-lib.sh's
    `qq_lock_acquire` uses, so an old (bash) and new (this) writer serialize against each other
    correctly during the migration — the concurrency protocol is frozen across both. Reuses
    `quintessence.store.acquire_flock`, the primitive `state_lock` is also built on (D1: one
    flock-with-timeout mechanism, not two copies to keep in sync)."""
    if wait is None:
        wait = float(store.config.get_int("QQ_LOCK_WAIT"))
    store.qdir.mkdir(parents=True, exist_ok=True)
    lock_path = store.qdir / ".qq.lock"
    with acquire_flock(lock_path, wait,
                        f"qq: timed out after {wait:g}s waiting for the qq lock "
                        f"(another session is writing)", mode=storemode.OWNER_ONLY):
        yield


# ---- git plumbing ------------------------------------------------------------------------------
# libc is resolved ONCE, at import, so the post-fork child never has to run the dynamic loader
# (a dlopen between fork and exec can deadlock if any other thread held the loader lock at fork
# time). None on a platform without prctl -> the tie-off is simply skipped.
try:
    import ctypes as _ctypes
    _LIBC = _ctypes.CDLL(None, use_errno=True)
    _LIBC.prctl   # resolve the symbol now, not in the child
except Exception:   # pragma: no cover - non-Linux / no libc
    _LIBC = None

_PR_SET_PDEATHSIG = 1


def _git_child_dies_with_us():
    """preexec for the MUTATING git subprocesses (add/commit): Linux PR_SET_PDEATHSIG, so if the
    qq process is killed mid-transaction (SIGKILL, OOM, harness timeout) the git child receives
    SIGTERM instead of surviving as an unsupervised orphan that holds `.git/index.lock` against
    the next writer after the flock has auto-released (2026-07-29 review, lock-4). SIGKILL cannot
    be caught, so a parent-death signal is the only tie-off available for that case.

    Runs between fork and exec, where almost nothing is safe to do: it makes exactly one call
    through the already-resolved handle above. `_preexec()` decides whether it is used at all —
    a threaded process (an MCP server) never takes this path."""
    try:
        _LIBC.prctl(_PR_SET_PDEATHSIG, signal.SIGTERM, 0, 0, 0)
    except Exception:
        pass


def _preexec():
    """The preexec_fn to pass to git, or None. None when libc/prctl is unavailable, and — the
    load-bearing case — whenever this process has more than one thread: preexec_fn forks and then
    runs Python in the child, which CPython documents as unsafe in the presence of threads. The
    CLI is single-threaded so it gets the tie-off; a long-lived concurrent host (qq-search-mcp /
    qq-remote-mcp, which serve write verbs too) does not, and falls back to the behaviour every
    release before this one had — plus the clean `.git/index.lock` error in commit_push. Correct
    degradation beats a deadlock in a server."""
    if _LIBC is None or threading.active_count() > 1:
        return None
    return _git_child_dies_with_us


def _rev_parse_head(qdir: Path) -> str:
    r = subprocess.run(["git", "-C", str(qdir), "rev-parse", "HEAD"],
                        capture_output=True, text=True, umask=STORE_GIT_UMASK)
    return r.stdout.strip() if r.returncode == 0 else "none"


def _show_diff(qdir: Path, rev: str, rel: str) -> str:
    """Colored diff of what a commit just changed at `rel` — qq-write's own visual-review
    echo (`git --no-pager show --color=always --format='' <rev> -- <rel>`), `|| true` on
    failure (matches bash: never fatal)."""
    r = subprocess.run(["git", "-C", str(qdir), "--no-pager", "show", "--color=always",
                         "--format=", rev, "--", rel], capture_output=True, text=True, umask=STORE_GIT_UMASK)
    return r.stdout if r.returncode == 0 else ""


def commit_push(store: Store, msg: str, paths: list[str]) -> tuple[bool, Optional[str]]:
    """Stage + commit ONLY `paths` (path-scoped, per I2 — never `-A`/a bare `git commit`), under
    the caller-held `qq_lock`. Returns (committed, note): note is the "qq: no changes to commit"
    line qq-lib.sh's `qq_commit_push` itself prints when the pathspec has nothing staged/dirty
    (idempotent no-op, matching bash exactly — some callers, e.g. qq-write's REPLACE-mode
    no-op, print BOTH this note and their own follow-up line).

    A2 (carried ruling): `QQ_WRITE_TXN` is set ONLY in the `env` dict passed to the `git commit`
    subprocess call below — never assigned into `os.environ`, so this process's own environment
    (and anything else it might spawn) never carries the marker. git's own hook subprocesses
    (pre-commit/pre-push, and anything a post-commit hook execs, e.g. a mirror push) are children
    of THIS `git commit` invocation and inherit ITS env, so they still see the marker — the
    narrowing is that nothing else does."""
    qdir = str(store.qdir)
    # -z so odd path names parse exactly, and per-entry XY status so staging is asked for only
    # where staging is NEEDED (0845bb0 review finding): a FULLY-STAGED change (index column set,
    # worktree column blank — e.g. an out-of-band `git rm`, which no hook blocks) has nothing on
    # disk for `git add`'s pathspec to match, so the old blanket add exited 128 and WEDGED every
    # sweep-carrying verb until the index was resolved by hand. Staged state needs no add — the
    # commit below picks it up by path. What this function CANNOT do is make a staged rename
    # whole on its own: a status scoped to the new name reports a plain 'A' with no origin
    # field (git pairs the halves only when the pathspec already covers both), so the caller
    # that can see the rename — the sweep, via its UNSCOPED porcelain — must put the origin in
    # `paths` itself (_absorb_out_of_band's `also=`). The 8babe64 review caught this function's
    # first draft carrying an origin-collecting branch that was doubly dead: it could only
    # fire when the origin was already in `paths`, into a list nothing consumed.
    status = subprocess.run(["git", "-C", qdir, "status", "--porcelain", "-z", "--", *paths],
                             capture_output=True, text=True, umask=STORE_GIT_UMASK)
    entries = [e for e in status.stdout.split("\0") if e]
    need_add: list[str] = []
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        xy, rel = entry[:2], entry[3:]
        if xy and xy[0] in "RC":
            i += 1                                # the origin path is its own NUL field — skip
        if xy[1:2] != " " or xy == "??":          # worktree-side change: staging needed
            need_add.append(rel)
    if not entries:
        return False, f"qq: no changes to commit for {' '.join(paths)}"
    add = subprocess.run(["git", "-C", qdir, "add", "--", *need_add], capture_output=True,
                          preexec_fn=_preexec(), umask=STORE_GIT_UMASK) if need_add else None
    if add is not None and add.returncode != 0:
        err = (add.stderr or b"").decode("utf-8", "replace").strip()
        if "index.lock" in err:
            raise WriteError(
                f"qq: git is mid-operation in the store (`.git/index.lock` held) – most likely a "
                f"previous writer died mid-commit and its git child is still finishing (or died "
                f"uncleanly).\n"
                f"  Wait a moment and retry; if it persists with no git process running for this "
                f"store, remove {store.qdir / '.git' / 'index.lock'} and retry.", 1)
        raise WriteError(f"qq: git add failed (exit {add.returncode}):\n{err}", 1)
    env = dict(os.environ)
    env["QQ_WRITE_TXN"] = str(os.getpid())
    commit = subprocess.run(["git", "-C", qdir, "commit", "--quiet", "-m", msg, "--", *paths],
                            env=env, capture_output=True, preexec_fn=_preexec(), umask=STORE_GIT_UMASK)
    if commit.returncode != 0:
        # The file is staged but the commit failed. The overwhelmingly common cause on a fresh
        # box/container/CI is a missing git author identity (git exits 128 with "please tell me
        # who you are"). Translate to a clean, actionable WriteError instead of leaking git's raw
        # stderr as an uncaught CalledProcessError traceback.
        err = (commit.stderr or b"").decode("utf-8", "replace").strip()
        low = err.lower()
        if "tell me who you are" in low or "empty ident" in low or "user.email" in low:
            raise WriteError(
                "qq: git has no author identity configured, so the write could not be committed.\n"
                "  Set it once (quintessence commits every write, so git needs an author):\n"
                "    git config --global user.name  \"Your Name\"\n"
                "    git config --global user.email you@example.com\n"
                "  then re-run the write.", 1)
        if "index.lock" in err:
            raise WriteError(
                f"qq: git is mid-operation in the store (`.git/index.lock` held) – most likely a "
                f"previous writer died mid-commit and its git child is still finishing (or died "
                f"uncleanly).\n"
                f"  Wait a moment and retry; if it persists with no git process running for this "
                f"store, remove {store.qdir / '.git' / 'index.lock'} and retry.", 1)
        raise WriteError(f"qq: git commit failed (exit {commit.returncode}):\n{err}", 1)
    return True, None


# ---- state-dir writes (A1: owner-locked, not the bash original's unlocked append) -------------
def _unstage(store: Store, paths: list[str]) -> None:
    """Return `paths` in the git INDEX to their committed state. Every rollback below restores
    working-tree BYTES, but commit_push's own `git add` has already staged the failed content —
    so without this the index stays diverged from both HEAD and the restored file, and the next
    successful write silently commits the failed content along with its own (2026-07-29
    post-fix hunt). Best-effort: a rollback must never raise over its own cleanup."""
    try:
        subprocess.run(["git", "-C", str(store.qdir), "reset", "--quiet", "--", *paths],
                        capture_output=True, umask=STORE_GIT_UMASK)
    except Exception:
        pass


def _append_activity_log(store: Store, topic: str) -> None:
    """Records a top-level HEAD write for the digest's "last touched" footer. Under
    `state_lock` (a DEDICATED lock from the git-tree `.qq.lock` — a state-dir mutation never
    contends with a HEAD write) — a deliberate FIX over bash's `>> "$ACTLOG"`, which is
    genuinely unlocked today. Fail-open (`|| true` in
    bash) preserved: a lock timeout or I/O error here never aborts the write it's attached to."""
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        with state_lock(store):
            store.state_dir.mkdir(parents=True, exist_ok=True)
            with open(store.state_dir / "activity.log", "a", encoding="utf-8") as fh:
                fh.write(f"{ts}\t{topic}\n")
    except ConfigError:
        raise   # fail-open covers a lock timeout or I/O, not a config value the reader refuses
    except Exception:
        pass


def _write_index_file(store: Store) -> None:
    """Unlocked local write of INDEX.md's fresh content — matches bash's `reindex()`
    (`reindex_to "$INDEX"`), which is itself lock-free (the CALLER commits it under a lock,
    e.g. `finalize`'s own `qq_lock_acquire`, or the check --write auto-fix below)."""
    storemode.write_text(store, store.index_path, compute_index_text(store))


# ---- qq-write engine (a port of the qq-write transaction; the legacy binary stays as an
# escape hatch) ----------------------------------------------------------------------------------
# Caller-supplied timestamp forms stripped so qq (not the writer) owns the update-line stamp.
# These two are the tree's ONLY deliberately non-reader spellings of anything stamp-shaped
# (named as such in heads.py's module docstring): DELIBERATELY LOOSER than the reader's grammar
# (whitespace- and case-tolerant, fractional seconds) because they are courtesy STRIPPERS for
# sloppy imitations of `qq show` output, not guards or acceptances. Stripping MORE than the
# reader parses is the safe direction — whatever they fail to strip lands as prose AFTER the
# stamp `_normalize_prepend_first_line` composes, where no reader parses it. Acceptance
# decisions must never be spelled this way (see _first_line_keepable_stamp).
_UPDATED_MARKER_RE = re.compile(r"^\s*>\s*updated:\s*", re.IGNORECASE)
_LEADING_ISO_RE = re.compile(r"^\s*\d{4}-\d{2}-\d{2}T[0-9:]+(?:\.\d+)?Z?\s*")
# A rewrite whose content carries an update stamp THIS far in the future is treated as fabricated,
# not clock skew (real fabrications were 10-16h ahead; this tolerates ordinary skew).
_FUTURE_STAMP_GRACE = timedelta(minutes=5)


def _strip_caller_stamp(content: str) -> str:
    """Remove any caller-supplied timestamp from the FIRST line so `qq update` (not the caller)
    owns the stamp: a leading `> updated: <ts>` marker or a bare leading ISO8601 timestamp is
    stripped, leaving bare prose for `_normalize_prepend_first_line` to stamp with now(). This
    closes the fabrication vector where a writer (esp. a weak model mimicking `qq show`) hand-authors
    a FUTURE `> updated:` line that then wins the newest-line sort and misreports HEAD state
    (2026-07-09, flowtun-stack). Continuation lines are untouched; kept separate from `_normalize`
    so that helper stays idempotent (the engine re-applies it and must return its own output verbatim)."""
    parts = content.split("\n", 1)
    first = parts[0]
    rest = ("\n" + parts[1]) if len(parts) > 1 else ""
    stripped = first
    while True:
        # To a FIXPOINT, not once. Stripping a single `> updated: ` left a SECOND one intact, and
        # _normalize_prepend_first_line returns any '>'-leading line verbatim — so
        # `qq update t "> updated: > updated: 2030-01-01T00:00:00Z x"` landed the caller's 2030
        # stamp, which then wins the newest-line sort, owns the menu's UPDATED column and the
        # digest's age ranking until 2030. Pre-existing; it became worth fixing here because the
        # derived marker now sits on that line and makes a forgery read as machine-attested.
        after = _UPDATED_MARKER_RE.sub("", stripped, count=1)
        after = _LEADING_ISO_RE.sub("", after, count=1)
        if after == stripped:
            break
        stripped = after
    return f"{stripped}{rest}"


def _future_stamp_lines(content: str) -> "list[str]":
    """Real update-lines in `content` whose reader-parsed stamp is more than the grace window
    in the FUTURE vs now() — the fabricated-timestamp guard for `qq rewrite` (a future stamp
    wins the newest-line sort).

    The guard's grammar IS the reader's (2026-08-09 ruling): it walks heads.update_lines — so
    an indented quoted line no longer trips it (round-five finding (b): `qq show | qq rewrite`
    refused a HEAD whose own neutralized quote was indented), a fenced or body-region example
    is legal to quote, and a future DATE-ONLY stamp (`2032-01-01`), which the reader parses
    and ranks by, is now refused where the old spelling let it through. A stamp the reader
    cannot parse is not refused because it cannot misreport: every ranking surface derives its
    epoch from this same parse, so an unparseable stamp ranks as no stamp at all."""
    cutoff = datetime.now(timezone.utc) + _FUTURE_STAMP_GRACE
    bad = []
    for item in head_update_lines(content):
        ts = item.timestamp
        dt = stamp_datetime(ts) if ts else None
        if dt is not None and dt > cutoff:
            bad.append(item.marker.strip())
    return bad


def _normalize_target(store: Store, target: str) -> str:
    """Exact port of qq-write's target-normalization `case`: an absolute path already inside
    $QUINTESSENCE_DIR is relativized; any other absolute path is refused; a path with a '/' or an
    explicit '.md' filename is taken literally; every other bare topic — INCLUDING a name that
    merely contains a dot ('v1.2-plan') — gets '.md' (a dotted name is a topic, not an extension,
    else the HEAD is written without .md and becomes invisible to every read verb). Then the
    `..`-traversal guard."""
    qdir = str(store.qdir)
    prefix = qdir + "/"
    if target.startswith(prefix):
        rel = target[len(prefix):]
    elif target.startswith("/"):
        raise WriteError(f"qq-write: {target} is outside {qdir}", 2)
    elif "/" in target:
        rel = target            # has a slash -> literal relpath
    elif target.endswith(".md"):
        rel = target            # already a .md filename -> literal
    else:
        rel = target + ".md"    # bare topic (INCLUDING a dotted name like 'v1.2-plan') -> <topic>.md
    if "/../" in f"/{rel}/":
        raise WriteError("qq-write: path may not traverse (..)", 2)
    if any(ord(c) < 0x20 or ord(c) == 0x7f for c in rel):
        raise WriteError(f"qq-write: {rel!r} contains a control character", 2)
    if rel.startswith("-"):
        raise WriteError(
            f"qq-write: {rel!r} looks like a command-line flag, not a topic"
            " — qq verbs take no flag in the topic position (see `qq help`)", 2)
    return rel


def _refuse_outside_after_resolving(store: Store, abs_path, rel: str) -> None:
    """The write lands inside the store once symlinks are followed, and never THROUGH a
    symlink. `_normalize_target` is lexical: `qq update X.md` with `X.md -> ~/.bashrc` passed
    every guard and inserted an update-line into the shell rc, with nothing in git to show for
    it (posture review 2026-10-08, M4). Runs under the write lock, right before the file I/O,
    so what it checks is what is written. INVARIANTS.md:
    a-write-lands-inside-the-store-after-resolving."""
    qreal = store.qdir.resolve()

    def _inside(p) -> bool:
        try:
            p.resolve().relative_to(qreal)
            return True
        except (ValueError, OSError):
            return False

    if abs_path.is_symlink():
        raise WriteError(f"qq-write: {rel} is a symlink – a HEAD is written in place, never "
                         f"through a link", 2)
    if not _inside(abs_path.parent) or not _inside(abs_path):
        raise WriteError(f"qq-write: {rel} resolves outside {store.qdir}", 2)


def _first_line_keepable_stamp(first: str) -> bool:
    """Should the composer KEEP `first`'s leading text as the update-line's own timestamp?
    The acceptance is the reader's grammar (heads.stamp_of), narrowed two ways the reader is
    not: the stamp must carry a time (a bare leading date is overwhelmingly prose — a note that
    happens to open with '2026-08-09 was the day …' must not become a stamp), and it must be
    delimited from what follows by whitespace or end-of-line. Until the d78810c review this was
    `_ISO_PREFIX_RE` = `^\\d{4}-\\d{2}-\\d{2}T` — an acceptance LOOSER than the reader, which is
    the divergence class the reader unification exists to close: `2099-12-31Team offsite`
    slipped the courtesy stripper (no parseable time), passed this branch (date + `T` + any
    char), and landed as a date-only 2099 stamp the reader ranked by until 2099. Narrower than
    the reader means the rejected shape becomes inert prose behind a fresh stamp; looser meant
    a forged stamp. Fractional-seconds and abutting variants are prose to the reader
    (split_stamped rejects them for the same reason), so they are prose here too."""
    ts = stamp_of(first)
    if not ts or "T" not in ts:
        return False
    return len(first) == len(ts) or first[len(ts)].isspace()


def _neutralize_caller_update_lines(content: str) -> str:
    """Move any line of CALLER content that the reader would treat as HEAD structure one step
    out of the reader's grammar, so the only structure a `qq update` can add is the one line qq
    composes itself.

    This replaces three rounds of trying to RECOGNISE forged stamps, which does not work and
    could not have: each round closed one stamp spelling and the next round found another. It
    asks the reader's own questions instead — with ONE reader (heads._classify, 2026-08-09
    ruling) there is exactly one set of questions, and a new stamp format cannot reopen this,
    because no stamp is ever examined.

    Three line shapes are structure to the reader, and each gets the smallest visible nudge
    that makes it prose:
    - a column-0 `> updated:` line would BE an update-line → indented one space;
    - a column-0 `> essence:` line would WIN the menu's first-essence-wins column (it lands
      above the real essence) → indented one space;
    - a column-0 `## ` line would END the header region, making every OLDER update-line below
      it body — invisible to count, brief, menu and digest at once → indented one space.
    A line inside a caller-supplied fence is already inert to the reader and is left exactly as
    written — fencing a quoted example is the clean way to quote one. But a fence the caller
    OPENS and never closes would swallow the rest of the HEAD the same way a stray `## ` would,
    and indenting cannot neutralize a fence (the fence grammar accepts any indent) — so a
    dangling fence is CLOSED with a visible closing-fence line appended after the content.

    Nothing is refused and nothing is deleted; what the caller wrote lands, visibly. The FIRST
    line is exempt from all of it: `qq update` composes that line itself
    (`_normalize_prepend_first_line` prefixes any non-update-line first line, so a fence or
    `## ` spelling there ends up mid-line, out of every grammar), and its fence state cannot
    leak because the composed line never begins a fence."""
    lines = content.split("\n")
    out = [lines[0]]
    state = FENCE_CLOSED
    for ln in lines[1:]:
        in_fence = state[0]
        state = fence_toggle(ln, state)
        if not in_fence and (is_update_marker(ln) or is_essence_marker(ln)
                             or is_body_header(ln)):
            out.append(" " + ln)
        else:
            out.append(ln)
    if state[0]:
        out.append(state[1] * state[2])
    return "\n".join(out)


def _normalize_prepend_first_line(content: str) -> str:
    """qq-write's prepend "safety net": the FIRST piped line must start with '> updated:
    <ISO8601>'. Already '>'-prefixed -> verbatim. Starts with an ISO8601 date+T -> just add the
    '> updated: ' marker, keep the caller's timestamp. Anything else (bare prose) -> stamp with
    now. Only the first line is ever touched; continuation lines ride along verbatim (this is
    why the whole `content` string is manipulated, not just its first line in isolation)."""
    first = content.split("\n", 1)[0]
    # The reader's marker test, not `startswith(">")`. Any '>'-leading first line used to pass
    # through verbatim on the assumption it was an already-stamped update-line — so
    # `qq update t $'> essence: x\n> updated: <forged> y'` produced content qq never stamped at
    # all, and the caller's second line became the HEAD's newest update-line. That assumption is
    # the root the forgery grew from; only a real update-line is left alone now. (First-line
    # context: no fence or body state can precede line one, so the bare predicate IS the
    # reader's answer here.)
    if is_update_marker(first):
        return content
    if _first_line_keepable_stamp(first):
        return f"> updated: {content}"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"> updated: {ts} {content}"


# A marker this module wrote, in the shape agentid.marker() produces. Matched by SHAPE rather
# than by value so a marker from any session is recognised — deliberately narrow (a model-id
# charset and an 8-char id), so ordinary prose that merely opens with a bracket, `[[wiki-link]]`
# most of all, is left alone.
# The session half MUST admit everything `agentid._SID_RE` does — `.`, `_` and `-` included.
# Hand-respelling it as `[0-9A-Za-z]{1,64}` (the first version) meant any id with a dash in
# its first 8 characters produced a marker this could not strip, reintroducing the very
# double-stamp it exists to prevent. Unreachable under a uuid; the module's contract is that
# the environment is not trusted to supply one. Bounded at 8 because `marker()` emits
# `sid[:8]` and can produce nothing longer — every character of slack here is prose this
# eats. Residual, accepted: an agent-authored line opening with a bracketed phrase of the
# same shape (`[wip, session hand-off] ...`) still loses that phrase. A human's write is
# never touched, and agents are told not to type markers at all.
_AGENT_MARKER_RE = re.compile(
    r"^\[[0-9A-Za-z][0-9A-Za-z._:\[\]-]{0,63}, session [0-9A-Za-z][0-9A-Za-z._-]{0,7}\]\s*")


def _insert_agent_marker(content: str) -> str:
    """Put the writing session's derived identity between an update-line's stamp and its text:
    `> updated: <ISO> [<model>, session <id8>] <text>`.

    After the stamp rather than at the end of the line, and the reason first given for that was
    wrong: it said `head_meta()` feeds the menu's UPDATED column from this line verbatim, so a
    trailing marker would go unseen. `head_meta` (heads.py) in fact returns EVERYTHING after
    `> updated: `, so a trailing marker would appear in that column too. The constraint that
    decided it at the time was `cli._epoch_of`, which then took the first date-shaped run
    ANYWHERE in the line — a marker placed before the stamp would have captured the digest's age
    ranking the moment a model id contained something date-shaped. Since the 2026-08-09 reader
    unification `_epoch_of` reads only the leading stamp, so that hazard is gone; the placement
    stays because it is now load-bearing the other way (the stamp must stay leading for the
    reader to parse it) and because continuation lines make "the end of the line" mid-thought as
    often as not, which is the remaining argument against trailing.

    The cost, stated because it is paid on every row: `qq menu` and INDEX.md now carry the marker
    between the stamp and the essence text.

    Nothing downstream is disturbed by the insertion: `UpdateItem.timestamp` and `_epoch_of`
    both read the ISO stamp that still leads the line, which is what the refs join (B2) and the
    digest's age ranking are keyed on.

    Fail-soft in both directions — no agent session, or a first line that is not a stamped
    update-line, leaves `content` exactly as it arrived."""
    mk = agentid.marker()
    if not mk:
        return content
    parts = content.split("\n", 1)
    rest = ("\n" + parts[1]) if len(parts) > 1 else ""
    stamped = split_stamped(parts[0])   # the reader's own stamp spans — see heads.split_stamped
    if stamped is None:
        return content
    # Drop ANY existing marker of this shape, not just one this session would have written. The
    # first version compared against `mk` itself, which made "cannot double-stamp" true only for a
    # replay by the same model. It is not: the authoring gate's documented ratification path is a
    # DIFFERENT session replaying a queued proposal through the same verb, so the common case is
    # exactly the one that slipped through — `[opus…] [sonnet…] the drafted claim`. A session
    # resumed onto another model replaying its own earlier text does the same.
    lead, text = stamped
    while True:                       # every leading marker, not one: a line doubled by the
        stripped = _AGENT_MARKER_RE.sub("", text, count=1)   # earlier bug must come back clean
        if stripped == text:
            break
        text = stripped
    text = text.lstrip()
    return f"{lead}{mk} {text}{rest}"


def _absorb_out_of_band(store: Store, rel: str, also: "Optional[list[str]]" = None) -> None:
    """Commit any uncommitted out-of-band change to `rel` as its own absorb commit. Call
    UNDER the write lock, before the verb's own read-modify-write, so the verb's commit
    contains only what qq composed. Path-scoped: only `rel` is examined and committed, so a
    concurrent stray edit to a DIFFERENT file stays put for its own verb to absorb. A clean
    file is a no-op.

    `also`: extra paths that are part of THE SAME out-of-band change and must ride the same
    commit — today the origin half of a staged rename, which only the sweep's UNSCOPED
    porcelain can see (a status scoped to the new name reports a plain 'A' with no origin
    field, so commit_push alone would commit the addition half and leave the staged deletion
    behind to wedge the next verb — 0845bb0 review finding)."""
    dirty = subprocess.run(
        ["git", "-C", str(store.qdir), "status", "--porcelain", "--", rel],
        capture_output=True, text=True, umask=STORE_GIT_UMASK)
    if dirty.stdout.strip():
        commit_push(store, f"qq: absorb out-of-band edit to {rel}", [rel, *(also or [])])


def _in_index_scope(rel: str) -> bool:
    """A path INDEX.md derives a line from: a top-level HEAD file, not INDEX itself."""
    return "/" not in rel and rel.endswith(".md") and rel != "INDEX.md"


def _absorb_all_heads_out_of_band(store: Store) -> None:
    """Absorb EVERY hand-edited (or hand-created) top-level HEAD, each as its own absorb
    commit — for the verbs that COMMIT a regenerated INDEX.md (finalize, delete, `qq check
    --write`'s reindex fix). A 2026-08-10 ruling, closing the f1a0a14 review's
    residual: INDEX.md re-derives a line from every HEAD, so path-scoped absorption let an
    index commit carry content from a DIFFERENT, still-dirty HEAD before that HEAD's own
    history recorded it. Swept first, the rule is global: anything committed is either
    qq-composed or a visibly-absorbed hand edit.

    Scope = what the index derives from: top-level *.md except INDEX.md itself (INDEX is
    derived — regeneration, not absorption, is its truth). A rename can cross that boundary
    in either direction, so the scope test runs on BOTH halves and the in-scope half decides
    absorption — testing only the destination dropped a top-level→subdirectory `git mv`
    whole, leaving the staged rename for every future sweep to drop identically. The bare
    `qq reindex` verb is NOT a call site on purpose: it never commits, so it puts nothing
    into history to attribute. Call under the write lock."""
    porcelain = subprocess.run(
        ["git", "-C", str(store.qdir), "status", "--porcelain", "-z"],
        capture_output=True, text=True, umask=STORE_GIT_UMASK)
    entries = [e for e in porcelain.stdout.split("\0") if e]
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        status, rel = entry[:2], entry[3:]
        origin: "Optional[str]" = None
        if status and status[0] in "RC":
            if i < len(entries):   # rename/copy: the next NUL field is the ORIGIN path —
                origin = entries[i]   # it rides the same absorb commit (one change, two paths)
                i += 1
        rel_ok = _in_index_scope(rel)
        origin_ok = origin is not None and _in_index_scope(origin)
        if not rel_ok and not origin_ok:
            continue
        primary = rel if rel_ok else origin
        other = origin if rel_ok else rel
        _absorb_out_of_band(store, primary, also=[other] if other is not None else None)


def _read_head_file(path: Path) -> str:
    """Read a HEAD-tree file the way Store.read_head does: a PermissionError becomes
    HeadUnreadable (qq's backstop turns it into a line + exit 1), never a traceback."""
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except PermissionError as e:
        raise HeadUnreadable(e.errno, e.strerror, str(path)) from e


def _refuse_unreadable(path: Path, label: str, topic: str, code: int) -> None:
    """Refuse, before any side effect, a verb whose HEAD exists but this user may not read
    (a 0600 HEAD withheld from the worker uid) — same exit status as that verb's
    missing-HEAD refusal, wording distinct from it. Never changes a mode."""
    if path.is_file() and not os.access(path, os.R_OK):
        raise WriteError(f"{label}: HEAD '{topic}' exists but is not readable by this user", code)


def _shrink_guard(abs_path: Path, new_content: str, rel: str, topic_hint: str) -> None:
    """REPLACE-mode-only guard against the classic mistake (piping only a new paragraph, which
    silently wipes the rest of a HEAD): refuse a >50% shrink of a non-trivial (>800B) file UNLESS
    the H1 title line is unchanged (a deliberate compaction/rewrite always preserves the H1;
    an accidental fragment-clobber drops or changes it) — exact port of qq-write's own test."""
    old_bytes = abs_path.stat().st_size
    new_bytes = len(new_content.encode("utf-8"))
    if old_bytes > 800 and new_bytes < old_bytes // 2:
        old_text = _read_head_file(abs_path)
        old_h1 = old_text.split("\n", 1)[0]
        new_h1 = new_content.split("\n", 1)[0]
        if new_h1 == old_h1 and new_h1.startswith("# "):
            return
        raise WriteError(
            f"qq-write: REFUSING — new content ({new_bytes} B) is <half the current {rel} "
            f"({old_bytes} B) and the H1 title was dropped/changed.\n"
            f"  Looks like an accidental clobber (append-instead-of-rewrite?). Compose the FULL "
            f"file (qq show {topic_hint}), or pass --replace if the shrink is intentional.", 2)


def _check_base(store: Store, base: str, before: str, rel: str, topic_hint: str) -> None:
    """--base optimistic-concurrency guard, checked UNDER the lock against the live HEAD: refuse
    if `rel` moved since `base` (a concurrent session wrote it) — path-scoped on purpose (a
    commit to a DIFFERENT HEAD doesn't trip it). Exact port of qq-write's own two checks."""
    qdir = str(store.qdir)
    valid = subprocess.run(["git", "-C", qdir, "cat-file", "-e", f"{base}^{{commit}}"],
                            capture_output=True, umask=STORE_GIT_UMASK)
    if valid.returncode != 0:
        raise WriteError(f"qq-write: --base '{base}' is not a valid commit", 2)
    diff = subprocess.run(["git", "-C", qdir, "diff", "--quiet", base, before, "--", rel],
                           capture_output=True, umask=STORE_GIT_UMASK)
    if diff.returncode != 0:
        raise WriteError(
            f"qq-write: REFUSING — {rel} changed since --base {base} (a concurrent session "
            f"wrote it).\n"
            f"  Re-read the current HEAD (qq show {topic_hint}) and rebuild your edit from it, "
            f"then retry.", 3)


def _prepend_insert(existing_text: str, insert_text: str) -> str:
    """Merge-safe insert: `insert_text` lands right after the FIRST '# ' title line — literal
    port of qq-write's awk (line-oriented, NOT fence-aware; matching today's engine exactly is
    the point of this phase, not fixing the fence-awareness wart here). No '# ' line at all
    (a malformed HEAD)
    -> raw prepend at the very top (`cat tmp abs`, byte concatenation, not line-reprocessed)."""
    if not re.search(r"(?m)^# ", existing_text):
        return insert_text + existing_text
    lines = existing_text.split("\n")
    if existing_text.endswith("\n"):
        lines = lines[:-1]
    insert_lines = insert_text.split("\n")
    if insert_text.endswith("\n"):
        insert_lines = insert_lines[:-1]
    out: list[str] = []
    done = False
    for line in lines:
        if not done and line.startswith("# "):
            out.append(line)
            out.extend(insert_lines)
            done = True
            continue
        out.append(line)
    return "\n".join(out) + "\n"


def _essence_merge(text: str, essence_new: str) -> str:
    """Refresh the FIRST '> essence:' line, or CREATE one right before the first '## ' body
    section if none exists yet, or append at EOF if there's no '## ' section either — literal
    port of the awk block shared by qq-write's `--essence` flag and qq-legacy's own `essence)`
    case (both use the identical snippet; this is the one shared implementation). The '## '
    branch does NOT consume that line (the awk falls through to its own `{print}` rule), so the
    '## ' line itself is still appended, right after the new essence line + a blank line."""
    lines = text.split("\n")
    if text.endswith("\n"):
        lines = lines[:-1]
    out: list[str] = []
    done = False
    for line in lines:
        if not done and line.startswith("> essence:"):
            out.append(f"> essence: {essence_new}")
            done = True
            continue
        if not done and line.startswith("## "):
            out.append(f"> essence: {essence_new}")
            out.append("")
            done = True
            out.append(line)
            continue
        out.append(line)
    if not done:
        out.append(f"> essence: {essence_new}")
    return "\n".join(out) + "\n"


def _is_top_level_head(rel: str) -> bool:
    return "/" not in rel and rel.endswith(".md")


def _compact_soft_limits(store: Store) -> tuple[int, int]:
    """The SOFT compaction thresholds `_post_write_notes` compares against. `_execute_write`
    reads them BEFORE the write: a value the reader refuses then stops the verb with nothing
    written, so the operator who fixes it and re-runs does not land the update-line twice. Read
    after the commit, the refusal ended a verb whose write had already landed, and said so in
    words that read as "nothing happened".
    INVARIANTS.md: a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only."""
    return (store.config.get_int("QQ_COMPACT_SOFT_BYTES"),
            store.config.get_int("QQ_COMPACT_SOFT_LINES"))


def _post_write_notes(store: Store, rel: str, new_text: str,
                      soft_limits: tuple[int, int]) -> list[str]:
    """Only for a top-level HEAD write (`rel` has no '/' and ends '.md' — a journal snapshot or
    INDEX.md write never triggers this): records the activity-log entry, then the advisory
    compaction nudge if the update-line region has grown past the SOFT threshold. Exact port of
    qq-write's post-commit block, minus the activity-log's own locking (see
    `_append_activity_log`). `soft_limits` is `_compact_soft_limits`, read before the write."""
    if not _is_top_level_head(rel):
        return []
    topic = rel[:-3]
    _append_activity_log(store, topic)
    head = parse_head(new_text)
    ulb = head.update_line_region_bytes
    ul = count_update_markers(new_text)
    soft_bytes, soft_lines = soft_limits
    if ulb > soft_bytes or ul > soft_lines:
        return [f"qq-write: NOTE – {topic} update-lines now {ulb // 1024}kB / {ul} lines; "
                f"consider `qq compact` (folds old update-lines to the journal, keeps newest ~5, "
                f"body untouched)"]
    return []


def _execute_write(store: Store, target: str, content: str, *, msg: Optional[str] = None,
                    base: Optional[str] = None, replace: bool = False, prepend: bool = False,
                    essence_text: Optional[str] = None,
                    transform: Optional[Callable[[str], str]] = None,
                    gate_check: Optional[Callable[[], None]] = None) -> str:
    """The qq-write engine itself — line-for-line port of the bash script's own control flow
    (see the module docstring for the ordering rationale). `essence_text` is the `--essence`
    flag qq-write exposes for direct/scripted use (rides on `prepend` only); no verb wired from
    the `qq` CLI passes it today — `qq essence` is its own, simpler, non-qq-write case (see
    `essence()` below) — kept here for a faithful, complete port of the primitive.

    `transform` (2026-07-29 review, lock-1) is REPLACE mode computed UNDER the lock: the new
    content is derived from the file's live bytes at write time (`transform(current_text)`),
    not from an earlier unlocked read — so a concurrent update that lands between a caller's
    read and this write is IN the input, never silently dropped. A transform caller passes
    empty `content` and needs no `--base` (the read and write happen under one lock hold).

    `gate_check` is a zero-arg callable invoked under the write lock before any file I/O.
    The `update` verb uses it to re-evaluate the authoring gate's target-existence input
    under the lock, closing the window where a concurrent `qq new` between the pre-lock
    check and the lock could let an untrusted update land on a newly-created gated topic."""
    if essence_text is not None and not prepend:
        raise WriteError("qq-write: --essence only works with --prepend-update (REPLACE mode "
                          "composes the full file anyway)", 2)
    if transform is not None and prepend:
        raise WriteError("qq-write: transform is REPLACE-mode only", 2)

    rel = _normalize_target(store, target)
    abs_path = store.qdir / rel
    topic_hint = rel[:-3] if rel.endswith(".md") else rel

    if not content and transform is None:
        raise WriteError(f"qq-write: refusing to write empty content to {rel}", 2)
    if prepend and not abs_path.is_file():
        raise WriteError(f"qq-write: --prepend-update needs an existing {rel}", 2)
    _refuse_unreadable(abs_path, "qq-write", topic_hint, 2 if prepend else 1)
    if msg is None:
        msg = f"qq-write(prepend): {rel}" if prepend else f"qq-write: {rel}"

    if prepend:
        content = _normalize_prepend_first_line(content)

    if not prepend and not replace and abs_path.is_file():
        _shrink_guard(abs_path, content, rel, topic_hint)

    soft_limits = _compact_soft_limits(store) if _is_top_level_head(rel) else (0, 0)

    with qq_lock(store):
        if gate_check is not None:
            gate_check()

        # Re-check existence UNDER the lock (2026-07-29 review, lock-3): the pre-lock checks
        # above (and the verbs' own) can be invalidated by a concurrent `qq delete` while we
        # waited for the lock — refuse cleanly instead of tracebacking on the read below.
        if (prepend or transform is not None) and not abs_path.is_file():
            raise WriteError(
                f"qq-write: {rel} disappeared while waiting for the write lock (a concurrent "
                f"session deleted it) — nothing written. See journal/{topic_hint}/ to recover.", 1)

        # Absorb an out-of-band edit BEFORE this verb's own write lands (2026-07-29 review
        # lock-2, extended to the prepend path by a 2026-08-09 ruling). Two reasons,
        # one per mode: on REPLACE an uncommitted stray edit would otherwise be destroyed with
        # no trace, not even in git history; on PREPEND it would survive on disk but ride this
        # write's commit — attributed to the writing session forever, which matters because
        # git's introducing commit is the store's provenance layer (the write-lock hook keeps
        # raw commits out, so "who wrote this line" is answered by history — but only if a
        # hand edit gets its OWN absorb commit instead of hiding inside a legitimate one).
        # A `--base`-guarded caller then refuses below (rel moved since base), so the writer
        # re-reads and sees the absorbed content.
        if abs_path.is_file():
            _absorb_out_of_band(store, rel)

        before = _rev_parse_head(store.qdir)
        if base is not None:
            _check_base(store, base, before, rel, topic_hint)

        _refuse_outside_after_resolving(store, abs_path, rel)
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        orig_text = _read_head_file(abs_path) if abs_path.is_file() else None
        if prepend:
            new_text = _prepend_insert(orig_text, content)
            if essence_text is not None:
                new_text = _essence_merge(new_text, essence_text)
        elif transform is not None:
            new_text = transform(orig_text)
        else:
            new_text = content
        storemode.write_text(store, abs_path, new_text)

        try:
            committed, note = commit_push(store, msg, [rel])
        except WriteError:
            # Roll the file back so disk matches HEAD (2026-07-29 review, engine-003 / lock-4):
            # a failed commit must not leave the new line sitting dirty in the tree, where a
            # retry would land it a second time (duplicated update-line).
            if orig_text is None:
                abs_path.unlink(missing_ok=True)
            else:
                storemode.write_text(store, abs_path, orig_text)
            _unstage(store, [rel])
            raise
        after = _rev_parse_head(store.qdir)

    out: list[str] = []
    if note:
        out.append(note)
    if before != after:
        diff = _show_diff(store.qdir, after, rel)
        if diff:
            out.append(diff.rstrip("\n"))
        out.append(f"qq-write: {rel} committed + mirrored")
        out.extend(_post_write_notes(store, rel, new_text, soft_limits))
    else:
        out.append(f"qq-write: {rel} – no change to commit")
    return "\n".join(out) + "\n"


# ---- the intent-named write verbs (one tool: writing folds into `qq <verb>`) -----------------
def update(store: Store, topic: str, content: str, refs: Optional[list[str]] = None) -> str:
    """`qq update <topic>` — add an update-line, merge-safe. `content` is the ALREADY-resolved
    text (arg-joined-with-space or raw stdin; see the `qq` dispatcher, which does that argv/
    stdin resolution — this function only knows "the text to prepend", matching qq-write's own
    `--prepend-update` contract). Default commit message intentionally reproduces qq-write's own
    shape (`qq-write(prepend): <rel>`, NOT "qq update: ...") — `qq update` has always been a
    thin wrapper over `"$ENGINE/qq-write" "$t" --prepend-update` with no `-m`, so this is the
    real git-log message today; changing it would be a silent behavior change this port must
    not make.

    B1 reality binding rides AFTER the engine call, outside the lock: the write's own
    stdout/store behavior is untouched (bind_write is fail-soft and only ever adds stderr
    warnings + a state-dir record), and a REFUSED write (WriteError above) never binds. Runs
    on the no-op path too — re-asserting an identical line still asserts its claims.

    B1 amendment (i), ratified into B2: the update-line's stamp is resolved HERE (the same
    first-line normalization the engine applies, run early — idempotent, so the engine's own
    pass returns it verbatim) and threaded into bind_write as `line_ts`, so the REF record's
    line_ts equals the stamp a reader sees on the rendered line (B2's join key); `asof` stays
    the bind time. Empty content is NOT pre-normalized — the engine's own empty-content
    refusal must still see it empty.

    AUTHORING GATE (quintessence.authgate): checked after normalization (a queued proposal
    carries the same stamped line a direct write would have landed) and ONLY for a write that
    would otherwise proceed (non-empty content, existing target) — every refusal path stays
    identical even for gated slugs. Gated + untrusted -> the line is queued as a PROPOSED
    write, never touches the HEAD; the raised WriteGateDiverted (exit 0) also means bind_write
    below never runs — nothing landed, so nothing binds. When the target does NOT exist at the
    pre-lock check but the slug IS gated and the model untrusted, a gate_recheck closure is
    passed to _execute_write and re-evaluated under the write lock — a concurrent `qq new`
    that creates the topic in the window between the pre-lock check and the lock is caught
    and diverted to the queue instead of landing."""
    gate_recheck = None
    if content:
        content = canonical_newlines(content)    # the readers' line model, BEFORE any line decision
        content = _strip_caller_stamp(content)   # qq owns the stamp — ignore any caller timestamp
        content = _neutralize_caller_update_lines(content)   # ...and owns the only update-line
        content = _normalize_prepend_first_line(content)
        content = _insert_agent_marker(content)  # ...and owns the attribution, for the same reason
        reason = authgate.gate_reason(store.config, topic)
        if reason is not None:
            if _gate_target_exists(store, topic):
                _gate_divert(store, "update", topic, content, reason)
            def gate_recheck():
                if _gate_target_exists(store, topic):
                    _gate_divert(store, "update", topic, content, reason)
    out = _execute_write(store, topic, content, prepend=True, gate_check=gate_recheck)
    line_ts = UpdateItem(marker=content.split("\n", 1)[0]).timestamp
    bind_write(store, topic, content, explicit=refs, line_ts=line_ts)
    return out


def new(store: Store, topic: str, essence_arg: str, refs: Optional[list[str]] = None) -> str:
    """`qq new <topic> [essence text...]` — the SOLE creation entrypoint (carried ruling). Own
    existence check BEFORE the engine call (matches bash: `new)`'s own `[ -f "$f" ] && refuse`,
    a separate guard from the engine's, which has none for the missing-file case since REPLACE
    mode has nothing to guard). Scaffold text is an exact port of the bash `printf` template."""
    f = store.head_path(topic)
    if f.is_file():
        raise WriteError(f"qq new: HEAD '{topic}' already exists (use qq update / qq rewrite)", 1)
    # AUTHORING GATE: after the duplicate refusal (identical error behavior), before the
    # scaffold is composed. The queued text is the ESSENCE ARG (the only free text `new`
    # takes — possibly empty); a trusted session ratifies by replaying `qq new <topic> <text>`,
    # which regenerates the deterministic scaffold itself.
    reason = authgate.gate_reason(store.config, topic)
    if reason is not None:
        _gate_divert(store, "new", topic, essence_arg, reason)
    essence_arg = _neutralize_caller_update_lines(canonical_newlines(essence_arg))
    ess = essence_arg if essence_arg else "<one-line essence: what this thread is about>"
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # The scaffold's "(created)" IS an update-line, so it carries the writing session's identity
    # like any other (see _insert_agent_marker). Composed here rather than run through that helper
    # because the scaffold is built whole; empty off-harness, leaving the bash template's bytes.
    mk = agentid.marker()
    created = f"{mk} (created)" if mk else "(created)"
    content = (f"# Quintessence — {topic}\n"
               f"> updated: {ts} {created}\n"
               f"> essence: {ess}\n\n"
               f"## RE-ENTER HERE\n\n"
               f"## Notes\n")
    out = _execute_write(store, topic, content)
    # B1: the scaffold's only free text is the essence arg; binding the whole scaffold is
    # equivalent (the template itself contains no extractable referents). line_ts = the
    # scaffold's own "(created)" update-line stamp (amendment i).
    bind_write(store, topic, content, explicit=refs, line_ts=ts)
    return out


def rewrite(store: Store, topic: str, content: str, refs: Optional[list[str]] = None,
            allow_future: bool = False) -> str:
    """`qq rewrite <topic>` — RARE whole-file replace from stdin, auto-guarded: `--base`
    (checked under the lock; an uncommitted out-of-band edit to the HEAD is absorbed as its
    own commit first and then trips this same guard — see `_execute_write`, review lock-2).
    NOTE the byte-shrink guard does NOT run on this path (`replace=True` skips it, as legacy's
    `--replace` did); the fragment-clobber protection here is the base guard + git history.

    CARRIED RULING (sanctioned behavior CHANGE from legacy — see checks.py's P4 docstring and
    the P5 brief): a MISSING topic now REFUSES and points at `qq new`, matching `update`'s
    existing missing-HEAD refusal, instead of legacy's silent, unscaffolded create (qq-write's
    plain/REPLACE path has no existence check at all — a typo'd topic used to silently fork a
    malformed near-duplicate HEAD). `qq new` is the only path that can create a HEAD now.

    B1 binding scope: only lines NOVEL vs the pre-rewrite file bind. A rewrite recomposes the
    whole HEAD, so binding the full text would re-fingerprint (and born-stale-warn on) every
    HISTORICAL update-line's referents — noise the warn-first rollout can't afford; those lines
    bound at their own write time. The line-set diff is deliberately crude (exact-line
    membership): a merely-edited line counts as novel and re-binds, which errs toward binding —
    the safe direction.

    B1 amendment (i): novel lines bind PER OWNING UPDATE-LINE STAMP (see _novel_line_buckets),
    so a recomposed update-line's refs keep a line_ts that matches its rendered stamp (B2's
    join key). Novel lines under no update-line (body/meta) and explicit --ref values bind
    with line_ts = bind time, as before. Each bucket is its own bind_write call (each capped
    at MAX_REFS independently — rewrite is the rare verb, the cap exists per-line-of-claims)."""
    if not store.has_head(topic):
        raise WriteError(f"qq rewrite: no HEAD '{topic}' (qq new {topic} first)", 1)
    content = canonical_newlines(content)   # BEFORE the guard: a \r-hidden line is real to every
    # text-mode reader, so the guard must see it as its own line too (round-five finding (a))
    # FUTURE-STAMP GUARD: refuse a whole-file replace carrying a fabricated FUTURE '> updated:'
    # stamp (it would win the newest-line sort and misreport state). --allow-future is the escape
    # hatch for a DELIBERATE timestamp repair/migration (e.g. correcting an earlier bad stamp).
    if content and not allow_future:
        fut = _future_stamp_lines(content)
        if fut:
            shown = "\n  ".join(fut[:5])
            more = f"\n  …and {len(fut) - 5} more" if len(fut) > 5 else ""
            raise WriteError(
                f"qq rewrite: refusing — {len(fut)} '> updated:' line(s) are stamped in the "
                f"FUTURE (fabricated timestamps win the newest-line sort and misreport HEAD "
                f"state). Fix the stamp(s), or pass --allow-future for a deliberate timestamp "
                f"repair/migration:\n  {shown}{more}", 2)   # wording kept: pinned by a surface test
    # AUTHORING GATE: after the missing-HEAD refusal, before anything is read/locked. Empty
    # content falls through to the engine's own empty-content refusal (identical error path);
    # otherwise the WHOLE proposed file is queued verbatim — the ratifier replays it through
    # `qq rewrite` in a trusted session, where the shrink/--base guards apply as usual.
    if content:
        reason = authgate.gate_reason(store.config, topic)
        if reason is not None:
            _gate_divert(store, "rewrite", topic, content, reason)
    try:
        old_lines = set(store.read_head(topic).splitlines())
    except OSError:
        old_lines = set()   # fail-soft: unreadable old content just widens binding to all lines
    base = _rev_parse_head(store.qdir)
    out = _execute_write(store, topic, content, replace=True, base=base)
    for line_ts, novel_text in _novel_line_buckets(content, old_lines):
        bind_write(store, topic, novel_text, line_ts=line_ts)
    if refs:
        bind_write(store, topic, "", explicit=refs)
    return out


def _novel_line_buckets(content: str, old_lines: set) -> "list[tuple[Optional[str], str]]":
    """Group a rewrite's NOVEL lines by the stamp of the update-line that owns them: a
    '> updated:' line opens a bucket keyed by its own timestamp (None if unstamped); any other
    '> ' meta line or a section header closes it (continuation lines in between ride their
    marker's bucket). Marker recognition is the one reader's (update_marker_flags), so a fenced
    or body-region pasted example no longer opens a bucket under its fake stamp — it binds under
    the None bucket like any other prose, which errs toward binding, never away from it. The
    bucket-closing rules themselves stay crude and line-oriented on purpose. Buckets come back
    in first-seen order, each as one text blob for bind_write."""
    buckets: "dict[Optional[str], list[str]]" = {}
    order: "list[Optional[str]]" = []
    cur: "Optional[str]" = None
    lines = content.split("\n")
    flags = update_marker_flags(lines)
    for ln, is_marker in zip(lines, flags):
        if is_marker:
            cur = UpdateItem(marker=ln).timestamp
        elif ln.startswith("> ") or ln.startswith("#"):
            cur = None
        if ln in old_lines:
            continue
        if cur not in buckets:
            buckets[cur] = []
            order.append(cur)
        buckets[cur].append(ln)
    return [(ts, "\n".join(buckets[ts])) for ts in order]


# ---- essence (qq-legacy's OWN case, never went through qq-write) -----------------------------
def essence(store: Store, topic: str, text: str, refs: Optional[list[str]] = None) -> str:
    """`qq essence <topic> <text>` — refresh (or create) the one-line essence. NOT built on
    `_execute_write`: qq-legacy's `essence)` case never called qq-write either — it locks,
    merges, and commits inline with its own simpler message/no-diff-echo/no-activity-log
    contract (ported here verbatim, including the wart that it always prints "updated" even on
    a true no-op — matching bash exactly, not newly introduced)."""
    f = store.head_path(topic)
    if not f.is_file():
        raise WriteError(f"qq essence: no HEAD '{topic}' (qq new {topic} first)", 1)
    _refuse_unreadable(f, "qq essence", topic, 1)
    text = _neutralize_caller_update_lines(canonical_newlines(text))
    # AUTHORING GATE: after the missing-HEAD refusal; the essence text (even an empty one —
    # legacy would happily write '> essence: ') is queued rather than landed.
    reason = authgate.gate_reason(store.config, topic)
    if reason is not None:
        _gate_divert(store, "essence", topic, text, reason)
    with qq_lock(store):
        if not f.is_file():   # re-check under the lock (review lock-3): concurrent delete
            raise WriteError(f"qq essence: no HEAD '{topic}' (deleted by a concurrent session "
                             f"while waiting for the lock)", 1)
        # Same absorb rule as the engine (see _absorb_out_of_band): the merge below is computed
        # from the live bytes, so without this a hand edit rode the essence commit.
        _absorb_out_of_band(store, f"{topic}.md")
        old_text = _read_head_file(f)
        new_text = _essence_merge(old_text, text)
        storemode.write_text(store, f, new_text)
        try:
            _, note = commit_push(store, f"qq essence: {topic}", [f"{topic}.md"])
        except WriteError:
            storemode.write_text(store, f, old_text)   # review engine-003: disk matches HEAD
            _unstage(store, [f"{topic}.md"])
            raise
    # B1: the new essence text's own claims. line_ts stays bind-time (amendment i does not
    # apply: an essence line carries no rendered stamp for B2 to join on — sweep-owned refs).
    bind_write(store, topic, text, explicit=refs)
    out: list[str] = []
    if note:
        out.append(note)
    out.append(f"qq essence: {topic} updated")
    return "\n".join(out) + "\n"


# ---- finalize / save / checkpoint (journal snapshot, unchanged semantics) --------------------
def finalize(store: Store, topic: str) -> str:
    """`qq finalize <topic>` (aliases: `save`, `checkpoint`) — snapshot the current HEAD into
    the append-only journal, reindex, commit+mirror both under one lock. Exact port of
    qq-legacy's `finalize|save|checkpoint)` case, including the activity-log append being
    UNCONDITIONAL here (a fresh journal filename is always new content, so `commit_push` always
    has something to commit in practice) and the message being printed regardless."""
    f = store.head_path(topic)
    if not f.is_file():
        raise WriteError(f"no HEAD for '{topic}' to finalize (write {f} first)", 1)
    _refuse_unreadable(f, "qq finalize", topic, 1)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with qq_lock(store):
        if not f.is_file():   # re-check under the lock (review lock-3): concurrent delete
            raise WriteError(f"no HEAD for '{topic}' to finalize (deleted by a concurrent "
                             f"session while waiting for the lock)", 1)
        # Absorb first (16479b2 review, finding 1): the snapshot below is a byte-copy of the
        # live file, so a dirty HEAD used to put hand-edited content into the finalize commit
        # and leave t.md dirty. ALL heads, not just this one (2026-08-10 ruling): the INDEX
        # this verb commits derives from every HEAD — see _absorb_all_heads_out_of_band.
        _absorb_all_heads_out_of_band(store)
        jdir = store.journal_subdir(topic)   # guarded (defense-in-depth; head_path above already
        jdir.mkdir(parents=True, exist_ok=True)   # rejects a traversal topic via the snapshot source)
        snap = _fresh_snapshot_path(jdir, ts)
        try:
            storemode.copy_file(store, f, snap)   # no mtime carry; the mode is the store's rule, not f's
        except OSError as e:
            snap.unlink(missing_ok=True)   # don't leave a partial snapshot behind
            raise WriteError(
                f"qq finalize: could not write journal snapshot {snap} ({e.strerror or e}) — "
                f"check the journal directory is writable ({jdir}). Nothing was committed; "
                f"'{topic}' HEAD is unchanged.", 1) from e
        _write_index_file(store)
        try:
            commit_push(store, f"qq finalize: {topic}",
                        [f"journal/{topic}/{snap.name}", "INDEX.md"])
        except WriteError:
            snap.unlink(missing_ok=True)   # don't leave an uncommitted snapshot behind
            _unstage(store, [f"journal/{topic}/{snap.name}", "INDEX.md"])
            raise
        _append_activity_log(store, topic)
    return f"journaled: journal/{topic}/{snap.name}  | reindexed + mirrored\n"


def _fresh_snapshot_path(jdir: Path, ts: str) -> Path:
    """A journal snapshot filename that NEVER overwrites an existing snapshot (2026-07-29
    review, engine-001): the stamp has 1-second resolution, and two finalize/compact calls in
    the same second used to silently replace each other's snapshot — `-2`, `-3`, … suffixes
    disambiguate. Callers hold the qq lock, so exists() here is race-free."""
    snap = jdir / f"{ts}.md"
    n = 1
    while snap.exists():
        n += 1
        snap = jdir / f"{ts}-{n}.md"
    return snap


# ---- reindex / delete / compact (P9: the last legacy-owned store mutations) --------------------
# The trio write.py's own module docstring deferred ("DELIBERATELY NOT PORTED (this phase)"),
# now ported with the same care budget: built ON the transaction primitives above, faithful to
# each qq-legacy case body, every departure flagged inline rather than made silently.

def reindex(store: Store) -> str:
    """`qq reindex` — regenerate INDEX.md in place. Exact port of qq-legacy's `reindex)` case
    (`reindex; echo "reindexed $INDEX"`): UNLOCKED and UNCOMMITTED, deliberately — bash's
    `reindex()` is lock-free and the bare verb never committed; the callers that need
    durability run it under their own lock and name INDEX.md in their commit (finalize, delete,
    `qq check --write`'s index_autofix_finding). The fresh INDEX.md sits in the working tree
    until the next write-path commit picks it up. Adding a lock/commit here would turn "refresh
    my local menu" into a write transaction — a behavior change this port must not make."""
    _write_index_file(store)
    return f"reindexed {store.index_path}\n"


def delete(store: Store, topic: str) -> str:
    """`qq delete <topic>` (alias: `rm`) — retire a HEAD: snapshot its FINAL state to the
    journal (a recovery point), THEN remove the live HEAD + reindex, all under the lock.
    Archive-then-remove, not destruction — the journal copy + git history keep it recoverable,
    and the journal dir is left intact on purpose. Exact port of qq-legacy's `delete|rm)` case:
    same timestamp shape, same commit message + path list, same final message; the topic guard
    rides head_path/journal_subdir (StorePathError), the same choke point _qq_guard_topic fed.
    commit_push's no-op note is printed before the message when present, matching bash (where
    qq_commit_push prints its own note inline) — unreachable in practice here, since the rm'd
    HEAD always dirties the pathspec.

    JUDGMENT CALL (flagged for review, not silently decided): like legacy, delete does NOT
    consult the authoring gate (quintessence.authgate). The gate protects what gets WRITTEN
    into a HEAD; whether an untrusted session may RETIRE a gated HEAD is a policy question
    legacy never answered (its delete predates the gate). Ported bug-for-bug — raise at review
    if retirement should gate too."""
    f = store.head_path(topic)
    if not f.is_file():
        raise WriteError(f"qq delete: no HEAD '{topic}'", 1)
    _refuse_unreadable(f, "qq delete", topic, 1)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    with qq_lock(store):
        if not f.is_file():   # re-check under the lock (review lock-3): concurrent delete won
            raise WriteError(f"qq delete: no HEAD '{topic}' (already deleted by a concurrent "
                             f"session)", 1)
        # Absorb first (16479b2 review, finding 1, the worse half): without this, a dirty
        # HEAD's hand edit reached history only inside the journal snapshot under the deleting
        # session's commit — the HEAD's own `git log -p` could never answer who wrote it.
        # ALL heads, not just this one (2026-08-10 ruling): the INDEX this verb commits
        # derives from every HEAD — see _absorb_all_heads_out_of_band.
        _absorb_all_heads_out_of_band(store)
        jdir = store.journal_subdir(topic)
        jdir.mkdir(parents=True, exist_ok=True)
        snap = _fresh_snapshot_path(jdir, ts)
        try:
            storemode.copy_file(store, f, snap)   # no mtime carry; the mode is the store's rule
        except OSError as e:
            snap.unlink(missing_ok=True)   # don't leave a partial snapshot behind
            raise WriteError(
                f"qq delete: could not write journal snapshot {snap} ({e.strerror or e}) — "
                f"check the journal directory is writable ({jdir}). Nothing was deleted; "
                f"'{topic}' HEAD is unchanged.", 1) from e
        f.unlink()
        _write_index_file(store)
        try:
            _, note = commit_push(store, f"qq delete: {topic} (final state journaled)",
                                  [f"journal/{topic}/{snap.name}", f"{topic}.md", "INDEX.md"])
        except WriteError:
            # Roll back (review engine-003): restore the live HEAD from the snapshot we just
            # took, so a failed commit doesn't leave the store half-deleted on disk.
            storemode.copy_file(store, snap, f)
            snap.unlink(missing_ok=True)
            _write_index_file(store)
            _unstage(store, [f"journal/{topic}/{snap.name}", f"{topic}.md", "INDEX.md"])
            raise
    out: list[str] = []
    if note:
        out.append(note)
    out.append(f"qq delete: removed HEAD '{topic}' – final state journaled at "
               f"journal/{topic}/{snap.name} (recover via the journal or git)")
    return "\n".join(out) + "\n"


def _compact_transform(text: str, keep_n: int) -> str:
    """Line-for-line port of `compact)`'s awk program. The update-line region is everything
    between the title and `> essence:`; an update-line BLOCK (a `> updated:` line plus its
    un-prefixed continuation lines) inherits one keep/drop decision, so a dropped block takes
    its continuations with it (the stranded-continuation bug the awk's comment records fixing).
    Essence + body (## sections) are always kept; the first `# ` line is the title and keeps
    any pre-update preamble flowing (keep=1); anything BEFORE the title matches no rule and is
    dropped — exactly awk's fall-through `{next}`. Update-line recognition comes from the one
    reader (update_marker_flags) since 2026-08-09: a fenced quoted example is a continuation of
    its block, kept or dropped with it, never a block boundary of its own."""
    out: list[str] = []
    seen_title = False
    body = False
    keep = False
    u = 0
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()   # awk sees records, not a trailing empty field
    flags = update_marker_flags(lines)
    for ln, is_marker in zip(lines, flags):
        if not seen_title and ln.startswith("# "):
            out.append(ln); seen_title = True; keep = True; continue
        if is_essence_marker(ln):
            body = True; out.append(ln); continue
        if body:
            out.append(ln); continue
        if is_marker:
            u += 1
            keep = u <= keep_n
            if keep:
                out.append(ln)
            continue
        if keep:
            out.append(ln)
    return "\n".join(out) + "\n"


def compact(store: Store, topic: str, keep_n: int = 5) -> str:
    """`qq compact <topic> [keep-N=5]` — trim a HEAD's update-line stack to the newest N,
    folding the older ones to the journal: finalize FIRST (the full pre-trim state becomes a
    journal snapshot), then whole-file replace through the REPLACE path with the trim computed
    UNDER the write lock from the file's live bytes (`transform`, 2026-07-29 review lock-1 —
    legacy, and this port until then, read the file and captured `--base` in separate unlocked
    steps, so a concurrent `qq update` landing in the gap was silently dropped from the
    compacted HEAD; with the locked transform a racing update is in the trim's input and, being
    newest, always survives). Lines the trim folds are always older than the just-taken
    snapshot, so nothing the journal doesn't hold is ever removed. Same <=N short-circuit
    message (exit 0), finalize's own output suppressed (`>/dev/null` in legacy), the engine
    write's output NOT suppressed, same trailing trim message.

    Like delete: no authoring-gate consult (legacy had none, and compact introduces no new
    free text — every surviving line is already in the HEAD; the folded ones are in the
    finalize snapshot). Flagged, not silent."""
    f = store.head_path(topic)
    if not f.is_file():
        raise WriteError(f"qq compact: no HEAD '{topic}'", 1)
    try:
        ul = count_update_markers(store.read_head(topic))
    except HeadUnreadable:
        raise WriteError(f"qq compact: HEAD '{topic}' exists but is not readable by this user", 1)
    if ul <= keep_n:
        return f"qq compact: {topic} has {ul} update-line(s) (<= {keep_n}) – nothing to trim\n"
    finalize(store, topic)   # output discarded — matches `"$0" finalize "$t" >/dev/null`
    trimmed = {"from": ul}
    def _trim(current: str) -> str:
        trimmed["from"] = count_update_markers(current)
        return _compact_transform(current, keep_n)
    out = _execute_write(store, topic, "", replace=True, transform=_trim)
    return (out + f"qq compact: {topic} trimmed {trimmed['from']} -> {keep_n} update-lines "
                  f"(older folded to journal)\n")


# ---- `qq check --write`'s ONE sanctioned auto-fix -------------------------------------------
def index_autofix_finding(store: Store, wait: Optional[float] = None) -> Optional[Finding]:
    """Port of run_check's section 7 in WRITE mode: reindex + commit INDEX.md under the SAME
    transaction lock/marker discipline as every other write, when (and only when) it's actually
    stale. Falls back to the flag-only "[T1 index]" finding if the lock can't be acquired within
    `wait` seconds (default: QQ_LOCK_WAIT) — degrade, don't block/fail the whole `qq check
    --write` run, matching bash's non-fatal `qq_lock_acquire 2>/dev/null` inside run_check.
    Returns None if the index was already fresh (no finding at all, matching
    `Checks.index_staleness_finding`). `wait` is exposed only so a lock-timeout degrade can be
    tested on a fast clock (tests/py/test_write.py); the `qq` dispatcher never passes it.

    Deliberately NOT a method on `Checks` (quintessence.checks, L2/read-only) — this performs a
    real git-tree write, which is L0 write-path territory; `checks.py`'s own docstring reserved
    exactly this seam for P5. Called from the `qq` dispatcher's `_cmd_check`, which substitutes
    this finding for `Checks.index_staleness_finding()`'s flag-only one when `--write` is given."""
    fresh = compute_index_text(store)
    try:
        current = store.read_index()
    except OSError:
        current = None
    if current == fresh:
        return None
    try:
        with qq_lock(store, wait=wait):
            # 2026-08-10 ruling: the INDEX committed here derives from every HEAD, so every
            # dirty HEAD is absorbed first (see _absorb_all_heads_out_of_band). Absorption
            # commits files without changing their bytes, so `fresh` (computed above from
            # those same bytes) is still the right content to write.
            _absorb_all_heads_out_of_band(store)
            storemode.write_text(store, store.index_path, fresh)
            commit_push(store, "qq check: reindex stale INDEX", ["INDEX.md"])
        return Finding(cls="T1 fix", fields={})
    except LockTimeout:
        return Finding(cls="T1 index", fields={"kind": "stale"})
