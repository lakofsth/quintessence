# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""_scratchroot.unrooted: the scratch root, and the fixture name directly under it, are taken out
of text a word assertion reads (tests/INVARIANTS.md
a-test-oracle-over-paths-does-not-read-the-scratch-directory-name)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _scratchroot  # noqa: E402
from _scratchroot import unrooted  # noqa: E402

ROOT = "/var/tmp/sw-scratch/20261106T111005Z-refused-17-config"


class TestUnrooted(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"TMPDIR": ROOT})
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(_scratchroot.tempfile, "gettempdir", return_value=ROOT)
        q.start()
        self.addCleanup(q.stop)

    def test_a_word_in_the_root_or_the_fixture_name_is_gone_and_the_test_s_own_names_stay(self):
        out = unrooted("refused: %s/tmp17config/state/pending.md is not 17 bytes" % ROOT)
        self.assertEqual(out, "refused: <scratch>/<fixture>/state/pending.md is not 17 bytes")
        self.assertNotIn("config", out)
        self.assertEqual(out.count("17"), 1, "only the product's own 17 is left")

    def test_the_root_alone_and_a_root_that_is_a_prefix_of_another_name(self):
        self.assertEqual(unrooted(ROOT), "<scratch>/<fixture>")
        self.assertEqual(unrooted(ROOT + "x/y"), ROOT + "x/y", "a longer name is not the root")

    def test_bytes_and_collections_keep_their_reading(self):
        self.assertEqual(unrooted((ROOT + "/f/a").encode()), b"<scratch>/<fixture>/a")
        self.assertEqual(unrooted([ROOT + "/f/a", "b"]), ["<scratch>/<fixture>/a", "b"])
        self.assertEqual(unrooted({ROOT + "/f/a": 1}), ["<scratch>/<fixture>/a"])

    def test_the_fixture_name_ends_at_a_delimiter_output_wraps_a_path_in(self):
        self.assertEqual(unrooted("'%s/f17': refused" % ROOT), "'<scratch>/<fixture>': refused")
        self.assertEqual(unrooted("(%s/f17)" % ROOT), "(<scratch>/<fixture>)")


if __name__ == "__main__":
    unittest.main()
