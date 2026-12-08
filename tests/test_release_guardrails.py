"""Regression tests for release safety boundaries."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_production_and_external_integrations_remain_explicitly_disabled() -> None:
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    bicep = (ROOT / "infrastructure/azure/main.bicep").read_text(encoding="utf-8")
    parameters = (ROOT / "infrastructure/azure/parameters.dev.example.json").read_text(
        encoding="utf-8"
    )
    assert "NEXORA_CRM_API_ENABLED=false" in env
    assert "NEXORA_TWILIO_ENABLED=false" in env
    assert "NEXORA_GRAPH_MAIL_ENABLED=false" in env
    assert "NEXORA_GITHUB_WEBHOOK_ENABLED=false" in env
    assert "NEXORA_DECISION_AUTH_MODE=password" in env
    assert "param deployResources bool = false" in bicep
    assert '"deployResources": {\n      "value": false' in parameters
    for name in (
        "NEXORA_TWILIO_AUTH_TOKEN",
        "NEXORA_CRM_ENCRYPTION_KEY",
        "NEXORA_CRM_FINGERPRINT_KEY",
        "NEXORA_ENTRA_CLIENT_SECRET",
    ):
        line = next(item for item in env.splitlines() if item.startswith(name + "="))
        assert line == name + "="


def test_local_proxy_does_not_publish_the_api_or_bind_publicly() -> None:
    compose = (ROOT / "compose.proxy.yaml").read_text(encoding="utf-8")
    api = compose.split("  api:", 1)[1].split("  proxy:", 1)[0]
    proxy = compose.split("  proxy:", 1)[1].split("networks:", 1)[0]
    assert "expose:" in api
    assert "ports:" not in api
    assert '127.0.0.1:8080:8080' in proxy
    assert "condition: service_healthy" in proxy


def test_runtime_images_use_non_root_processes() -> None:
    api_dockerfile = (ROOT / "Dockerfile.api").read_text(encoding="utf-8")
    proxy_dockerfile = (ROOT / "deploy/proxy/Dockerfile").read_text(encoding="utf-8")
    assert "USER 10001:10001" in api_dockerfile
    assert "nginx-unprivileged" in proxy_dockerfile


def test_go_live_readiness_and_operational_runbooks_exist() -> None:
    required = (
        "docs/release/GO_LIVE_READINESS.md",
        "docs/operations/incident-response.md",
        "docs/operations/backup-restore-drill.md",
        "docs/security/production-security-baseline.md",
        "SECURITY.md",
    )
    for path in required:
        assert (ROOT / path).is_file()
