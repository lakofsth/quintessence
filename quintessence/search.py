# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""quintessence.search — L2: associative (semantic) recall over the corpus.

Port of qqsearch_core.py behind the same config + cache-identity discipline. All
configuration (corpus root, cache
path, embedder endpoint/model, source filters) flows through a `Config` resolved ONCE at
`SearchIndex.__init__` — no module-import-time `os.environ` reads, no module-level constants
derived at import. What was a `--transcripts`-style pre-import environ trick (see qq-ask's old
comment) becomes a constructor `overrides={...}` on a fresh `Config` instead. Stdlib-only,
matching qqsearch_core; numpy, where importable, only makes scoring fast (VECTOR STORE below).

VECTOR STORE (2026-11-26): the cache is `quintessence.vecstore`'s binary file
(`store_cache_path`, `<stem>.<identity>.vec`), memory-mapped and never parsed as text, scored by one
float64-accumulated matrix-vector product where numpy is importable and by `cosine` where it is
not; written only when a build added or reaped an entry. The identity's JSON cache from before it
is converted once (`_maybe_migrate_legacy_cache`). INVARIANTS.md:
`qq-search-ranks-as-the-reference-reads-the-store-unparsed-and-writes-it-only-on-change`.

D4 (cache identity): the on-disk cache path is derived from
`(corpus-root realpath hash, embed model, chunker version)` — see `cache_identity()` /
`identity_cache_path()`. Two corpus views (a restricted `--transcripts` root vs. the default kb,
or a model rename) can never share a cache file, so the >50% reap-guard (kept, belt-and-braces)
almost never has to fire in the first place. `CHUNKER_VERSION` bump = clean invalidation (a new
identity file; the old one is simply an orphan under a DIFFERENT identity path, not reaped from
under a live consumer).

