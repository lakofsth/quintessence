# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""quintessence.storemode — the mode a store file is written at, and the check that reports drift.

INVARIANT (tests/INVARIANTS.md
`a-store-file-is-closed-to-other-accounts-and-a-withheld-one-to-the-group`): no file under the
store is readable by the other class, and a withheld topic's file, and every file under the
store's `.git`, has no group or other bits, whatever umask or prior mode it was written under.

WHY THE WRITE PATH DECIDES THE MODE, not the umask and not the file's previous mode. On the author's
host (25 Nov 2026) the store sat at umask 0002 behind a directory with `other::r-x`, so every HEAD qq
created was 0664 and any local account could `cat` it. The redact list is a filter on qq's own
read verbs, so a `cat` never consults it. Two withheld topics were 0664 for good, because a
rewrite kept the file's existing mode.

WHY .git IS CLOSED AS A WHOLE. Git's objects hold every revision of every topic, withheld ones
included, and a pack mixes them. No per-file mode can separate them, so the repository is
owner-only. qq's own git children run under `STORE_GIT_UMASK`, and `qq init` sets
`core.sharedRepository=0600`, so a git run by anyone else in the store does the same. No
read verb runs git in the store, so no reading account loses anything.

WHAT IS LEFT TO THE DEPLOY STEP: the directories' own modes and whatever group or ACL grants the
reading accounts their access. Those are host decisions. This module sets file modes only.
"""
from __future__ import annotations

import os
import stat
from typing import Optional

from .remotepolicy import read_entries, slug_matches
from .store import HeadUnreadable

OWNER_ONLY = 0o600
NEW_FILE = 0o660          # create mode for a new non-withheld file: the umask can only narrow it
NO_OTHER = 0o7770         # mask that clears the other class
STORE_GIT_UMASK = 0o077   # umask for every git child qq runs in the store
GIT_SHARED = "0600"       # core.sharedRepository a store `qq init` makes is given


def withheld_entries(config) -> Optional[list]:
    """The redact list in force for modes. [] = nothing withheld (no list configured, or no file
    at the configured path). None = a list exists but cannot be read, which closes EVERY topic:
    an unreadable list must not open a withheld file."""
    path = config.get_path("QQ_REDACT_FILE")
    if not path or not os.path.lexists(path):
        return []
    return read_entries(path)


def is_closed(rel: str, entries: Optional[list]) -> bool:
    """Whether the store-relative path `rel` must have no group or other bits: it is under
    .git, or it names a withheld topic (the read side's own matcher, over the relative path so
    a journal snapshot `journal/<topic>/…` matches its topic)."""
    if rel.split(os.sep, 1)[0] == ".git":
        return True
    return entries is None or slug_matches(rel, entries)


def _rel(qdir, path) -> str:
    return os.path.relpath(os.path.abspath(os.fspath(path)), os.path.abspath(os.fspath(qdir)))


def write_bytes(qdir, path, data: bytes, entries: Optional[list]) -> None:
    """Write `data` to `path` in the store at `qdir`, in place (symlinks followed, like the
    Path.write_text it replaces), with the mode `wanted_mode` decides. The mode is set on the
    open descriptor after truncation and BEFORE the first byte is written, so the new content is
    never readable at a wider mode than the one it ends with."""
    rel = _rel(qdir, path)
    closed = is_closed(rel, entries)
    fd = os.open(os.fspath(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_CLOEXEC,
                 OWNER_ONLY if closed else NEW_FILE)
    try:
        cur = stat.S_IMODE(os.fstat(fd).st_mode)
        want = OWNER_ONLY if closed else cur & NO_OTHER
        if cur != want:
            # BEST-EFFORT, as in atomicio: a filesystem with no unix modes refuses chmod, and
            # that must not abort a write. `qq modes` reports what is left.
            try:
                os.fchmod(fd, want)
            except OSError:
                pass
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            view = view[n:]
    finally:
        os.close(fd)


def write_text(store, path, text: str) -> None:
    """`write_bytes` for a Store: UTF-8 text, with the redact list read from the store's config."""
    write_bytes(store.qdir, path, text.encode("utf-8"), withheld_entries(store.config))


def copy_file(store, src, dst) -> None:
    """Copy `src` to `dst` inside the store, with the DESTINATION's mode decided here. It replaces
    shutil.copy, which carries the source's mode, so a 0664 HEAD made a 0664 journal snapshot."""
    try:
        with open(os.fspath(src), "rb") as fh:
            data = fh.read()
    except PermissionError as e:
        # The source is a HEAD this user cannot read: the same refusal every HEAD read makes
        # (INVARIANTS.md an-unreadable-head-is-reported-not-raised), still an OSError.
        raise HeadUnreadable(e.errno, e.strerror, e.filename) from e
    write_bytes(store.qdir, dst, data, withheld_entries(store.config))


def drift(qdir, entries: Optional[list]) -> tuple[list[str], list[str]]:
    """(drifted, unlisted): every regular file under `qdir` whose mode breaks the invariant, as
    `<octal mode> <rel>  (<why>)`, and every directory the walk could not list, because a
    directory nobody could look into must not be reported clean. Symlinks are not followed."""
    bad: list[str] = []
    unlisted: list[str] = []

    def onerror(err: OSError) -> None:
        unlisted.append(_rel(qdir, err.filename) if err.filename else str(err))

    for dirpath, _dirs, files in os.walk(os.fspath(qdir), onerror=onerror):
        for name in files:
            p = os.path.join(dirpath, name)
            try:
                st = os.lstat(p)
            except OSError:
                unlisted.append(_rel(qdir, p))
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = _rel(qdir, p)
            m = stat.S_IMODE(st.st_mode)
            if is_closed(rel, entries) and m & 0o077:
                why = ".git: group/other bits" if rel.split(os.sep, 1)[0] == ".git" \
                    else "withheld: group/other bits"
                bad.append(f"{m:04o} {rel}  ({why})")
            elif m & 0o007:
                bad.append(f"{m:04o} {rel}  (other bits)")
    return sorted(bad), sorted(unlisted)


def render_drift(qdir, entries: Optional[list]) -> tuple[int, str, str]:
    """`qq modes`: (exit status, stdout, stderr). 0 = no drift; 1 = drift or an unlisted dir."""
    bad, unlisted = drift(qdir, entries)
    out = "".join(b + "\n" for b in bad)
    err = "".join(f"qq modes: cannot list {u} – not checked\n" for u in unlisted)
    if entries is None:
        err += "qq modes: the redact list cannot be read – every topic is treated as withheld\n"
    if bad or unlisted:
        err += (f"qq modes: {len(bad)} store file(s) drift from the mode rule"
                f"{f', {len(unlisted)} path(s) not checked' if unlisted else ''} in {qdir}\n")
        return 1, out, err
    return 0, f"qq modes: no store file drifts in {qdir}\n", err

