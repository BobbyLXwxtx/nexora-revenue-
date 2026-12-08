from __future__ import annotations

import asyncio

from integrations.application import create_app


def run(app, path):
    sent = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)

    asyncio.run(
        app(
            {"type": "http", "method": "GET", "path": path, "headers": []},
            receive,
            send,
        )
    )
    return sent


def test_unified_app_keeps_crm_and_twilio_disabled_by_default() -> None:
    app = create_app()
    assert run(app, "/crm/leads")[0]["status"] == 503
    assert run(app, "/crm/metrics")[0]["status"] == 503
    assert run(app, "/crm/email-drafts")[0]["status"] == 503
    assert run(app, "/webhooks/twilio/voice")[0]["status"] == 503
    assert run(app, "/webhooks/engineering/github")[0]["status"] == 503
    assert run(app, "/healthz")[0]["status"] == 200
    assert run(app, "/unregistered")[0]["status"] == 404
