"""Fail-closed verification of the PostgreSQL login identity used by each service."""

SERVICE_ROLES = frozenset(
    {
        "nexora_twilio_intake",
        "nexora_crm_api",
        "nexora_email_draft_runtime",
        "nexora_readonly_analyst",
        "nexora_decision_runtime",
        "nexora_event_ingress",
    }
)


class DatabaseIdentity:
    """Verified PostgreSQL login and its single assigned service role."""

    __slots__ = ("login_role", "service_role")

    def __init__(self, *, login_role: str, service_role: str) -> None:
        self.login_role = login_role
        self.service_role = service_role


class DatabaseIdentityError(PermissionError):
    """Raised when a connection is not authenticated as its dedicated service identity."""


def verify_database_identity(connection: object, *, expected_service_role: str) -> DatabaseIdentity:
    """Require an unprivileged login inheriting exactly its designated service role.

    This deliberately rejects SET ROLE sessions, superusers, role administrators,
    bypass-RLS identities, and logins inheriting more than one NEXORA service role.
    The connection must be authenticated directly as a dedicated LOGIN principal.
    """
    if expected_service_role not in SERVICE_ROLES:
        raise ValueError("unknown_nexora_service_role")

    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT session_user,
                   current_user,
                   login.rolcanlogin,
                   login.rolsuper,
                   login.rolcreatedb,
                   login.rolcreaterole,
                   login.rolreplication,
                   login.rolbypassrls,
                   ARRAY(
                       SELECT service_role.role_name
                         FROM unnest(%s::text[]) AS service_role(role_name)
                        WHERE pg_has_role(session_user, service_role.role_name, 'MEMBER')
                        ORDER BY service_role.role_name
                   ),
                   ARRAY(
                       SELECT service_role.role_name
                         FROM unnest(%s::text[]) AS service_role(role_name)
                        WHERE pg_has_role(session_user, service_role.role_name, 'USAGE')
                        ORDER BY service_role.role_name
                   )
              FROM pg_roles AS login
             WHERE login.rolname = session_user
            """,
            (sorted(SERVICE_ROLES), sorted(SERVICE_ROLES)),
        )
        row = cursor.fetchone()

    if row is None:
        raise DatabaseIdentityError("database_login_role_not_found")
    (
        login_role,
        current_role,
        can_login,
        is_superuser,
        can_create_db,
        can_create_roles,
        can_replicate,
        bypasses_rls,
        memberships,
        usable_memberships,
    ) = row
    if (
        not login_role
        or current_role != login_role
        or not can_login
        or is_superuser
        or can_create_db
        or can_create_roles
        or can_replicate
        or bypasses_rls
    ):
        raise DatabaseIdentityError("database_login_role_is_privileged_or_impersonated")
    if (
        tuple(memberships or ()) != (expected_service_role,)
        or tuple(usable_memberships or ()) != (expected_service_role,)
    ):
        raise DatabaseIdentityError("database_service_role_membership_mismatch")
    return DatabaseIdentity(login_role=login_role, service_role=expected_service_role)
