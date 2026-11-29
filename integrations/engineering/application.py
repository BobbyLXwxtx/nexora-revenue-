"""Disabled-by-default composition for the dedicated GitHub engineering webhook."""

from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager

from integrations.engineering.asgi import (
    GitHubEngineeringWebhookASGI,
    GitHubWebhookDisabledASGI,
)


def create_app(environ: Mapping[str, str] | None = None):
    settings = os.environ if environ is None else environ
    if settings.get("NEXORA_GITHUB_WEBHOOK_ENABLED", "false").lower() != "true":
        return GitHubWebhookDisabledASGI()

    required = (
        "NEXORA_GITHUB_WEBHOOK_SECRET",
        "NEXORA_GITHUB_WEBHOOK_REPOSITORY",
        "NEXORA_ENGINEERING_INGRESS_AUTH_MODE",
    )
    missing = [key for key in required if not settings.get(key)]
    if missing:
        raise RuntimeError("missing_required_github_webhook_configuration")

    secret = settings["NEXORA_GITHUB_WEBHOOK_SECRET"]
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("github_webhook_secret_must_be_at_least_32_bytes")
    repository_name = settings["NEXORA_GITHUB_WEBHOOK_REPOSITORY"]

    @contextmanager
    def receipt_scope() -> Iterator:
        from integrations.shared.postgres_connection import connect_event_ingress_database
        from integrations.engineering.github_webhooks import (
            PostgresGitHubReceiptRepository,
        )

        connection = connect_event_ingress_database(settings)
        with connection:
            yield PostgresGitHubReceiptRepository(connection)

    return GitHubEngineeringWebhookASGI(
        secret=secret,
        repository_full_name=repository_name,
        receipt_factory=receipt_scope,
    )


app = create_app()
