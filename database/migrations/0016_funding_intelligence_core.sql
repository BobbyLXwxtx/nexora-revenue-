-- NEXORA Funding Intelligence Core (FIC)
-- PostgreSQL is the canonical business data store. Composio is the only external
-- integration/execution bus. No provider credentials or document bytes are stored here.
-- Apply through the ordered migration runner; do not run manually against production.

CREATE TABLE organizations (
    organization_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 240),
    organization_type TEXT NOT NULL CHECK (organization_type IN (
        'for_profit', 'nonprofit', 'municipality', 'health_authority', 'university',
        'indigenous_government', 'economic_development', 'education', 'other'
    )),
    industry TEXT,
    province TEXT NOT NULL DEFAULT 'Alberta',
    country TEXT NOT NULL DEFAULT 'Canada',
    employee_count INTEGER CHECK (employee_count IS NULL OR employee_count >= 0),
    annual_revenue_cad NUMERIC(18,2) CHECK (
        annual_revenue_cad IS NULL OR annual_revenue_cad >= 0
    ),
    website_url TEXT,
    -- Ciphertext-only storage slots. Do not write plaintext until the application encryption
    -- and key-management adapter is implemented and independently tested.
    contact_name_ciphertext BYTEA,
    contact_email_ciphertext BYTEA,
    contact_email_hmac CHAR(64),
    contact_phone_ciphertext BYTEA,
    status TEXT NOT NULL DEFAULT 'prospect' CHECK (
        status IN ('prospect', 'active', 'paused', 'closed')
    ),
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX organizations_contact_email_hmac_uq
    ON organizations (contact_email_hmac)
    WHERE contact_email_hmac IS NOT NULL;
CREATE INDEX organizations_status_idx ON organizations (status, created_at DESC);
CREATE INDEX organizations_province_type_idx
    ON organizations (province, organization_type);

CREATE TABLE funding_profiles (
    funding_profile_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL UNIQUE REFERENCES organizations(organization_id),
    sectors TEXT[] NOT NULL DEFAULT '{}',
    focus_areas TEXT[] NOT NULL DEFAULT '{}',
    funding_targets JSONB NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(funding_targets) = 'array'),
    grant_preferences JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(grant_preferences) = 'object'),
    procurement_preferences JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(procurement_preferences) = 'object'),
    preferred_jurisdictions TEXT[] NOT NULL DEFAULT '{}',
    risk_tolerance TEXT NOT NULL DEFAULT 'moderate' CHECK (
        risk_tolerance IN ('low', 'moderate', 'high')
    ),
    capacity_score SMALLINT CHECK (
        capacity_score IS NULL OR capacity_score BETWEEN 0 AND 100
    ),
    capacity_evidence TEXT,
    profile_version BIGINT NOT NULL DEFAULT 1 CHECK (profile_version > 0),
    reviewed_at TIMESTAMPTZ,
    updated_by TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE opportunities (
    opportunity_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_provider TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_external_id TEXT,
    source_url TEXT,
    application_url TEXT,
    opportunity_type TEXT NOT NULL CHECK (opportunity_type IN (
        'grant', 'contribution', 'tax_credit', 'loan', 'incentive',
        'procurement', 'tender', 'rfp', 'other'
    )),
    title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 500),
    funder TEXT,
    amount_min_cad NUMERIC(18,2) CHECK (amount_min_cad IS NULL OR amount_min_cad >= 0),
    amount_max_cad NUMERIC(18,2) CHECK (amount_max_cad IS NULL OR amount_max_cad >= 0),
    currency CHAR(3) NOT NULL DEFAULT 'CAD',
    deadline DATE,
    published_at DATE,
    jurisdiction TEXT,
    provinces TEXT[] NOT NULL DEFAULT '{}',
    sectors TEXT[] NOT NULL DEFAULT '{}',
    summary TEXT,
    eligibility JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(eligibility) = 'object'),
    requirements JSONB NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(requirements) = 'array'),
    status TEXT NOT NULL DEFAULT 'unverified' CHECK (
        status IN ('unverified', 'open', 'closing_soon', 'closed', 'paused', 'archived')
    ),
    verification_status TEXT NOT NULL DEFAULT 'unverified' CHECK (
        verification_status IN ('unverified', 'source_checked', 'human_verified')
    ),
    source_checked_at TIMESTAMPTZ,
    verified_by TEXT,
    source_fingerprint CHAR(64),
    first_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (amount_min_cad IS NULL OR amount_max_cad IS NULL OR amount_max_cad >= amount_min_cad),
    CHECK (
        status NOT IN ('open', 'closing_soon') OR (
            verification_status IN ('source_checked', 'human_verified')
            AND source_url IS NOT NULL
            AND source_url ~* '^https://'
            AND length(trim(source_url)) > 0
            AND source_checked_at IS NOT NULL
        )
    ),
    CHECK (
        verification_status <> 'human_verified' OR (
            source_url IS NOT NULL
            AND length(trim(source_url)) > 0
            AND source_checked_at IS NOT NULL
            AND verified_by IS NOT NULL
            AND length(trim(verified_by)) > 0
        )
    )
);