MIGRATION (cache-identity cutover): a fresh identity path has no cache the first time a
deployment runs
this engine. Blindly starting from empty would force a full, expensive re-embed of the whole kb
at cutover. `_maybe_migrate_legacy_cache` copies the legacy cache (`QQ_CACHE`, unchanged
meaning — see its KeyDef) into the new identity path IF an empirical sample of the CURRENT
corpus's chunk keys already hits it under the CURRENT model (the on-disk cache has no separate
recorded-model field; the model is baked into every key's hash preimage — `sha256(model +
"\\0" + text)` — so a hit is only possible if the legacy cache was built with THIS model; a
different model would produce a completely different hash, negligible collision odds). See
`_maybe_migrate_legacy_cache`'s docstring for the exact sample-size/threshold judgment call
(flagged for review).

A7 (orphan decay): the >50% reap-guard is deliberately conservative — it can block a cache from
ever shrinking on an install whose corpus view is PERSISTENTLY (not just transiently) smaller
than what's cached. Bounded per-key decay (`ORPHAN_DECAY_SECONDS`) force-drops a key that has
been continuously orphaned for that long, regardless of what the bulk guard would otherwise
allow — see `_reap`'s docstring (judgment call, flagged for review).

CHECKPOINTING (grounded finding, 2026-07-03, folded in mid-build per the reviewing judge):
`build_index()` used to call `_save_cache` exactly once, at the very end. A production run
against ~169 uncached transcript sessions took over 3 hours on a CPU embedder; systemd's
`TimeoutStartSec=3600` TERM'd it before that one save ever ran, so NOTHING persisted — every
subsequent attempt restarted the embed from zero. `build_index` now checkpoints the cache every
`CHECKPOINT_INTERVAL` NEW embeddings, via the same atomic (`tmp` + `os.replace`) write the final
save uses, so a killed run keeps whatever it already embedded. A checkpoint is deliberately
ADD-ONLY (no reap) — reaping only ever happens once, at the true end of a build, against the
FULL live set; reaping mid-walk would resurrect exactly the "partial corpus view wipes the
shared cache" bug the reap-guard exists to prevent.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import stat
import sys
import time
import urllib.request
from pathlib import Path
from typing import Optional

from .atomicio import (TEMP_GRACE_SECONDS, atomic_write_json,
                       best_effort_write, is_generated_temp_name)
from .config import Config
from . import httpdirect
from .store import LockTimeout, acquire_flock
from . import vecstore

HOME = os.path.expanduser("~")

# ---- corpus scan defaults (mergeable via QQ_CORPUS_CONFIG; see _load_corpus_config) --------
_DEFAULT_SHORTLABEL = {"quintessence": "qq", "memory": "mem"}
_DEFAULT_WHOLE = {"memory"}
_DEFAULT_EXCLUDE = (
    "/origin/", "/profiling/", "/.git/", "/journal/", "/node_modules/", "/__pycache__/",
    "/.venv/", "/venv/", "/site-packages/", "/.tox/",
    "/.pytest_cache/", "/.mypy_cache/", "/.ruff_cache/",
    "/quintessence/INDEX.md", "/memory/MEMORY.md",
)
SCRIPT_EXT = (".sh", ".py", ".bash")
MAXFILE = 200_000
WINDOW = 1800


def hit_realpath(hit: dict) -> str:
    """A search hit's ORIGINAL file path (~-relative), resolved THROUGH the ~/kb symlink farm to
    the real file — never the `kb/<source>/…` farm path (an internal indexing artifact). `path`
    is HOME-relative (see chunks(): `disp = full.replace(HOME + "/", "")`)."""
    real = os.path.realpath(os.path.join(HOME, hit.get("path", "")))
    return "~/" + os.path.relpath(real, HOME) if real.startswith(HOME + os.sep) else real


def hit_locator(hit: dict) -> str:
    """How to FETCH a search hit's full content, chosen BY SOURCE so an agent reaches for the
    right tool with zero translation (no path-guessing, no prefix-stripping):
      • a quintessence HEAD (source label 'qq', or 'qq/<store>' when composed) → the `qq show
        <slug>` command. qq OWNS HEADs — read via show/brief, write via update/rewrite.
      • any other corpus article (docs, scripts, memory facts, code) → its original file path.
        qq only INDEXES these; it is NOT their write-path (they're plain files in their own repos).
      • an atomic memory fact (source label 'mem') → the `qq fact <name>` command (read-only).
        Facts are small and shown with a preview; the command prints the whole fact. No path —
        facts have no qq write-path (curated out-of-band), so nothing here invites an edit.
    Deliberately NOT a single universal `qq` accessor: that would blur the HEAD-vs-file ownership
    line and train the model to try `qq update` on a file qq doesn't own."""
    src = str(hit.get("source", "")).split("/", 1)[0]
    if src in ("qq", "mem"):
        slug = os.path.basename(hit.get("path", ""))
        if slug.endswith(".md"):
            slug = slug[:-3]
        return f"qq show {slug}" if src == "qq" else f"qq fact {slug}"
    return hit_realpath(hit)

# Per-model prefix convention (unchanged): nomic/e5-style use symmetric search_document/
# search_query tags; Qwen3-Embedding wants NO doc prefix + an asymmetric query instruction.
_QWEN_INSTRUCT = ("Instruct: Given a question, retrieve notes, design docs and facts "
                  "that answer it\nQuery: ")

# ---- D4: cache identity ----------------------------------------------------------------
CHUNKER_VERSION = 1   # bump on any change to chunking (window size, split regex, script-header
                      # extraction, ...) -> a clean new identity path, no half-matched cache.


def cache_identity(kb_root: str, embed_model: str, chunker_version: int = CHUNKER_VERSION) -> str:
    """(corpus-root realpath hash, embed model, chunker version) -> a short, filesystem-safe
    identity string. Two corpus roots, models, or chunker versions never collide."""
    root_hash = hashlib.sha256(os.path.realpath(os.path.expanduser(kb_root)).encode()).hexdigest()[:16]
    model_slug = re.sub(r"[^A-Za-z0-9]+", "-", embed_model).strip("-") or "model"
    return f"{root_hash}-{model_slug}-v{chunker_version}"


def identity_cache_path(legacy_cache_path: str, identity: str) -> str:
    """The identity-scoped cache file, sitting beside the configured (legacy-meaning) QQ_CACHE
    path — QQ_CACHE still names the cache ROOT/location an install configures; D4 identity-
    scoping is layered on as a derived filename in the same directory (per the P1 KeyDef note:
    "identity-scoping ... is a P3 concern, not this key"), not a redefinition of QQ_CACHE."""
    base, ext = os.path.splitext(legacy_cache_path)
    ext = ext or ".json"
    return f"{base}.{identity}{ext}"


STORE_EXT = ".vec"


def store_cache_path(legacy_cache_path: str, identity: str) -> str:
    """The identity-scoped BINARY vector store (quintessence.vecstore), beside the configured
    QQ_CACHE path: the same `<base>.<identity>` stem as `identity_cache_path`, with the extension
    `.vec` whatever the configured one is. A different NAME from the JSON cache it supersedes, on
    purpose: a qq that predates the store (a long-lived MCP server, a second checkout on the same
    host) still reads and writes `identity_cache_path`'s JSON file, and would otherwise read the
    binary file as broken JSON and re-embed the whole corpus over it."""
    base, _ext = os.path.splitext(legacy_cache_path)
    return f"{base}.{identity}{STORE_EXT}"


# ---- A7 orphan decay + checkpoint cadence (judgment calls, flagged for review) --------------
ORPHAN_DECAY_SECONDS = 14 * 86400   # a key continuously orphaned this long is force-dropped
                                    # even if the bulk >50% reap-guard would otherwise block the
                                    # whole-cache reap -- bounds unbounded accumulation on an
                                    # install whose corpus view is PERSISTENTLY smaller than what
                                    # got cached (D4 identity-scoping makes this rare, not
                                    # impossible: e.g. files deleted from a stable corpus root).
                                    # Wall-clock (not a build/run COUNT) so it doesn't depend on
                                    # how often this one-shot CLI happens to be invoked.
_MIGRATION_SAMPLE_SIZE = 25         # D4 migration: chunks sampled for the model-match check
_MIGRATION_HIT_THRESHOLD = 0.5      # fraction of the sample that must already hit the legacy
                                    # cache before we trust it enough to copy wholesale
CHECKPOINT_INTERVAL = 100           # NEW embeddings between mid-build cache checkpoints
                                    # (module constant, not a Config key, per the grounded
                                    # 2026-07-03 finding: a long CPU-embed run that gets TERM'd
                                    # before the old single end-of-build save must not lose
                                    # everything it already embedded).


class SearchIndex:
    """Associative recall over the configured corpus. Construct once per process (CLI: a fresh
    one per invocation; the MCP server: one for its lifetime, revalidated per call by corpus
    signature, unchanged from qqsearch_core). All configuration resolved HERE, once,
    from the Config passed in — no ambient environ reads anywhere below this constructor."""

    def __init__(self, config: Config, source_roots: Optional[dict] = None):
        self.config = config
        self.kb_root = config.get_path("QQ_KB_ROOT")
        self.legacy_cache_path = config.get_path("QQ_CACHE")
        self.embed_model = config.get_str("QQ_EMBED_MODEL")
        self.ollama_url = config.get_str("QQ_OLLAMA_URL")
        self.keep_alive = config.get_str("QQ_KEEP_ALIVE")
        self.num_gpu = config.get("QQ_EMBED_NUM_GPU")   # None (unset) or an int
        self.reap_force = config.get_bool("QQ_REAP_FORCE")
        self.gc_days = config.get_int("QQ_CACHE_GC_DAYS")
        # recall-02: QQ_REDACT_FILE used to be honored ONLY by quintessence.ask.Ask (its own
        # _redact_entries/_slug_redacted) — a bare SearchIndex.search()/grep_fallback() call
        # (qq-search, search_continuity, quintessence.searchcompose's per-store fallback) read
        # straight past it, so a slug an operator configured as redacted still came back verbatim
        # from the near-identical `search` retrieval path. Same matching semantics, applied here
        # too — see _redact_entries/_slug_redacted below (a deliberate re-implementation, same
        # shape as Ask's, since Ask's is private to the ask path).
        self.min_sim = config.get_float("QQ_SEARCH_MIN_SIM")
        self.redact_file = config.get_path("QQ_REDACT_FILE")
        # A caller that has ALREADY established the reader may see the list sets this instead of
        # relying on a second env var. `Ask` does exactly that (its own QQ_ASK_UNREDACTED escape
        # hatch predates this filter and must keep working on its own — see Ask.__init__), and
        # so does any future caller that judges liftability itself.
        self.redact_lifted = False

        self.shortlabel = dict(_DEFAULT_SHORTLABEL)
        self.whole = set(_DEFAULT_WHOLE)
        self.exclude = _DEFAULT_EXCLUDE
        self._load_corpus_config(config.get_path("QQ_CORPUS_CONFIG"))

        # P8 recall composition: an explicit {label: root_dir} map, bypassing the normal
        # "one source per kb_root SUBDIRECTORY" scan (see _iter_sources/chunks). None (the
        # default) is byte-identical to pre-P8 behaviour — only quintessence.searchcompose's
        # project-store SearchIndex ever passes this. Every named root is scanned SECTIONED
        # (never whole-file), matching how the user's own "quintessence" source is chunked
        # today (heading-split, not the {"memory"}-only whole-file treatment).
        self.source_roots = dict(source_roots) if source_roots is not None else None

        identity = cache_identity(self.kb_root, self.embed_model, CHUNKER_VERSION)
        # `cache_path` is the binary store this engine reads and writes; `json_cache_path` is the
        # identity-scoped JSON cache of the engine before it, read once to migrate (see
        # `_maybe_migrate_legacy_cache`) and never written.
        self.json_cache_path = identity_cache_path(self.legacy_cache_path, identity)
        self.cache_path = store_cache_path(self.legacy_cache_path, identity)
        if self.cache_path == self.json_cache_path:   # QQ_CACHE itself ends in `.vec`
            self.json_cache_path = self.cache_path + ".json"
        self._store_memo = None   # (stat key, VectorCache) of the last store read
        self._scorer = None       # numpy scoring arrays for self._index (see _score_arrays)

        self._index: Optional[list] = None
        self._index_sig = None
        self.last_build_dropped: list = []
        self.last_search_floored: int = 0
        self._migrated = False   # only attempt the legacy-cache migration once per instance
        self._gc_ran = False     # only attempt the identity-cache GC once per instance

    # ---- corpus config merge (unchanged behaviour, now per-instance not a global mutation) --
    def _load_corpus_config(self, path: str) -> None:
        try:
            with open(path) as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            return
        if isinstance(cfg.get("shortlabel"), dict):
            self.shortlabel.update(cfg["shortlabel"])
        if isinstance(cfg.get("whole"), list):
            self.whole.update(cfg["whole"])
        if isinstance(cfg.get("exclude"), list):
            self.exclude = self.exclude + tuple(cfg["exclude"])

    # ---- embed-prefix convention -------------------------------------------------------------
    def _doc_prefix(self) -> str:
        return "" if "qwen3-embedding" in self.embed_model.lower() else "search_document: "

    def _query_prefix(self) -> str:
        return _QWEN_INSTRUCT if "qwen3-embedding" in self.embed_model.lower() else "search_query: "

    def embed_query(self, query: str):
        """Public wrapper: embed `query` with THIS index's query-prefix convention. Exists so a
        multi-store caller (quintessence.searchcompose) can embed a query ONCE against one
        index's embed config and reuse the vector across every store's SearchIndex without
        reaching into the `_query_prefix`/`embed` internals directly."""
        return self.embed(query, self._query_prefix())

    # ---- embed call: QQ_EMBED_NUM_GPU hook -----------------------------------------------------
    def _embed_call(self, text: str, prefix: str):
        options = {"num_ctx": 2048}
        if self.num_gpu is not None:
            options["num_gpu"] = self.num_gpu   # additive only; unset -> byte-identical request
        req = urllib.request.Request(
            f"{self.ollama_url}/api/embeddings",
            data=json.dumps({"model": self.embed_model, "prompt": prefix + text,
                             "keep_alive": self.keep_alive, "options": options}).encode(),
            headers={"Content-Type": "application/json"})
        with httpdirect.urlopen(req, timeout=60) as r:
            return json.load(r)["embedding"]

    def embed(self, text: str, prefix: str):
        for cap in (WINDOW * 3, 1500):
            try:
                return self._embed_call(text[:cap], prefix)
            except Exception:
                continue
        return None

    @staticmethod
    def cosine(a, b) -> float:
        d = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a))
        nb = math.sqrt(sum(y * y for y in b))
        return d / (na * nb) if na and nb else 0.0

    # ---- corpus walk (unchanged) --------------------------------------------------------------
    def _is_script(self, full: str, name: str) -> bool:
        if name.endswith(SCRIPT_EXT):
            return True
        if "." not in name:
            try:
                with open(full, "rb") as f:
                    return f.read(2) == b"#!"
            except OSError:
                return False
        return False

    def _script_header(self, full: str):
        try:
            with open(full, encoding="utf-8", errors="replace") as f:
                head = f.read(4000)
        except OSError:
            return None
        lines = head.splitlines()
        i = 1 if lines and lines[0].startswith("#!") else 0
        rest = "\n".join(lines[i:]).lstrip()
        for q in ('"""', "'''"):
            if rest.startswith(q):
                end = rest[3:].find(q)
                if end != -1:
                    return rest[3:3 + end].strip() or None
        out = []
        for ln in lines[i:]:
            if ln.startswith("#"):
                out.append(ln.lstrip("#").rstrip())
            elif not out and not ln.strip():
                continue
            else:
                break
        return "\n".join(out).strip() or None

    @staticmethod
    def _inside_root(root_real: str, dp: str, d: str) -> bool:
        """A directory entry the walk may descend into: its REAL path is under the root's real
        path. The walk follows symlinks so a corpus source may itself be a link, but a link from
        inside a source to anywhere outside it (`.quintessence/escape -> ~`) would index every
        note and script header it reaches and surface them as recall (posture review
        2026-10-08, M5b). INVARIANTS.md: a-project-store-is-one-this-operator-scaffolded."""
        full = os.path.join(dp, d)
        if not os.path.islink(full):
            return True
        real = os.path.realpath(full)
        return real == root_real or real.startswith(root_real + os.sep)

    def _files(self, root: str):
        seen = set()
        root_real = os.path.realpath(root)
        for dp, dirs, names in os.walk(root, followlinks=True):
            rp = os.path.realpath(dp)
            if rp in seen:
                dirs[:] = []
                continue
            seen.add(rp)
            dirs[:] = [d for d in dirs
                       if not any(x in os.path.join(dp, d) + "/" for x in self.exclude)
                       and self._inside_root(root_real, dp, d)]
            for n in sorted(names):
                if n.startswith("transcript-"):
                    continue
                full = os.path.join(dp, n)
                if n.endswith(".md") or self._is_script(full, n):
                    yield full

    @staticmethod
    def _windows(text: str):
        if len(text) <= WINDOW:
            yield text
            return
        cur, n = [], 0
        for ln in text.splitlines(keepends=True):
            if n + len(ln) > WINDOW and cur:
                yield "".join(cur)
                cur, n = [], 0
            cur.append(ln)
            n += len(ln)
        if cur:
            yield "".join(cur)

    def _emit(self, label, disp, title, text):
        wins = list(self._windows(text))
        for j, w in enumerate(wins):
            if w.strip():
                yield label, disp, (title if len(wins) == 1 else f"{title} ·{j+1}/{len(wins)}"), w

    # ---- source enumeration: shared by chunks() and _corpus_signature() so the two can never
    # silently diverge on what counts as "the corpus" -------------------------------------------
    def _iter_sources(self):
        """Yield (label, root_dir, whole) triples. Default mode: one source per SUBDIRECTORY of
        `self.kb_root` (unchanged pre-P8 behaviour — the classic kb/<source> symlink-farm shape).
        `source_roots` mode (P8 recall composition): the caller-supplied {label: root_dir} map
        is used verbatim instead — every entry SECTIONED (whole=False), and `root_dir` need not
        be a subdirectory of kb_root at all (kb_root is still used for cache-identity/signature
        existence checks, but not for enumeration) — this is what lets a project store's own
        top-level *.md HEADs be indexed: the default-mode loop below would skip them outright
        (`if not os.path.isdir(root): continue` requires each SOURCE to be a directory one level
        under kb_root; a project store's HEADs sit directly at its root, not nested a level
        down — see test-ask.sh's documented LEGACY BUG for the historical version of this exact
        gap)."""
        if self.source_roots is not None:
            for label, root in sorted(self.source_roots.items()):
                yield label, root, False
            return
        roots = sorted(os.listdir(self.kb_root)) if os.path.isdir(self.kb_root) else []
        for entry in roots:
            root = os.path.join(self.kb_root, entry)
            if not os.path.isdir(root):
                continue
            label = self.shortlabel.get(entry, entry)
            whole = entry in self.whole
            yield label, root, whole

    def chunks(self):
        for label, root, whole in self._iter_sources():
            for full in self._files(root):
                if any(x in full for x in self.exclude):
                    continue
                disp = full.replace(HOME + "/", "")
                if not full.endswith(".md"):
                    hdr = self._script_header(full)
                    if hdr:
                        base = os.path.basename(full)
                        yield from self._emit(label, disp, "(script) " + base, base + "\n" + hdr)
                    continue
                try:
                    if os.path.getsize(full) > MAXFILE:
                        continue
                    with open(full) as fh:
                        body = fh.read()
                except OSError:
                    continue
                if whole:
                    if body.strip():
                        yield from self._emit(label, disp, "(fact)", body.strip())
                    continue
                parts = re.split(r"(?m)^(#{1,3} .+)$", body)
                if parts[0].strip():
                    yield from self._emit(label, disp, "(top)", parts[0].strip())
                for i in range(1, len(parts) - 1, 2):
                    title = parts[i].lstrip("# ").strip()
                    text = (parts[i] + parts[i + 1]).strip()
                    if text:
                        yield from self._emit(label, disp, title, text)

    # ---- cache I/O (atomic: tmp + os.replace, reused for BOTH the mid-build checkpoint and the
    # true end-of-build save -- a checkpoint is just this same call, made before the reap step) --
    def _load_cache(self) -> "vecstore.VectorCache":
        """The store as a mutable {key: vector} mapping (quintessence.vecstore.VectorCache). The
        payload is MAPPED, never parsed as text: only the key header is JSON. An unchanged file
        (same inode, size and mtime -- a writer only ever replaces it) is not re-read at all.

        With no store yet, the identity's JSON cache from before the store is read instead, so
        a reader that runs before the one-time migration (or whose migration could not take the
        lock) still has every vector rather than none. A file that is not a store reads as empty,
        loudly -- the next save replaces it, as a corrupt JSON cache was replaced before."""
        try:
            st = os.stat(self.cache_path)
        except OSError:
            st = None
        if st is not None:
            key = (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)
            if self._store_memo is not None and self._store_memo[0] == key:
                return self._store_memo[1].copy()
            try:
                vc = vecstore.read(self.cache_path)
            except (vecstore.NotAStore, OSError) as e:
                sys.stderr.write(f"qq-search: {e} – reading it as an empty cache\n")
                return vecstore.VectorCache()
            if vc is not None:
                self._store_memo = (key, vc)
                return vc.copy()
        legacy = self._read_json_cache(self.json_cache_path)
        return vecstore.VectorCache.from_dict(legacy or {})

    @staticmethod
    def _read_json_cache(path: str) -> Optional[dict]:
        """A JSON-era cache file as a dict, or None if absent, unreadable or not an object."""
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _save_cache(self, cache, mode: Optional[int] = None) -> None:
        vecstore.save(self.cache_path, cache, mode=mode)

    # ---- A1 remainder (LOW severity): cache lock, keyed on cache identity ----------------------
    def _cache_lock(self):
        """flock-with-timeout over a lock file COLOCATED with (and so implicitly keyed on) this
        instance's identity-scoped cache path (`self.cache_path` already embeds the D4 identity
        hash — corpus root + embed model + chunker version — so two DIFFERENT identities never
        share a lock file and never make each other wait). Reuses `quintessence.store.
        acquire_flock`, the SAME flock-with-timeout primitive `state_lock`/`qq_lock` are built on
        (D1: one mechanism, not two copies to keep in sync) and the SAME `QQ_LOCK_WAIT` knob —
        but deliberately NOT the single shared `$QQ_STATE_DIR/.state.lock` file itself: an embed
        run can take minutes end-to-end (see CHECKPOINTING above) and only ever holds this lock
        for the brief load-merge-save spans in `build_index` below, but even those brief holds
        would otherwise contend with unrelated findings/activity-log/waveoff writers (and with a
        DIFFERENT corpus identity's own cache spans) on one global lock for no reason — a
        colocated per-identity file avoids that cross-contention while keeping identical
        crash-safe/timeout semantics. JUDGMENT CALL (flagged for review): the brief the DIST
        engine work was scoped from says "state_lock keyed on the cache identity" — read as "the
        state_lock DISCIPLINE (acquire_flock, QQ_LOCK_WAIT, crash-safe release), scoped per
        identity" rather than literally the one shared `.state.lock` file, since the latter
        would reintroduce needless contention this fix doesn't need to accept."""
        wait = float(self.config.get_int("QQ_LOCK_WAIT"))
        lock_path = Path(self.cache_path + ".lock")
        return acquire_flock(lock_path, wait,
                              f"qq-search: timed out after {wait:g}s waiting for the embedding "
                              f"cache lock ({lock_path})")

    # ---- legacy-cache migration ------------------------------------------------------------
    def _maybe_migrate_legacy_cache(self) -> None:
        """Write this identity's binary store, ONCE, from the JSON cache an earlier engine left,
        with no re-embedding. Two sources, tried in order, and only while no store exists yet:

          1. `json_cache_path` -- this identity's own JSON cache (the format before
             quintessence.vecstore). Converted unconditionally: it is the same identity, so
             every key in it was embedded under this corpus root, model and chunker version.
          2. the legacy QQ_CACHE path (the D4 cutover, unchanged in substance), converted IF a
             sample of the CURRENT corpus's chunk keys already hits it under the CURRENT model.
             JUDGMENT CALL flagged for review: `_MIGRATION_SAMPLE_SIZE`/
             `_MIGRATION_HIT_THRESHOLD` are a cheap, reasonable default (25 chunks, majority
             hit), not a number anything else depends on. A model mismatch (or an
             inconclusive/empty sample) leaves the store absent, so THIS build simply embeds
             fresh -- never silently wrong, only potentially a one-time full re-embed if the
             sample happens to be unlucky.

        The conversion runs under `_cache_lock()` and re-checks for a store inside it, so two
        first users do not both pay the conversion. A lock timeout skips it for this run;
        `_load_cache` still reads the JSON source meanwhile, so nothing is re-embedded.

        The source's MODE travels with the vectors (`mode=`): a deliberately-0600 cache must not
        become a 0644 store (fourteenth pass, F1, which found the same loss on the earlier
        copy-based cutover). The JSON source is left where it is -- a qq that predates the store
        may still be using it -- and is no longer this instance's own file, so the identity GC
        sweeps it once QQ_CACHE_GC_DAYS pass without a write. Its orphan-ages sidecar is carried
        to the store's, so a key's decay clock does not restart at the cutover."""
        if self._migrated or os.path.exists(self.cache_path):
            return
        self._migrated = True
        try:
            with self._cache_lock():
                if os.path.exists(self.cache_path):
                    return
                self._migrate_locked()
        except LockTimeout as e:
            sys.stderr.write(f"qq-search: {e} – vector-store migration deferred to a later run\n")

    def _migrate_locked(self) -> None:
        for src, sampled in ((self.json_cache_path, False), (self.legacy_cache_path, True)):
            try:
                src_mode = stat.S_IMODE(os.stat(src).st_mode)
            except OSError:
                continue
            data = self._read_json_cache(src)
            if not data:
                continue
            note = "same identity"
            if sampled:
                sample = []
                for _label, _path, _title, text in self.chunks():
                    sample.append(text)
                    if len(sample) >= _MIGRATION_SAMPLE_SIZE:
                        break
                if not sample:
                    return
                hits = sum(1 for t in sample
                           if hashlib.sha256(f"{self.embed_model}\0{t}".encode()).hexdigest()
                           in data)
                if hits < len(sample) * _MIGRATION_HIT_THRESHOLD:
                    return
                note = (f"model match confirmed by a {len(sample)}-chunk sample, {hits} hit")
            os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
            self._save_cache(data, mode=src_mode)
            ages_src = src + ".orphan-ages.json"
            if not os.path.exists(self._orphan_ages_path()) and os.path.exists(ages_src):
                ages = self._read_json_cache(ages_src)
                if ages:
                    self._save_orphan_ages(ages)
            sys.stderr.write(
                f"qq-search: migrated embedding cache {src} ({len(data)} vectors; {note}) -> "
                f"{self.cache_path} – binary vector store, no re-embed\n")
            return

    # ---- A7: final reap (bulk guard + bounded per-key decay) -----------------------------------
    def _orphan_ages_path(self) -> str:
        return self.cache_path + ".orphan-ages.json"

    def _load_orphan_ages(self) -> dict:
        try:
            with open(self._orphan_ages_path()) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _save_orphan_ages(self, ages: dict) -> None:
        path = self._orphan_ages_path()
        with best_effort_write("orphan-ages sidecar", path):
            atomic_write_json(path, ages)

    def _reap(self, cache, live: set, now: Optional[float] = None):
        """End-of-build only (never mid-checkpoint). Two independent mechanisms:
          1. Bulk reap-guard (unchanged): refuse to drop >50% of the cache in one save unless
             QQ_REAP_FORCE=1 -- protects against a partial-corpus-view/model-rename wipe.
          2. A7 orphan decay: a key continuously orphaned for >= ORPHAN_DECAY_SECONDS is
             force-dropped regardless of #1 -- so a cache that legitimately, persistently trips
             the bulk guard (not a one-off wipe) still eventually bounds its own size.

        Returns a new mapping (the argument is not mutated): a `dict` or a
        `vecstore.VectorCache`, whichever came in, with the dropped keys deleted -- so a store's
        kept rows stay mapped rather than being copied out into a fresh dict on every build. A
        reap that drops nothing returns a mapping of the same length, which is how
        `_final_save_locked` knows not to write. The orphan-ages sidecar, likewise, is written
        only when its contents change."""
        now = now if now is not None else time.time()
        orphans = {k for k in cache if k not in live}
        ages = self._load_orphan_ages()
        cache = cache.copy()
        decay_drop = set()
        next_ages: dict = {}
        for k in orphans:
            first_seen = ages.get(k, now)
            if now - first_seen >= ORPHAN_DECAY_SECONDS:
                decay_drop.add(k)
            else:
                next_ages[k] = first_seen
        for k in decay_drop:
            del cache[k]
        orphans -= decay_drop
        would_drop = len(orphans)
        if would_drop > len(cache) // 2 and not self.reap_force:
            if would_drop:
                sys.stderr.write(
                    f"qq-search: reap-guard – refusing to drop {would_drop}/{len(cache)} cached "
                    f"vectors in one save (partial corpus view or model change?); set "
                    f"QQ_REAP_FORCE=1 to override\n")
        else:
            for k in orphans:
                del cache[k]
            next_ages = {}
        if next_ages != ages:
            self._save_orphan_ages(next_ages)
        return cache

    # ---- P8 recall composition GC rider: sweep orphaned per-identity cache files -------------
    def _gc_stale_identity_caches(self) -> None:
        """Best-effort, opportunistic: remove per-identity cache files (and their
        `.orphan-ages.json` sidecars) whose mtime is older than `QQ_CACHE_GC_DAYS`, from the
        SAME directory as this instance's own `cache_path` — cleans up identities orphaned by
        throwaway/one-off corpus roots (a `--transcripts` probe, an ad-hoc `QQ_KB_ROOT`
        override, a test run against a real cache dir) that will never be revisited, so the
        directory doesn't accumulate one sidecar pair per one-off run forever (grounded finding
        2026-07-03: ~80 orphan-ages sidecars vs. 3 real caches on a live install).

        Runs at MOST ONCE per SearchIndex instance (see the `self._gc_ran` guard in
        build_index) — cheap for a one-shot CLI call, and a long-lived caller (the MCP server,
        A3-revalidating on every tool call) must not repeat a directory listdir+stat sweep on
        every single call.

        HARD CONSTRAINT (judge's ruling): NEVER remove a `*.lock` file. Deleting a HELD lock
        file breaks mutual exclusion by inode swap — a concurrent holder's open fd still refers
        to the OLD (now-unlinked) inode and believes it holds the lock, while a fresh acquirer
        creates a NEW file at the same path and flocks THAT (different) inode; both then believe
        they hold exclusive access to the same identity's cache with no exclusion between them.
        Also never removes: a temp file from an in-flight atomic write
        (`atomicio.is_generated_temp_name` — `<target>.tmp.` and exactly twelve lowercase hex
        with at least one of them a letter, since racing a real one could delete a save in
        progress; that predicate accepted any 8+ alphanumeric tail until 2026-08-04, which is
        what put foreign `report.tmp.20260804`-shaped files on a one-hour deadline here, and it
        accepted all-decimal twelve until the letter condition, which is how a
        `settings.json.tmp.202608041200` backup could die), the legacy
        (non-identity-scoped) `QQ_CACHE` path itself (still a valid D4 migration source even if
        old), or any of THIS instance's own current identity files (its own cache, orphan-ages
        sidecar, or lock — about to be used by this very call).

        A file that merely LOOKS like a temp — `notes.tmp.md`, `report.tmp.20260804`, or the
        legacy `<name>.tmp` — is neither reclaimed at the one-hour grace nor exempt from the age
        sweep: it is an ordinary
        file in this directory and is treated as one. The skip used to be the wide
        `atomicio.is_temp_name` and exited with `continue`, which carried such a file past the
        age check too, exempting it from `QQ_CACHE_GC_DAYS` permanently in the one directory
        this sweep exists to bound (sixteenth pass, F2).

        Errors are swallowed throughout: GC is a housekeeping nicety, never allowed to turn a
        search/build into a crash."""
        if self.gc_days <= 0:
            return
        cache_dir = os.path.dirname(self.cache_path)
        try:
            names = os.listdir(cache_dir)
        except OSError:
            return
        cutoff = time.time() - self.gc_days * 86400
        own = {self.cache_path, self._orphan_ages_path(), self.cache_path + ".lock",
               self.legacy_cache_path}
        if not os.path.exists(self.cache_path):
            # Until the store exists, this identity's JSON cache is its migration source and is
            # protected as the cache itself was; after it, the JSON is an old engine's file and
            # ages out under QQ_CACHE_GC_DAYS like any other.
            own.add(self.json_cache_path)
        for name in names:
            if name.endswith(".lock"):   # population-claim-check: not a completeness claim
                continue   # HARD CONSTRAINT: never a lock file
            full = os.path.join(cache_dir, name)
            if full in own:
                # HARD CONSTRAINT, and it has to be tested BEFORE the temp branch below, not
                # after it. An operator may reasonably point QQ_CACHE at a name ending `.tmp` --
                # the embedding cache IS regenerable scratch -- and the delete predicate of the
                # day (`is_own_temp_name`, deleted at `eb6f3e0`) called any name ending `.tmp`
                # ours, so the reclaim deleted this instance's own live cache and the legacy
                # migration source, silently, an hour after they were written.
                # The blanket skip this branch replaced happened to protect them; the reclaim
                # that replaced it did not. (Tenth pass, F1.)
                #
                # Pinned by test_a_generated_tail_cache_name_is_still_this_instance_s_own,
                # whose QQ_CACHE basename carries a tail _open_unique_temp really emits. The
                # test written WITH this branch used a bare `embeddings.tmp`, which the later
                # narrowing of the delete side to is_generated_temp_name stopped matching --
                # so the ordering sat unpinned for two commits while a docstring said it was
                # pinned (fourteenth pass, F2). Narrowing a predicate voids the mutations of
                # every test that leans on it; re-run them.
                continue
            if is_generated_temp_name(name):
                # RECLAIM litter, at the one-hour grace rather than at the directory's own age
                # policy. Load-bearing: unique temp names mean a hard kill leaves a NEW orphan
                # each time instead of reusing one path, so without this a repeatedly OOM-killed
                # build accumulates 350 MB files in the very directory this reaper exists to
                # bound. Pinned by test_stale_temps_are_reclaimed_but_in_flight_ones_are_not,
                # which ages its temp into the window only this branch covers (older than
                # TEMP_GRACE_SECONDS, younger than the general cutoff), so removing the branch
                # goes red. An earlier version of that test aged it 9999 days, which the general
                # sweep reclaimed anyway — green either way, pinning nothing.
                #
                # ONE predicate, the NARROW one, and it decides both halves. This is a directory
                # sweep: it does not know the target basenames, so the only names it can honestly
                # claim are the ones _open_unique_temp generates, tail and all -- and the delete
                # side has been too generous here twice (`notes.tmp.md` read as a temp to
                # is_temp_name, seventh pass F2; then `is_own_temp_name`, since deleted, called
                # ANY name ending `.tmp` ours, eleventh pass F1).
                #
                # The SKIP used to be wider than the delete -- `is_temp_name`, anything merely
                # containing `.tmp.` -- and it exits with `continue`, which carried it past the
                # general age check as well. So an operator's `notes.tmp.md` in the cache
                # directory was exempt from QQ_CACHE_GC_DAYS forever, in the one directory this
                # sweep exists to bound, and no test justified the width (sixteenth pass, F2).
                # A foreign `.tmp`-shaped file is now treated as what it is: an ordinary file,
                # kept off the one-hour deadline and swept at the directory's own age policy like
                # any other. Nothing is lost by narrowing, because the wide skip was never what
                # kept a save alive: QQ_CACHE_GC_DAYS is whole days and <= 0 disables the sweep,
                # so the smallest enabled cutoff is 24h and a seconds-old temp of any spelling
                # already survives the general check on mtime alone.
                #
                # THE AGE COMES FROM THE NAME'S OWN INODE, `os.lstat`, which is what the
                # primitive's `entry.stat(follow_symlinks=False)` reads beside every write
                # target. This line followed symlinks until 2026-08-04, and the two paths
                # disagreed on exactly that one property (twentieth pass, F3): on a DANGLING
                # link `os.path.getmtime` raises ENOENT, the suppress below absorbs it, and the
                # `continue` carries the entry past the general age check as well -- so a broken
                # link wearing a generated tail was exempt from every age check there is, in the
                # one directory this sweep exists to bound. That is the sixteenth pass's F2
                # again, narrowed to one input. A link's own mtime is a perfectly readable fact;
                # reading it here reclaims the link (never its target -- `os.remove` on a symlink
                # removes the link) on the same terms as any other name of this shape.
                with contextlib.suppress(OSError):
                    if time.time() - os.lstat(full).st_mtime > TEMP_GRACE_SECONDS:
                        os.remove(full)
                continue
            try:
                if not os.path.isfile(full):
                    continue
                if os.stat(full).st_mtime >= cutoff:
                    continue
                os.remove(full)
            except OSError:
                continue

    # ---- build / search ---------------------------------------------------------------------
    def _corpus_signature(self):
        n, newest = 0, 0.0
        if not os.path.isdir(self.kb_root):
            return (0, 0.0)
        seen = set()
        for _label, root, _whole in self._iter_sources():
            if not os.path.isdir(root):
                continue
            root_real = os.path.realpath(root)
            for dp, dirs, names in os.walk(root, followlinks=True):
                rp = os.path.realpath(dp)
                if rp in seen:
                    dirs[:] = []
                    continue
                seen.add(rp)
                dirs[:] = [d for d in dirs
                           if not any(x in os.path.join(dp, d) + "/" for x in self.exclude)
                           and self._inside_root(root_real, dp, d)]
                try:
                    dm = os.stat(dp).st_mtime
                    if dm > newest:
                        newest = dm
                except OSError:
                    pass
                for nm in names:
                    if nm.startswith("transcript-"):
                        continue
                    if not (nm.endswith(".md") or nm.endswith(SCRIPT_EXT) or "." not in nm):
                        continue
                    full = os.path.join(dp, nm)
                    if any(x in full for x in self.exclude):
                        continue
                    try:
                        st = os.stat(full)
                    except OSError:
                        continue
                    n += 1
                    if st.st_mtime > newest:
                        newest = st.st_mtime
        return (n, newest)

    # ---- A1 remainder: the three locked load-merge-save spans build_index() uses -------------
    # Each is its OWN brief `_cache_lock()` hold — acquire, reload-merge-save, release — never
    # held across `self.embed()` (CHECKPOINTING's whole point: an embed run can take minutes/
    # hours). The RELOAD before merge is what actually fixes the lost-update race: a concurrent
    # same-identity builder's own checkpoint, saved in ITS locked span between ours, is picked
    # up here instead of being silently overwritten by a stale in-memory snapshot (atomic
    # tmp+replace already prevented on-disk CORRUPTION; it never prevented this). Pulled out as
    # methods (not inline in build_index) so each span's merge behavior is independently
    # unit-testable — see tests/py/test_search.py's TestConcurrentCacheLocking.
    def _load_cache_locked(self, force: bool) -> dict:
        """The initial span: `{}` if `force`, else whatever's on disk right now."""
        try:
            with self._cache_lock():
                return {} if force else self._load_cache()
        except LockTimeout as e:
            sys.stderr.write(f"qq-search: {e} – building this run from an empty in-memory "
                              f"cache view (on-disk cache untouched)\n")
            return {}

    def _checkpoint_locked(self, local_cache: dict, new_keys: dict) -> dict:
        """A mid-build span: re-load the on-disk cache, merge `new_keys` in (ADD-only, no reap —
        reaping is end-of-build-only, against the FULL live set), save, return the merged cache
        to keep building on. On a lock timeout, `new_keys` is merged into `local_cache` LOCALLY
        (so this process's own already-embedded vectors are never dropped from its own working
        set) but NOT persisted — the on-disk save is simply deferred to the next span."""
        try:
            with self._cache_lock():
                fresh = self._load_cache()
                fresh.update(new_keys)
                self._save_cache(fresh)
                return fresh
        except LockTimeout as e:
            sys.stderr.write(f"qq-search: {e} – checkpoint skipped, retrying at the next "
                              f"checkpoint/final save\n")
            merged = local_cache.copy()
            merged.update(new_keys)
            return merged

    def _final_save_locked(self, pending: dict, live: set, miss: int, n_before: int) -> None:
        """The end-of-build span: re-load, merge `pending` in, reap (against `live` — safe only
        because two concurrent same-identity builders share the same D4 identity and so, modulo
        timing skew, the same corpus view), save ONLY if this span added an entry or the reap
        dropped one. On a lock timeout: loud stderr only — the caller's in-memory `index` for
        THIS call is already complete/correct regardless (see build_index); only on-disk
        persistence lags.

        The write condition is what this span changed, judged against the file as re-loaded
        here — not `miss`, and not a length compared with the build's first load. `miss` counts
        vectors a mid-build checkpoint may already have written, and a length that moved because
        ANOTHER builder saved in between is that builder's change, already on disk; either one
        made every such search rewrite the whole store (750 MB as JSON) for nothing. A key in
        `pending` that a concurrent builder already wrote is not re-added: for one identity the
        key is a hash of model and text, so the vector is the same one. (`miss`/`n_before` stay
        in the signature for the callers and tests that pass them.)"""
        try:
            with self._cache_lock():
                cache = self._load_cache()
                added = 0
                for k, v in pending.items():
                    if k not in cache:
                        cache[k] = v
                        added += 1
                n_merged = len(cache)
                cache = self._reap(cache, live)
                if added or len(cache) != n_merged:
                    self._save_cache(cache)
        except LockTimeout as e:
            sys.stderr.write(f"qq-search: {e} – final save skipped this run (this call's own "
                              f"index is still complete/correct; on-disk cache persistence "
                              f"deferred to a future build)\n")

    def build_index(self, force: bool = False) -> list:
        """Embed all chunks (incremental by content hash). Revalidated against the corpus
        signature on every call: a long-lived caller (the MCP server) sees a changed
        corpus rebuild instead of serving its startup snapshot forever.

        A1 remainder (LOW severity, flagged for review): the cache's load-merge-save spans go
        through `_load_cache_locked`/`_checkpoint_locked`/`_final_save_locked` above (each its
        own brief `_cache_lock()` hold) instead of one open-coded read at the top and one write
        at the bottom — see those methods' docstrings for why this actually fixes the
        lost-update race, not just serializes the pre-existing (still lossy) logic."""
        if not self._gc_ran:
            self._gc_ran = True
            self._gc_stale_identity_caches()

        sig = self._corpus_signature()
        if self._index is not None and not force and sig == self._index_sig:
            return self._index

        self._maybe_migrate_legacy_cache()

        cache = self._load_cache_locked(force)
        n_before = len(cache)
        index, live, miss, dropped = [], set(), 0, []
        keys: list = []      # the cache key of each index entry, parallel to `index`
        per_source: dict = {}
        since_checkpoint = 0
        pending: dict = {}   # keys embedded since the last successful locked load/save span
        for label, path, title, text in self.chunks():
            per_source[label] = per_source.get(label, 0) + 1
            key = hashlib.sha256(f"{self.embed_model}\0{text}".encode()).hexdigest()
            live.add(key)
            vec = cache.view(key) if isinstance(cache, vecstore.VectorCache) else cache.get(key)
            if vec is None:
                vec = self.embed(text, self._doc_prefix())   # UNLOCKED — can take minutes; the
                                                               # lock must never span this call
                if vec is None:
                    dropped.append((label, path, title))
                    continue
                cache[key] = vec
                pending[key] = vec
                miss += 1
                since_checkpoint += 1
                if since_checkpoint >= CHECKPOINT_INTERVAL:
                    cache = self._checkpoint_locked(cache, pending)
                    pending = {}
                    since_checkpoint = 0
            index.append((label, path, title, text, vec))
            keys.append(key)
        self.last_build_dropped = dropped

        # This "did a configured source produce anything" sanity check is meaningful only in
        # DEFAULT mode (kb_root subdirectories ARE the source list); under source_roots (P8), a
        # project store's qdir legitimately contains OTHER subdirectories (journal/, memory/,
        # .git/) that are deliberately excluded, not misconfigured — os.listdir(kb_root) here
        # would otherwise warn about every one of them on every project-store build.
        if self.source_roots is None and os.path.isdir(self.kb_root):
            for entry in sorted(os.listdir(self.kb_root)):
                if os.path.isdir(os.path.join(self.kb_root, entry)):
                    lbl = self.shortlabel.get(entry, entry)
                    if per_source.get(lbl, 0) == 0:
                        sys.stderr.write(
                            f"qq-search: warning – corpus source '{entry}' produced 0 chunks "
                            f"(exclude rule or empty dir?)\n")

        self._final_save_locked(pending, live, miss, n_before)
        self._index = index
        self._index_sig = sig
        self._index_keys = keys
        self._index_cache = cache
        self._scorer = None
        return index

    # ---- scoring: one normalised matrix-vector product (numpy), or `cosine` without it -------
    def _score_arrays(self):
        """(matrices, positions, norms, labels) for the current `self._index`, built once per
        index and only when numpy is importable; None otherwise.

        Every vector an entry scores against is a row either of the mapped store matrix the
        build ended on (`_index_cache`'s base; no copy) or of a small matrix stacked from the
        vectors embedded since that load. `positions[i]` is entry i's row in the two laid end to
        end, so a search is `concat(base @ q, extra @ q)[positions]` -- a matrix-vector product
        per matrix and a gather. Row norms are float64 sums of the stored float32 values."""
        np = vecstore.numpy()
        if np is None or self._index is None:
            return None
        if self._scorer is not None and self._scorer[0] is self._index:
            return self._scorer[1]
        keys = getattr(self, "_index_keys", None)
        cache = getattr(self, "_index_cache", None)
        if keys is None or len(keys) != len(self._index):   # an _index set by hand: no rows
            keys, cache = [None] * len(self._index), None
        base = cache.base_matrix() if isinstance(cache, vecstore.VectorCache) else None
        n_base = 0 if base is None else base.shape[0]
        pos = np.empty(len(self._index), dtype=np.int64)
        extra_vecs = []
        for i, key in enumerate(keys):
            r = cache.row_of(key) if base is not None else -1
            if r >= 0:
                pos[i] = r
            else:
                pos[i] = n_base + len(extra_vecs)
                extra_vecs.append(self._index[i][4])
        mats, norms = [], []
        if base is not None:
            mats.append(base)
            norms.append(np.sqrt(np.einsum("ij,ij->i", base, base, dtype=np.float64)))
        if extra_vecs:
            width = max(len(v) for v in extra_vecs)
            extra = np.zeros((len(extra_vecs), width), dtype=np.float32)
            for j, v in enumerate(extra_vecs):
                extra[j, :len(v)] = np.asarray(v, dtype=np.float32)
            mats.append(extra)
            norms.append(np.sqrt(np.einsum("ij,ij->i", extra, extra, dtype=np.float64)))
        all_norms = np.concatenate(norms) if norms else np.zeros(0)
        labels = np.array([r[0] for r in self._index], dtype=object)
        arrays = (mats, pos, all_norms[pos] if len(pos) else all_norms, labels)
        self._scorer = (self._index, arrays)
        return arrays

    def _vector_scores(self, qv, arrays):
        """Every index entry's cosine with `qv`, as `cosine()` defines it: the dot product over
        the shorter of the two vectors (`zip` truncation), divided by the FULL norms of both,
        and 0.0 where either norm is zero."""
        np = vecstore.numpy()
        mats, pos, norms, _labels = arrays
        q = np.asarray(qv, dtype=np.float64).reshape(-1)
        qn = float(np.sqrt(np.dot(q, q)))
        dots = []
        for m in mats:
            d = min(m.shape[1], q.shape[0])
            # Accumulated in float64 over the float32 rows, without copying the matrix to
            # float64. A float32 product (`m @ q.astype(float32)`) is ~40% faster and differed
            # from `cosine` by up to 9.8e-7 on the live 34k-entry corpus; this differs by 3e-15
            # (the embedder's values are float32 already, so storing them as float32 loses
            # nothing). Measured 2026-11-26, deliverables/live-differential.py.
            dots.append(np.einsum("ij,j->i", m[:, :d], q[:d], dtype=np.float64) if d
                        else np.zeros(m.shape[0], dtype=np.float64))
        dot = (np.concatenate(dots) if dots else np.zeros(0))[pos]
        denom = norms * qn
        out = np.zeros(len(pos), dtype=np.float64)
        ok = denom != 0
        out[ok] = dot[ok] / denom[ok]
        return out

    def probe_embedder(self):
        try:
            with httpdirect.urlopen(f"{self.ollama_url}/api/tags", timeout=4) as r:
                names = [m.get("name", "") for m in json.load(r).get("models", [])]
        except Exception as e:
            return False, f"unreachable at {self.ollama_url} ({type(e).__name__}) – is ollama running?"
        base = self.embed_model.split(":")[0]
        if any(n == self.embed_model or n.split(":")[0] == base for n in names):
            return True, f"ok – {self.ollama_url} has {self.embed_model}"
        return False, (f"reachable at {self.ollama_url} but model '{self.embed_model}' not "
                        f"pulled (run: ollama pull {self.embed_model})")

    # ---- recall-02: redaction (deliberate re-implementation of Ask._redact_entries/
    # _slug_redacted — that pair is private to the ask path; the two are exercised by their own
    # test suites, not pinned to each other by a parity test the way remotepolicy.py's matcher
    # is, since neither is a security boundary in the same sense — see CONFIG.md's QQ_REDACT_FILE
    # row) ------------------------------------------------------------------------------------
    def _redact_entries(self) -> list:
        try:
            with open(self.redact_file) as f:
                raw = f.read().splitlines()
        except OSError:
            return []
        out = []
        for ln in raw:
            ln = re.sub(r"\s+#.*$", "", ln).strip()
            if ln and not ln.startswith("#"):
                out.append(ln)
        return out

    @staticmethod
    def _slug_redacted(path: str, entries: list) -> bool:
        base = os.path.basename(path)
        if base.endswith(".md"):
            base = base[:-3]
        for e in entries:
            if e.endswith("*"):
                pre = e[:-1]
                if base.startswith(pre) or pre in path:
                    return True
            elif base == e or e in path:
                return True
        return False

    def _filter_redacted(self, hits: list) -> list:
        """PROVISIONAL — the semantics here are an OPEN DESIGN QUESTION (the 2026-07-29
        'redaction scope' entry in the design record); this is the reversible middle, not a ruling.
        Filtering is LIFTABLE per-call (QQ_SEARCH_UNREDACTED), because the redact list is
        model-dependent by design and the auto-recall hook establishes the reader's model
        itself before calling search — without the lift, filtering here would silently override
        that hook's own decision to show a slug to an ungated reader."""
        if self.redact_lifted or self.config.get_bool("QQ_SEARCH_UNREDACTED"):
            return hits
        entries = self._redact_entries()
        if not entries:
            return hits
        return [h for h in hits if not self._slug_redacted(h["path"], entries)]

    def grep_fallback(self, query: str, k: int = 6, source: Optional[str] = None):
        terms = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 3]
        if not terms:
            return []
        scored = []
        for label, path, title, text in self.chunks():
            if source is not None and label != source:
                continue
            m = sum(1 for w in terms if w in text.lower())
            if m:
                scored.append((m, label, path, title, text))
        scored.sort(key=lambda x: -x[0])
        hits = [{"score": round(m / len(terms), 4), "source": lb, "path": p, "title": t,
                 "snippet": re.sub(r"\s+", " ", txt)[:280], "text": txt, "degraded": True}
                for m, lb, p, t, txt in scored[:k]]
        return self._filter_redacted(hits)

    def search(self, query: str, k: int = 6, source: Optional[str] = None,
               query_vector: Optional[list] = None,
               min_sim: Optional[float] = None,
               with_stats: bool = False):
        """`query_vector` (P8 recall composition): a precomputed embedding, scored against THIS
        index without embedding `query` again — quintessence.searchcompose embeds a query ONCE
        and reuses it across every store's SearchIndex rather than re-embedding per store.
        Default None reproduces the exact pre-P8 single-embed-per-call behaviour byte-for-byte.

        `min_sim`: override the configured QQ_SEARCH_MIN_SIM floor for this call. Pass 0 to
        disable filtering (the ask path does this — it applies its own evidence floor). None
        (the default) uses the configured value.

        After each call, `self.last_search_floored` holds the count of hits that scored above
        zero but fell below the floor — lets a caller distinguish "nothing matched" from
        "candidates existed but none cleared the relevance bar".

        `with_stats`: when True, return `(hits, {"floored": int})` instead of just `hits`.
        The floored count in the dict is computed from a call-local counter, immune to
        concurrent overwrites of the shared attribute. The attribute is still written for
        existing callers that read it."""
        qv = query_vector if query_vector is not None else self.embed(query, self._query_prefix())
        if qv is None:
            self.last_search_floored = 0
            fallback = self.grep_fallback(query, k=k, source=source)
            if with_stats:
                return fallback, {"floored": 0}
            return fallback
        index = self.build_index()
        arrays = self._score_arrays()
        if arrays is not None:
            np = vecstore.numpy()
            sc = self._vector_scores(qv, arrays)
            sel = np.arange(len(index)) if source is None else \
                np.flatnonzero(arrays[3] == source)
            # A STABLE sort on the negated score is the ordering `sorted(..., key=-score)` gives
            # below: equal scores keep index order.
            order = sel[np.argsort(-sc[sel], kind="stable")][:k]
            scored = [(float(sc[i]),) + tuple(index[i][:4]) for i in order]
        else:
            cand = [r for r in index if source is None or r[0] == source]
            scored = sorted(((self.cosine(qv, v), lb, p, t, txt) for lb, p, t, txt, v in cand),
                            key=lambda x: -x[0])[:k]
        hits = [{"score": round(score, 4), "source": lb, "path": p, "title": t,
                 "snippet": re.sub(r"\s+", " ", txt)[:280], "text": txt}
                for score, lb, p, t, txt in scored]
        floor = self.min_sim if min_sim is None else min_sim
        n_before_floor = len(hits)
        if floor > 0:
            hits = [h for h in hits if h["score"] >= floor]
        floored = n_before_floor - len(hits)
        self.last_search_floored = floored
        filtered = self._filter_redacted(hits)
        if with_stats:
            return filtered, {"floored": floored}
        return filtered
