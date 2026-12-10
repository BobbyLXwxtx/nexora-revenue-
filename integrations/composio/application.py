"""Disabled-by-default Composio webhook application composition root."""
from __future__ import annotations

import os
from collections.abc import Mapping

from integrations.composio.asgi import ComposioWebhookASGI, ComposioWebhookDisabledASGI


def create_webhook_app(environ: Mapping[str, str] | None = None):
    settings = os.environ if environ is None else environ
    if settings.get("NEXORA_COMPOSIO_WEBHOOK_ENABLED", "false").lower() != "true":
        return ComposioWebhookDisabledASGI()

    required = ("COMPOSIO_WEBHOOK_SECRET", "NEXORA_COMPOSIO_WEBHOOK_DATABASE_URL")
    missing = [name for name in required if not settings.get(name)]
    if missing:
        raise RuntimeError("missing_required_composio_webhook_configuration:" + ",".join(missing))

    return ComposioWebhookASGI(
        secret=settings["COMPOSIO_WEBHOOK_SECRET"],
        database_url=settings["NEXORA_COMPOSIO_WEBHOOK_DATABASE_URL"],
    )
