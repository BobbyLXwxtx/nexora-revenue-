-- Append-only decision authority, assumption, cycle, and self-healing backlog records.
-- Confidence and consensus are advisory inputs; this schema grants no execution authority.

CREATE TABLE decision_evaluations (
    decision_id UUID PRIMARY KEY,
    requester_id TEXT NOT NULL,
    action_key TEXT NOT NULL,
    target_environment TEXT NOT NULL,
    policy_version_id TEXT NOT NULL,
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    confidence_score SMALLINT NOT NULL CHECK (confidence_score BETWEEN 0 AND 100),
    risk_score SMALLINT NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
    impact_score SMALLINT NOT NULL CHECK (impact_score BETWEEN 0 AND 100),
    cost_score SMALLINT NOT NULL CHECK (cost_score BETWEEN 0 AND 100),
    policy_compliance_score SMALLINT NOT NULL CHECK (policy_compliance_score IN (0, 100)),
    recommendation TEXT NOT NULL,
    execute_allowed BOOLEAN NOT NULL,
    result_snapshot JSONB NOT NULL CHECK (jsonb_typeof(result_snapshot) = 'object'),
    request_snapshot JSONB NOT NULL CHECK (jsonb_typeof(request_snapshot) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX decision_evaluations_created_at_idx
    ON decision_evaluations (created_at DESC);
CREATE INDEX decision_evaluations_policy_version_idx
    ON decision_evaluations (policy_version_id, created_at DESC);

CREATE TABLE assumption_records (
    assumption_id UUID PRIMARY KEY,
    decision_id UUID NOT NULL REFERENCES decision_evaluations (decision_id),
    topic TEXT NOT NULL,
    scope TEXT NOT NULL CHECK (
        scope IN ('implementation_detail', 'ui_layout', 'test_fixture',
                  'documentation_format', 'nonproduction_tooling')
    ),
    reason TEXT NOT NULL,
    decision_text TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    confidence_score SMALLINT NOT NULL CHECK (confidence_score BETWEEN 0 AND 100),
    policy_version_id TEXT NOT NULL,
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX assumption_records_decision_idx ON assumption_records (decision_id);
CREATE INDEX assumption_records_topic_idx ON assumption_records (topic, created_at DESC);

CREATE TABLE autonomous_cycle_runs (
    cycle_id UUID PRIMARY KEY,
    trigger_source TEXT NOT NULL CHECK (trigger_source IN ('interval', 'event', 'manual_replay')),
    policy_version_id TEXT NOT NULL,
    started_at TIMESTAMPTZ NOT NULL,
    completed_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('completed', 'partial', 'failed')),
    observations_reviewed INTEGER NOT NULL CHECK (observations_reviewed >= 0),
    decisions_recorded INTEGER NOT NULL CHECK (decisions_recorded >= 0),
    work_items_ensured INTEGER NOT NULL CHECK (work_items_ensured >= 0),
    summary JSONB NOT NULL CHECK (jsonb_typeof(summary) = 'object'),
    CHECK (completed_at >= started_at)
);

CREATE TABLE engineering_work_items (
    work_item_id UUID PRIMARY KEY,
    dedupe_key TEXT NOT NULL UNIQUE,
    work_type TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    decision_id UUID REFERENCES decision_evaluations (decision_id),
    policy_version_id TEXT NOT NULL,
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    priority_score NUMERIC(7, 2) NOT NULL,
    confidence_score SMALLINT NOT NULL CHECK (confidence_score BETWEEN 0 AND 100),
    risk_score SMALLINT NOT NULL CHECK (risk_score BETWEEN 0 AND 100),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_work_items_priority_idx
    ON engineering_work_items (priority_score DESC, created_at ASC);

CREATE TABLE engineering_work_item_events (
    event_id UUID PRIMARY KEY,
    work_item_id UUID NOT NULL REFERENCES engineering_work_items (work_item_id),
    from_state TEXT NOT NULL,
    to_state TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    evidence_ref TEXT NOT NULL,
    policy_version_id TEXT NOT NULL,
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_work_item_events_item_idx
    ON engineering_work_item_events (work_item_id, created_at DESC);

CREATE TRIGGER decision_evaluations_no_update_delete
BEFORE UPDATE OR DELETE ON decision_evaluations
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER assumption_records_no_update_delete
BEFORE UPDATE OR DELETE ON assumption_records
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER autonomous_cycle_runs_no_update_delete
BEFORE UPDATE OR DELETE ON autonomous_cycle_runs
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_work_items_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_work_items
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_work_item_events_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_work_item_events
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE OR REPLACE FUNCTION reject_control_record_truncate() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION '% is append-only; TRUNCATE is forbidden', TG_TABLE_NAME;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER decision_evaluations_no_truncate
BEFORE TRUNCATE ON decision_evaluations
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

CREATE TRIGGER assumption_records_no_truncate
BEFORE TRUNCATE ON assumption_records
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

CREATE TRIGGER autonomous_cycle_runs_no_truncate
BEFORE TRUNCATE ON autonomous_cycle_runs
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

CREATE TRIGGER engineering_work_items_no_truncate
BEFORE TRUNCATE ON engineering_work_items
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

CREATE TRIGGER engineering_work_item_events_no_truncate
BEFORE TRUNCATE ON engineering_work_item_events
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

CREATE OR REPLACE FUNCTION validate_engineering_work_item_transition() RETURNS trigger AS $$
DECLARE
    v_current_state TEXT;
    v_expected_state TEXT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext(NEW.work_item_id::TEXT), 0);
    SELECT to_state
      INTO v_current_state
      FROM engineering_work_item_events
     WHERE work_item_id = NEW.work_item_id
     ORDER BY created_at DESC, event_id DESC
     LIMIT 1;
    IF NOT FOUND THEN
        v_current_state := 'queued';
    END IF;

    IF NEW.from_state <> v_current_state THEN
        RAISE EXCEPTION 'work item state conflict: expected %, got %',
            v_current_state, NEW.from_state;
    END IF;

    v_expected_state := CASE v_current_state
        WHEN 'queued' THEN CASE WHEN NEW.to_state IN ('triaged', 'blocked', 'rejected') THEN NEW.to_state END
        WHEN 'triaged' THEN CASE WHEN NEW.to_state IN ('approved', 'in_progress', 'blocked', 'rejected') THEN NEW.to_state END
        WHEN 'approved' THEN CASE WHEN NEW.to_state IN ('in_progress', 'blocked') THEN NEW.to_state END
        WHEN 'in_progress' THEN CASE WHEN NEW.to_state IN ('validating', 'blocked') THEN NEW.to_state END
        WHEN 'validating' THEN CASE WHEN NEW.to_state IN ('review', 'in_progress', 'rejected') THEN NEW.to_state END
        WHEN 'review' THEN CASE WHEN NEW.to_state IN ('merged', 'completed', 'in_progress', 'rejected') THEN NEW.to_state END
        WHEN 'merged' THEN CASE WHEN NEW.to_state IN ('completed', 'reverted') THEN NEW.to_state END
        WHEN 'blocked' THEN CASE WHEN NEW.to_state IN ('triaged', 'rejected') THEN NEW.to_state END
        ELSE NULL
    END;

    IF v_expected_state IS NULL THEN
        RAISE EXCEPTION 'invalid engineering work item transition: % -> %',
            v_current_state, NEW.to_state;
    END IF;

    IF NEW.to_state IN ('approved', 'merged', 'completed', 'reverted', 'rejected')
       AND NOT pg_has_role(session_user, 'nexora_engineering_approver', 'MEMBER') THEN
        RAISE EXCEPTION
            'engineering_work_item_final_transition_requires_independent_approver';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER engineering_work_item_transition_guard
BEFORE INSERT ON engineering_work_item_events
FOR EACH ROW EXECUTE FUNCTION validate_engineering_work_item_transition();


-- Durable engineering event inbox and append-only acknowledgement history.
CREATE TABLE engineering_observations (
    observation_id UUID PRIMARY KEY,
    dedupe_key TEXT NOT NULL UNIQUE,
    event_type TEXT NOT NULL CHECK (
        event_type IN (
            'engineering.story.created',
            'engineering.story.approved',
            'engineering.design.completed',
            'engineering.implementation.started',
            'engineering.pr.created',
            'engineering.code.reviewed',
            'engineering.test.completed',
            'engineering.security.scanned',
            'engineering.build.completed',
            'engineering.deployment.started',
            'engineering.deployment.completed',
            'engineering.incident.opened',
            'engineering.incident.closed'
        )
    ),
    source_ref TEXT NOT NULL,
    publisher_id TEXT NOT NULL,
    policy_version_id TEXT NOT NULL,
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_decision_runtime') THEN
        CREATE ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_engineering_approver') THEN
        CREATE ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
END
$decision_roles$;

ALTER ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE CREATE ON SCHEMA public FROM nexora_engineering_approver;
DO $decision_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_decision_runtime',
        current_database()
    );
END
$decision_connect$;
GRANT USAGE ON SCHEMA public TO nexora_decision_runtime;
GRANT SELECT, INSERT ON decision_evaluations, assumption_records,
    autonomous_cycle_runs, engineering_work_items, engineering_work_item_events,
    engineering_observations, engineering_observation_events
    TO nexora_decision_runtime;
GRANT SELECT, INSERT ON audit_events TO nexora_decision_runtime;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq TO nexora_decision_runtime;
REVOKE UPDATE, DELETE, TRUNCATE ON decision_evaluations, assumption_records,
    autonomous_cycle_runs, engineering_work_items, engineering_work_item_events,
    engineering_observations, engineering_observation_events,
    audit_events FROM nexora_decision_runtime;
),
    request_snapshot JSONB NOT NULL CHECK (jsonb_typeof(request_snapshot) = 'object'),
    assumptions_snapshot JSONB NOT NULL CHECK (jsonb_typeof(assumptions_snapshot) = 'array'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_observations_created_idx
    ON engineering_observations (created_at ASC, observation_id);

CREATE TABLE engineering_observation_events (
    event_id UUID PRIMARY KEY,
    observation_id UUID NOT NULL REFERENCES engineering_observations (observation_id),
    from_state TEXT NOT NULL,
    to_state TEXT NOT NULL CHECK (to_state IN ('pending', 'acknowledged', 'rejected')),
    decision_id UUID,
    actor_id TEXT NOT NULL,
    evidence_ref TEXT NOT NULL,
    policy_version_id TEXT NOT NULL,
    artifact_digest CHAR(64) NOT NULL CHECK (artifact_digest ~ '^[0-9a-f]{64}
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_decision_runtime') THEN
        CREATE ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_engineering_approver') THEN
        CREATE ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
END
$decision_roles$;

ALTER ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE CREATE ON SCHEMA public FROM nexora_engineering_approver;
DO $decision_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_decision_runtime',
        current_database()
    );
END
$decision_connect$;
GRANT USAGE ON SCHEMA public TO nexora_decision_runtime;
GRANT SELECT, INSERT ON decision_evaluations, assumption_records,
    autonomous_cycle_runs, engineering_work_items, engineering_work_item_events
    TO nexora_decision_runtime;
GRANT SELECT, INSERT ON audit_events TO nexora_decision_runtime;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq TO nexora_decision_runtime;
REVOKE UPDATE, DELETE, TRUNCATE ON decision_evaluations, assumption_records,
    autonomous_cycle_runs, engineering_work_items, engineering_work_item_events,
    audit_events FROM nexora_decision_runtime;
),
    created_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX engineering_observation_events_latest_idx
    ON engineering_observation_events (observation_id, created_at DESC, event_id DESC);

CREATE TRIGGER engineering_observations_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_observations
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_observation_events_no_update_delete
BEFORE UPDATE OR DELETE ON engineering_observation_events
FOR EACH ROW EXECUTE FUNCTION reject_control_record_mutation();

CREATE TRIGGER engineering_observations_no_truncate
BEFORE TRUNCATE ON engineering_observations
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

CREATE TRIGGER engineering_observation_events_no_truncate
BEFORE TRUNCATE ON engineering_observation_events
FOR EACH STATEMENT EXECUTE FUNCTION reject_control_record_truncate();

CREATE OR REPLACE FUNCTION validate_engineering_observation_transition() RETURNS trigger AS $
DECLARE
    v_current_state TEXT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext(NEW.observation_id::TEXT), 2);
    SELECT to_state
      INTO v_current_state
      FROM engineering_observation_events
     WHERE observation_id = NEW.observation_id
     ORDER BY created_at DESC, event_id DESC
     LIMIT 1;

    IF NOT FOUND THEN
        v_current_state := 'new';
    END IF;

    IF NEW.from_state <> v_current_state THEN
        RAISE EXCEPTION 'engineering observation state conflict: expected %, got %',
            v_current_state, NEW.from_state;
    END IF;

    IF NOT (
        (v_current_state = 'new' AND NEW.to_state = 'pending')
        OR (v_current_state = 'pending' AND NEW.to_state IN ('acknowledged', 'rejected'))
    ) THEN
        RAISE EXCEPTION 'invalid engineering observation transition: % -> %',
            v_current_state, NEW.to_state;
    END IF;

    IF NEW.to_state = 'pending' AND NEW.decision_id IS NOT NULL THEN
        RAISE EXCEPTION 'pending engineering observation cannot contain a decision ID';
    END IF;
    IF NEW.to_state = 'acknowledged' AND NEW.decision_id IS NULL THEN
        RAISE EXCEPTION 'acknowledged engineering observation requires a decision ID';
    END IF;
    RETURN NEW;
END;
$ LANGUAGE plpgsql;

CREATE TRIGGER engineering_observation_transition_guard
BEFORE INSERT ON engineering_observation_events
FOR EACH ROW EXECUTE FUNCTION validate_engineering_observation_transition();

DO $decision_roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_decision_runtime') THEN
        CREATE ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_engineering_approver') THEN
        CREATE ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
END
$decision_roles$;

ALTER ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE CREATE ON SCHEMA public FROM nexora_engineering_approver;
DO $decision_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_decision_runtime',
        current_database()
    );
END
$decision_connect$;
GRANT USAGE ON SCHEMA public TO nexora_decision_runtime;
GRANT SELECT, INSERT ON decision_evaluations, assumption_records,
    autonomous_cycle_runs, engineering_work_items, engineering_work_item_events
    TO nexora_decision_runtime;
GRANT SELECT, INSERT ON audit_events TO nexora_decision_runtime;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq TO nexora_decision_runtime;
REVOKE UPDATE, DELETE, TRUNCATE ON decision_evaluations, assumption_records,
    autonomous_cycle_runs, engineering_work_items, engineering_work_item_events,
    audit_events FROM nexora_decision_runtime;