CREATE UNIQUE INDEX opportunities_source_identity_uq
    ON opportunities (source_provider, source_external_id)
    WHERE source_external_id IS NOT NULL;
CREATE INDEX opportunities_status_deadline_idx
    ON opportunities (status, deadline NULLS LAST);
CREATE INDEX opportunities_type_sector_idx
    ON opportunities (opportunity_type, sectors);
CREATE INDEX opportunities_source_verified_idx
    ON opportunities (verification_status, source_checked_at DESC);

CREATE TABLE opportunity_scores (
    opportunity_score_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(organization_id),
    funding_profile_id UUID NOT NULL REFERENCES funding_profiles(funding_profile_id),
    opportunity_id UUID NOT NULL REFERENCES opportunities(opportunity_id),
    profile_version BIGINT NOT NULL CHECK (profile_version > 0),
    fit_score NUMERIC(5,2) NOT NULL CHECK (fit_score BETWEEN 0 AND 100),
    win_probability NUMERIC(5,2) CHECK (
        win_probability IS NULL OR win_probability BETWEEN 0 AND 100
    ),
    probability_model_version TEXT,
    probability_validated_at TIMESTAMPTZ,
    effort_score NUMERIC(5,2) CHECK (effort_score IS NULL OR effort_score BETWEEN 0 AND 100),
    competition_score NUMERIC(5,2) CHECK (
        competition_score IS NULL OR competition_score BETWEEN 0 AND 100
    ),
    strategic_score NUMERIC(5,2) CHECK (
        strategic_score IS NULL OR strategic_score BETWEEN 0 AND 100
    ),
    confidence TEXT NOT NULL DEFAULT 'low' CHECK (confidence IN ('low', 'medium', 'high')),
    priority TEXT NOT NULL DEFAULT 'normal' CHECK (
        priority IN ('low', 'normal', 'high', 'critical')
    ),
    score_version TEXT NOT NULL,
    explanation TEXT NOT NULL,
    evidence_refs JSONB NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(evidence_refs) = 'array'),
    missing_information JSONB NOT NULL DEFAULT '[]'::jsonb
        CHECK (jsonb_typeof(missing_information) = 'array'),
    scored_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        win_probability IS NULL
        OR (probability_model_version IS NOT NULL AND probability_validated_at IS NOT NULL)
    ),
    UNIQUE (funding_profile_id, opportunity_id, profile_version, score_version)
);
CREATE INDEX opportunity_scores_org_priority_idx
    ON opportunity_scores (organization_id, priority, fit_score DESC);
CREATE INDEX opportunity_scores_opportunity_idx
    ON opportunity_scores (opportunity_id, scored_at DESC);

