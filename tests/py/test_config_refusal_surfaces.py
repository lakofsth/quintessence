# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""A config value any qq reader refuses is refused at `qq config set`, reported by `qq doctor`,
and surfaces as one named line on every entry point that reads it: never a traceback, never
silence (config-grammar series part 2).

INVARIANTS.md: `a-typed-integer-read-from-configuration-is-ascii-decimal-digits-only` (the
part-2 clause).

Every site set here is derived: the numeric keys from the KEYS registry, the verbs from qq's own
NATIVE_VERBS and _DIRECT_EXEC, the bash readers from every tracked shell file, the broad catches
from an AST walk. The oracle for "the reader refuses" is the reader itself (Config.get over a
config file holding the bytes `qq config set` would write), never a list of spellings typed here.
"""
import ast
import os
import re
import signal
import subprocess
import sys
import tempfile
import unittest

ENGINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ENGINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _treefiles  # noqa: E402
from _scratchroot import unrooted  # noqa: E402  (tests/INVARIANTS.md a-test-oracle-over-paths-does-not-read-the-scratch-directory-name)

from quintessence import admin  # noqa: E402
from quintessence.config import KEYS, KEYS_BY_NAME, Config, ConfigError  # noqa: E402

NUMERIC_KEYS = [k.name for k in KEYS if k.type in ("int", "float")]
CONFIG_REFUSED_EXIT = 3

# Spellings to put to both sides. Which of them the reader refuses is decided by the reader, per
# key, below; this list only has to be wide enough that both answers occur for every key.
SPELLINGS = ["7", "0", "+7", "1_000", " 5", "5 ", "-1", "-0.5", "0.35", ".5", "1e3", "nan", "inf",
             "٣", "0x10", "", "7.0", '"7"', "'+7'", "9" * 5000]


def reader_refuses(key, value_as_written, tmp):
    """Does Config.get refuse KEY when the config file holds `KEY=<value_as_written>`?"""
    path = os.path.join(tmp, f"oracle-{key}")
    with open(path, "w") as fh:
        fh.write(f"{key}={value_as_written}\n")
    try:
        Config(env={}, config_file=path).get(key)
    except ConfigError:
        return True
    return False


def base_env(tmp, **extra):
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("QQ_") or k == "QUINTESSENCE_DIR")}
    env.update({
        "HOME": os.path.join(tmp, "home"),
        "XDG_CONFIG_HOME": os.path.join(tmp, "home", ".config"),
        "QUINTESSENCE_DIR": os.path.join(tmp, "store"),
        "QQ_CONFIG": os.path.join(tmp, "config"),
        "QQ_STATE_DIR": os.path.join(tmp, "state"),
        "QQ_MEMDIR": os.path.join(tmp, "mem"),
        "QQ_KB_ROOT": os.path.join(tmp, "kb"),
        "QQ_CACHE": os.path.join(tmp, "cache", "embeddings.json"),
        "QQ_OLLAMA_URL": "http://127.0.0.1:1",
        "QQ_RECONCILE_REGISTRY": "",
        "GIT_CONFIG_GLOBAL": os.path.join(tmp, "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "PYTHONPATH": ENGINE,
    })
    env.pop("QQ_SANDBOX", None)
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    env.update(extra)
    os.makedirs(env["HOME"], exist_ok=True)
    with open(env["GIT_CONFIG_GLOBAL"], "w") as fh:
        fh.write("[user]\n\tname = t\n\temail = t@t\n")
    return env


def make_store(tmp):
    q = os.path.join(tmp, "store")
    os.makedirs(q, exist_ok=True)
    subprocess.run(["git", "init", "-q", q], check=True)
    subprocess.run(["git", "-C", q, "config", "user.email", "t@t"], check=True)
    subprocess.run(["git", "-C", q, "config", "user.name", "t"], check=True)
    with open(os.path.join(q, "t.md"), "w") as fh:
        fh.write("# t\n> updated: 2026-11-01 00:00 UTC\n> essence: e\n\n## Updates\n- u1\n")
    return q


def run(argv, env, stdin=""):
    return subprocess.run(argv, input=stdin, capture_output=True, text=True, env=env, timeout=120)


def assert_one_named_line(tc, p, key, layer_word):
    err = unrooted(p.stderr)
    tc.assertNotIn("Traceback", err)
    tc.assertEqual(p.returncode, CONFIG_REFUSED_EXIT, f"rc {p.returncode}; stderr:\n{err}")
    lines = [ln for ln in err.splitlines() if ln.strip()]
    tc.assertEqual(len(lines), 1, f"want one stderr line, got:\n{err}")
    tc.assertIn(key, lines[0])
    tc.assertIn(layer_word, lines[0])


# ---- 1. qq config set applies the reader's own grammar ------------------------------------------
class TestConfigSetRefusesWhatTheReaderRefuses(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name

    def test_oracle_can_say_both(self):
        # Rule 3: the oracle must be able to refuse and to accept, or agreement with it is empty.
        self.assertTrue(reader_refuses("QQ_LOCK_WAIT", "+7", self.tmp))
        self.assertFalse(reader_refuses("QQ_LOCK_WAIT", "7", self.tmp))

    def test_every_numeric_key_set_agrees_with_its_reader(self):
        self.assertIn("QQ_LOCK_WAIT", NUMERIC_KEYS)
        for key in NUMERIC_KEYS:
            answers = set()
            for s in SPELLINGS:
                with self.subTest(key=key, value=s[:12]):
                    cfg_path = os.path.join(self.tmp, f"cfg-{key}")
                    with open(cfg_path, "w") as fh:
                        fh.write("QQ_DIGEST_PIN=x\n")
                    before = open(cfg_path).read()
                    # What `qq config set` writes is `KEY=<value>`; the reader reads that line.
                    refuses = reader_refuses(key, s, self.tmp)
                    answers.add(refuses)
                    cfg = Config(env={}, config_file=cfg_path)
                    try:
                        admin.config_set(cfg, key, s, env={})
                        set_refused, msg = False, ""
                    except admin.AdminError as e:
                        set_refused, msg = True, str(e)
                    self.assertEqual(set_refused, refuses,
                                     f"set {'refused' if set_refused else 'accepted'} what the "
                                     f"reader {'refuses' if refuses else 'accepts'}: {msg}")
                    if set_refused:
                        self.assertIn(key, msg)
                        self.assertEqual(open(cfg_path).read(), before,
                                         "a refused set must leave the file as it was")
                        self.assertNotIn("\n", msg.strip())
            self.assertEqual(answers, {True, False}, f"{key}: spellings did not reach both answers")

    def test_qq_config_set_refusal_through_the_dispatcher(self):
        env = base_env(self.tmp)
        p = run([sys.executable, os.path.join(ENGINE, "qq"), "config", "set", "QQ_LOCK_WAIT", "+7"],
                env)
        self.assertEqual(p.returncode, 2, unrooted(p.stderr))
        self.assertIn("QQ_LOCK_WAIT", unrooted(p.stderr))
        self.assertNotIn("Traceback", unrooted(p.stderr))
        self.assertFalse(os.path.exists(env["QQ_CONFIG"]) and
                         "QQ_LOCK_WAIT" in open(env["QQ_CONFIG"]).read())


# ---- 2. every entry point: one named line, exit 3 -----------------------------------------------
def _native_verbs():
    tree = ast.parse(open(os.path.join(ENGINE, "qq")).read())
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and \
                isinstance(node.targets[0], ast.Name) and \
                node.targets[0].id in ("NATIVE_VERBS", "_DIRECT_EXEC"):
            out[node.targets[0].id] = ast.literal_eval(node.value)
    return set(out["NATIVE_VERBS"]), set(out["_DIRECT_EXEC"])


class TestEveryEntryPointReportsOneNamedLine(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name
        make_store(self.tmp)
        self.qq = os.path.join(ENGINE, "qq")

    def test_pipeexit_turns_a_refusal_into_one_line_and_exit_3(self):
        script = os.path.join(self.tmp, "ep")
        with open(script, "w") as fh:
            fh.write("import sys\nsys.path.insert(0, %r)\n"
                     "from quintessence import pipeexit\n"
                     "from quintessence.config import Config\n"
                     "pipeexit.run(lambda: Config(env={'QQ_LOCK_WAIT': '+7'},"
                     " config_file='/nonexistent').get('QQ_LOCK_WAIT'))\n" % ENGINE)
        p = run([sys.executable, script], base_env(self.tmp))
        assert_one_named_line(self, p, "QQ_LOCK_WAIT", "the environment")

    def test_write_verbs_and_check_name_a_refused_lock_wait(self):
        env = base_env(self.tmp, QQ_LOCK_WAIT="+7")
        for argv in (["new", "fresh"], ["update", "t", "a line"], ["finalize", "t"],
                     ["check", "--write", "--fast"], ["config", "get", "QQ_LOCK_WAIT"]):
            with self.subTest(argv=argv):
                assert_one_named_line(self, run([sys.executable, self.qq, *argv], env),
                                      "QQ_LOCK_WAIT", "the environment")

    def test_file_layer_is_named(self):
        env = base_env(self.tmp)
        with open(env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_LOCK_WAIT=1_000\n")
        assert_one_named_line(self, run([sys.executable, self.qq, "update", "t", "x"], env),
                              "QQ_LOCK_WAIT", "the config file")

    def test_config_get_of_a_refused_file_value_prints_it_and_names_the_refusal(self):
        env = base_env(self.tmp)
        with open(env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_LOCK_WAIT=+7\nQQ_XREF_MAX=12\n")
        p = run([sys.executable, self.qq, "config", "get", "QQ_LOCK_WAIT"], env)
        self.assertEqual(p.stdout, "+7\n")   # what the file says, still: that is get's question
        assert_one_named_line(self, p, "QQ_LOCK_WAIT", "the config file")
        ok = run([sys.executable, self.qq, "config", "get", "QQ_XREF_MAX"], env)   # control
        self.assertEqual((ok.returncode, ok.stdout, ok.stderr), (0, "12\n", ""))

    def test_search_and_ask_name_a_refused_recall_key(self):
        env = base_env(self.tmp, QQ_CACHE_GC_DAYS="+1")
        for verb in ("search", "ask"):
            with self.subTest(verb=verb):
                assert_one_named_line(self, run([sys.executable, self.qq, verb, "foo"], env),
                                      "QQ_CACHE_GC_DAYS", "the environment")

    def test_check_does_not_swallow_a_refused_xref_key(self):
        # The xref leg of `qq check` sits in a broad catch that once read a refusal as "xref
        # skipped", so the check succeeded with the key's refusal nowhere.
        env = base_env(self.tmp, QQ_XREF_SIM="nan")
        assert_one_named_line(self, run([sys.executable, self.qq, "check"], env),
                              "QQ_XREF_SIM", "the environment")

    def test_no_verb_shows_a_traceback_with_every_numeric_key_refused(self):
        native, direct = _native_verbs()
        self.assertIn("update", native)
        self.assertEqual(direct, {"search", "ask"})
        env = base_env(self.tmp, **{k: "+7" for k in NUMERIC_KEYS})
        args = {"update": ["t", "x"], "essence": ["t", "x"], "new": ["n2"], "rewrite": ["t"],
                "finalize": ["t"], "save": ["t"], "checkpoint": ["t"], "show": ["t"],
                "load": ["t"], "brief": ["t"], "path": ["t"], "fact": ["f"], "delete": ["zz"],
                "rm": ["zz"], "compact": ["t"], "config": ["get", "QQ_LOCK_WAIT"],
                "init": [os.path.join(self.tmp, "init-store")], "waveoff": ["a", "b"],
                "search": ["foo"], "ask": ["foo"]}
        refused_rc = []
        for verb in sorted(native | direct):
            with self.subTest(verb=verb):
                p = run([sys.executable, self.qq, verb, *args.get(verb, [])], env)
                self.assertNotIn("Traceback", unrooted(p.stderr))
                if p.returncode == CONFIG_REFUSED_EXIT:
                    lines = [ln for ln in unrooted(p.stderr).splitlines() if ln.strip()]
                    self.assertEqual(len(lines), 1, unrooted(p.stderr))
                    self.assertRegex(lines[0], r"QQ_[A-Z_]+")
                    refused_rc.append(verb)
        # positive control: the sweep did reach refusals
        self.assertIn("update", refused_rc)
        self.assertIn("search", refused_rc)


# ---- 3./4. doctor names the key ------------------------------------------------------------------
class TestDoctorNamesARefusedKey(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name

    def _doctor(self, file_text, env=None):
        path = os.path.join(self.tmp, "config")
        with open(path, "w") as fh:
            fh.write(file_text)
        over = {"QUINTESSENCE_DIR": os.path.join(self.tmp, "store"),
                "QQ_MEMDIR": os.path.join(self.tmp, "mem"),
                "QQ_STATE_DIR": os.path.join(self.tmp, "state"),
                "QQ_KB_ROOT": os.path.join(self.tmp, "kb"),
                "QQ_OLLAMA_URL": "http://127.0.0.1:1", "QQ_ASK_ENDPOINTS": []}
        return admin.doctor(Config(env=env or {}, config_file=path, overrides=over), ENGINE)

    def test_clean_config_has_no_refusal_line(self):
        rc, text = self._doctor("")
        self.assertNotIn("refused", unrooted(text))

    def test_every_numeric_key_refused_in_the_file_is_named_and_fails(self):
        for key in NUMERIC_KEYS:
            if KEYS_BY_NAME[key].scope == "internal-constant":
                continue
            with self.subTest(key=key):
                rc, text = self._doctor(f"{key}=+7\n")
                t = unrooted(text)
                self.assertEqual(rc, 1, t)
                self.assertRegex(t, rf"✗ .*{key}.*refused|✗ {key}")
                self.assertIn("the config file", t)
                self.assertNotIn("could not import", t)
                self.assertNotIn("required deps OK", t)

    def test_a_bad_file_value_masked_by_a_good_environment_value_is_still_named(self):
        # The authoring gate reads its keys through get_noenv (file > default), so a refused file
        # value under a good environment value is still a value a reader refuses (review
        # 20261123T094301Z-10ca4ff3: doctor's get_noenv leg had no test).
        rc, text = self._doctor("QQ_LOCK_WAIT=+7\n", env={"QQ_LOCK_WAIT": "5"})
        t = unrooted(text)
        self.assertEqual(rc, 1, t)
        self.assertRegex(t, r"✗ .*QQ_LOCK_WAIT.*refused|✗ QQ_LOCK_WAIT")
        self.assertIn("the config file", t)
        # control: the same good environment value over a good file value is clean
        rc, text = self._doctor("QQ_LOCK_WAIT=7\n", env={"QQ_LOCK_WAIT": "5"})
        self.assertNotIn("refused", unrooted(text))

    def test_recall_key_is_not_reported_as_a_python_problem(self):
        for key, value in (("QQ_EMBED_NUM_GPU", "+1"), ("QQ_CACHE_GC_DAYS", "1_0")):
            with self.subTest(key=key):
                rc, text = self._doctor(f"{key}={value}\n")
                t = unrooted(text)
                self.assertNotIn("python3?", t)
                emb = [ln for ln in t.splitlines() if "embedder" in ln]
                self.assertTrue(emb and key in emb[0], t)


# ---- 5. the Stop hook does not read a failed check as healthy ------------------------------------
class TestFinalizeCheckSurfacesACheckThatCouldNotRun(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name
        make_store(self.tmp)
        self.env = base_env(self.tmp, QQ_XREF_DISABLE="1")
        self.findings = os.path.join(self.env["QQ_STATE_DIR"], "pending-findings.md")

    def _hook(self, sid):
        return run(["bash", os.path.join(ENGINE, "finalize-check.sh")], self.env,
                   stdin='{"session_id":"%s"}' % sid)

    def test_refused_check_key_is_on_stderr_and_in_pending_findings_then_clears(self):
        with open(self.env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_COMPACT_HARD_LINES=1_5\n")
        p = self._hook("s1")
        self.assertEqual(p.returncode, 0)
        self.assertIn("QQ_COMPACT_HARD_LINES", unrooted(p.stderr))
        self.assertTrue(os.path.exists(self.findings), "no pending-findings line was written")
        text = unrooted(open(self.findings).read())
        self.assertIn("could not run", text)
        self.assertIn("QQ_COMPACT_HARD_LINES", text)
        # The value is in the config file, and the line says so. The hook sources qq-config.sh,
        # which exports the file's keys before qq runs; the refusal used to say "from the
        # environment" (review 20261123T094301Z-10ca4ff3).
        for where in (unrooted(p.stderr), text):
            self.assertIn("from the config file", where)
            self.assertNotIn("from the environment", where)
        # the value fixed: the next session's check runs and the line is gone
        with open(self.env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_COMPACT_HARD_LINES=15\n")
        p = self._hook("s2")
        self.assertEqual(p.returncode, 0, unrooted(p.stderr))
        self.assertNotIn("could not run", unrooted(open(self.findings).read()))

    def test_a_refused_environment_value_is_still_named_as_the_environment(self):
        # control for the file attribution above: a value the operator exported is not the file's
        self.env["QQ_COMPACT_HARD_LINES"] = "1_5"
        with open(self.env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_COMPACT_HARD_LINES=15\n")
        p = self._hook("s4")
        self.assertIn("QQ_COMPACT_HARD_LINES", unrooted(p.stderr))
        self.assertIn("from the environment", unrooted(p.stderr))
        self.assertNotIn("from the config file", unrooted(p.stderr))

    def test_control_a_healthy_check_writes_no_failure_line(self):
        p = self._hook("s3")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stderr.strip(), "")
        if os.path.exists(self.findings):
            self.assertNotIn("could not run", unrooted(open(self.findings).read()))


# ---- 6. bash reads numeric keys through the python grammar ---------------------------------------
def _shell_files():
    out = []
    for rel in _treefiles.engine_files(ENGINE):
        if rel.startswith("tests/"):
            continue
        path = os.path.join(ENGINE, rel)
        if rel.endswith(".sh"):
            out.append(rel)
            continue
        try:
            with open(path, "rb") as fh:
                first = fh.readline()
        except OSError:
            continue
        if first.startswith(b"#!") and (b"bash" in first or first.rstrip().endswith(b"/sh")):
            out.append(rel)
    return out


def _raw_numeric_reads(text):
    """(key, line) for every expansion of a numeric key that is not through _qq_int_key."""
    bad = []
    for ln in text.splitlines():
        code = ln.split("#", 1)[0] if not ln.lstrip().startswith("#") else ""
        for key in NUMERIC_KEYS:
            if re.search(r"\$\{?" + key + r"\b", code):
                bad.append((key, ln.strip()))
    return bad


class TestBashReadsNumericKeysThroughThePythonGrammar(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name

    def test_instrument_flags_a_raw_read(self):
        self.assertTrue(_raw_numeric_reads('flock -w "$QQ_LOCK_WAIT" 9'))
        self.assertTrue(_raw_numeric_reads('X="${QQ_IDLE_AUTOSAVE_DELAY:-3000}"'))
        self.assertFalse(_raw_numeric_reads('w=$(_qq_int_key QQ_LOCK_WAIT 30) || return 3'))
        self.assertIn("qq-lib.sh", _shell_files())

    def test_no_shell_file_expands_a_numeric_key_raw(self):
        found = {rel: _raw_numeric_reads(open(os.path.join(ENGINE, rel), errors="replace").read())
                 for rel in _shell_files()}
        found = {k: v for k, v in found.items() if v}
        self.assertEqual(found, {})

    def test_every_bash_call_site_defaults_to_the_registry_default(self):
        sites = []
        for rel in _shell_files():
            text = open(os.path.join(ENGINE, rel), errors="replace").read()
            for key, default in re.findall(r"_qq_int_key (QQ_[A-Z0-9_]+) (\S+?)\)", text):
                sites.append((rel, key))
                with self.subTest(rel=rel, key=key):
                    self.assertIn(key, NUMERIC_KEYS)
                    self.assertFalse(KEYS_BY_NAME[key].signed,
                                     "_qq_int_key reads the unsigned grammar only")
                    self.assertEqual(default, str(KEYS_BY_NAME[key].default))
        self.assertIn(("findings.sh", "QQ_LOCK_WAIT"), sites)
        self.assertIn(("qq-lib.sh", "QQ_LOCK_WAIT"), sites)

    def _bash_read(self, env_value=None, file_value=None, key="QQ_LOCK_WAIT", default="30"):
        env = base_env(self.tmp)
        env.pop(key, None)
        if env_value is not None:
            env[key] = env_value
        with open(env["QQ_CONFIG"], "w") as fh:
            if file_value is not None:
                fh.write(f"{key}={file_value}\n")
        return run(["bash", "-c", f'. "$1"; _qq_int_key {key} {default}', "_",
                    os.path.join(ENGINE, "qq-config.sh")], env)

    def test_bash_accepts_exactly_what_python_accepts(self):
        for key in ("QQ_LOCK_WAIT", "QQ_IDLE_AUTOSAVE_DELAY"):
            for s in SPELLINGS:
                with self.subTest(key=key, value=s[:12]):
                    try:
                        want = str(Config(env={key: s}, config_file="/nonexistent").get(key))
                    except ConfigError as e:
                        want = None
                        why = str(e)
                    p = self._bash_read(env_value=s, key=key)
                    if want is None:
                        self.assertNotEqual(p.returncode, 0, f"bash accepted {s!r}")
                        self.assertEqual(p.stdout, "")
                        lines = [ln for ln in unrooted(p.stderr).splitlines() if ln.strip()]
                        self.assertEqual(len(lines), 1, unrooted(p.stderr))
                        self.assertIn(key, lines[0])
                        self.assertIn("the environment", lines[0])
                        # same reason as python's
                        self.assertIn(why.split(": ")[-1].split(" (want")[0], lines[0])
                    else:
                        self.assertEqual(p.returncode, 0, unrooted(p.stderr))
                        self.assertEqual(p.stdout, want)

    def test_bash_default_and_file_layer(self):
        p = self._bash_read()
        self.assertEqual((p.returncode, p.stdout), (0, "30"))
        p = self._bash_read(file_value="+7")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("the config file", unrooted(p.stderr))
        p = self._bash_read(file_value=" 5 ")   # the dotenv trim, on both sides
        self.assertEqual((p.returncode, p.stdout), (0, "5"))

    def test_a_file_value_exported_by_a_parent_shell_is_named_as_the_file(self):
        # A hook sources qq-config.sh and runs a child that sources it again (or runs python):
        # the child sees the file's keys in its environment. They are the file's while the value
        # is the file's, and the environment's once a caller overrides it (`KEY=5 child`).
        env = base_env(self.tmp)
        with open(env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_LOCK_WAIT=+7\n")
        cfg = os.path.join(ENGINE, "qq-config.sh")
        py = ("from quintessence.config import Config\n"
              "try: Config().get('QQ_LOCK_WAIT')\n"
              "except Exception as e: print(e)\n")
        for override, want in (("", "the config file"), ("QQ_LOCK_WAIT=+8 ", "the environment")):
            for child in (f'bash -c \'. "$1"; _qq_int_key QQ_LOCK_WAIT 30\' _ "$1"',
                          f'{sys.executable} -c "$2"'):
                with self.subTest(override=override, child=child[:4]):
                    p = run(["bash", "-c", f'. "$1"; {override}{child} 2>&1', "_", cfg, py], env)
                    out = unrooted(p.stdout)
                    self.assertIn("QQ_LOCK_WAIT", out)
                    self.assertIn(f"from {want}", out)

    def test_python_names_the_file_only_for_the_shell_loaders_own_export(self):
        path = os.path.join(self.tmp, "c")
        with open(path, "w") as fh:
            fh.write("QQ_LOCK_WAIT=+7\n")

        def layer(env):
            try:
                Config(env=env, config_file=path).get("QQ_LOCK_WAIT")
            except ConfigError as e:
                return unrooted(str(e))
            return ""
        marker = " QQ_LOCK_WAIT "
        self.assertIn("from the config file", layer({"QQ_LOCK_WAIT": "+7", "_QQ_FROM_FILE": marker}))
        self.assertIn("from the environment", layer({"QQ_LOCK_WAIT": "+8", "_QQ_FROM_FILE": marker}))
        self.assertIn("from the environment", layer({"QQ_LOCK_WAIT": "+7"}))
        self.assertIn("from the environment",
                      layer({"QQ_LOCK_WAIT": "+7", "_QQ_FROM_FILE": " QQ_LOCK_WAITX "}))

    def test_state_lock_and_qq_lock_refuse_and_do_not_run(self):
        env = base_env(self.tmp, QQ_LOCK_WAIT="+7")
        os.makedirs(env["QUINTESSENCE_DIR"], exist_ok=True)
        for src, call in (("findings.sh", "findings_with_state_lock echo RAN"),
                          ("qq-lib.sh", "qq_lock_acquire && echo RAN")):
            with self.subTest(src=src):
                p = run(["bash", "-c", f'. "$1"; {call}', "_", os.path.join(ENGINE, src)], env)
                self.assertNotIn("RAN", unrooted(p.stdout))
                self.assertNotEqual(p.returncode, 0)
                self.assertIn("QQ_LOCK_WAIT", unrooted(p.stderr))
                self.assertIn("'+7'", unrooted(p.stderr))


# ---- 7. no broad catch swallows a refusal --------------------------------------------------------
def _py_sources():
    out = {}
    for rel in _treefiles.engine_files(ENGINE):
        if rel.startswith("tests/"):
            continue
        path = os.path.join(ENGINE, rel)
        try:
            src = open(path, encoding="utf-8").read()
            out[rel] = ast.parse(src, rel)
        except (SyntaxError, UnicodeDecodeError, OSError, ValueError):
            if rel.endswith(".py"):
                raise
    return out


def _reads_numeric(fn_node):
    for n in ast.walk(fn_node):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            if n.func.attr in ("get_int", "get_float"):
                return True
            if n.func.attr in ("get", "get_noenv") and n.args and \
                    isinstance(n.args[0], ast.Constant) and n.args[0].value in NUMERIC_KEYS:
                return True
    return False


def _reader_names(trees):
    """Names that, called, read a numeric key: every function or method that does so directly,
    and every class whose __init__ does (a constructor call), closed over one call level."""
    direct = set()
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name == "__init__" and \
                            _reads_numeric(item):
                        direct.add(node.name)
            elif isinstance(node, ast.FunctionDef) and node.name != "__init__" and \
                    _reads_numeric(node):
                direct.add(node.name)
    return direct


def _called_names(body):
    for stmt in body:
        for n in ast.walk(stmt):
            if isinstance(n, ast.Call):
                f = n.func
                yield f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute)
                                                            else None), n


def _broad(handler):
    t = handler.type
    if t is None:
        return True
    names = [t] if not isinstance(t, ast.Tuple) else list(t.elts)
    return any(isinstance(x, ast.Name) and x.id in ("Exception", "BaseException") for x in names)


def _passes_config_error(try_node):
    for h in try_node.handlers:
        if _broad(h):
            return False
        t = h.type
        names = [t] if not isinstance(t, ast.Tuple) else list(t.elts)
        if any(isinstance(x, (ast.Name, ast.Attribute)) and
               ast.unparse(x).endswith("ConfigError") for x in names):
            return True
    return True


def broad_catches_over_readers(trees):
    readers = _reader_names(trees)
    bad = []
    for rel, tree in trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Try) or _passes_config_error(node):
                continue
            direct = any(_reads_numeric(s) for s in node.body)
            via = sorted({name for name, _ in _called_names(node.body) if name in readers})
            if direct or via:
                bad.append(f"{rel}:{node.lineno} {'direct' if direct else ''} {via}".strip())
    return bad


class TestNoBroadCatchSwallowsARefusal(unittest.TestCase):
    def test_instrument_sees_a_swallowing_catch(self):
        src = ("class SearchIndex:\n def __init__(self, c):\n  self.d = c.get_int('QQ_X')\n"
               "def f(c):\n try:\n  SearchIndex(c)\n except Exception:\n  pass\n"
               "def g(c):\n try:\n  SearchIndex(c)\n except ConfigError:\n  raise\n"
               " except Exception:\n  pass\n")
        trees = {"x.py": ast.parse(src)}
        self.assertEqual(len(broad_catches_over_readers(trees)), 1)

    def test_no_broad_catch_wraps_a_numeric_reader(self):
        trees = _py_sources()
        self.assertIn("SearchIndex", _reader_names(trees))   # positive control
        self.assertEqual(broad_catches_over_readers(trees), [])


# ---- 8. what the reviews of 19bdb34 found ------------------------------------------------------
# Characters python's str.strip() trims and bash's [[:space:]] does not.
EDGE_CHARS = ["\x1c", "\x1f", "\x85", "\xa0", " ", "　"]
# Values a terminal would act on or hide, and the quote/backslash cases of repr.
ODD_ENV_SPELLINGS = ([f"5{c}" for c in EDGE_CHARS] + [f"{c}5" for c in EDGE_CHARS]
                     + ["5\n", "5\nextra line", "\x1b[8m5", "5\r", "5'", '5"', "5'\"", "5\\",
                        "–5", "1" * 30 + "\x1b" + "x" * 20, "5\x1c5", "٣٣"])


class TestBashRefusalLineIsPythons(unittest.TestCase):
    """_qq_int_key's refusal is python's line, byte for byte: the same reason (the strip set is
    str.strip()'s), the same value shown (repr, so a control character is visible and the line
    stays one line) and the same length count."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name

    def test_bash_refusal_line_is_pythons_line(self):
        from quintessence.config import refusal_line
        env = base_env(self.tmp)
        open(env["QQ_CONFIG"], "w").close()
        compared = 0
        for s in SPELLINGS + ODD_ENV_SPELLINGS:
            try:
                Config(env={"QQ_LOCK_WAIT": s}, config_file="/nonexistent").get("QQ_LOCK_WAIT")
                continue
            except ConfigError as e:
                want = refusal_line("qq", e) + "\n"
            with self.subTest(value=repr(s[:24])):
                p = run(["bash", "-c", '. "$1"; _qq_int_key QQ_LOCK_WAIT 30', "_",
                         os.path.join(ENGINE, "qq-config.sh")], dict(env, QQ_LOCK_WAIT=s))
                self.assertEqual(p.returncode, CONFIG_REFUSED_EXIT)
                self.assertEqual(p.stderr, want)
                compared += 1
        self.assertGreater(compared, len(ODD_ENV_SPELLINGS))

    def test_without_python_a_control_byte_is_still_escaped(self):
        env = base_env(self.tmp)
        open(env["QQ_CONFIG"], "w").close()
        p = run(["bash", "-c", '. "$1"; PATH=/nonexistent; _qq_int_key QQ_LOCK_WAIT 30', "_",
                 os.path.join(ENGINE, "qq-config.sh")], dict(env, QQ_LOCK_WAIT="\x1b[8m5\n"))
        self.assertEqual(p.returncode, CONFIG_REFUSED_EXIT)
        self.assertIn("'\\x1b[8m5\\x0a'", p.stderr)
        self.assertEqual(p.stderr.count("\n"), 1)


