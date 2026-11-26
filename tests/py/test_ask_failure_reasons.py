# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Thomas Lakofski
"""Certification check for `asks-reason-names-only-what-it-observed`.

    qq ask's reason text and result never state a cause the code did not observe, and no
    single malformed config entry stops qq ask from starting.

This file holds the ladder half (the config half is `TestWholeNumberValueSpellings` in
`test_ask.py`). Each class is one reviewer probe of 7ec3e05, rebuilt on the stand-in
ladder of `test_ask_rung_ladder.py`, so the only seam observed is `httpdirect.urlopen`:

  * 7ec3e05-2 — "every rung failed" names every rung, including those that never certified;
  * 7ec3e05-3 — "(completion timeout is Ns)" only when a failure WAS a timeout, and an
    HTTPError is named as one, with its status;
  * 7ec3e05-7 — when a lower rung answers, which upper rung failed and how is carried in the
    result dict, survives --json, and is printed by render();
  * 7ec3e05-8 — a URL repeated in QQ_ASK_ENDPOINTS is probed and asked once.
"""
import json
import os
import sys
import unittest
import urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_ask_rung_ladder import (  # noqa: E402
    ANSWERS, HTTP_500, RAISES, _Ladder, _LadderCase, _Rung)
from quintessence import ask as ask_module  # noqa: E402
from quintessence.ask import render  # noqa: E402

TIMES_OUT = "times-out"              # the read timed out: socket.timeout is TimeoutError
CONNECT_TIMES_OUT = "connect-times-out"   # urllib wraps a connect timeout in URLError

A, B, C = "http://127.0.0.1:8090", "http://127.0.0.1:11435", "http://127.0.0.1:8095"
SUFFIX = f"completion timeout is {ask_module.COMPLETION_TIMEOUT}s"


class _TimingLadder(_Ladder):
    """The rung ladder, plus the two shapes a real completion timeout arrives in."""

    @staticmethod
    def _complete(rung):
        if rung.completion is TIMES_OUT:
            raise TimeoutError("The read operation timed out")
        if rung.completion is CONNECT_TIMES_OUT:
            raise urllib.error.URLError(TimeoutError("timed out"))
        return _Ladder._complete(rung)


class TestEveryRungFailedNamesEveryRung(_LadderCase):
    """7ec3e05-2: the reason says "every rung", so every configured rung is in it."""

    def test_a_rung_that_never_certified_is_named_beside_one_that_failed_to_complete(self):
        ladder = _Ladder(_Rung(A, certifies=False), _Rung(B, completion=HTTP_500))
        result = self.run_ask(ladder)
        self.assertTrue(result["degraded"])
        self.assertIn("every rung failed", result["answer"])
        self.assertIn(A, result["answer"],
                      "the rung that never certified is missing from 'every rung failed'")
        self.assertIn(f"{A} did not certify", result["answer"])
        self.assertIn(B, result["answer"])

    def test_the_rungs_are_named_in_ladder_order(self):
        ladder = _Ladder(_Rung(A, completion=HTTP_500), _Rung(B, certifies=False),
                         _Rung(C, completion=HTTP_500))
        answer = self.run_ask(ladder)["answer"]
        for url in (A, B, C):
            self.assertIn(url, answer)
        self.assertLess(answer.index(A), answer.index(B))
        self.assertLess(answer.index(B), answer.index(C))

    def test_the_result_carries_each_rung_and_its_stage(self):
        ladder = _Ladder(_Rung(A, certifies=False), _Rung(B, completion=HTTP_500))
        failures = self.run_ask(ladder).get("rung_failures")
        self.assertEqual([(f["endpoint"], f["stage"]) for f in failures or []],
                         [(A, "probe"), (B, "completion")])


