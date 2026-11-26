# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""No `qq config set` leaves the file holding a line it was not asked to write: a value carrying a
character str.splitlines() splits on (but the readers do not) stays inside its own line on the
next set.

INVARIANTS.md: `a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only`
(the line-separator clause).
"""
import os
import sys
import tempfile
import unittest

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ENGINE)

from quintessence import admin  # noqa: E402
from quintessence.config import Config  # noqa: E402

SEPARATORS = ["\x0b", "\x0c", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]


class TestSetWritesOneLine(unittest.TestCase):
    def test_a_separator_in_a_value_never_becomes_a_line(self):
        for sep in SEPARATORS:
            with self.subTest(sep=repr(sep)):
                with tempfile.TemporaryDirectory() as tmp:
                    f = os.path.join(tmp, "config")
                    open(f, "w").close()
                    cfg = Config(env={}, config_file=f)
                    for key, val in (("QQ_CORPUS_NAME", "x" + sep + "QQ_LOCK_WAIT=+7"),
                                     ("QQ_XREF_MAX", "5"), ("QQ_CORPUS_NAME", "y" + sep + "z=1")):
                        try:
                            admin.config_set(cfg, key, val)
                        except admin.AdminError:
                            pass
                    with open(f, newline="", encoding="utf-8") as fh:
                        raw = fh.read()
                    self.assertEqual(len(raw.split("\n")) - 1, 2, repr(raw))
                    fresh = Config(env={}, config_file=f)
                    self.assertEqual(fresh.get("QQ_LOCK_WAIT"), Config(env={}).get("QQ_LOCK_WAIT"))


if __name__ == "__main__":
    unittest.main()
