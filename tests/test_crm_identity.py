from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from integrations.crm.identity import EntraJWTActorResolver


def test_entra_resolver_verifies_expected_tenant_audience_and_role_claims() -> None:
    tenant = "tenant-guid"
    client = "crm-api-client"
    issuer = f"https://login.microsoftonline.com/{tenant}/v2.0"
    claims = {
        "oid": "user-object-id",
        "sub": "subject-id",
        "exp": (datetime.now(UTC) + timedelta(minutes=5)).timestamp(),
        "iss": issuer,
        "aud": client,
        "azp": "approved-spa-client",
        "tid": tenant,
        "scp": "access_as_user",
        "roles": ["SALES_REPRESENTATIVE"],
    }
    calls = []

    def decoder(token, key, **kwargs):
        calls.append(kwargs)
        assert token == "synthetic-token"
        assert key == "synthetic-public-key"
        return claims

    resolver = EntraJWTActorResolver(
        tenant_id=tenant,
        client_id=client,
        allowed_client_ids={"approved-spa-client"},
        key_resolver=lambda token: "synthetic-public-key",
        jwt_decoder=decoder,
    )
    actor = resolver.resolve("Bearer synthetic-token")
    assert actor.principal_id == "user-object-id"
    assert actor.tenant_id == tenant
    assert actor.roles == frozenset({"SALES_REPRESENTATIVE"})
    assert calls[0]["algorithms"] == ["RS256"]
    assert calls[0]["audience"] == client
    assert calls[0]["issuer"] == issuer
    assert "scp" in calls[0]["options"]["require"]


@pytest.mark.parametrize(
    "claim, value",
    [
        ("tid", "another-tenant"),
        ("aud", "another-client"),
        ("iss", "https://untrusted.example.test"),
        ("exp", 1),
    ],
)
def test_entra_resolver_rejects_wrong_or_expired_claims(claim, value) -> None:
    tenant = "tenant-guid"
    client = "crm-api-client"
    claims = {
        "oid": "user-object-id",
        "sub": "subject-id",
        "exp": (datetime.now(UTC) + timedelta(minutes=5)).timestamp(),
        "iss": f"https://login.microsoftonline.com/{tenant}/v2.0",
        "aud": client,
        "azp": "approved-spa-client",
        "tid": tenant,
        "scp": "access_as_user",
        "roles": ["SALES_MANAGER"],
    }
    claims[claim] = value
    resolver = EntraJWTActorResolver(
        tenant_id=tenant,
        client_id=client,
        allowed_client_ids={"approved-spa-client"},
        key_resolver=lambda token: "key",
        jwt_decoder=lambda token, key, **kwargs: claims,
    )
    with pytest.raises(PermissionError):
        resolver.resolve("Bearer synthetic-token")


def test_entra_resolver_rejects_missing_or_invalid_bearer_token() -> None:
    resolver = EntraJWTActorResolver(
        tenant_id="tenant",
        client_id="client",
        allowed_client_ids={"approved-spa-client"},
        key_resolver=lambda token: "key",
        jwt_decoder=lambda token, key, **kwargs: {},
    )
    with pytest.raises(PermissionError, match="bearer_token_required"):
        resolver.resolve("Basic token")

def test_entra_resolver_rejects_unapproved_client_application() -> None:
    tenant = "tenant-guid"
    client = "crm-api-client"
    claims = {
        "oid": "user-object-id",
        "sub": "subject-id",
        "exp": (datetime.now(UTC) + timedelta(minutes=5)).timestamp(),
        "iss": f"https://login.microsoftonline.com/{tenant}/v2.0",
        "aud": client,
        "azp": "unapproved-client",
        "tid": tenant,
        "scp": "access_as_user",
        "roles": ["SALES_MANAGER"],
    }
    resolver = EntraJWTActorResolver(
        tenant_id=tenant,
        client_id=client,
        allowed_client_ids={"approved-spa-client"},
        key_resolver=lambda token: "key",
        jwt_decoder=lambda token, key, **kwargs: claims,
    )
    with pytest.raises(PermissionError, match="claims_invalid"):
        resolver.resolve("Bearer synthetic-token")


def test_entra_resolver_rejects_unknown_role_claim() -> None:
    tenant = "tenant-guid"
    client = "crm-api-client"
    claims = {
        "oid": "user-object-id",
        "sub": "subject-id",
        "exp": (datetime.now(UTC) + timedelta(minutes=5)).timestamp(),
        "iss": f"https://login.microsoftonline.com/{tenant}/v2.0",
        "aud": client,
        "azp": "approved-spa-client",
        "tid": tenant,
        "scp": "access_as_user",
        "roles": ["SUPER_ADMIN"],
    }
    resolver = EntraJWTActorResolver(
        tenant_id=tenant,
        client_id=client,
        allowed_client_ids={"approved-spa-client"},
        key_resolver=lambda token: "key",
        jwt_decoder=lambda token, key, **kwargs: claims,
    )
    with pytest.raises(PermissionError, match="claims_invalid"):
        resolver.resolve("Bearer synthetic-token")




def test_entra_resolver_accepts_required_scope_alongside_other_delegated_scopes() -> None:
    tenant = "tenant-guid"
    client = "crm-api-client"
    claims = {
        "oid": "user-object-id",
        "sub": "subject-id",
        "exp": (datetime.now(UTC) + timedelta(minutes=5)).timestamp(),
        "iss": f"https://login.microsoftonline.com/{tenant}/v2.0",
        "aud": client,
        "azp": "approved-spa-client",
        "tid": tenant,
        "scp": "profile access_as_user",
        "roles": ["SALES_MANAGER"],
    }
    resolver = EntraJWTActorResolver(
        tenant_id=tenant,
        client_id=client,
        allowed_client_ids={"approved-spa-client"},
        required_scope="access_as_user",
        key_resolver=lambda token: "key",
        jwt_decoder=lambda token, key, **kwargs: claims,
    )
    actor = resolver.resolve("Bearer synthetic-token")
    assert actor.principal_id == "user-object-id"

@pytest.mark.parametrize("scope_claim", [None, "", "other_scope", "other_scope another_scope"])
def test_entra_resolver_rejects_missing_or_unapproved_delegated_scope(scope_claim) -> None:
    tenant = "tenant-guid"
    client = "crm-api-client"
    claims = {
        "oid": "user-object-id",
        "sub": "subject-id",
        "exp": (datetime.now(UTC) + timedelta(minutes=5)).timestamp(),
        "iss": f"https://login.microsoftonline.com/{tenant}/v2.0",
        "aud": client,
        "azp": "approved-spa-client",
        "tid": tenant,
        "roles": ["SALES_MANAGER"],
    }
    if scope_claim is not None:
        claims["scp"] = scope_claim
    resolver = EntraJWTActorResolver(
        tenant_id=tenant,
        client_id=client,
        allowed_client_ids={"approved-spa-client"},
        required_scope="access_as_user",
        key_resolver=lambda token: "key",
        jwt_decoder=lambda token, key, **kwargs: claims,
    )
    with pytest.raises(PermissionError, match="claims_invalid"):
        resolver.resolve("Bearer synthetic-token")
