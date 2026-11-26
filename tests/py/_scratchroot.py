# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Read a test's output with the ambient scratch root taken out.

A fixture lives under TMPDIR, so a command's output, an exception's message or a list of paths
often names that directory. A fixed word searched for anywhere in such text is then decided
partly by what the scratch directory is called: `assertNotIn("refused", out)` goes red under a
TMPDIR named `...refused...`, and `assertIn("17", line)` passes vacuously under one whose name
holds `17` -- a job runner's scratch is named after its job, with a timestamp, so both happen
(tests/INVARIANTS.md a-test-oracle-over-paths-does-not-read-the-scratch-directory-name).

`unrooted(x)` returns `x` with every spelling of the scratch root -- TMPDIR as given, as
`tempfile.gettempdir()` normalises it, and both resolved through symlinks -- and the one directory
name directly under it replaced by `<scratch>/<fixture>`. That first name is the one `mkdtemp` or
`TemporaryDirectory` chose at random, so it is as ambient as the root itself; every name below it
is the test's own and is kept. A str or bytes comes back as the same type; a list, tuple, set,
frozenset or dict (its keys) comes back as a list of its members, each read the same way.
"""
import os
import re
import tempfile

PLACEHOLDER = "<scratch>/<fixture>"


def scratch_roots():
    """Every spelling of the ambient scratch root, longest first, so a longer spelling that
    contains a shorter one is replaced before it."""
    seen = []
    for r in (os.environ.get("TMPDIR", ""), tempfile.gettempdir()):
        if not r:
            continue
        for s in (os.path.abspath(r), os.path.realpath(r)):
            s = s.rstrip("/")
            if s and s not in seen:
                seen.append(s)
    seen.sort(key=len, reverse=True)
    return seen


def _pattern():
    roots = "|".join(re.escape(r) for r in scratch_roots())
    # The root, then optionally the one directory name directly beneath it. A name ends at a
    # slash, whitespace, a quote, or a delimiter that output wraps a path in.
    # The root must end where a name ends, so `/tmp` does not eat the front of `/tmpfoo`.
    return re.compile("(?:%s)(?![\\w.-])(?:/[^/\\s'\"`)\\]>,:;]+)?" % roots)


def _str(s):
    return _pattern().sub(lambda m: PLACEHOLDER, s)


def unrooted(x):
    """`x` with the scratch root and the fixture directory directly under it replaced."""
    if isinstance(x, str):
        return _str(x)
    if isinstance(x, bytes):
        return os.fsencode(_str(os.fsdecode(x)))
    if isinstance(x, dict):
        x = list(x.keys())
    if isinstance(x, (list, tuple, set, frozenset)):
        return [unrooted(i) for i in x]
    raise TypeError("unrooted: cannot read a %s" % type(x).__name__)
