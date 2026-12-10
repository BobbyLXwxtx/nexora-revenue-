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
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_funding_runtime') THEN
        CREATE ROLE nexora_funding_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_composio_executor') THEN
        CREATE ROLE nexora_composio_executor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexora_composio_webhook') THEN
        CREATE ROLE nexora_composio_webhook NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
    END IF;
END
$roles$;

ALTER ROLE nexora_twilio_intake NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_crm_api NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_email_draft_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_readonly_analyst NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_funding_runtime NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_composio_executor NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;
ALTER ROLE nexora_composio_webhook NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM PUBLIC;
DO $database_connect$
BEGIN
    EXECUTE format(
        'GRANT CONNECT ON DATABASE %I TO nexora_twilio_intake, nexora_crm_api, '
        || 'nexora_email_draft_runtime, nexora_readonly_analyst, '
        || 'nexora_funding_runtime, nexora_composio_executor, '
        || 'nexora_composio_webhook',
        current_database()
    );
END
$database_connect$;
GRANT USAGE ON SCHEMA public TO
    nexora_twilio_intake,
    nexora_crm_api,
    nexora_email_draft_runtime,
    nexora_readonly_analyst,
    nexora_funding_runtime,
    nexora_composio_executor,
    nexora_composio_webhook;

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

-- No service identity may mutate governance decisions or authority records.
REVOKE ALL ON policy_artifacts, policy_versions, approval_decisions,
    governance_change_proposals, policy_version_activations,
    governance_authority_grants, governance_authority_revocations,
    workflow_definitions, workflow_instances, workflow_transition_events,
    execution_requests, execution_results
    FROM nexora_twilio_intake, nexora_crm_api,
         nexora_email_draft_runtime, nexora_readonly_analyst;

-- Service roles are not owners and cannot create schema objects or administer roles.
REVOKE CREATE ON SCHEMA public FROM
    nexora_twilio_intake, nexora_crm_api,
    nexora_email_draft_runtime, nexora_readonly_analyst;


-- Signed webhook ingress inserts only a minimal verified event envelope.
GRANT SELECT, INSERT ON composio_webhook_events TO nexora_composio_webhook;
GRANT INSERT ON activity_log TO nexora_composio_webhook;
GRANT SELECT, INSERT ON audit_events TO nexora_composio_webhook;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq
    TO nexora_composio_webhook;

-- Funding Intelligence runtime owns business CRUD but cannot delete records,
-- modify approvals, or execute external actions directly.
GRANT SELECT, INSERT, UPDATE ON
    organizations, funding_profiles, opportunities, opportunity_scores,
    funding_pipeline, applications, documents, tasks, composio_connections,
    agent_runs, communications, awards, payments
    TO nexora_funding_runtime;
GRANT SELECT, INSERT ON activity_log TO nexora_funding_runtime;
GRANT SELECT ON composio_webhook_events TO nexora_funding_runtime;
GRANT UPDATE (status, processed_at, last_error_code) ON composio_webhook_events TO nexora_funding_runtime;
GRANT SELECT, INSERT ON audit_events TO nexora_funding_runtime;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq
    TO nexora_funding_runtime;
GRANT SELECT ON workflow_definitions, workflow_instances, workflow_transition_events,
    approval_decisions, governance_authority_grants, governance_authority_revocations,
    policy_versions, policy_version_activations
    TO nexora_funding_runtime;

-- The isolated Composio executor may execute only previously approved,
-- policy-allowlisted requests. It cannot create or alter approvals/policies.
GRANT SELECT ON organizations, composio_connections, workflow_definitions,
    workflow_instances, approval_decisions, governance_authority_grants,
    governance_authority_revocations, policy_versions, policy_version_activations
    TO nexora_composio_executor;
GRANT SELECT, INSERT ON execution_requests TO nexora_composio_executor;
GRANT UPDATE (status, composio_connection_id, composio_tool_slug, arguments_sha256,
              attempted_at, completed_at, last_error_code)
    ON execution_requests TO nexora_composio_executor;
GRANT SELECT, INSERT ON execution_results TO nexora_composio_executor;
GRANT SELECT, INSERT ON agent_runs TO nexora_composio_executor;
GRANT UPDATE (status, output_summary, error_code, completed_at, retry_count)
    ON agent_runs TO nexora_composio_executor;
GRANT SELECT, INSERT ON activity_log, audit_events TO nexora_composio_executor;
GRANT USAGE, SELECT ON SEQUENCE audit_events_chain_position_seq
    TO nexora_composio_executor;

-- No runtime can delete funding records or mutate the append-only activity ledger.
REVOKE DELETE, TRUNCATE ON
    organizations, funding_profiles, opportunities, opportunity_scores,
    funding_pipeline, applications, documents, tasks, composio_connections,
    agent_runs, communications, awards, payments, activity_log
    FROM nexora_funding_runtime, nexora_composio_executor;
REVOKE UPDATE, DELETE, TRUNCATE ON activity_log
    FROM nexora_funding_runtime, nexora_composio_executor;

-- No integration runtime can alter approvals, policy versions, workflow definitions,
-- workflow instances, governance authority, or immutable audit/event history.
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON
    policy_artifacts, policy_versions, approval_decisions,
    governance_change_proposals, policy_version_activations,
    governance_authority_grants, governance_authority_revocations,
    workflow_definitions, workflow_instances, workflow_transition_events,
    execution_requests, execution_results
    FROM nexora_funding_runtime, nexora_composio_executor;
-- Re-apply only the narrow executor writes granted above.
GRANT SELECT, INSERT ON execution_requests TO nexora_composio_executor;
GRANT UPDATE (status, composio_connection_id, composio_tool_slug, arguments_sha256,
              attempted_at, completed_at, last_error_code)
    ON execution_requests TO nexora_composio_executor;
GRANT SELECT, INSERT ON execution_results TO nexora_composio_executor;

REVOKE CREATE ON SCHEMA public FROM
    nexora_funding_runtime, nexora_composio_executor, nexora_composio_webhook;
