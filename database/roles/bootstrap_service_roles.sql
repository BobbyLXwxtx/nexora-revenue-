-- DBA-only bootstrap for service database identities.
-- Execute after all schema migrations, using a dedicated database administrator.
-- Roles are NOLOGIN groups. Bind separate secret-managed login principals to each role.
-- Never grant these roles to the migration owner or to one another.

DO $roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_twilio_intake') THEN
        CREATE ROLE nexora_twilio_intake NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_crm_api') THEN
        CREATE ROLE nexora_crm_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_email_draft_runtime') THEN
        CREATE ROLE nexora_email_draft_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_readonly_analyst') THEN
        CREATE ROLE nexora_readonly_analyst NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_decision_runtime') THEN
        CREATE ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_event_ingress') THEN
        CREATE ROLE nexora_event_ingress NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_engineering_approver') THEN
        CREATE ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
END
$roles$;

ALTER ROLE nexora_twilio_intake NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_crm_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_email_draft_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_readonly_analyst NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_decision_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_event_ingress NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_engineering_approver NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM nexora_engineering_approver;
REVOKE CREATE ON SCHEMA public FROM nexora_engineering_approver;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
DO $database_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_twilio_intake, nexora_crm_api, '
        || 'nexora_email_draft_runtime, nexora_readonly_analyst, nexora_decision_runtime, '
        || 'nexora_event_ingress',
        current_database()
    );
END
$database_connect$;
GRANT USAGE ON SCHEMA public TO
    nexora_twilio_intake,
    nexora_crm_api,
    nexora_email_draft_runtime,
    nexora_readonly_analyst,
    nexora_decision_runtime,
    nexora_event_ingress;

-- Twilio can insert immutable inbound records and inspect only its idempotency key.
GRANT SELECT (lead_id, source_system, source_event_id, request_fingerprint)
    ON crm_leads TO nexora_twilio_intake;
GRANT INSERT (lead_id, source_system, source_event_id, source_channel,
              caller_e164_ciphertext, dialed_number_ciphertext,
              enquiry_text_ciphertext, request_fingerprint, classification, provenance)
    ON crm_leads TO nexora_twilio_intake;
GRANT INSERT ON crm_follow_up_tasks, crm_lead_events, twilio_call_events
    TO nexora_twilio_intake;

-- CRM staff API can read operational CRM data and update only governed lifecycle fields.
GRANT SELECT ON crm_leads, crm_follow_up_tasks, crm_lead_events TO nexora_crm_api;
GRANT UPDATE (status, owner_id, version) ON crm_leads TO nexora_crm_api;
GRANT INSERT ON crm_lead_events TO nexora_crm_api;

-- Outlook runtime reads approved policy/template/consent facts and owns only draft outbox.
GRANT SELECT (lead_id, owner_id) ON crm_leads TO nexora_email_draft_runtime;
GRANT SELECT ON approved_email_templates, policy_versions, policy_version_activations,
    approval_decisions, email_consent_records, email_consent_revocations,
    email_suppression_records, email_draft_outbox
    TO nexora_email_draft_runtime;
GRANT INSERT (idempotency_key, request_fingerprint, template_id, template_version,
              recipient_email_ciphertext, recipient_email_hmac, consent_id,
              purpose, lead_id, requested_by)
    ON email_draft_outbox TO nexora_email_draft_runtime;
GRANT INSERT ON email_draft_events TO nexora_email_draft_runtime;
GRANT UPDATE (status, graph_message_id, updated_at)
    ON email_draft_outbox TO nexora_email_draft_runtime;

-- Analysts receive summary/reporting reads only; no personal detail table access.
GRANT SELECT (lead_id, status, owner_id, contact_permission_status, version,
              created_at, last_verified_at)
    ON crm_leads TO nexora_readonly_analyst;
GRANT SELECT ON crm_follow_up_tasks TO nexora_readonly_analyst;

-- Each service appends to and verifies the shared tamper-evident audit chain.
GRANT SELECT, INSERT ON audit_events TO
    nexora_twilio_intake, nexora_crm_api, nexora_email_draft_runtime;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq TO
    nexora_twilio_intake, nexora_crm_api, nexora_email_draft_runtime;

-- Decision runtime can append decision, assumption, cycle, work-item and audit records only.
GRANT SELECT, INSERT ON decision_evaluations, assumption_records,
    autonomous_cycle_runs, engineering_work_items, engineering_work_item_events,
    engineering_observations, engineering_observation_events
    TO nexora_decision_runtime;
GRANT SELECT ON engineering_external_event_receipts TO nexora_decision_runtime;
GRANT SELECT, INSERT ON engineering_external_receipt_events
    TO nexora_decision_runtime;
GRANT SELECT, INSERT ON audit_events TO nexora_decision_runtime;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq
    TO nexora_decision_runtime;
GRANT SELECT, INSERT ON engineering_external_event_receipts, audit_events
    TO nexora_event_ingress;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq
    TO nexora_event_ingress;

-- No service identity may mutate governance decisions or authority records.
REVOKE ALL ON policy_artifacts, policy_versions, approval_decisions,
    governance_change_proposals, policy_version_activations,
    governance_authority_grants, governance_authority_revocations,
    workflow_definitions, workflow_instances, workflow_transition_events,
    execution_requests, execution_results
    FROM nexora_twilio_intake, nexora_crm_api,
         nexora_email_draft_runtime, nexora_readonly_analyst, nexora_decision_runtime, nexora_event_ingress;

-- Outlook draft runtime may retrieve active policies and approval evidence; no governance writes.
GRANT SELECT ON policy_versions, policy_version_activations, approval_decisions
    TO nexora_email_draft_runtime;

-- Decision runtime may read only active-policy lookup columns; never policy content or metadata.
GRANT SELECT (policy_version_id, artifact_id, expires_at) ON policy_versions
    TO nexora_decision_runtime;
GRANT SELECT (artifact_id, artifact_type, artifact_key) ON policy_artifacts
    TO nexora_decision_runtime;
GRANT SELECT (activation_id, policy_version_id, effective_at, created_at)
    ON policy_version_activations TO nexora_decision_runtime;

-- Service roles are not owners and cannot create schema objects or administer roles.
REVOKE CREATE ON SCHEMA public FROM
    nexora_twilio_intake, nexora_crm_api,
    nexora_email_draft_runtime, nexora_readonly_analyst, nexora_decision_runtime,
    nexora_event_ingress;