CREATE TABLE funding_pipeline (
    pipeline_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(organization_id),
    opportunity_id UUID NOT NULL REFERENCES opportunities(opportunity_id),
    opportunity_score_id UUID REFERENCES opportunity_scores(opportunity_score_id),
    stage TEXT NOT NULL DEFAULT 'discovered' CHECK (stage IN (
        'discovered', 'qualified', 'analyzing', 'preparing', 'drafting',
        'review', 'ready', 'submitted', 'under_review', 'approved',
        'rejected', 'funded', 'withdrawn', 'closed'
    )),
    estimated_value_cad NUMERIC(18,2) CHECK (
        estimated_value_cad IS NULL OR estimated_value_cad >= 0
    ),
    success_probability NUMERIC(5,2) CHECK (
        success_probability IS NULL OR success_probability BETWEEN 0 AND 100
    ),
    probability_model_version TEXT,
    probability_validated_at TIMESTAMPTZ,
    owner_id TEXT,
    next_action TEXT,
    next_action_date DATE,
    priority TEXT NOT NULL DEFAULT 'normal' CHECK (
        priority IN ('low', 'normal', 'high', 'critical')
    ),
    status_notes TEXT,
    decision_date DATE,
    created_from TEXT NOT NULL DEFAULT 'manual' CHECK (
        created_from IN ('manual', 'agent', 'import')
    ),
    version BIGINT NOT NULL DEFAULT 1 CHECK (version > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (
        success_probability IS NULL
        OR (probability_model_version IS NOT NULL AND probability_validated_at IS NOT NULL)
    ),
    UNIQUE (organization_id, opportunity_id),
    UNIQUE (pipeline_id, organization_id, opportunity_id)
);
CREATE INDEX funding_pipeline_stage_priority_idx
    ON funding_pipeline (stage, priority, next_action_date);
CREATE INDEX funding_pipeline_org_idx
    ON funding_pipeline (organization_id, updated_at DESC);
CREATE INDEX funding_pipeline_owner_idx
    ON funding_pipeline (owner_id, stage);

CREATE TABLE applications (
    application_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_id UUID NOT NULL,
    organization_id UUID NOT NULL,
    opportunity_id UUID NOT NULL,
    requested_amount_cad NUMERIC(18,2) CHECK (
        requested_amount_cad IS NULL OR requested_amount_cad >= 0
    ),
    application_status TEXT NOT NULL DEFAULT 'not_started' CHECK (
        application_status IN (
            'not_started', 'drafting', 'internal_review', 'client_review',
            'ready', 'submitted', 'under_review', 'approved', 'rejected', 'withdrawn'
        )
    ),
    generated_by_ai BOOLEAN NOT NULL DEFAULT false,
    human_reviewed BOOLEAN NOT NULL DEFAULT false,
    human_reviewed_by TEXT,
    human_reviewed_at TIMESTAMPTZ,
    submission_approved BOOLEAN NOT NULL DEFAULT false,
    submission_approval_id UUID REFERENCES approval_decisions(approval_id),
    submission_approved_by TEXT,
    submission_approved_at TIMESTAMPTZ,
    submission_reference TEXT,
    submitted_at TIMESTAMPTZ,
    decision_at TIMESTAMPTZ,
    version BIGINT NOT NULL DEFAULT 1 CHECK (version > 0),
    notes TEXT,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (pipeline_id, organization_id, opportunity_id)
        REFERENCES funding_pipeline (pipeline_id, organization_id, opportunity_id),
    CHECK (
        NOT human_reviewed
        OR (human_reviewed_by IS NOT NULL AND human_reviewed_at IS NOT NULL)
    ),
    CHECK (
        NOT submission_approved
        OR (
            human_reviewed
            AND human_reviewed_by IS NOT NULL
            AND human_reviewed_at IS NOT NULL
            AND submission_approval_id IS NOT NULL
            AND submission_approved_by IS NOT NULL
            AND submission_approved_at IS NOT NULL
        )
    ),
    CHECK (
        application_status <> 'submitted'
        OR (
            submission_approved
            AND submitted_at IS NOT NULL
            AND submission_reference IS NOT NULL
        )
    ),
    UNIQUE (application_id, organization_id)
);
CREATE INDEX applications_pipeline_status_idx
    ON applications (pipeline_id, application_status, updated_at DESC);

CREATE TABLE documents (
    document_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID,
    organization_id UUID NOT NULL REFERENCES organizations(organization_id),
    storage_provider TEXT NOT NULL CHECK (storage_provider IN (
        'google_drive', 'onedrive', 'sharepoint', 'dropbox', 'notion', 'other'
    )),
    external_file_id TEXT NOT NULL,
    document_type TEXT NOT NULL,
    file_name TEXT,
    mime_type TEXT,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    review_status TEXT NOT NULL DEFAULT 'requested' CHECK (
        review_status IN ('requested', 'received', 'needs_review', 'approved', 'rejected', 'expired')
    ),
    verified_at TIMESTAMPTZ,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (application_id, organization_id)
        REFERENCES applications (application_id, organization_id),
    UNIQUE (storage_provider, external_file_id, organization_id)
);
CREATE INDEX documents_application_idx ON documents (application_id, review_status);

CREATE TABLE tasks (
    task_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_id UUID REFERENCES funding_pipeline(pipeline_id),
    application_id UUID REFERENCES applications(application_id),
    organization_id UUID REFERENCES organizations(organization_id),
    agent_name TEXT,
    owner_id TEXT,
    title TEXT NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 300),
    description TEXT,
    status TEXT NOT NULL DEFAULT 'open' CHECK (
        status IN ('open', 'in_progress', 'blocked', 'review', 'completed', 'cancelled')
    ),
    priority TEXT NOT NULL DEFAULT 'normal' CHECK (
        priority IN ('low', 'normal', 'high', 'critical')
    ),
    due_date DATE,
    completed_at TIMESTAMPTZ,
    approval_required BOOLEAN NOT NULL DEFAULT false,
    approval_id UUID REFERENCES approval_decisions(approval_id),
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (NOT approval_required OR approval_id IS NOT NULL)
);
CREATE INDEX tasks_queue_idx ON tasks (status, priority, due_date);
CREATE INDEX tasks_pipeline_idx ON tasks (pipeline_id, status);

