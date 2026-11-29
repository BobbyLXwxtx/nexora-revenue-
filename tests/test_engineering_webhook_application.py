"""Composition tests for the disabled-by-default engineering webhook app."""

from __future__ import annotations

import pytest

from integrations.engineering.application import (
    create_app,
)
from integrations.engineering.asgi import GitHubWebhookDisabledASGI


def test_engineering_webhook_is_disabled_by_default() -> None:
    assert isinstance(create_app({}), GitHubWebhookDisabledASGI)


def test_engineering_webhook_requires_secret_repository_and_database_auth() -> None:
    base = {
        "NEXORA_GITHUB_WEBHOOK_ENABLED": "true",
        "NEXORA_GITHUB_WEBHOOK_SECRET": "synthetic-github-secret-0123456789-abcdef",
        "NEXORA_GITHUB_WEBHOOK_REPOSITORY": "BobbyLXwxtx/nexora-revenue-",
    }
    with pytest.raises(RuntimeError, match="missing_required_github_webhook_configuration"):
        create_app({**base, "NEXORA_ENGINEERING_INGRESS_DATABASE_URL": "postgresql://synthetic@localhost/nexora"})


def test_engineering_webhook_rejects_short_secret() -> None:
    with pytest.raises(RuntimeError, match="at_least_32_bytes"):
        create_app(
            {
                "NEXORA_GITHUB_WEBHOOK_ENABLED": "true",
                "NEXORA_GITHUB_WEBHOOK_SECRET": "too-short",
                "NEXORA_GITHUB_WEBHOOK_REPOSITORY": "BobbyLXwxtx/nexora-revenue-",
                "NEXORA_ENGINEERING_INGRESS_AUTH_MODE": "password",
                "NEXORA_ENGINEERING_INGRESS_DATABASE_URL": "postgresql://synthetic@localhost/nexora",
            }
        )
