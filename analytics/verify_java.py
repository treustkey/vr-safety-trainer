"""Check both implementations against the same scoring and ID examples."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
from decimal import Decimal
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from analytics.assess import evaluate_session


def verify(java):
    base = ROOT / "java-analytics/build"
    runner = [java, "-cp", "{}{}{}".format(base, ";" if sys.platform == "win32" else ":",
              base / "gson-2.13.2.jar"), "training.Main"]
    data = ROOT / "data"
    initial = json.loads((data / "scenario.json").read_text(encoding="utf-8"))
    good = json.loads((data / "session_good.json").read_text(encoding="utf-8"))
    with TemporaryDirectory() as temp:
        location = Path(temp)
        for label, file in [("good","good"),("late","late"),("unity","unity")]:
            log = data / f"session_{file}.json"
            output = location / "result.json"
            subprocess.run([*runner, str(data/"scenario.json"), str(log), str(output)],
                           check=True, capture_output=True)
            expected = evaluate_session(initial, json.loads(log.read_text(encoding="utf-8")))
            assert json.loads(output.read_text(encoding="utf-8")) == expected, label
            print(f"{label}: {expected['score']} / {expected['passed']}")
        for step, weight in zip(initial["steps"], [0.03, 0.04, 0.08]):
            step["weight"] = weight
        good["events"][0]["t_s"] = 6
        scenario, log, out = (location / f"{f}.json" for f in ("scenario","log","result"))
        log.write_text(json.dumps(good), encoding="utf-8")
        for threshold, passed in [(79.999,True),(80,True),(80.001,False)]:
            initial["pass_score"] = threshold
            raw = json.dumps(initial)
            scenario.write_text(raw, encoding="utf-8")
            subprocess.run([*runner,str(scenario),str(log),str(out)],check=True,capture_output=True)
            expected = evaluate_session(json.loads(raw,parse_float=Decimal),good)
            assert (expected["score"],expected["passed"]) == (80.0,passed)
            assert json.loads(out.read_text(encoding="utf-8")) == expected
            print(f"threshold {threshold}: {expected['score']} / {passed}")
        for blank in ("","  ","\u00a0"):
            invalid = dict(good,learner_id=blank)
            log.write_text(json.dumps(invalid),encoding="utf-8")
            output = subprocess.run([*runner,str(scenario),str(log),str(out)],capture_output=True,text=True)
            assert output.returncode == 2 and "learner_id" in output.stderr
            try:
                evaluate_session(initial,invalid)
            except ValueError as exc:
                assert "learner_id" in str(exc)
            else:
                raise AssertionError("Python accepted blank learner_id")
        print("Blank learner IDs rejected by both implementations")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    verify(parser.parse_args().java)