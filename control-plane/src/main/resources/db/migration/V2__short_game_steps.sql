-- attempt_number remains the globally unique per-case reservation sequence.
-- step_attempt counts reservations for one action, including abandoned calls.
ALTER TABLE eval_attempt ADD COLUMN step_number INTEGER;
ALTER TABLE eval_attempt ADD COLUMN step_attempt INTEGER;
ALTER TABLE eval_attempt ADD COLUMN committed_step INTEGER;
CREATE UNIQUE INDEX uq_step_attempt ON eval_attempt (run_id, case_id, step_number, step_attempt);
CREATE UNIQUE INDEX uq_committed_step ON eval_attempt (run_id, case_id, committed_step);
