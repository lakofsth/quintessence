# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""The recall hook (resume-match.sh) says once per session, in additionalContext, that recall is
off when qq-search refuses a config value (exit 3); every other qq-search failure stays silent and
the hook always exits 0.

INVARIANTS.md: `a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only` (the
recall-hook clause). Text read from the hook is read with the scratch root taken out (unrooted).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _scratchroot import unrooted  # noqa: E402

HOOK = os.path.join(ENGINE, "resume-match.sh")
PROMPT = "what did we decide about the probe topic"


class TestRecallHookRefusal(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        t = self._td.name
        self.store = os.path.join(t, "store")
        os.makedirs(self.store)
        os.makedirs(os.path.join(t, "home"))
        self.cfg = os.path.join(t, "config")
        self.env = {k: v for k, v in os.environ.items()
                    if not (k.startswith("QQ_") or k == "QUINTESSENCE_DIR")}
        self.env.update({
            "HOME": os.path.join(t, "home"), "QUINTESSENCE_DIR": self.store,
            "QQ_CONFIG": self.cfg, "QQ_STATE_DIR": os.path.join(t, "state"),
            "QQ_MEMDIR": os.path.join(t, "mem"), "QQ_KB_ROOT": os.path.join(t, "kb"),
            "QQ_CACHE": os.path.join(t, "cache", "embeddings.json"),
            "QQ_OLLAMA_URL": "http://127.0.0.1:1", "QQ_RECONCILE_REGISTRY": "",
        })

    def hook(self, sid):
        p = subprocess.run(["bash", HOOK], input=json.dumps({"prompt": PROMPT, "session_id": sid}),
                           capture_output=True, text=True, env=self.env, timeout=120)
        self.assertEqual(p.returncode, 0, unrooted(p.stderr))
        if not p.stdout.strip():
            return ""
        return unrooted(json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"])

    def write(self, text):
        with open(self.cfg, "w") as fh:
            fh.write(text)

    def test_a_refused_value_is_named_once_per_session(self):
        self.write("QQ_EMBED_NUM_GPU=+1\n")
        first = self.hook("p11")
        self.assertIn("recall is OFF", first)
        self.assertIn("config value refused: QQ_EMBED_NUM_GPU", first)
        second = self.hook("p11")
        self.assertNotIn("config value refused", second)
        self.assertIn("config value refused: QQ_EMBED_NUM_GPU", self.hook("p12"))

    def test_another_failure_stays_silent(self):
        self.write("")  # ollama unreachable: qq-search fails, but not with exit 3
        ctx = self.hook("p13")
        self.assertNotIn("recall is OFF", ctx)
        self.assertNotIn("refused", ctx)


if __name__ == "__main__":
    unittest.main()
