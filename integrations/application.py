"""Unified NEXORA ASGI entry point; every integration is disabled by default."""

from __future__ import annotations

from integrations.composio.application import create_webhook_app
from integrations.composio.asgi import ComposioWebhookDisabledASGI
from integrations.crm.application import create_app as create_crm_app
from integrations.microsoft365.application import create_app as create_outlook_app
from integrations.twilio.application import create_app as create_twilio_app


class NEXORAASGI:
    def __init__(
        self,
        *,
        crm_app,
        outlook_app,
        twilio_app,
        composio_webhook_app=None,
    ) -> None:
        self._crm_app = crm_app
        self._outlook_app = outlook_app
        self._twilio_app = twilio_app
        self._composio_webhook_app = composio_webhook_app or ComposioWebhookDisabledASGI()

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        path = str(scope.get("path", ""))
        if path == "/crm/email-drafts":
            await self._outlook_app(scope, receive, send)
            return
        if path in {"/crm/leads", "/crm/metrics"} or path.startswith("/crm/leads/"):
            await self._crm_app(scope, receive, send)
            return
        if path.startswith("/webhooks/twilio/"):
            await self._twilio_app(scope, receive, send)
            return
        if path == "/webhooks/composio":
            await self._composio_webhook_app(scope, receive, send)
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
        outlook_app=create_outlook_app(),
        twilio_app=create_twilio_app(),
        composio_webhook_app=create_webhook_app(),
    )


app = create_app()
