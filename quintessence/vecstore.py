# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""quintessence.vecstore — the embedding cache's on-disk store: one binary file, memory-mapped.

WHY. Until 2026-11-26 the embedding cache was one JSON object `{key: [float, ...]}`. On a 35,022-
vector corpus that file was 750 MB, and `qq search` parsed it twice per call (11.8 s of
`json.load`) and then scored it with pure-Python `sum()` over generators (11.4 s). This module
replaces the payload with a float32 matrix that is mapped, not parsed, so loading costs a page-
cache lookup plus a JSON parse of the KEY list only (~2 MB for that corpus, tens of milliseconds).
INVARIANTS.md: `qq-search-ranks-as-the-reference-reads-the-store-unparsed-and-writes-it-only-on-change`.

FORMAT (version 1), little-endian throughout:

    bytes 0..7    MAGIC  b"QQVEC\\x00\\x01\\n"
    bytes 8..15   H, uint64: the length of the header that follows
    H bytes       UTF-8 JSON {"format": 1, "dim": D, "count": N, "keys": [N keys]}, padded with
                  spaces so the payload starts on a 64-byte boundary (JSON ignores trailing
                  whitespace, so the padding is part of a valid header)
    N*D*4 bytes   row-major float32; row i is the vector of keys[i]

and nothing after it: a file whose size is not exactly `16 + H + N*D*4` is refused as corrupt, so
a truncated copy cannot be mapped and read as zeros.

A vector shorter than D is stored padded with zeros. That is invisible to every consumer the old
JSON payload had: a zero contributes nothing to a dot product or to a norm, and `cosine()` already
truncated mismatched pairs with `zip` — so a padded row scores exactly as the unpadded one did.

NUMPY IS OPTIONAL. The core package is stdlib-only (README, "Dependencies"), and qq is published,
so this module reads and writes the same file without numpy: the payload is mapped with `mmap` and
viewed as floats with `memoryview.cast("f")`, zero-copy. With numpy importable the same mapping is
viewed as an `(N, D)` float32 array and `SearchIndex.search` scores it with one matrix-vector
product; without it search falls back to `SearchIndex.cosine` over the same stored values. Both
paths read the identical float32 values, so they rank alike (pinned by
`TestVectorStoreRanking` in tests/py/test_search.py). numpy is imported lazily, on the first
store read, so `qq` commands that never search do not pay for importing it.

