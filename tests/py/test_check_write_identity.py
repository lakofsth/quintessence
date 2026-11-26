# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""`qq check --write` on a box with no git author identity renders the WriteError as its message
(no traceback, its own exit status). Invariant: `a-write-error-is-rendered-never-raised`
(tests/INVARIANTS.md)."""
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HEAD = "# t\n> updated: 2026-11-01 00:00 UTC\n> essence: an essence\n\n## Updates\n- u1\n"


class CheckWriteWithoutIdentity(unittest.TestCase):
    def test_renders_message(self):
        with tempfile.TemporaryDirectory() as td:
            q = os.path.join(td, "q")
            os.makedirs(q)
            subprocess.run(["git", "-C", q, "init", "-q"], check=True,
                           env={"PATH": os.environ["PATH"], "HOME": td})
            with open(os.path.join(q, "t.md"), "w") as f:
                f.write(HEAD)
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("GIT_", "QQ_", "QUINTESSENCE"))}
            env.update(HOME=td, QUINTESSENCE_DIR=q, GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_CONFIG_SYSTEM=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                       QQ_XREF_DISABLE="1", QQ_STATE_DIR=os.path.join(td, "state"),
                       EMAIL="", GIT_AUTHOR_NAME="", GIT_COMMITTER_NAME="")
            for k in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME", "EMAIL"):
                env.pop(k)
            r = subprocess.run([sys.executable, os.path.join(ROOT, "qq"), "check", "--write"],
                               env=env, capture_output=True, text=True)
            self.assertNotIn("Traceback", r.stderr, r.stderr)
            self.assertIn("no author identity", r.stderr)
            self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
