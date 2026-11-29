"""Microsoft Entra client-credential token provider for the Graph draft-only adapter."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from integrations.microsoft365.graph_mail import GraphMailError

GRAPH_DEFAULT_SCOPE = "https://graph.microsoft.com/.default"


class EntraClientCredentialTokenProvider:
    """Acquire app-only Graph tokens; credentials must come from an approved secret store."""

    def __init__(
        self,
        *,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        application_factory: Callable[..., Any] | None = None,
    ) -> None:
        if not all((tenant_id, client_id, client_secret)):
            raise ValueError("entra_client_credentials_required")
        if application_factory is None:
            import msal

            application_factory = msal.ConfidentialClientApplication
        self._application = application_factory(
            client_id=client_id,
            authority=f"https://login.microsoftonline.com/{tenant_id}",
            client_credential=client_secret,
        )

    def get_access_token(self) -> str:
        result = self._application.acquire_token_for_client(scopes=[GRAPH_DEFAULT_SCOPE])
        token = result.get("access_token") if isinstance(result, dict) else None
        if not isinstance(token, str) or not token:
            # Never expose token endpoint error payloads, credentials, or claims in logs.
            raise GraphMailError("entra_graph_token_acquisition_failed")
        return token