LIFETIME. A loaded `VectorCache` holds its mapping open for as long as it lives. A writer never
modifies a store in place — `save()` goes through `atomicio.atomic_write` (temp + fsync +
`os.replace`) — so a mapping always sees the complete file it was opened on, even after the name
has moved on to a newer one (the old inode lives until the last mapping of it closes).
"""
from __future__ import annotations

import json
import mmap
import os
import sys
from collections.abc import MutableMapping
from typing import Optional

from .atomicio import atomic_write

MAGIC = b"QQVEC\x00\x01\n"
FORMAT = 1
_ALIGN = 64
_PREAMBLE = len(MAGIC) + 8

# numpy, resolved on first use. `False` = not yet tried; `None` = not importable (or disabled
# by a test, which sets this to None directly).
_np = False


def numpy():
    """The numpy module, or None. Imported once, lazily."""
    global _np
    if _np is False:
        try:
            import numpy as np   # noqa: PLC0415 — deliberately lazy, see module docstring
            _np = np
        except Exception:
            _np = None
    return _np


class NotAStore(ValueError):
    """The file exists but is not a version-1 vector store (wrong magic, bad header, or a size
    that does not match its own header)."""


class VectorCache(MutableMapping):
    """key -> vector, over a read-only mapped base matrix plus an in-memory overlay.

    Reads through the mapping interface (`cache[k]`, `.get`, `.items()`) return a list of Python
    floats, as the JSON payload did, so a caller that does arithmetic on a vector in Python
    (tools/topology_scan.py, the tests) gets float64 arithmetic over the same values. `view(k)`
    is the hot path's read: a zero-copy numpy row where numpy is importable. Writes and deletes
    go to the overlay and never touch the mapping, so a loaded cache can be mutated freely and
    saved to a new file. `changed` says whether anything was set or deleted since load."""

    def __init__(self, keys=(), base=None, dim: int = 0, mapping=None):
        self._keys = list(keys)
        self._pos = {k: i for i, k in enumerate(self._keys)}
        self._base = base      # numpy (N, D) array, a flat memoryview of N*D floats, or None
        self._dim = dim
        self._mm = mapping     # the mmap the base views; kept alive with the cache
        self._over: dict = {}  # key -> vector set since load
        self._dead: set = set()  # base keys deleted since load (never also in _over)

    # ---- construction ---------------------------------------------------------------------
    @classmethod
    def from_dict(cls, d) -> "VectorCache":
        c = cls()
        for k, v in d.items():
            c._over[k] = v
        return c

    def copy(self) -> "VectorCache":
        c = VectorCache.__new__(VectorCache)
        c._keys, c._pos, c._base, c._dim, c._mm = (self._keys, self._pos, self._base,
                                                   self._dim, self._mm)
        c._over = dict(self._over)
        c._dead = set(self._dead)
        return c

    # ---- mapping protocol -------------------------------------------------------------------
    def _row(self, i: int) -> list:
        if getattr(self._base, "ndim", 0) == 2:
            return self._base[i].tolist()
        d = self._dim
        return self._base[i * d:(i + 1) * d].tolist()

    def view(self, key, default=None):
        """`get`, except that a base row comes back as a numpy row VIEW (no copy, no float
        objects) where numpy is importable. For `SearchIndex.build_index`'s per-chunk loop."""
        if key in self._over:
            return self._over[key]
        i = self._pos.get(key)
        if i is None or key in self._dead:
            return default
        if getattr(self._base, "ndim", 0) == 2:
            return self._base[i]
        return self._row(i)

    def __getitem__(self, key):
        if key in self._over:
            return self._over[key]
        i = self._pos.get(key)
        if i is None or key in self._dead:
            raise KeyError(key)
        return self._row(i)

    def __contains__(self, key) -> bool:
        return key in self._over or (key in self._pos and key not in self._dead)

    def __setitem__(self, key, vec) -> None:
        self._dead.discard(key)
        self._over[key] = vec

    def __delitem__(self, key) -> None:
        found = False
        if key in self._over:
            del self._over[key]
            found = True
        if key in self._pos and key not in self._dead:
            self._dead.add(key)
            found = True
        if not found:
            raise KeyError(key)

    def __iter__(self):
        for k in self._keys:
            if k not in self._dead and k not in self._over:
                yield k
        yield from list(self._over)

    def __len__(self) -> int:
        return (len(self._keys) - len(self._dead)
                + sum(1 for k in self._over if k not in self._pos or k in self._dead))

    def __eq__(self, other):
        # Mapping.__eq__ compares values with `==`, which a numpy row answers elementwise.
        if not hasattr(other, "keys"):
            return NotImplemented
        if set(self.keys()) != set(other.keys()):
            return False
        return all(_as_list(self[k]) == _as_list(other[k]) for k in self.keys())

    __hash__ = None

    # ---- store-specific -------------------------------------------------------------------------
    @property
    def changed(self) -> bool:
        return bool(self._over or self._dead)

    def row_of(self, key) -> int:
        """The row of `key` in the mapped base, or -1 if its vector is not a base row (set since
        load, or absent)."""
        if key in self._over or key in self._dead:
            return -1
        return self._pos.get(key, -1)

    def base_matrix(self):
        """The mapped base as a numpy (N, D) float32 array, or None without numpy or a base."""
        return self._base if getattr(self._base, "ndim", 0) == 2 else None

    def to_dict(self) -> dict:
        """A plain {key: [float, ...]} copy (tests, and anything that wants lists)."""
        return {k: _as_list(self[k]) for k in self}


def _as_list(v) -> list:
    return v.tolist() if hasattr(v, "tolist") else list(v)


