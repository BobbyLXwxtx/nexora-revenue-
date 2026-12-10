"""Unified NEXORA ASGI entry point.

Composio is the only enabled external integration boundary. The CRM API is internal.
Legacy direct Microsoft 365 and Twilio routes are explicitly retired from this entry
point so future external connections cannot silently bypass Composio.
"""
from __future__ import annotations

from integrations.composio.application import create_webhook_app
from integrations.composio.asgi import ComposioWebhookDisabledASGI
from integrations.crm.application import create_app as create_crm_app


class LegacyIntegrationDisabledASGI:
    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        body = b'{"error":"legacy_direct_integration_retired_use_composio"}'
        await send(
            {
                "type": "http.response.start",
                "status": 410,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class NEXORAASGI:
    def __init__(
        self,
        *,
        crm_app,
        composio_webhook_app=None,
        legacy_disabled_app=None,
    ) -> None:
        self._crm_app = crm_app
        self._composio_webhook_app = composio_webhook_app or ComposioWebhookDisabledASGI()
        self._legacy_disabled_app = legacy_disabled_app or LegacyIntegrationDisabledASGI()

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        path = str(scope.get("path", ""))
        if path in {"/crm/leads", "/crm/metrics"} or path.startswith("/crm/leads/"):
            await self._crm_app(scope, receive, send)
            return
        if path == "/webhooks/composio":
            await self._composio_webhook_app(scope, receive, send)
            return
        if path == "/crm/email-drafts" or path.startswith("/webhooks/twilio/"):
            await self._legacy_disabled_app(scope, receive, send)
            return
        await send(
            {
                "type": "http.response.start",
                "status": 404,
                "headers": [
                    (b"content-type", b"text/plain; charset=utf-8"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b"Not Found"})


def create_app():
    return NEXORAASGI(
        crm_app=create_crm_app(),
        composio_webhook_app=create_webhook_app(),
    )


app = create_app()
