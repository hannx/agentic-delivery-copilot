-- State of one Program (Story 2.9): completed runs, their Signals and facts, finalisations.
-- Append-only: every table refuses UPDATE and DELETE (AD-4, AD-14).

CREATE TABLE runs (
    run_id TEXT PRIMARY KEY,
    program_id TEXT NOT NULL,
    week INTEGER NOT NULL CHECK (week >= 1),
    previous_run_id TEXT REFERENCES runs (run_id),
    record_json TEXT NOT NULL
);

CREATE TABLE run_signals (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    position INTEGER NOT NULL,
    signal_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('new', 'ongoing', 'closed')),
    signal_json TEXT NOT NULL,
    PRIMARY KEY (run_id, position),
    UNIQUE (run_id, signal_id)
);

CREATE TABLE run_facts (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    position INTEGER NOT NULL,
    fact_id TEXT NOT NULL,
    value TEXT NOT NULL,
    unit TEXT NOT NULL,
    currency TEXT,
    fact_json TEXT NOT NULL,
    PRIMARY KEY (run_id, fact_id),
    UNIQUE (run_id, position)
);

CREATE TABLE finalisations (
    run_id TEXT NOT NULL UNIQUE REFERENCES runs (run_id),
    program_id TEXT NOT NULL,
    week INTEGER NOT NULL,
    finalised_at TEXT NOT NULL,
    UNIQUE (program_id, week)
);

CREATE TRIGGER runs_no_update BEFORE UPDATE ON runs
BEGIN SELECT RAISE(ABORT, 'state is append-only: runs cannot be updated'); END;
CREATE TRIGGER runs_no_delete BEFORE DELETE ON runs
BEGIN SELECT RAISE(ABORT, 'state is append-only: runs cannot be deleted'); END;

CREATE TRIGGER run_signals_no_update BEFORE UPDATE ON run_signals
BEGIN SELECT RAISE(ABORT, 'state is append-only: run_signals cannot be updated'); END;
CREATE TRIGGER run_signals_no_delete BEFORE DELETE ON run_signals
BEGIN SELECT RAISE(ABORT, 'state is append-only: run_signals cannot be deleted'); END;

CREATE TRIGGER run_facts_no_update BEFORE UPDATE ON run_facts
BEGIN SELECT RAISE(ABORT, 'state is append-only: run_facts cannot be updated'); END;
CREATE TRIGGER run_facts_no_delete BEFORE DELETE ON run_facts
BEGIN SELECT RAISE(ABORT, 'state is append-only: run_facts cannot be deleted'); END;

CREATE TRIGGER finalisations_no_update BEFORE UPDATE ON finalisations
BEGIN SELECT RAISE(ABORT, 'state is append-only: finalisations cannot be updated'); END;
CREATE TRIGGER finalisations_no_delete BEFORE DELETE ON finalisations
BEGIN SELECT RAISE(ABORT, 'state is append-only: finalisations cannot be deleted'); END;
