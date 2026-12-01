-- Overrides of one Program (Story 5.1, FR-25): what each run proposed that the DM can
-- override (its Review Items), and her Overrides, each with original, value, reason, role,
-- time and direction. Append-only: UPDATE and DELETE are refused (AD-4, AD-14).

CREATE TABLE review_items (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    position INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('rag_status', 'risk_score', 'signal', 'cr_candidate')),
    target_id TEXT NOT NULL,
    item_json TEXT NOT NULL,
    PRIMARY KEY (run_id, position),
    UNIQUE (run_id, kind, target_id)
);

CREATE TABLE overrides (
    override_id INTEGER PRIMARY KEY,
    program_id TEXT NOT NULL,
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    week INTEGER NOT NULL CHECK (week >= 1),
    kind TEXT NOT NULL CHECK (kind IN ('rag_status', 'risk_score', 'signal', 'cr_candidate')),
    target_id TEXT NOT NULL,
    original TEXT NOT NULL,
    value TEXT NOT NULL,
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    role TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    direction TEXT NOT NULL
        CHECK (direction IN ('softening', 'hardening', 'unchanged', 'not_comparable')),
    override_json TEXT NOT NULL
);

CREATE INDEX overrides_by_run ON overrides (program_id, run_id);

CREATE TRIGGER review_items_no_update BEFORE UPDATE ON review_items
BEGIN SELECT RAISE(ABORT, 'state is append-only: review_items cannot be updated'); END;
CREATE TRIGGER review_items_no_delete BEFORE DELETE ON review_items
BEGIN SELECT RAISE(ABORT, 'state is append-only: review_items cannot be deleted'); END;

CREATE TRIGGER overrides_no_update BEFORE UPDATE ON overrides
BEGIN SELECT RAISE(ABORT, 'state is append-only: overrides cannot be updated'); END;
CREATE TRIGGER overrides_no_delete BEFORE DELETE ON overrides
BEGIN SELECT RAISE(ABORT, 'state is append-only: overrides cannot be deleted'); END;
