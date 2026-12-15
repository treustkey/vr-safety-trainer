PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS learner (
    learner_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(learner_id)) > 0),
    display_name TEXT NOT NULL,
    position TEXT
);
CREATE TABLE IF NOT EXISTS instructor (
    instructor_id TEXT PRIMARY KEY NOT NULL,
    display_name TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scenario (
    scenario_id TEXT PRIMARY KEY NOT NULL,
    title TEXT NOT NULL,
    version INTEGER NOT NULL CHECK(version > 0),
    pass_score TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS step (
    step_id INTEGER PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenario,
    ordinal INTEGER NOT NULL CHECK(ordinal > 0),
    action TEXT NOT NULL,
    weight TEXT NOT NULL,
    deadline_s REAL NOT NULL CHECK(deadline_s > 0),
    critical INTEGER NOT NULL CHECK(critical IN (0,1)),
    UNIQUE(scenario_id, ordinal),
    UNIQUE(scenario_id, action)
);
CREATE TABLE IF NOT EXISTS assignment (
    assignment_id INTEGER PRIMARY KEY,
    learner_id TEXT NOT NULL REFERENCES learner,
    instructor_id TEXT NOT NULL REFERENCES instructor,
    scenario_id TEXT NOT NULL REFERENCES scenario,
    assigned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    origin_decision_id INTEGER UNIQUE REFERENCES learning_decision
);
CREATE TABLE IF NOT EXISTS session (
    session_id TEXT PRIMARY KEY NOT NULL,
    assignment_id INTEGER NOT NULL REFERENCES assignment,
    started_at TEXT,
    ended_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    status TEXT NOT NULL CHECK(status = 'completed')
);
CREATE TABLE IF NOT EXISTS event (
    event_id TEXT PRIMARY KEY NOT NULL,
    session_id TEXT NOT NULL REFERENCES session,
    ordinal INTEGER NOT NULL CHECK(ordinal > 0),
    action TEXT NOT NULL,
    t_s REAL NOT NULL CHECK(t_s >= 0),
    status TEXT NOT NULL CHECK(status IN ('ok','late','duplicate','unknown','out_of_order')),
    UNIQUE(session_id, ordinal)
);
CREATE TABLE IF NOT EXISTS result (
    session_id TEXT PRIMARY KEY NOT NULL REFERENCES session,
    score REAL NOT NULL CHECK(score BETWEEN 0 AND 100),
    passed INTEGER NOT NULL CHECK(passed IN (0,1)),
    recommendation TEXT NOT NULL,
    missing_json TEXT NOT NULL,
    critical_json TEXT NOT NULL,
    assessed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS attempt_review (
    review_id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES result,
    instructor_id TEXT NOT NULL REFERENCES instructor,
    reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    feedback TEXT NOT NULL CHECK(length(trim(feedback)) > 0)
);
CREATE TABLE IF NOT EXISTS learning_decision (
    decision_id INTEGER PRIMARY KEY,
    review_id INTEGER NOT NULL UNIQUE REFERENCES attempt_review,
    outcome TEXT NOT NULL CHECK(outcome IN ('complete','repeat','additional')),
    rationale TEXT NOT NULL CHECK(length(trim(rationale)) > 0),
    decided_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS session_by_assignment ON session(assignment_id);
CREATE INDEX IF NOT EXISTS review_by_session ON attempt_review(session_id);