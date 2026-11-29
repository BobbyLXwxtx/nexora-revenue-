-- Email templates require both an activated policy version and a separate template approval.
CREATE OR REPLACE FUNCTION guard_approved_email_template() RETURNS trigger AS $$
DECLARE
    v_approval approval_decisions%ROWTYPE;
    v_activation policy_version_activations%ROWTYPE;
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

    SELECT * INTO v_activation
      FROM policy_version_activations
     WHERE policy_version_id = NEW.policy_version_id
       AND effective_at <= now();
    IF NOT FOUND THEN
        RAISE EXCEPTION 'email_template_policy_version_not_activated';
    END IF;

    SELECT * INTO v_policy
      FROM policy_versions
     WHERE policy_version_id = NEW.policy_version_id
       AND (expires_at IS NULL OR expires_at > now());
    IF NOT FOUND THEN
        RAISE EXCEPTION 'email_template_policy_version_expired';
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
