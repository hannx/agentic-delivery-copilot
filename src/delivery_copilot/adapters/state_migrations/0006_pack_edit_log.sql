-- SteerCo Pack edit log of one Program (Story 5.6, FR-26, SM-7): one row per version of a run's
-- pack, numbered 1, 2, 3 in order (version 1 is the first draft, then one per conversational
-- edit), with a code-sanitised summary (never client text), the changed locations and the
-- warning kinds. It outlives the run's review/ folder. Append-only: UPDATE and DELETE are
-- refused (AD-4, AD-14).

CREATE TABLE pack_edit_log (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    version INTEGER NOT NULL CHECK (version >= 1),
    program_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    locations_json TEXT NOT NULL,
    warnings_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    entry_json TEXT NOT NULL,
    PRIMARY KEY (run_id, version)
);

CREATE TRIGGER pack_edit_log_no_update BEFORE UPDATE ON pack_edit_log
BEGIN SELECT RAISE(ABORT, 'state is append-only: pack_edit_log cannot be updated'); END;
CREATE TRIGGER pack_edit_log_no_delete BEFORE DELETE ON pack_edit_log
BEGIN SELECT RAISE(ABORT, 'state is append-only: pack_edit_log cannot be deleted'); END;
