from __future__ import annotations

import pytest

from integrations.microsoft365.entra import (
    GRAPH_DEFAULT_SCOPE,
    EntraClientCredentialTokenProvider,
)
from integrations.microsoft365.graph_mail import GraphMailError


class FakeMSAL:
    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.scopes = None

    def acquire_token_for_client(self, *, scopes):
        self.scopes = scopes
        return {"access_token": "synthetic-token"}


def test_entra_token_provider_uses_tenant_and_graph_default_scope() -> None:
    instances = []

    def factory(**kwargs):
        instance = FakeMSAL(**kwargs)
        instances.append(instance)
        return instance

    provider = EntraClientCredentialTokenProvider(
        tenant_id="tenant-guid",
        client_id="client-guid",
        client_secret="test-secret",
        application_factory=factory,
    )
    assert provider.get_access_token() == "synthetic-token"
    assert instances[0].kwargs["authority"].endswith("/tenant-guid")
    assert instances[0].scopes == [GRAPH_DEFAULT_SCOPE]


def test_entra_token_provider_fails_closed_without_credentials_or_token() -> None:
    with pytest.raises(ValueError, match="credentials_required"):
        EntraClientCredentialTokenProvider(
            tenant_id="", client_id="client", client_secret="secret"
        )

    provider = EntraClientCredentialTokenProvider(
        tenant_id="tenant",
        client_id="client",
        client_secret="secret",
        application_factory=lambda **kwargs: type(
            "NoToken",
            (),
            {"acquire_token_for_client": lambda self, *, scopes: {"error": "invalid_client"}},
        )(),
    )
    with pytest.raises(GraphMailError, match="token_acquisition_failed"):
        provider.get_access_token()
