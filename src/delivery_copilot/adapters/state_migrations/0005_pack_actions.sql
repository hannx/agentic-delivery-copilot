-- SteerCo Pack actions of one Program (Story 5.3, FR-18): the action list of a run's pack, in
-- order, recorded when the pack is finalised (Story 5.7). The next week's Pack writer reads the
-- list of the last final run as its previous actions. Append-only: UPDATE and DELETE are
-- refused (AD-4, AD-14).

CREATE TABLE pack_actions (
    run_id TEXT NOT NULL REFERENCES runs (run_id),
    position INTEGER NOT NULL CHECK (position >= 0),
    action_json TEXT NOT NULL,
    PRIMARY KEY (run_id, position)
);

CREATE TRIGGER pack_actions_no_update BEFORE UPDATE ON pack_actions
BEGIN SELECT RAISE(ABORT, 'state is append-only: pack_actions cannot be updated'); END;
CREATE TRIGGER pack_actions_no_delete BEFORE DELETE ON pack_actions
BEGIN SELECT RAISE(ABORT, 'state is append-only: pack_actions cannot be deleted'); END;
