-- Justified numbers of a run's SteerCo Pack (Story 5.7, FR-27): one row per number the DM
-- justified, with the pack value, the source value (NULL when no fact is of its kind), the DM's
-- reason and role, and the time, like an Override. Append-only: UPDATE and DELETE are refused
-- (AD-4, AD-14).

CREATE TABLE number_justifications (
    justification_id INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    program_id TEXT NOT NULL,
    location TEXT NOT NULL,
    pack_value TEXT NOT NULL,
    source_value TEXT,
    reason TEXT NOT NULL CHECK (trim(reason) <> ''),
    role TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    justification_json TEXT NOT NULL
);

CREATE TRIGGER number_justifications_no_update BEFORE UPDATE ON number_justifications
BEGIN SELECT RAISE(ABORT, 'state is append-only: number_justifications cannot be updated'); END;
CREATE TRIGGER number_justifications_no_delete BEFORE DELETE ON number_justifications
BEGIN SELECT RAISE(ABORT, 'state is append-only: number_justifications cannot be deleted'); END;
