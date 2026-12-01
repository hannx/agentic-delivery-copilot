-- Error Log of one Program (Story 3.2, AD-17): one row per failed check or reported error.
-- Entries are written while a run is going, before the run is recorded, so run_id has no
-- foreign key to runs. Append-only: UPDATE and DELETE are refused (AD-4, AD-14).

CREATE TABLE error_log (
    entry_id INTEGER PRIMARY KEY,
    program_id TEXT NOT NULL,
    run_id TEXT NOT NULL,
    error_type TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    entry_json TEXT NOT NULL
);

CREATE INDEX error_log_by_run ON error_log (program_id, run_id);

CREATE TRIGGER error_log_no_update BEFORE UPDATE ON error_log
BEGIN SELECT RAISE(ABORT, 'state is append-only: error_log cannot be updated'); END;
CREATE TRIGGER error_log_no_delete BEFORE DELETE ON error_log
BEGIN SELECT RAISE(ABORT, 'state is append-only: error_log cannot be deleted'); END;
