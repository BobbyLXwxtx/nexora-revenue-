-- Add append-only protection for versioned governance and decision records.
-- This supplements, but does not replace, restricted database roles and external retention.
BEGIN;

CREATE OR REPLACE FUNCTION reject_control_record_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; create a new version or event', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER policy_versions_no_update_delete
BEFORE UPDATE OR DELETE ON policy_versions
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER workflow_definitions_no_update_delete
BEFORE UPDATE OR DELETE ON workflow_definitions
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER approval_decisions_no_update_delete
BEFORE UPDATE OR DELETE ON approval_decisions
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER workflow_transition_events_no_update_delete
BEFORE UPDATE OR DELETE ON workflow_transition_events
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER execution_results_no_update_delete
BEFORE UPDATE OR DELETE ON execution_results
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

COMMIT;
