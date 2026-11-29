-- Runtime may reserve a draft but must not create a pre-completed outbox row.
ALTER TABLE email_draft_outbox
    ALTER COLUMN status SET DEFAULT 'pending';