CREATE TABLE composio_connections (
    composio_connection_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID REFERENCES organizations(organization_id),
    composio_user_id TEXT NOT NULL,
    toolkit_slug TEXT NOT NULL,
    connected_account_id TEXT NOT NULL UNIQUE,
    auth_config_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'active', 'expired', 'inactive', 'revoked', 'error')
    ),
    granted_scopes TEXT[] NOT NULL DEFAULT '{}',
    connected_by TEXT NOT NULL,
    connected_at TIMESTAMPTZ,
    last_checked_at TIMESTAMPTZ,
    last_error_code TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX composio_connections_org_toolkit_idx
    ON composio_connections (organization_id, toolkit_slug, status);
CREATE INDEX composio_connections_user_idx
    ON composio_connections (composio_user_id, status);

CREATE TABLE agent_runs (
    agent_run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_instance_id UUID REFERENCES workflow_instances(workflow_instance_id),
    execution_request_id UUID REFERENCES execution_requests(execution_request_id),
    organization_id UUID REFERENCES organizations(organization_id),
    entity_type TEXT,
    entity_id UUID,
    agent_name TEXT NOT NULL,
    action TEXT NOT NULL,
    composio_connection_id UUID REFERENCES composio_connections(composio_connection_id),
    composio_tool_slug TEXT,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled', 'needs_approval')
    ),
    input_summary TEXT,
    output_summary TEXT,
    error_code TEXT,
    retry_count SMALLINT NOT NULL DEFAULT 0 CHECK (retry_count >= 0),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (completed_at IS NULL OR started_at IS NOT NULL),
    UNIQUE (execution_request_id)
);
CREATE INDEX agent_runs_org_status_idx ON agent_runs (organization_id, status, created_at DESC);

CREATE TABLE communications (
    communication_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline_id UUID REFERENCES funding_pipeline(pipeline_id),
    application_id UUID REFERENCES applications(application_id),
    organization_id UUID REFERENCES organizations(organization_id),
    composio_connection_id UUID REFERENCES composio_connections(composio_connection_id),
    toolkit_slug TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound')),
    communication_type TEXT NOT NULL CHECK (
        communication_type IN ('email', 'calendar', 'meeting', 'chat', 'notification', 'other')
    ),
    subject_ciphertext BYTEA,
    external_message_id TEXT,
    external_thread_id TEXT,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (
        status IN ('draft', 'pending_approval', 'sent', 'received', 'failed')
    ),
    approval_id UUID REFERENCES approval_decisions(approval_id),
    redacted_summary TEXT,
    occurred_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (status <> 'sent' OR direction = 'outbound'),
    CHECK (status <> 'sent' OR approval_id IS NOT NULL)
);
CREATE UNIQUE INDEX communications_external_message_uq
    ON communications (toolkit_slug, external_message_id)
    WHERE external_message_id IS NOT NULL;
