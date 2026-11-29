-- Harden the mock execution record lifecycle.
-- Request identity/payload are immutable after creation; only status may advance.
CREATE OR REPLACE FUNCTION guard_execution_request_update() RETURNS trigger AS $$
BEGIN
    IF NEW.execution_request_id <> OLD.execution_request_id
       OR NEW.idempotency_key <> OLD.idempotency_key
       OR NEW.action_key <> OLD.action_key
       OR NEW.requested_by <> OLD.requested_by
       OR NEW.workflow_instance_id <> OLD.workflow_instance_id
       OR NEW.approval_id IS DISTINCT FROM OLD.approval_id
       OR NEW.request_payload <> OLD.request_payload
       OR NEW.created_at <> OLD.created_at THEN
        RAISE EXCEPTION 'execution_request_identity_and_payload_are_immutable';
    END IF;
    IF NEW.status <> OLD.status AND NOT (
        OLD.status = 'pending'
        AND NEW.status IN ('blocked', 'simulated', 'completed', 'failed',
                           'reconciliation_required')
    ) THEN
        RAISE EXCEPTION 'invalid_execution_status_transition';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER execution_requests_guard_update
BEFORE UPDATE ON execution_requests
FOR EACH ROW EXECUTE FUNCTION guard_execution_request_update();

CREATE OR REPLACE FUNCTION reject_execution_result_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'execution_results is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER execution_results_no_update_delete
BEFORE UPDATE OR DELETE ON execution_results
FOR EACH ROW EXECUTE FUNCTION reject_execution_result_mutation();

CREATE INDEX idx_execution_approval ON execution_requests (approval_id);
