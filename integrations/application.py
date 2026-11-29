"""Unified NEXORA ASGI entry point; each integration remains disabled by default."""

from __future__ import annotations

from integrations.engineering.application import create_app as create_engineering_app
from integrations.engineering.asgi import GitHubWebhookDisabledASGI
from integrations.crm.application import create_app as create_crm_app
from integrations.microsoft365.application import create_app as create_outlook_app
from integrations.twilio.application import create_app as create_twilio_app


class NEXORAASGI:
    def __init__(
        self, *, crm_app, outlook_app, twilio_app, engineering_app=None
    ) -> None:
        self._crm_app = crm_app
        self._outlook_app = outlook_app
        self._twilio_app = twilio_app
        self._engineering_app = engineering_app or GitHubWebhookDisabledASGI()

    async def __call__(self, scope, receive, send) -> None:
        if scope.get("type") != "http":
            return
        path = str(scope.get("path", ""))
        if path == "/healthz" and scope.get("method") == "GET":
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [
                        (b"content-type", b"application/json; charset=utf-8"),
                        (b"cache-control", b"no-store"),
                        (b"x-content-type-options", b"nosniff"),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": b'{"status":"ok"}'})
            return
        if path == "/crm/email-drafts":
            await self._outlook_app(scope, receive, send)
            return
        if path in {"/crm/leads", "/crm/metrics"} or path.startswith("/crm/leads/"):
            await self._crm_app(scope, receive, send)
            return
        if path.startswith("/webhooks/twilio/"):
            await self._twilio_app(scope, receive, send)
            return
        if path == "/webhooks/engineering/github":
            await self._engineering_app(scope, receive, send)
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
        engineering_app=create_engineering_app(),
    )


app = create_app()