# ---- read ---------------------------------------------------------------------------------------
def read(path: str) -> Optional[VectorCache]:
    """The store at `path` as a VectorCache, or None if no file exists there. Raises NotAStore
    for a file that is not a well-formed version-1 store. Parses the KEY header as JSON and maps
    the payload; it never parses the vectors as text."""
    try:
        f = open(path, "rb")
    except FileNotFoundError:
        return None
    with f:
        pre = f.read(_PREAMBLE)
        if len(pre) != _PREAMBLE or pre[:len(MAGIC)] != MAGIC:
            raise NotAStore(f"{path}: not a vector store (bad magic)")
        hlen = int.from_bytes(pre[len(MAGIC):], "little")
        size = os.fstat(f.fileno()).st_size
        if hlen > size - _PREAMBLE:
            raise NotAStore(f"{path}: header length {hlen} exceeds the file")
        try:
            hdr = json.loads(f.read(hlen).decode("utf-8"))
            n, d, keys = int(hdr["count"]), int(hdr["dim"]), hdr["keys"]
        except (ValueError, KeyError, TypeError, UnicodeDecodeError) as e:
            raise NotAStore(f"{path}: unreadable header ({e})") from None
        if hdr.get("format") != FORMAT or not isinstance(keys, list) or len(keys) != n \
                or n < 0 or d < 0:
            raise NotAStore(f"{path}: header does not describe a format-{FORMAT} store")
        off = _PREAMBLE + hlen
        if size != off + n * d * 4:
            raise NotAStore(f"{path}: size {size} != {off + n * d * 4} that its header implies")
        if n * d == 0:
            return VectorCache(keys, None if n == 0 else _empty_rows(n), d)
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    np = numpy()
    if np is not None:
        base = np.frombuffer(mm, dtype="<f4", count=n * d, offset=off).reshape(n, d)
    elif sys.byteorder == "little":
        base = memoryview(mm)[off:off + n * d * 4].cast("f")
    else:   # pragma: no cover — a big-endian host without numpy: copy and swap once
        from array import array
        a = array("f")
        a.frombytes(mm[off:off + n * d * 4])
        a.byteswap()
        base = a
    return VectorCache(keys, base, d, mm)


def _empty_rows(n: int):
    """A base of n zero-length rows (dim 0): every vector empty, as `cosine` scores them 0."""
    np = numpy()
    return np.zeros((n, 0), dtype="<f4") if np is not None else memoryview(b"").cast("f")


# ---- write --------------------------------------------------------------------------------------
def _rows_bytes(vec, dim: int) -> bytes:
    """One vector as `dim` little-endian float32s, zero-padded."""
    np = numpy()
    if np is not None:
        a = np.zeros(dim, dtype="<f4")
        v = np.asarray(vec, dtype="<f4").reshape(-1)
        a[:v.shape[0]] = v
        return a.tobytes()
    from array import array
    a = array("f", (float(x) for x in vec))
    if len(a) < dim:
        a.extend([0.0] * (dim - len(a)))
    if sys.byteorder != "little":   # pragma: no cover
        a.byteswap()
    return a.tobytes()


def _vec_len(vec) -> int:
    shape = getattr(vec, "shape", None)
    return int(shape[0]) if shape is not None else len(vec)


def save(path: str, cache, mode: Optional[int] = None) -> None:
    """Write `cache` (a VectorCache or any {key: vector} mapping) to `path` atomically: temp file
    in the same directory, fsync, `os.replace`. `mode` as `atomicio.atomic_write`'s."""
    vc = cache if isinstance(cache, VectorCache) else None
    keys = list(cache.keys())
    dim = 0
    if vc is not None and vc._keys:
        dim = vc._dim
    over = vc._over.values() if vc is not None else (cache[k] for k in keys)
    for v in over:
        dim = max(dim, _vec_len(v))
    header = json.dumps({"format": FORMAT, "dim": dim, "count": len(keys), "keys": keys},
                        separators=(",", ":")).encode("utf-8")
    pad = (-(_PREAMBLE + len(header))) % _ALIGN
    header += b" " * pad
    with atomic_write(path, mode=mode) as fh:
        out = fh.buffer      # binary payload under the text handle atomic_write yields: nothing
        out.write(MAGIC)     # is ever written through the text layer, so there is nothing to
        out.write(len(header).to_bytes(8, "little"))   # interleave, and atomic_write's flush +
        out.write(header)    # fsync of the text handle flushes this buffer too.
        base_np = vc.base_matrix() if vc is not None else None
        for k in keys:
            i = vc.row_of(k) if vc is not None else -1
            if i >= 0 and base_np is not None and vc._dim == dim:
                out.write(base_np[i].astype("<f4", copy=False).tobytes())
            elif i >= 0 and base_np is None and vc._dim == dim:
                out.write(vc._base[i * dim:(i + 1) * dim].tobytes()
                          if sys.byteorder == "little" else _rows_bytes(vc._row(i), dim))
            else:
                out.write(_rows_bytes(cache[k], dim))
