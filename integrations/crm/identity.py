"""Microsoft Entra access-token verification for the internal CRM API."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from integrations.crm.service import CRMActor


class EntraJWTActorResolver:
    """Verify Entra RS256 tokens and bind them to an explicitly allowed client app.

    JWKS retrieval is cached by PyJWKClient. The token audience identifies this API;
    the authorized-party claim identifies the client application allowed to call it.
    Neither request headers nor JSON bodies can supply trusted identity or roles.
    """

    _KNOWN_ROLES = frozenset(
        {
            "CEO_OWNER",
            "ADMINISTRATOR",
            "CRO",
            "SALES_MANAGER",
            "SALES_REPRESENTATIVE",
            "COMPLIANCE_ADMINISTRATOR",
            "READ_ONLY_ANALYST",
        }
    )

    def __init__(
        self,
        *,
        tenant_id: str,
        client_id: str,
        allowed_client_ids: frozenset[str] | set[str] | None = None,
        required_scope: str = "access_as_user",
        key_resolver: Callable[[str], Any] | None = None,
        jwt_decoder: Callable[..., dict[str, Any]] | None = None,
        jwks_client: Any | None = None,
    ) -> None:
        if not tenant_id or not client_id:
            raise ValueError("entra_tenant_and_client_ids_required")
        if not allowed_client_ids or any(not value for value in allowed_client_ids):
            raise ValueError("entra_allowed_client_ids_required")
        if (
            not isinstance(required_scope, str)
            or not required_scope
            or required_scope != required_scope.strip()
            or " " in required_scope
        ):
            raise ValueError("entra_required_delegated_scope_invalid")
        self._tenant_id = tenant_id
        self._client_id = client_id
        self._allowed_client_ids = frozenset(allowed_client_ids)
        self._required_scope = required_scope
        self._issuer = f"https://login.microsoftonline.com/{tenant_id}/v2.0"

        if key_resolver is None or jwt_decoder is None:
            import jwt
            from jwt import PyJWKClient

            self._jwks = jwks_client or PyJWKClient(
                f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys",
                cache_keys=True,
                lifespan=3600,
            )
            self._key_resolver = key_resolver or (
                lambda token: self._jwks.get_signing_key_from_jwt(token).key
            )
            self._jwt_decoder = jwt_decoder or jwt.decode
        else:
            self._jwks = jwks_client
            self._key_resolver = key_resolver
            self._jwt_decoder = jwt_decoder

    def resolve(self, authorization: str) -> CRMActor:
        if not authorization.startswith("Bearer "):
            raise PermissionError("entra_bearer_token_required")
        token = authorization[7:].strip()
        if not token or len(token) > 16_384:
            raise PermissionError("entra_access_token_invalid")
        try:
            signing_key = self._key_resolver(token)
            claims = self._jwt_decoder(
                token,
                signing_key,
                algorithms=["RS256"],
                audience=self._client_id,
                issuer=self._issuer,
                options={"require": ["exp", "iss", "aud", "sub", "tid", "azp", "scp"]},
            )
        except Exception as exc:
            raise PermissionError("entra_access_token_verification_failed") from exc

        if claims.get("tid") != self._tenant_id:
            raise PermissionError("entra_access_token_tenant_mismatch")
        principal_id = claims.get("oid") or claims.get("sub")
        expires_at = claims.get("exp")
        roles = claims.get("roles", [])
        authorized_party = claims.get("azp")
        delegated_scopes = claims.get("scp")
        if (
            not isinstance(principal_id, str)
            or not principal_id
            or not isinstance(expires_at, (int, float))
            or isinstance(expires_at, bool)
            or expires_at <= datetime.now(UTC).timestamp()
            or claims.get("iss") != self._issuer
            or claims.get("tid") != self._tenant_id
            or self._client_id not in (
                claims.get("aud")
                if isinstance(claims.get("aud"), list)
                else [claims.get("aud")]
            )
            or not isinstance(authorized_party, str)
            or authorized_party not in self._allowed_client_ids
            or not isinstance(delegated_scopes, str)
            or self._required_scope not in delegated_scopes.split()
            or not isinstance(roles, list)
            or not all(isinstance(role, str) and role in self._KNOWN_ROLES for role in roles)
        ):
            raise PermissionError("entra_access_token_claims_invalid")
        return CRMActor(
            principal_id=principal_id,
            issuer=self._issuer,
            tenant_id=self._tenant_id,
            roles=frozenset(roles),
            expires_at=datetime.fromtimestamp(expires_at, UTC),
        )
