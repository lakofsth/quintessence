# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""After a successful `qq config set KEY VALUE` every reader reads VALUE for KEY, whatever spelling
of the key's line the file held, and `qq config get` reports the line the readers take.

INVARIANTS.md: `a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only`
(the spelling clause).
"""
import os
import sys
import tempfile
import unittest

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ENGINE)

from quintessence import admin  # noqa: E402
from quintessence.config import Config, ConfigError  # noqa: E402

# Spellings of a key's line that the dotenv parsers (python and bash) take as KEY.
LINES = ["{k}=+7", " {k}=+7", "{k} =+7", "{k} = +7", "\t{k}=+7", "{k}=+7\r", "  {k}  =  +7  "]


class TestSetReplacesTheLineTheReadersTake(unittest.TestCase):
    def test_every_spelling(self):
        key = "QQ_LOCK_WAIT"
        for tmpl in LINES:
            with self.subTest(line=tmpl):
                with tempfile.TemporaryDirectory() as tmp:
                    f = os.path.join(tmp, "config")
                    with open(f, "w", newline="") as fh:
                        fh.write("# QQ_LOCK_WAIT=3\n" + tmpl.format(k=key) + "\n")
                    cfg = Config(env={}, config_file=f)
                    rc, _out, _err = admin.config_cmd(cfg, ["get", key])
                    self.assertEqual(rc, 3, "get must report the line the readers take")
                    admin.config_set(cfg, key, "7")
                    fresh = Config(env={}, config_file=f)
                    self.assertEqual(fresh.get(key), 7)
                    self.assertEqual(fresh.get_noenv(key), 7)
                    rc, out, err = admin.config_cmd(fresh, ["get", key])
                    self.assertEqual((rc, out.strip(), err), (0, "7", ""))


if __name__ == "__main__":
    unittest.main()
