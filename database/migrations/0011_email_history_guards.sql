-- Tighten approval binding and prevent deletion/truncation of email execution history.
CREATE OR REPLACE FUNCTION guard_approved_email_template() RETURNS trigger AS $$
DECLARE
    v_approval approval_decisions%ROWTYPE;
    v_policy policy_versions%ROWTYPE;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        RAISE EXCEPTION 'approved_email_templates_are_immutable';
    END IF;

    SELECT * INTO v_approval
      FROM approval_decisions
     WHERE approval_id = NEW.approval_id
       AND subject_type = 'email_template'
       AND subject_id = NEW.template_id::text
       AND policy_version_id = NEW.policy_version_id
       AND decision = 'approved';
    IF NOT FOUND THEN
        RAISE EXCEPTION 'approved_email_template_approval_required';
    END IF;

    SELECT * INTO v_policy
      FROM policy_versions
     WHERE policy_version_id = NEW.policy_version_id
       AND status = 'approved'
       AND effective_at IS NOT NULL
       AND effective_at <= now()
       AND (expires_at IS NULL OR expires_at > now());
    IF NOT FOUND THEN
        RAISE EXCEPTION 'approved_email_template_policy_not_active';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER approved_email_templates_no_truncate
BEFORE TRUNCATE ON approved_email_templates
FOR EACH STATEMENT EXECUTE FUNCTION reject_email_history_mutation();

CREATE TRIGGER email_draft_outbox_no_delete
BEFORE DELETE ON email_draft_outbox
FOR EACH ROW EXECUTE FUNCTION reject_email_history_mutation();

CREATE TRIGGER email_draft_outbox_no_truncate
BEFORE TRUNCATE ON email_draft_outbox
FOR EACH STATEMENT EXECUTE FUNCTION reject_email_history_mutation();