class TestAValueConfigSetAcceptsReadsTheSameEverywhere(unittest.TestCase):
    """`qq config set` stores a value with str.strip()-only whitespace at an edge, python reads
    it as the number, and so must every bash reader and a python child of a sourcing shell (the
    seam finalize-check.sh crosses). Before, bash kept the character and refused the value."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name

    def test_set_then_python_bash_and_the_seam_read_five(self):
        env = base_env(self.tmp)
        cfg = os.path.join(ENGINE, "qq-config.sh")
        child = ("import sys\nfrom quintessence.config import Config, ConfigError\n"
                 "try: print(Config().get('QQ_LOCK_WAIT'))\n"
                 "except ConfigError as e: print('refused', e)\n")
        for c in EDGE_CHARS:
            for v in (f"5{c}", f"{c}5"):
                with self.subTest(value=repr(v)):
                    open(env["QQ_CONFIG"], "w").close()
                    p = run([sys.executable, os.path.join(ENGINE, "qq"), "config", "set",
                             "QQ_LOCK_WAIT", v], env)
                    self.assertEqual(p.returncode, 0, unrooted(p.stderr))
                    self.assertEqual(Config(env={}, config_file=env["QQ_CONFIG"])
                                     .get("QQ_LOCK_WAIT"), 5)
                    p = run(["bash", "-c", '. "$1"; _qq_int_key QQ_LOCK_WAIT 30', "_", cfg], env)
                    self.assertEqual((p.returncode, p.stdout), (0, "5"), unrooted(p.stderr))
                    p = run(["bash", "-c", '. "$1"; "$2" -c "$3"', "_", cfg, sys.executable,
                             child], env)
                    self.assertEqual(p.stdout.strip(), "5", unrooted(p.stdout + p.stderr))


class TestAStopThatOnlySnapshotsKeepsACheckFailure(unittest.TestCase):
    """A Stop that only snapshotted a HEAD (job 1) did not re-run the check, so it must not
    clear the [T1 check-failed] line an earlier Stop of the session wrote."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name
        make_store(self.tmp)
        self.env = base_env(self.tmp, QQ_XREF_DISABLE="1")
        self.findings = os.path.join(self.env["QQ_STATE_DIR"], "pending-findings.md")

    def _hook(self, sid):
        return run(["bash", os.path.join(ENGINE, "finalize-check.sh")], self.env,
                   stdin='{"session_id":"%s"}' % sid)

    def _checkrun(self):
        with open(self.findings) as fh:
            text = unrooted(fh.read())
        return text.split("<!-- CHECKRUN:START -->")[1].split("<!-- CHECKRUN:END -->")[0]

    def test_second_stop_of_a_session_with_only_a_snapshot_keeps_the_line(self):
        qq = [sys.executable, os.path.join(ENGINE, "qq")]
        p = run(qq + ["finalize", "t"], self.env)            # nothing stale at the first Stop
        self.assertEqual(p.returncode, 0, unrooted(p.stderr))
        with open(self.env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_COMPACT_HARD_LINES=1_5\n")
        self._hook("s1")
        self.assertIn("could not run", self._checkrun())
        head = os.path.join(self.env["QUINTESSENCE_DIR"], "t.md")
        future = os.path.getmtime(head) + 120              # the HEAD is now newer than its journal
        os.utime(head, (future, future))
        p = self._hook("s1")
        self.assertTrue(os.path.exists(os.path.join(self.env["QUINTESSENCE_DIR"], ".rewake-s1")),
                        "the second Stop did not take the snapshot path: the test is not testing")
        self.assertIn("could not run", self._checkrun(), unrooted(p.stderr))
        self.assertIn("QQ_COMPACT_HARD_LINES", self._checkrun())


class TestACompletedCheckWriteClearsAnEarlierCheckFailure(unittest.TestCase):
    """Once any `qq check --write` has run to completion, no [T1 check-failed] line from an
    earlier failed run remains, whoever ran it (not only the Stop hook's next session)."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name
        make_store(self.tmp)
        self.env = base_env(self.tmp, QQ_XREF_DISABLE="1")
        self.findings = os.path.join(self.env["QQ_STATE_DIR"], "pending-findings.md")
        self.qq = [sys.executable, os.path.join(ENGINE, "qq")]

    def _text(self):
        with open(self.findings) as fh:
            return unrooted(fh.read())

    def test_a_fixed_cause_and_a_manual_check_write_leave_no_check_failed_line(self):
        with open(self.env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_COMPACT_HARD_BYTES=4k\n")
        run(["bash", os.path.join(ENGINE, "finalize-check.sh")], self.env,
            stdin='{"session_id":"s1"}')
        self.assertIn("[T1 check-failed]", self._text())
        p = run(self.qq + ["config", "set", "QQ_COMPACT_HARD_BYTES", "4096"], self.env)
        self.assertEqual(p.returncode, 0, unrooted(p.stderr))
        p = run(self.qq + ["check", "--write"], self.env)
        self.assertEqual(p.returncode, 0, unrooted(p.stderr))
        self.assertNotIn("[T1 check-failed]", self._text())


class TestAuditsDoNotReportAFindingsWriteThatFailed(unittest.TestCase):
    """findings_set_section refuses a QQ_LOCK_WAIT the reader refuses. The audit runners read
    that: no "done", the baseline stays, the agent's findings file stays, a non-zero status."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name
        make_store(self.tmp)
        subprocess.run(["git", "-C", os.path.join(self.tmp, "store"), "add", "-A"], check=True)
        subprocess.run(["git", "-C", os.path.join(self.tmp, "store"), "commit", "-qm", "i"],
                       check=True)
        self.ca = os.path.join(self.tmp, "ca")
        os.makedirs(self.ca)
        open(os.path.join(self.ca, "thesis-draft.md"), "w").write("# t\n")
        self.fake = os.path.join(self.tmp, "fakeclaude.sh")
        with open(self.fake, "w") as fh:
            fh.write('#!/bin/bash\nprintf "[T3 audit] a finding\\n" > '
                     '"$QQ_STATE_DIR/.audit-findings.tmp"\n'
                     '[ -n "${FIDELITY_TMPF:-}" ] && printf "[F] a line\\n" > "$FIDELITY_TMPF"\n'
                     'exit 0\n')
        os.chmod(self.fake, 0o755)

    def _audit(self, script, **extra):
        env = base_env(self.tmp, CLAUDE_BIN=self.fake, CA_REPO=self.ca, **extra)
        open(env["QQ_CONFIG"], "w").close()
        return env, run(["bash", os.path.join(ENGINE, script), "--force"], env)

    def test_a_refused_lock_wait_fails_the_run_and_keeps_the_baseline(self):
        for script, baseline, tmpf, section in (
                ("consistency-audit.sh", ".audit-baseline", ".audit-findings.tmp", "AUDIT"),
                ("fidelity-audit.sh", ".fidelity-baseline", ".fidelity-findings.tmp", "FIDELITY")):
            with self.subTest(script=script):
                if not os.path.isfile(os.path.join(ENGINE, script)):
                    # fidelity-audit.sh is deployment-specific and the public export leaves it
                    # out; where it exists (any checkout) this leg runs.
                    self.skipTest(f"{script} is not in this tree")
                env, p = self._audit(script, QQ_LOCK_WAIT="+7")
                state = env["QQ_STATE_DIR"]
                out = unrooted(p.stdout + p.stderr)
                self.assertEqual(p.returncode, CONFIG_REFUSED_EXIT, out)
                self.assertNotIn("done", unrooted(p.stdout))
                self.assertIn("QQ_LOCK_WAIT", out)
                self.assertFalse(os.path.exists(os.path.join(state, baseline)), out)
                self.assertTrue(os.path.exists(os.path.join(state, tmpf)), out)
                # control: the same run with a readable value writes the section and the baseline
                env, p = self._audit(script)
                self.assertEqual(p.returncode, 0, unrooted(p.stdout + p.stderr))
                with open(os.path.join(state, "pending-findings.md")) as fh:
                    text = unrooted(fh.read())
                self.assertIn(f"<!-- {section}:START -->", text)
                self.assertTrue(os.path.exists(os.path.join(state, baseline)))
                os.unlink(os.path.join(state, baseline))


class TestARefusalNeverFollowsALandedWrite(unittest.TestCase):
    """A write verb that ends with a config refusal (exit 3) has written nothing: the operator
    who fixes the value and re-runs must not land the line twice. QQ_COMPACT_SOFT_* used to be
    read after the commit."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name
        self.store = make_store(self.tmp)
        subprocess.run(["git", "-C", self.store, "add", "-A"], check=True)
        subprocess.run(["git", "-C", self.store, "commit", "-qm", "i"], check=True)

    def _state(self):
        rev = subprocess.run(["git", "-C", self.store, "rev-parse", "HEAD"], capture_output=True,
                             text=True).stdout
        return rev, sorted(os.listdir(self.store)), open(os.path.join(self.store, "t.md")).read()

    def test_every_numeric_key_refused_by_update_or_new_leaves_the_store_as_it_was(self):
        env = base_env(self.tmp)
        qq = [sys.executable, os.path.join(ENGINE, "qq")]
        refused = set()
        for n, key in enumerate(NUMERIC_KEYS):
            for verb in (["update", "t", f"line for {key}"], ["new", f"fresh-{n}"]):
                with self.subTest(key=key, verb=verb[0]):
                    with open(env["QQ_CONFIG"], "w") as fh:
                        fh.write(f"{key}=+7\n")
                    before = self._state()
                    p = run(qq + verb, env)
                    if p.returncode == CONFIG_REFUSED_EXIT:
                        refused.add((key, verb[0]))
                        self.assertEqual(self._state(), before,
                                         f"{verb[0]} wrote, then refused {key}")
        self.assertIn(("QQ_COMPACT_SOFT_BYTES", "update"), refused)
        self.assertIn(("QQ_COMPACT_SOFT_LINES", "new"), refused)


class TestIdleAutosaveRangeChecksShowTheValueAsWritten(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = self._td.name

    def test_padded_values_are_quoted_as_the_file_holds_them(self):
        env = base_env(self.tmp)
        for line, want in (("QQ_IDLE_AUTOSAVE_POLL=000", "QQ_IDLE_AUTOSAVE_POLL: '000' from the config file"),
                           ("QQ_IDLE_AUTOSAVE_DELAY=0001234567890",
                            "QQ_IDLE_AUTOSAVE_DELAY: '0001234567890' from the config file")):
            with self.subTest(line=line):
                with open(env["QQ_CONFIG"], "w") as fh:
                    fh.write(line + "\n")
                p = run(["bash", os.path.join(ENGINE, "idle-autosave.sh"), "--required-timeout"], env)
                self.assertEqual(p.returncode, 1)
                self.assertIn(want, unrooted(p.stderr))


class TestAShellConfigReadIsTheSameWithSigpipeIgnored(unittest.TestCase):
    """INVARIANTS.md: a-shell-read-of-the-config-file-is-the-same-with-sigpipe-ignored.

    A systemd unit, and a python or node parent that does not reset it, hand their children
    SIGPIPE ignored. A shell reader that stops before the parse feeding it has finished then makes
    that parse's `printf` report "write error: Broken pipe" on stderr, where with the default
    disposition it died unseen. `_qq_file_value` returned at its first match, so a refusal naming
    the config file was preceded by that line wherever a caller captured stderr (setup's
    `✗ idle-autosave:` line under the landing gate, 26 Nov 2026)."""

    FILLER_LINES = 400    # with FILLER, past the 64 KiB a pipe holds: the parse is still writing at the match
    FILLER = "0123456789abcdef" * 13

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.tmp, "home"))
        self.env = base_env(self.tmp)
        with open(self.env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_LOCK_WAIT=+7\n")
            for i in range(self.FILLER_LINES):
                fh.write(f"QQ_FILLER_{i:05d}={self.FILLER}\n")
            fh.write("QQ_XREF_MAX=9\nQQ_LOCK_WAIT=30\n")

    def _bash(self, script, disposition):
        return subprocess.run(
            ["bash", "-c", script, "_", os.path.join(ENGINE, "qq-config.sh")],
            capture_output=True, text=True, env=self.env, timeout=120,
            preexec_fn=lambda: signal.signal(signal.SIGPIPE, disposition))

    def _both(self, script):
        default = self._bash(script, signal.SIG_DFL)
        ignored = self._bash(script, signal.SIG_IGN)
        return ((default.returncode, default.stdout, unrooted(default.stderr)),
                (ignored.returncode, ignored.stdout, unrooted(ignored.stderr)))

    def test_the_instrument_shows_a_reader_that_stops_early(self):
        # the control: under the ignored arm, an early stop IS reported, so a clean arm below means
        # the reader did not stop early and not that this harness cannot see it
        stop = ('f(){ local i; for ((i=0;i<20000;i++)); do printf "%s\\n" 0123456789abcdef; done; }; '
                'IFS= read -r l < <(f); sleep 0.3')
        self.assertEqual(self._bash(stop, signal.SIG_DFL).stderr, "")
        self.assertIn("Broken pipe", self._bash(stop, signal.SIG_IGN).stderr)

    def test_every_reader_of_the_parse_is_driven_here(self):
        text = open(os.path.join(ENGINE, "qq-config.sh")).read()
        readers = set()
        for m in re.finditer(r"^(\w+)\(\) \{.*?^\}", text, re.M | re.S):
            if "< <(_qq_config_pairs" in m.group(0):
                readers.add(m.group(1))
        self.assertEqual(readers, {"_qq_file_value", "_qq_load_config"},
                         "a new reader of _qq_config_pairs needs its own arm in this class")
        for f in _shell_files():
            if f != "qq-config.sh":
                self.assertNotIn("_qq_config_pairs", open(os.path.join(ENGINE, f)).read(),
                                 f"{f} reads the parse itself; drive it here")

    def test_file_value_first_match_middle_and_absent(self):
        for key, want_rc, want_out in (("QQ_LOCK_WAIT", 0, "+7"), ("QQ_XREF_MAX", 0, "9"),
                                       ("QQ_FILLER_00200", 0, self.FILLER),
                                       ("QQ_NOT_SET_ANYWHERE", 1, "")):
            with self.subTest(key=key):
                default, ignored = self._both(f'. "$1"; _qq_file_value {key}')
                self.assertEqual(default, (want_rc, want_out, ""))
                self.assertEqual(ignored, default)

    def test_a_refusal_naming_the_file_is_one_line_either_way(self):
        default, ignored = self._both('. "$1"; _qq_int_key QQ_LOCK_WAIT 30')
        self.assertEqual(default[0], CONFIG_REFUSED_EXIT)
        self.assertEqual(len(default[2].splitlines()), 1, default[2])
        self.assertIn("from the config file", default[2])
        self.assertEqual(ignored, default)

    def test_the_hook_setup_asks_says_only_the_refusal(self):
        with open(self.env["QQ_CONFIG"], "w") as fh:
            fh.write("QQ_IDLE_AUTOSAVE_DELAY=3000s\n")
            for i in range(self.FILLER_LINES):
                fh.write(f"QQ_FILLER_{i:05d}={self.FILLER}\n")
        out = {}
        for name, disposition in (("default", signal.SIG_DFL), ("ignored", signal.SIG_IGN)):
            p = subprocess.run(["bash", os.path.join(ENGINE, "idle-autosave.sh"), "--required-timeout"],
                               stdin=subprocess.DEVNULL, capture_output=True, text=True, env=self.env,
                               timeout=120,
                               preexec_fn=lambda d=disposition: signal.signal(signal.SIGPIPE, d))
            out[name] = (p.returncode, p.stdout, unrooted(p.stderr))
        self.assertEqual(out["default"][0], 1)
        self.assertTrue(out["default"][2].startswith(
            "qq: config value refused: QQ_IDLE_AUTOSAVE_DELAY: '3000s' from the config file"), out["default"][2])
        self.assertEqual(len(out["default"][2].splitlines()), 1)
        self.assertEqual(out["ignored"], out["default"])


if __name__ == "__main__":
    unittest.main()
