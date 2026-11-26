# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""tests/INVARIANTS.md
`qq-search-ranks-as-the-reference-reads-the-store-unparsed-and-writes-it-only-on-change`.

Three properties, one class each, and every one is timing-free:

  TestNoWriteWithoutChange — a build/search writes the store (or anything beside it) only when an
      entry was added or reaped. Writes are observed at `os.replace`, the one call every atomic
      write in the package ends in, so the spy sees every write path, the store's and the
      orphan-ages sidecar's alike, without knowing either.
  TestLoadParsesNoVectorAsText — loading the store hands no vector to a JSON parser. Observed at
      `json.load`/`json.loads` themselves: a file parsed whole is recognised by its name, a string
      by a vector value planted in it.
  TestRankingMatchesTheReference — on a fixture corpus and ten fixed queries, `search` returns the
      same entries in the same order as the pure-Python `cosine` reference over the ORIGINAL
      (float64) vectors, and every score agrees to 1e-6 — with numpy, and with numpy disabled.

Written to run unchanged at the base commit (4291518), where the first two classes are red and the
third cannot run (it reads `_vector_scores`, which did not exist): nothing here imports
quintessence.vecstore at module level.
"""
from __future__ import annotations

import array
import hashlib
import json
import os
import random
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))

from quintessence.config import Config  # noqa: E402
from quintessence.search import SearchIndex  # noqa: E402
import quintessence.search as searchmod  # noqa: E402


def make_index(base: str) -> SearchIndex:
    cfg = Config(env={}, config_file="/nonexistent",
                 overrides={"QQ_KB_ROOT": os.path.join(base, "kb"),
                            "QQ_CACHE": os.path.join(base, "cache", "embeddings.json"),
                            "QQ_EMBED_MODEL": "qwen3-embedding:0.6b"})
    return SearchIndex(cfg)


def write_corpus(base: str, n: int, source: str = "docs") -> None:
    d = os.path.join(base, "kb", source)
    os.makedirs(d, exist_ok=True)
    for i in range(n):
        with open(os.path.join(d, f"doc{i:02d}.md"), "w") as f:
            f.write(f"# doc {i}\nunique content sentinel number {i} in {source}\n")


PLANT = 0.8125   # exact in float32 and printed the same by json, so a parse of a vector shows it


class Embedder:
    """Deterministic 2-vector per text, its first component the planted value. Counts calls."""
    def __init__(self):
        self.calls = 0

    def __call__(self, text, prefix):
        self.calls += 1
        h = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
        return [PLANT, float(h % 997) / 997.0]


class _ReplaceSpy:
    """Every `os.replace` target, recorded and then performed."""
    def __init__(self):
        self.targets = []
        self._real = os.replace

    def __call__(self, src, dst, *a, **k):
        self.targets.append(os.fspath(dst))
        return self._real(src, dst, *a, **k)


def _writes_under(spy: _ReplaceSpy, directory: str) -> list:
    return [t for t in spy.targets if os.path.dirname(os.path.realpath(t))
            == os.path.realpath(directory)]


class TestNoWriteWithoutChange(unittest.TestCase):

    def test_a_search_over_an_unchanged_corpus_writes_nothing(self):
        """The CLI's shape: a fresh SearchIndex per call. The first call embeds and writes; the
        second sees the same corpus and must write NO file in the cache directory — not the store,
        and not the orphan-ages sidecar, which the base rewrote on every build."""
        with tempfile.TemporaryDirectory() as base:
            write_corpus(base, n=5)
            first = make_index(base)
            first.embed = Embedder()
            first.search("sentinel", k=3)
            cache_dir = os.path.dirname(first.cache_path)
            self.assertTrue(os.path.exists(first.cache_path), "fixture: the first search must "
                                                               "have written the store")

            second = make_index(base)
            emb = Embedder()
            second.embed = emb
            spy = _ReplaceSpy()
            with unittest.mock.patch("os.replace", spy):
                hits = second.search("sentinel", k=3)
            self.assertEqual(emb.calls, 1, "fixture: only the query is embedded on the second call")
            self.assertEqual(len(hits), 3, "fixture: the second search must still answer")
            self.assertEqual(_writes_under(spy, cache_dir), [],
                             "a search over an unchanged corpus wrote into the cache directory")

    def test_a_build_whose_misses_were_all_checkpointed_does_not_write_again(self):
        """`miss` counts vectors a mid-build checkpoint already wrote. With 4 new chunks and a
        checkpoint every 2, the two checkpoints are the only store writes; the base's final span
        wrote the same contents a third time because `miss` was non-zero."""
        with tempfile.TemporaryDirectory() as base:
            write_corpus(base, n=4)
            idx = make_index(base)
            idx.embed = Embedder()
            spy = _ReplaceSpy()
            with unittest.mock.patch.object(searchmod, "CHECKPOINT_INTERVAL", 2), \
                    unittest.mock.patch("os.replace", spy):
                idx.build_index()
            store_writes = [t for t in spy.targets
                            if os.path.realpath(t) == os.path.realpath(idx.cache_path)]
            self.assertEqual(len(store_writes), 2,
                             f"expected the two checkpoint writes only, saw {len(store_writes)}")

    def test_a_concurrent_builders_save_is_not_rewritten_by_a_span_that_added_nothing(self):
        """Builder B saves while builder A is mid-build. A's final span adds nothing and reaps
        nothing; the base compared the re-loaded length with A's first load, saw B's key as a
        change, and rewrote the whole store."""
        with tempfile.TemporaryDirectory() as base:
            idx_a, idx_b = make_index(base), make_index(base)
            idx_b._checkpoint_locked({}, {"kB": [1.0, 0.0]})
            spy = _ReplaceSpy()
            with unittest.mock.patch("os.replace", spy):
                idx_a._final_save_locked(pending={}, live={"kB"}, miss=0, n_before=0)
            self.assertEqual(_writes_under(spy, os.path.dirname(idx_a.cache_path)), [])

    def test_a_build_that_adds_an_entry_writes_it(self):
        """The positive control for the three above: a new chunk IS written, so a spy that never
        fires is not what keeps them green."""
        with tempfile.TemporaryDirectory() as base:
            write_corpus(base, n=3)
            first = make_index(base)
            first.embed = Embedder()
            first.build_index()
            write_corpus(base, n=4)          # one more chunk
            second = make_index(base)
            emb = Embedder()
            second.embed = emb
            spy = _ReplaceSpy()
            with unittest.mock.patch("os.replace", spy):
                second.build_index()
            self.assertEqual(emb.calls, 1)
            self.assertIn(os.path.realpath(second.cache_path),
                          [os.path.realpath(t) for t in spy.targets])
            self.assertEqual(len(second._load_cache()), 4)


class TestLoadParsesNoVectorAsText(unittest.TestCase):

    def _parses_during(self, fn):  # self unused: also called unbound from the migration class
        """(names of files json.load parsed, strings json.loads parsed) while `fn` runs."""
        files, strings = [], []
        real_load, real_loads = json.load, json.loads

        def load(fp, *a, **k):
            files.append(getattr(fp, "name", repr(fp)))
            return real_load(fp, *a, **k)

        def loads(s, *a, **k):
            strings.append(s.decode("utf-8", "replace") if isinstance(s, (bytes, bytearray))
                           else str(s))
            return real_loads(s, *a, **k)

        with unittest.mock.patch("json.load", load), unittest.mock.patch("json.loads", loads):
            fn()
        return files, strings

    def test_loading_the_store_parses_no_vector_as_text(self):
        with tempfile.TemporaryDirectory() as base:
            write_corpus(base, n=4)
            first = make_index(base)
            first.embed = Embedder()
            first.build_index()

            fresh = make_index(base)
            got = {}
            files, strings = self._parses_during(lambda: got.setdefault("c", fresh._load_cache()))
            self.assertEqual(len(got["c"]), 4, "fixture: the load must return the 4 vectors")
            self.assertTrue(all(float(v[0]) == PLANT for v in got["c"].values()),
                            "fixture: the planted value must be in every stored vector")
            stores = {os.path.realpath(fresh.cache_path)}
            self.assertEqual([f for f in files if os.path.realpath(str(f)) in stores], [],
                             "the vector store was handed to json.load")
            self.assertEqual([s[:80] for s in strings if str(PLANT) in s], [],
                             "json.loads was handed text holding a vector value")

    def test_the_parse_spy_sees_a_json_cache_it_is_handed(self):
        """Positive control: the spy does see a vector parsed as text, so its silence above is
        the load's and not the spy's."""
        with tempfile.TemporaryDirectory() as base:
            path = os.path.join(base, "c.json")
            with open(path, "w") as f:
                json.dump({"k": [PLANT, 0.5]}, f)

            def parse():
                with open(path) as fh:
                    json.load(fh)
                json.loads(json.dumps({"k": [PLANT]}))

            files, strings = self._parses_during(parse)
            self.assertEqual(files, [path])
            self.assertTrue(any(str(PLANT) in s for s in strings))


class TestOneTimeMigrationFromJson(unittest.TestCase):
    """The identity's JSON cache (the format before the store) becomes the store once, on first
    use, with no re-embedding; its mode and orphan ages travel; the JSON is left in place."""

    def test_the_identity_json_cache_becomes_the_store_without_a_re_embed(self):
        import stat
        with tempfile.TemporaryDirectory() as base:
            write_corpus(base, n=5)
            idx = make_index(base)
            keys = [hashlib.sha256(f"{idx.embed_model}\0{t}".encode()).hexdigest()
                    for _l, _p, _t, t in idx.chunks()]
            legacy = {k: [PLANT, i / 7.0] for i, k in enumerate(keys)}
            os.makedirs(os.path.dirname(idx.json_cache_path), exist_ok=True)
            with open(idx.json_cache_path, "w") as f:
                json.dump(legacy, f)
            os.chmod(idx.json_cache_path, 0o600)
            with open(idx.json_cache_path + ".orphan-ages.json", "w") as f:
                json.dump({"gone": 123.0}, f)
            self.assertFalse(os.path.exists(idx.cache_path))

            idx._maybe_migrate_legacy_cache()
            self.assertTrue(os.path.exists(idx.cache_path), "no store was written")
            self.assertEqual(stat.S_IMODE(os.stat(idx.cache_path).st_mode), 0o600)
            self.assertTrue(os.path.exists(idx.json_cache_path), "the JSON source must be left")
            self.assertEqual(idx._load_orphan_ages(), {"gone": 123.0},
                             "the orphan ages must travel with the vectors")
            emb = Embedder()
            idx.embed = emb
            idx.build_index()
            self.assertEqual(emb.calls, 0, "the migration must not re-embed anything")
            import array
            got = {k: [float(x) for x in v] for k, v in idx._load_cache().items()}
            self.assertEqual(got, {k: array.array("f", v).tolist() for k, v in legacy.items()})

            # and the NEXT call reads the store, not the JSON
            fresh = make_index(base)
            fresh.embed = Embedder()
            files, _strings = TestLoadParsesNoVectorAsText._parses_during(None, fresh.build_index)
            self.assertNotIn(os.path.realpath(fresh.json_cache_path),
                             [os.path.realpath(str(f)) for f in files])

    def test_the_mapping_interface_returns_lists_of_python_floats(self):
        """tools/topology_scan.py and xref do arithmetic on vectors in Python; a numpy float32 row
        there would accumulate in float32. Through `cache[k]` a stored vector is what JSON gave."""
        with tempfile.TemporaryDirectory() as base:
            write_corpus(base, n=2)
            idx = make_index(base)
            idx.embed = Embedder()
            idx.build_index()
            for v in make_index(base)._load_cache().values():
                self.assertIs(type(v), list)
                self.assertTrue(all(type(x) is float for x in v))

    def test_the_json_source_is_protected_from_the_gc_until_the_store_exists(self):
        with tempfile.TemporaryDirectory() as base:
            write_corpus(base, n=2)
            idx = make_index(base)
            os.makedirs(os.path.dirname(idx.json_cache_path), exist_ok=True)
            with open(idx.json_cache_path, "w") as f:
                json.dump({}, f)
            old = 0   # epoch: older than any QQ_CACHE_GC_DAYS
            os.utime(idx.json_cache_path, (old, old))
            idx._gc_stale_identity_caches()
            self.assertTrue(os.path.exists(idx.json_cache_path),
                            "the migration source was swept before the store existed")
            idx._save_cache({"k": [1.0]})
            idx._gc_stale_identity_caches()
            self.assertFalse(os.path.exists(idx.json_cache_path),
                             "once the store exists the JSON is an old engine's file and ages out")


QUERIES = [f"query {i}" for i in range(10)]
DIM = 48


def _vec(text: str, dim: int = DIM) -> list:
    """A deterministic float64 vector per text (seeded by its hash), the shape an embedder
    returns: a JSON list of Python floats."""
    rnd = random.Random(int(hashlib.sha256(text.encode()).hexdigest()[:16], 16))
    return [rnd.gauss(0.0, 1.0) for _ in range(dim)]


class _VecEmbedder:
    def __init__(self):
        self.originals = {}

    def __call__(self, text, prefix):
        if "zero vector" in text:
            v = [0.0] * DIM
        else:
            v = _vec(prefix + text)
        self.originals[text] = v
        return v


def _reference(index, qv, k, source=None):
    """The pure-Python reference: the base commit's `cosine` and `sorted`, over float64 lists."""
    cand = [r for r in index if source is None or r[0] == source]
    return sorted(((SearchIndex.cosine(qv, v), lb, p, t) for lb, p, t, _txt, v in cand),
                  key=lambda x: -x[0])[:k]


