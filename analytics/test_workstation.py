from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from assess import evaluate_session
from training_app import database, server

ROOT = Path(__file__).resolve().parents[1]
SCENARIO = json.loads((ROOT / "data/scenario.json").read_text(encoding="utf-8"))
GOOD = json.loads((ROOT / "data/session_good.json").read_text(encoding="utf-8"))
UNITY = json.loads((ROOT / "data/session_unity.json").read_text(encoding="utf-8"))


class FinalRulesTests(unittest.TestCase):
    def test_decimal_pass_threshold(self):
        scenario, journal = deepcopy(SCENARIO), deepcopy(GOOD)
        for step, weight in zip(scenario["steps"], ("0.03", "0.04", "0.08")):
            step["weight"] = Decimal(weight)
        journal["events"][0]["t_s"] = 6
        for threshold, passed in (("79.999", True), ("80", True), ("80.001", False)):
            with self.subTest(threshold=threshold):
                scenario["pass_score"] = Decimal(threshold)
                report = evaluate_session(scenario, journal)
                self.assertEqual((report["score"],report["passed"]),(80.0,passed))

    def test_blank_learner_id(self):
        for learner in ("", "  ", "\t", "\u00a0"):
            with self.subTest(learner=learner):
                with self.assertRaisesRegex(ValueError, "learner_id"):
                    evaluate_session(SCENARIO, dict(GOOD, learner_id=learner))


class WorkstationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.sqlite3"
        self.http = server(self.path, 0)
        self.addCleanup(self.http.server_close)
        self.worker = threading.Thread(target=self.http.serve_forever)
        self.worker.start()
        self.addCleanup(self.worker.join)
        self.addCleanup(self.http.shutdown)
        self.url = f"http://127.0.0.1:{self.http.server_port}"
        self.base = dict(learner_id=GOOD["learner_id"], display_name="Test trainee",
                         instructor_id="instructor-01", scenario_id=SCENARIO["scenario_id"])

    def call(self, path, data=None):
        request = Request(self.url + path, data=None if data is None else json.dumps(data).encode(),
                          headers={"Content-Type":"application/json"})
        with urlopen(request, timeout=5) as response:
            return json.load(response)

    def test_assign_unity_import_review_repeat_and_reopen(self):
        aid = self.call("/api/assign", self.base)["assignment_id"]
        ok = self.call("/api/submit", dict(assignment_id=aid,journal=GOOD))
        self.assertEqual((ok["score"],ok["passed"]),(100,True))
        bad = self.call("/api/submit", dict(assignment_id=aid,journal=UNITY))
        self.assertEqual((bad["score"],bad["passed"]),(0,False))
        result = self.call("/api/review", dict(session_id=UNITY["session_id"],
            instructor_id="instructor-01", feedback="Review late steps", rationale="Critical steps late",
            outcome="repeat"))
        current = self.call("/api/state")
        self.assertEqual(current["summary"],dict(sessions=2,passed=1,mean_score=50.0))
        self.assertEqual(len(current["events"]),6)
        self.assertEqual(current["reviews"][0]["next_assignment"], result["next_assignment"])
        with database(self.path) as db:
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            new = db.execute("SELECT learner_id,origin_decision_id FROM assignment WHERE assignment_id=?",
                             (result["next_assignment"],)).fetchone()
            self.assertEqual(tuple(new), (GOOD["learner_id"],result["decision_id"]))
            self.assertEqual(db.execute("SELECT count(*) FROM result").fetchone()[0], 2)

    def test_bad_input_and_rollback_on_duplicate_event(self):
        aid = self.call("/api/assign", self.base)["assignment_id"]
        for journal in (dict(GOOD, events={}), dict(GOOD, learner_id="wrong")):
            with self.assertRaises(HTTPError) as failure:
                self.call("/api/submit", dict(assignment_id=aid,journal=journal))
            self.assertEqual(failure.exception.code, 400)
        self.call("/api/submit", dict(assignment_id=aid,journal=GOOD))
        with self.assertRaises(HTTPError) as duplicate:
            self.call("/api/submit", dict(assignment_id=aid,journal=dict(GOOD,session_id="another")))
        self.assertEqual(duplicate.exception.code,409)
        current = self.call("/api/state")
        self.assertEqual(len(current["events"]),3)
        self.assertEqual([x["session_id"] for x in current["attempts"]],[GOOD["session_id"]])