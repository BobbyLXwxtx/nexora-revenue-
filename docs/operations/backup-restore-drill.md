# PostgreSQL backup and restore runbook

Status: planned procedure; no production database or backup system exists.

## Design requirements
- Enable encrypted automated backups and point-in-time recovery using the approved managed database service.
- Keep backup storage, encryption keys and administrative access separate from application runtime identities.
- Set retention only after business, privacy and legal requirements are approved.
- Document data residency, subprocessors, access logging, deletion exceptions and expiry.
- Back up database configuration, migration ledger and required operational metadata.
- Protect audit evidence separately with independently administered immutable retention.
- Never treat a database snapshot alone as proof that encryption keys can be recovered.

## Restore drill
1. Open an approved change record and use an isolated non-production restore target.
2. Select a known backup and record its timestamp, database version and recovery point.
3. Restore using a separately authorized DBA identity; do not expose the restored database publicly.
4. Verify schema migration checksums and expected migration head.
5. Verify row counts and integrity for synthetic test data; validate foreign keys, unique constraints, indexes and append-only triggers.
6. Verify service-role grants and runtime login identity checks using synthetic principals.
7. Verify encryption-key availability by decrypting approved synthetic fixtures only; never print plaintext.
8. Verify audit-chain integrity and compare external immutable audit evidence.
9. Run unit, integration and API authorization smoke tests.
10. Record measured recovery time and recovery point, deviations, approvals and corrective actions.
11. Destroy the temporary restore environment through the approved secure disposal process.

## Acceptance criteria
The drill passes only if the restored database matches the selected recovery point; migrations and integrity constraints verify; application principals retain only their approved permissions; encryption keys are recoverable and synthetic ciphertext decrypts; audit evidence verifies; service smoke tests pass; and measured RTO/RPO meet formally approved business objectives.

## Before production
Business leadership must approve RTO/RPO, retention, backup frequency, legal hold and deletion policy. Operations must assign an owner and schedule recurring restore drills. No backup, restore, or recovery capability is claimed to be provisioned or tested by the current repository CI.