class TestRankingMatchesTheReference(unittest.TestCase):

    def _corpus(self, base):
        write_corpus(base, n=14, source="docs")
        write_corpus(base, n=9, source="notes")
        with open(os.path.join(base, "kb", "notes", "zero.md"), "w") as f:
            f.write("# zero\nzero vector chunk\n")
        # three files with one identical chunk: one key, one vector, three entries that TIE on
        # every query — equal scores must keep index order, as the reference's stable sort does
        for name in ("tie-a.md", "tie-b.md", "tie-c.md"):
            with open(os.path.join(base, "kb", "docs", name), "w") as f:
                f.write("duplicated chunk text\n")

    def _check(self, numpy_off: bool):
        from quintessence import vecstore
        with tempfile.TemporaryDirectory() as base:
            self._corpus(base)
            build = make_index(base)
            emb = _VecEmbedder()
            build.embed = emb
            build.build_index()   # writes the store; the search below reads it back

            idx = make_index(base)
            qemb = _VecEmbedder()
            idx.embed = qemb
            with unittest.mock.patch.object(vecstore, "_np",
                                            None if numpy_off else vecstore._np):
                if numpy_off:
                    self.assertIsNone(vecstore.numpy(), "fixture: numpy must be disabled")
                index = idx.build_index()
                self.assertEqual(len(index), 27)
                # the reference scores the ORIGINAL float64 vectors, not the stored float32 ones
                ref_index = [(lb, p, t, txt, emb.originals[txt]) for lb, p, t, txt, _v in index]
                for q in QUERIES:
                    for source in (None, "notes"):
                        qv = _vec(idx._query_prefix() + q)
                        hits = idx.search(q, k=6, source=source, min_sim=0)
                        ref = _reference(ref_index, qv, 6, source)
                        self.assertEqual([(h["source"], h["path"], h["title"]) for h in hits],
                                         [(lb, p, t) for _s, lb, p, t in ref],
                                         f"ranking differs for {q!r} source={source}")
                        for h, r in zip(hits, ref):
                            self.assertAlmostEqual(h["score"], round(r[0], 4), delta=1e-4 + 1e-6)
                        if not numpy_off:
                            sc = idx._vector_scores(qv, idx._score_arrays())
                            for i, (lb, p, t, txt, v) in enumerate(ref_index):
                                self.assertAlmostEqual(float(sc[i]), SearchIndex.cosine(qv, v),
                                                       delta=1e-6)
                                # and against the values AS STORED (float32), to float64
                                # accumulation precision: a float32 product misses this by ~1e-7
                                v32 = array.array("f", v).tolist()
                                self.assertAlmostEqual(float(sc[i]), SearchIndex.cosine(qv, v32),
                                                       delta=1e-12)
                    # a query vector LONGER or SHORTER than the stored ones (a composed caller's
                    # vector from another store's model): `cosine` dots over the shorter, `zip`
                    # truncation, and divides by both FULL norms
                    for qv in (_vec("long " + q, DIM + 5), _vec("short " + q, DIM - 5)):
                        hits = idx.search(q, k=27, query_vector=qv, min_sim=0)
                        ref = _reference(ref_index, qv, 27)
                        self.assertEqual([(h["path"], h["title"]) for h in hits],
                                         [(p, t) for _s, _lb, p, t in ref],
                                         f"ranking differs for a {len(qv)}-dim query")
                # the tie: all three entries are present, in index order, on every query
                ties = [i for i, r in enumerate(index) if "tie-" in r[1]]
                self.assertEqual(len(ties), 3, "fixture: three tied entries")
                hits = idx.search("query 0", k=27, min_sim=0)
                order = [h["path"] for h in hits if "tie-" in h["path"]]
                self.assertEqual(order, [index[i][1] for i in ties],
                                 "tied entries must keep index order")
                self.assertEqual(set(qemb.originals), set(QUERIES),
                                 "fixture: only the queries are embedded")

    def test_numpy_scoring_ranks_as_the_reference(self):
        from quintessence import vecstore
        if vecstore.numpy() is None:
            self.skipTest("numpy is not importable here; the fallback test covers this host")
        self._check(numpy_off=False)

    def test_the_stdlib_fallback_ranks_as_the_reference(self):
        self._check(numpy_off=True)


if __name__ == "__main__":
    unittest.main()
