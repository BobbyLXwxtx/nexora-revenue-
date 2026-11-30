"""Negative privilege checks for the committed PostgreSQL service roles."""

from __future__ import annotations

import os

import pytest

DSN = os.environ.get("DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="DATABASE_URL is required")


def test_service_roles_are_non_login_and_non_admin() -> None:
    import psycopg

    expected = {
        "nexora_twilio_intake",
        "nexora_crm_api",
        "nexora_email_draft_runtime",
        "nexora_readonly_analyst",
        "nexora_decision_runtime",
        "nexora_event_ingress",
    }
    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole
                  FROM pg_roles
                 WHERE rolname = ANY(%s)
                """,
                (list(expected),),
            )
            rows = {row[0]: row[1:] for row in cursor.fetchall()}
            assert set(rows) == expected
            assert all(flags == (False, False, False, False) for flags in rows.values())


def test_service_roles_have_only_their_documented_table_privileges() -> None:
    import psycopg

    checks = {
        "nexora_twilio_intake": {
            ("crm_leads", "INSERT"): False,
            ("crm_leads", "SELECT"): False,
            ("crm_leads", "UPDATE"): False,
            ("crm_follow_up_tasks", "INSERT"): True,
            ("crm_lead_events", "INSERT"): True,
            ("audit_events", "INSERT"): True,
            ("policy_versions", "SELECT"): False,
            ("approval_decisions", "INSERT"): False,
        },
        "nexora_crm_api": {
            ("crm_leads", "SELECT"): True,
            ("crm_leads", "UPDATE"): False,
            ("crm_leads", "INSERT"): False,
            ("email_consent_records", "SELECT"): False,
            ("email_consent_records", "INSERT"): False,
            ("audit_events", "INSERT"): True,
            ("policy_versions", "UPDATE"): False,
        },
        "nexora_email_draft_runtime": {
            ("approved_email_templates", "SELECT"): True,
            ("policy_versions", "SELECT"): True,
            ("policy_version_activations", "SELECT"): True,
            ("approval_decisions", "SELECT"): True,
            ("policy_versions", "INSERT"): False,
            ("policy_versions", "UPDATE"): False,
            ("policy_version_activations", "INSERT"): False,
            ("approval_decisions", "INSERT"): False,
            ("email_consent_records", "SELECT"): True,
            ("email_draft_outbox", "SELECT"): True,
            ("email_draft_outbox", "INSERT"): False,
            ("email_draft_outbox", "UPDATE"): False,
            ("email_draft_outbox", "DELETE"): False,
            ("email_consent_records", "INSERT"): False,
            ("email_suppression_records", "INSERT"): False,
            ("crm_leads", "SELECT"): False,
            ("audit_events", "INSERT"): True,
        },
        "nexora_readonly_analyst": {
            ("crm_leads", "SELECT"): False,
            ("crm_leads", "UPDATE"): False,
            ("crm_follow_up_tasks", "SELECT"): True,
            ("audit_events", "INSERT"): False,
        },
        "nexora_event_ingress": {
            ("engineering_external_event_receipts", "SELECT"): True,
            ("engineering_external_event_receipts", "INSERT"): True,
            ("audit_events", "INSERT"): True,
            ("engineering_observations", "SELECT"): False,
            ("decision_evaluations", "SELECT"): False,
            ("crm_leads", "SELECT"): False,
            ("crm_leads", "INSERT"): False,
        },
        "nexora_decision_runtime": {
            ("policy_versions", "SELECT"): False,
            ("policy_version_activations", "SELECT"): False,
            ("policy_versions", "INSERT"): False,
            ("policy_versions", "UPDATE"): False,
            ("policy_version_activations", "INSERT"): False,
            ("policy_version_activations", "UPDATE"): False,
            ("decision_evaluations", "SELECT"): True,
            ("decision_evaluations", "INSERT"): True,
            ("assumption_records", "INSERT"): True,
            ("autonomous_cycle_runs", "INSERT"): True,
            ("engineering_work_items", "INSERT"): True,
            ("engineering_work_item_events", "INSERT"): True,
            ("engineering_observations", "SELECT"): True,
            ("engineering_observations", "INSERT"): True,
            ("engineering_observation_events", "SELECT"): True,
            ("engineering_observation_events", "INSERT"): True,
            ("audit_events", "INSERT"): True,
            ("crm_leads", "SELECT"): False,
            ("crm_leads", "UPDATE"): False,
        },
    }
    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            for role, privileges in checks.items():
                for (table, privilege), expected in privileges.items():
                    cursor.execute(
                        "SELECT has_table_privilege(%s, %s, %s)",
                        (role, table, privilege),
                    )
                    assert cursor.fetchone()[0] is expected, (
                        f"{role} unexpected {privilege} on {table}"
                    )
            allowed_policy_columns = [
                ("nexora_decision_runtime", "policy_artifacts", "artifact_id"),
                ("nexora_decision_runtime", "policy_artifacts", "artifact_type"),
                ("nexora_decision_runtime", "policy_artifacts", "artifact_key"),
                ("nexora_decision_runtime", "policy_versions", "policy_version_id"),
                ("nexora_decision_runtime", "policy_versions", "artifact_id"),
                ("nexora_decision_runtime", "policy_versions", "expires_at"),
                ("nexora_decision_runtime", "policy_version_activations", "activation_id"),
                ("nexora_decision_runtime", "policy_version_activations", "policy_version_id"),
                ("nexora_decision_runtime", "policy_version_activations", "effective_at"),
                ("nexora_decision_runtime", "policy_version_activations", "created_at"),
            ]
            for role, table, column in allowed_policy_columns:
                cursor.execute(
                    "SELECT has_column_privilege(%s, %s, %s, 'SELECT')",
                    (role, table, column),
                )
                assert cursor.fetchone()[0] is True
            cursor.execute(
                "SELECT has_column_privilege('nexora_decision_runtime', "
                "'policy_artifacts', 'owner_id', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_column_privilege('nexora_decision_runtime', "
                "'policy_artifacts', 'classification', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_column_privilege('nexora_event_ingress', "
                "'policy_artifacts', 'artifact_key', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_column_privilege('nexora_decision_runtime', "
                "'policy_versions', 'content', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_column_privilege('nexora_decision_runtime', "
                "'policy_versions', 'checksum_sha256', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_column_privilege('nexora_decision_runtime', "
                "'policy_version_activations', 'proposal_id', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_column_privilege('nexora_decision_runtime', "
                "'policy_version_activations', 'approval_id', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_column_privilege('nexora_decision_runtime', "
                "'policy_version_activations', 'activated_by', 'SELECT')"
            )
            assert cursor.fetchone()[0] is False


def test_sensitive_column_and_append_only_privileges_are_denied() -> None:
    import psycopg

    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            allowed_columns = [
                ("nexora_twilio_intake", "crm_leads", "lead_id", "INSERT"),
                ("nexora_twilio_intake", "crm_leads", "provenance", "INSERT"),
                ("nexora_crm_api", "crm_leads", "status", "UPDATE"),
                ("nexora_crm_api", "crm_leads", "owner_id", "UPDATE"),
                ("nexora_crm_api", "crm_leads", "version", "UPDATE"),
                ("nexora_email_draft_runtime", "email_draft_outbox", "status", "UPDATE"),
                ("nexora_email_draft_runtime", "email_draft_outbox", "graph_message_id", "UPDATE"),
                ("nexora_email_draft_runtime", "email_draft_outbox", "updated_at", "UPDATE"),
                ("nexora_email_draft_runtime", "email_draft_outbox", "requested_by", "INSERT"),
                ("nexora_email_draft_runtime", "crm_leads", "lead_id", "SELECT"),
                ("nexora_email_draft_runtime", "crm_leads", "owner_id", "SELECT"),
            ]
            for role, table, column, privilege in allowed_columns:
                cursor.execute(
                    "SELECT has_column_privilege(%s, %s, %s, %s)",
                    (role, table, column, privilege),
                )
                assert cursor.fetchone()[0] is True, (
                    f"{role} is missing {privilege} on {table}.{column}"
                )

            forbidden = [
                ("nexora_twilio_intake", "crm_leads", "caller_e164_ciphertext", "SELECT"),
                ("nexora_twilio_intake", "crm_leads", "status", "UPDATE"),
                ("nexora_twilio_intake", "crm_leads", "status", "INSERT"),
                ("nexora_twilio_intake", "crm_leads", "contact_permission_status", "INSERT"),
                ("nexora_email_draft_runtime", "email_draft_outbox", "status", "INSERT"),
                ("nexora_email_draft_runtime", "email_draft_outbox", "graph_message_id", "INSERT"),
                ("nexora_crm_api", "crm_leads", "caller_e164_ciphertext", "UPDATE"),
                ("nexora_crm_api", "crm_leads", "contact_permission_status", "UPDATE"),
                ("nexora_email_draft_runtime", "email_draft_outbox", "idempotency_key", "UPDATE"),
                (
                    "nexora_email_draft_runtime",
                    "email_draft_outbox",
                    "recipient_email_ciphertext",
                    "UPDATE",
                ),
            ]
            for role, table, column, privilege in forbidden:
                cursor.execute(
                    "SELECT has_column_privilege(%s, %s, %s, %s)",
                    (role, table, column, privilege),
                )
                assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_table_privilege('nexora_engineering_approver', "
                "'engineering_work_item_events', 'INSERT')"
            )
            assert cursor.fetchone()[0] is False
            cursor.execute(
                "SELECT has_schema_privilege('nexora_engineering_approver', 'public', 'CREATE')"
            )
            assert cursor.fetchone()[0] is False

            immutable = [
                "policy_versions",
                "policy_version_activations",
                "approval_decisions",
                "governance_authority_grants",
                "governance_authority_revocations",
                "workflow_definitions",
                "workflow_transition_events",
                "execution_results",
                "audit_events",
                "crm_lead_events",
                "twilio_call_events",
                "email_consent_records",
                "email_consent_revocations",
                "email_suppression_records",
                "email_draft_events",
                "decision_evaluations",
                "assumption_records",
                "autonomous_cycle_runs",
                "engineering_work_items",
                "engineering_work_item_events",
                "engineering_observations",
                "engineering_observation_events",
                "engineering_external_event_receipts",
                "engineering_external_receipt_events",
            ]
            roles = [
                "nexora_twilio_intake",
                "nexora_crm_api",
                "nexora_email_draft_runtime",
                "nexora_readonly_analyst",
                "nexora_decision_runtime",
                "nexora_event_ingress",
            ]
            for role in roles:
                for table in immutable:
                    for privilege in ("UPDATE", "DELETE", "TRUNCATE"):
                        cursor.execute(
                            "SELECT has_table_privilege(%s, %s, %s)",
                            (role, table, privilege),
                        )
                        assert cursor.fetchone()[0] is False, (
                            f"{role} unexpectedly has {privilege} on {table}"
                        )



def test_engineering_approver_role_is_unassigned_and_not_inherited() -> None:
    import psycopg

    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole
                  FROM pg_roles
                 WHERE rolname = 'nexora_engineering_approver'
                """
            )
            assert cursor.fetchone() == (False, False, False, False)
            cursor.execute(
                "SELECT pg_has_role('nexora_decision_runtime', "
                "'nexora_engineering_approver', 'MEMBER')"
            )
            assert cursor.fetchone()[0] is False

def test_service_roles_cannot_create_schema_objects() -> None:
    import psycopg

    with psycopg.connect(DSN) as connection:
        with connection.cursor() as cursor:
            for role in (
                "nexora_twilio_intake",
                "nexora_crm_api",
                "nexora_email_draft_runtime",
                "nexora_readonly_analyst",
                "nexora_decision_runtime",
                "nexora_event_ingress",
            ):
                cursor.execute(
                    "SELECT has_schema_privilege(%s, 'public', 'CREATE')",
                    (role,),
                )
                assert cursor.fetchone()[0] is False