CREATE INDEX communications_pipeline_idx
    ON communications (pipeline_id, occurred_at DESC);

CREATE TABLE awards (
    award_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    application_id UUID NOT NULL,
    organization_id UUID NOT NULL,
    approved_amount_cad NUMERIC(18,2) NOT NULL CHECK (approved_amount_cad >= 0),
    currency CHAR(3) NOT NULL DEFAULT 'CAD',
    award_date DATE,
    start_date DATE,
    end_date DATE,
    status TEXT NOT NULL DEFAULT 'conditional' CHECK (
        status IN ('conditional', 'accepted', 'active', 'completed', 'cancelled', 'clawed_back')
    ),
    award_reference TEXT,
    conditions_summary TEXT,
    verified_source_url TEXT,
    verified_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (application_id, organization_id)
        REFERENCES applications (application_id, organization_id),
    UNIQUE (award_id, organization_id),
    CHECK (end_date IS NULL OR start_date IS NULL OR end_date >= start_date)
);
CREATE INDEX awards_org_status_idx ON awards (organization_id, status, award_date DESC);

CREATE TABLE payments (
    payment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    award_id UUID NOT NULL,
    organization_id UUID NOT NULL,
    amount_cad NUMERIC(18,2) NOT NULL CHECK (amount_cad >= 0),
    currency CHAR(3) NOT NULL DEFAULT 'CAD',
    expected_date DATE,
    received_date DATE,
    status TEXT NOT NULL DEFAULT 'expected' CHECK (
        status IN ('expected', 'requested', 'received', 'delayed', 'withheld', 'reconciled')
    ),
    external_reference TEXT,
    reconciliation_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (award_id, organization_id)
        REFERENCES awards (award_id, organization_id),
    CHECK (status NOT IN ('received', 'reconciled') OR received_date IS NOT NULL)
);
CREATE INDEX payments_award_idx ON payments (award_id, status, expected_date);

CREATE TABLE activity_log (
    activity_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    audit_event_id UUID REFERENCES audit_events(audit_event_id),
    idempotency_key TEXT,
    source_system TEXT NOT NULL CHECK (
        source_system IN ('nexora', 'composio', 'human', 'system')
    ),
    actor_type TEXT NOT NULL CHECK (actor_type IN ('user', 'agent', 'system', 'composio')),
    actor_id TEXT,
    organization_id UUID REFERENCES organizations(organization_id),
    event_type TEXT NOT NULL,
    entity_type TEXT,
    entity_id UUID,
    correlation_id TEXT,
    summary TEXT NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb
        CHECK (jsonb_typeof(metadata) = 'object'),
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX activity_log_idempotency_uq
    ON activity_log (source_system, idempotency_key)
    WHERE idempotency_key IS NOT NULL;
CREATE INDEX activity_log_org_time_idx
    ON activity_log (organization_id, occurred_at DESC);
CREATE INDEX activity_log_entity_idx
    ON activity_log (entity_type, entity_id, occurred_at DESC);

CREATE OR REPLACE FUNCTION reject_funding_activity_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'activity_log is append-only';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER activity_log_no_update_or_delete
BEFORE UPDATE OR DELETE ON activity_log
FOR EACH ROW EXECUTE FUNCTION reject_funding_activity_mutation();

COMMENT ON TABLE composio_connections IS
    'References Composio connected accounts only. Never store provider OAuth/API credentials or tokens.';
COMMENT ON TABLE documents IS
    'Metadata and provider file IDs only. File bytes and access URLs are fetched through the connected provider and not stored here.';
COMMENT ON TABLE activity_log IS
    'Append-only domain activity ledger. Store redacted metadata and link to the tamper-evident audit_events chain.';
COMMENT ON COLUMN opportunity_scores.win_probability IS
    'Null until a validated, calibrated model and probability_model_version/probability_validated_at exist; never copy fit_score.';
COMMENT ON COLUMN funding_pipeline.success_probability IS
    'Null until validated model evidence exists; this is not the same as the opportunity fit score.';
