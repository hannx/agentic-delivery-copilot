-- Follow-up Runs of one Program (Story 6.2, FR-10): the DM's question on a recorded run, the
-- gated answer, and the facts its query tools registered, each new to the run. A Follow-up is
-- attached to its Weekly Run (in review or final) and names its own folder under the run
-- folder. Append-only: UPDATE and DELETE are refused (AD-4, AD-14).

CREATE TABLE followups (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    followup_id TEXT NOT NULL,
    program_id TEXT NOT NULL,
    asked_at TEXT NOT NULL,
    run_status TEXT NOT NULL CHECK (run_status IN ('review', 'final')),
    folder TEXT NOT NULL,
    question TEXT NOT NULL CHECK (length(trim(question)) > 0),
    status TEXT NOT NULL,
    followup_json TEXT NOT NULL,
    PRIMARY KEY (run_id, followup_id)
);

CREATE TABLE followup_facts (
    run_id TEXT NOT NULL,
    followup_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    fact_id TEXT NOT NULL,
    value TEXT NOT NULL,
    unit TEXT NOT NULL,
    currency TEXT,
    fact_json TEXT NOT NULL,
    PRIMARY KEY (run_id, followup_id, position),
    UNIQUE (run_id, fact_id),
    FOREIGN KEY (run_id, followup_id) REFERENCES followups (run_id, followup_id)
);

CREATE TRIGGER followups_no_update BEFORE UPDATE ON followups
BEGIN SELECT RAISE(ABORT, 'state is append-only: followups cannot be updated'); END;
CREATE TRIGGER followups_no_delete BEFORE DELETE ON followups
BEGIN SELECT RAISE(ABORT, 'state is append-only: followups cannot be deleted'); END;

CREATE TRIGGER followup_facts_no_update BEFORE UPDATE ON followup_facts
BEGIN SELECT RAISE(ABORT, 'state is append-only: followup_facts cannot be updated'); END;
CREATE TRIGGER followup_facts_no_delete BEFORE DELETE ON followup_facts
BEGIN SELECT RAISE(ABORT, 'state is append-only: followup_facts cannot be deleted'); END;
