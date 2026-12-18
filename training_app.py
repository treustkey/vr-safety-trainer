"""Local training workstation. Run from the repository root: python training_app.py."""
import argparse
from contextlib import contextmanager
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3

from analytics.assess import evaluate_session

ROOT = Path(__file__).resolve().parent
APP = ROOT / "workstation"


def required(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name}: заполните поле")
    return value.strip()


@contextmanager
def database(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys = ON")
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with database(path) as db:
        db.executescript((APP / "schema.sql").read_text(encoding="utf-8"))
        scenario = json.loads((ROOT / "data/scenario.json").read_text(encoding="utf-8"),
                              parse_float=Decimal)
        db.execute("INSERT OR IGNORE INTO instructor VALUES (?,?)", ("instructor-01", "Дежурный инструктор"))
        db.execute("INSERT OR IGNORE INTO scenario VALUES (?,?,?,?)",
                   (scenario["scenario_id"], scenario["title"], 1, str(scenario["pass_score"])))
        for i, step in enumerate(scenario["steps"], 1):
            db.execute("""INSERT OR IGNORE INTO step
                (scenario_id,ordinal,action,weight,deadline_s,critical) VALUES (?,?,?,?,?,?)""",
                (scenario["scenario_id"], i, step["action"], str(step["weight"]),
                 float(step["deadline_s"]), int(step["critical"])))


def rows(db, sql, params=()):
    return [dict(row) for row in db.execute(sql, params)]


def state(db):
    return {
        "scenarios": rows(db, "SELECT * FROM scenario ORDER BY scenario_id"),
        "instructors": rows(db, "SELECT * FROM instructor ORDER BY instructor_id"),
        "assignments": rows(db, """SELECT a.*, l.display_name FROM assignment a
            JOIN learner l USING(learner_id) ORDER BY assignment_id DESC"""),
        "attempts": rows(db, """SELECT s.*, r.score, r.passed, r.recommendation,
            r.missing_json, r.critical_json, a.learner_id, a.scenario_id
            FROM session s JOIN result r USING(session_id)
            JOIN assignment a USING(assignment_id) ORDER BY s.rowid DESC"""),
        "events": rows(db, "SELECT * FROM event ORDER BY session_id, ordinal"),
        "reviews": rows(db, """SELECT ar.*, ld.outcome, ld.rationale, ld.decision_id,
            a.assignment_id AS next_assignment FROM attempt_review ar
            JOIN learning_decision ld USING(review_id)
            LEFT JOIN assignment a ON a.origin_decision_id = ld.decision_id ORDER BY review_id"""),
        "summary": dict(db.execute("""SELECT count(*) AS sessions,
            coalesce(sum(passed),0) AS passed, round(avg(score),2) AS mean_score FROM result""").fetchone()),
    }


def assignment(db, identifier):
    row = db.execute("SELECT * FROM assignment WHERE assignment_id=?", (identifier,)).fetchone()
    if row is None:
        raise ValueError("Назначение не найдено")
    return row


def assign(db, data):
    learner = required(data.get("learner_id"), "ID обучающегося")
    name = required(data.get("display_name"), "Имя обучающегося")
    instructor = required(data.get("instructor_id"), "Инструктор")
    scenario_id = required(data.get("scenario_id"), "Сценарий")
    db.execute("""INSERT INTO learner(learner_id,display_name) VALUES (?,?)
        ON CONFLICT(learner_id) DO UPDATE SET display_name = excluded.display_name""", (learner, name))
    insert = db.execute("""INSERT INTO assignment(learner_id,instructor_id,scenario_id)
                         VALUES (?,?,?)""", (learner, instructor, scenario_id))
    return {"assignment_id": insert.lastrowid}


def submit(db, data):
    current = assignment(db, data.get("assignment_id"))
    journal = data.get("journal")
    if not isinstance(journal, dict):
        raise ValueError("Журнал должен быть объектом JSON")
    sid = required(journal.get("session_id"), "session_id")
    journal = dict(journal, session_id=sid)
    if journal.get("learner_id") != current["learner_id"]:
        raise ValueError("learner_id в журнале не совпадает с назначением")
    scenario_id = current["scenario_id"]
    scenario = dict(db.execute("SELECT * FROM scenario WHERE scenario_id=?", (scenario_id,)).fetchone())
    scenario["pass_score"] = Decimal(scenario["pass_score"])
    scenario["steps"] = rows(db, "SELECT * FROM step WHERE scenario_id=? ORDER BY ordinal", (scenario_id,))
    for step in scenario["steps"]:
        step["critical"] = bool(step["critical"])
        step["weight"] = Decimal(step["weight"])
    report = evaluate_session(scenario, journal)
    db.execute("INSERT INTO session(session_id,assignment_id,status) VALUES (?,?,'completed')",
               (sid, current["assignment_id"]))
    db.execute("""INSERT INTO result(session_id,score,passed,recommendation,missing_json,critical_json)
        VALUES (?,?,?,?,?,?)""", (sid, report["score"], int(report["passed"]), report["recommendation"],
        json.dumps(report["missing"], ensure_ascii=False), json.dumps(report["critical_failed"], ensure_ascii=False)))
    db.executemany("INSERT INTO event VALUES (?,?,?,?,?,?)",
                   ((e["event_id"], sid, i, e["action"], e["t_s"], e["status"])
                    for i, e in enumerate(report["events"], 1)))
    return report


def review(db, data):
    selected_id = data.get("session_id")
    normalized_id = required(selected_id, "session_id")
    instructor = required(data.get("instructor_id"), "Инструктор")
    feedback = required(data.get("feedback"), "Обратная связь")
    rationale = required(data.get("rationale"), "Обоснование решения")
    outcome = data.get("outcome")
    if outcome not in ("complete", "repeat", "additional"):
        raise ValueError("Выберите решение")
    # Prefer the exact key sent by the interface for journals imported by older versions.
    original = db.execute("""SELECT a.*, s.session_id
        FROM assignment a JOIN session s USING(assignment_id)
        JOIN result r USING(session_id)
        WHERE s.session_id IN (?,?)
        ORDER BY s.session_id <> ? LIMIT 1""", (selected_id, normalized_id, selected_id)).fetchone()
    if original is None:
        raise ValueError("Оцененная попытка не найдена")
    review_id = db.execute("""INSERT INTO attempt_review(session_id,instructor_id,feedback)
        VALUES (?,?,?)""", (original["session_id"], instructor, feedback)).lastrowid
    decision_id = db.execute("INSERT INTO learning_decision(review_id,outcome,rationale) VALUES (?,?,?)",
                             (review_id, outcome, rationale)).lastrowid
    next_assignment = None
    if outcome == "repeat":
        next_assignment = db.execute("""INSERT INTO assignment
            (learner_id,instructor_id,scenario_id,origin_decision_id) VALUES (?,?,?,?)""",
            (original["learner_id"], instructor, original["scenario_id"], decision_id)).lastrowid
    return {"decision_id": decision_id, "next_assignment": next_assignment}


def server(path, port=8080):
    class Handler(BaseHTTPRequestHandler):
        def respond(self, status, contents, mime="application/json; charset=utf-8"):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(contents)))
            self.end_headers()
            self.wfile.write(contents)

        def send_json(self, status, data):
            self.respond(status, json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8"))

        def do_GET(self):
            if self.path == "/":
                self.respond(200, (APP / "index.html").read_bytes(), "text/html; charset=utf-8")
            elif self.path == "/api/state":
                with database(path) as db:
                    self.send_json(200, state(db))
            else:
                self.send_json(404, {"error": "Страница не найдена"})

        def do_POST(self):
            action = {"/api/assign": assign, "/api/submit": submit, "/api/review": review}.get(self.path)
            if action is None:
                self.send_json(404, {"error": "Операция не найдена"})
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1_000_000:
                    raise ValueError("Допустимый размер JSON: от 1 байта до 1 МБ")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Тело запроса должно быть объектом")
                with database(path) as db:
                    output = action(db, data)
                self.send_json(200, output)
            except (ValueError, UnicodeError) as exc:
                self.send_json(400, {"error": str(exc)})
            except sqlite3.IntegrityError:
                self.send_json(409, {"error": "Повторный идентификатор или нарушена связь данных"})

    initialize(path)
    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=ROOT / "results/training.sqlite3")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    with server(args.db, args.port) as http:
        print(f"http://127.0.0.1:{http.server_port}", flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