class TestTheTimeoutSuffixOnlyForATimeout(_LadderCase):
    """7ec3e05-3: the timeout is quoted only when a failure was one."""

    def test_an_http_error_is_named_as_one_and_no_timeout_is_quoted(self):
        result = self.run_ask(_Ladder(_Rung(A, completion=HTTP_500)))
        self.assertIn("HTTPError 500", result["answer"])
        self.assertNotIn(SUFFIX, result["answer"],
                         "no failure was a timeout, so the timeout must not be quoted")

    def test_a_transport_error_that_is_not_a_timeout_quotes_no_timeout(self):
        result = self.run_ask(_Ladder(_Rung(A, completion=RAISES)))
        self.assertIn("URLError", result["answer"])
        self.assertNotIn(SUFFIX, result["answer"])

    def test_control_a_read_timeout_quotes_the_timeout(self):
        result = self.run_ask(_TimingLadder(_Rung(A, completion=TIMES_OUT)))
        self.assertIn("TimeoutError", result["answer"])
        self.assertIn(SUFFIX, result["answer"])

    def test_control_a_connect_timeout_wrapped_by_urllib_quotes_the_timeout(self):
        result = self.run_ask(_TimingLadder(_Rung(A, completion=CONNECT_TIMES_OUT)))
        self.assertIn("TimeoutError", result["answer"])
        self.assertIn(SUFFIX, result["answer"])

    def test_a_mixed_ladder_quotes_the_timeout_once(self):
        result = self.run_ask(_TimingLadder(_Rung(A, completion=TIMES_OUT),
                                            _Rung(B, completion=HTTP_500)))
        self.assertEqual(result["answer"].count(SUFFIX), 1)
        self.assertIn("HTTPError 500", result["answer"])


class TestAStepDownCarriesTheFailureAbove(_LadderCase):
    """7ec3e05-7: a lower rung answered — the result still says which rung failed, and how."""

    def test_the_result_names_the_rung_that_timed_out_and_how(self):
        result = self.run_ask(_TimingLadder(_Rung(A, completion=TIMES_OUT),
                                            _Rung(B, answer="from the second")))
        self.assertFalse(result["degraded"])
        self.assertEqual(result["endpoint"], B)
        failures = result.get("rung_failures")
        self.assertTrue(failures, "the upper rung's failure was thrown away")
        self.assertEqual(failures[0]["endpoint"], A)
        self.assertEqual(failures[0]["stage"], "completion")
        self.assertIn("TimeoutError", failures[0]["cause"])

    def test_the_failure_survives_json(self):
        result = self.run_ask(_Ladder(_Rung(A, completion=HTTP_500), _Rung(B)))
        back = json.loads(json.dumps(result))
        self.assertIn("HTTPError 500", back["rung_failures"][0]["cause"])

    def test_render_prints_the_failed_rung_and_its_cause(self):
        result = self.run_ask(_TimingLadder(_Rung(A, completion=TIMES_OUT), _Rung(B)))
        printed = render(result)
        line = [ln for ln in printed.splitlines() if ln.startswith("stepped past ")]
        self.assertEqual(len(line), 1, printed)
        self.assertIn(A, line[0])
        self.assertIn("TimeoutError", line[0])

    def test_a_rung_that_never_certified_is_carried_too(self):
        result = self.run_ask(_Ladder(_Rung(A, certifies=False), _Rung(B)))
        self.assertEqual([(f["endpoint"], f["stage"]) for f in result["rung_failures"]],
                         [(A, "probe")])
        self.assertIn(f"{A} did not certify", render(result))

    def test_control_a_top_rung_answer_carries_no_failure(self):
        result = self.run_ask(_Ladder(_Rung(A, completion=ANSWERS), _Rung(B)))
        self.assertFalse(result.get("rung_failures"))
        self.assertNotIn("stepped past", render(result))


class TestARepeatedEndpointIsAskedOnce(_LadderCase):
    """7ec3e05-8: `A,A` is one rung, not two attempts at the same server."""

    def test_a_repeated_url_is_probed_and_asked_once(self):
        ladder = _Ladder(_Rung(A, completion=HTTP_500), _Rung(B, completion=HTTP_500))
        result = self.run_ask(ladder, QQ_ASK_ENDPOINTS=f"{A},{A},{B},{A}")
        self.assertEqual(ladder.certified, [A, B])
        self.assertEqual(ladder.asked, [A, B])
        self.assertEqual(result["answer"].count(A), 1, result["answer"])

    def test_the_none_certified_count_counts_distinct_endpoints(self):
        ladder = _Ladder(_Rung(A, certifies=False))
        result = self.run_ask(ladder, QQ_ASK_ENDPOINTS=f"{A},{A}")
        self.assertEqual(ladder.certified, [A])
        self.assertNotIn("2 configured", result["answer"])


if __name__ == "__main__":
    unittest.main()
