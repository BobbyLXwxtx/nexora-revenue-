"""Static release checks for Entra browser authentication configuration."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_uses_pinned_msalauth_pkce_client_and_session_cache() -> None:
    package = (ROOT / "apps/dashboard/package.json").read_text(encoding="utf-8")
    auth = (ROOT / "apps/dashboard/auth.js").read_text(encoding="utf-8")
    source = (ROOT / "apps/dashboard/dashboard.js").read_text(encoding="utf-8")
    assert '"@azure/msal-browser": "5.30.0"' in package
    assert '"esbuild": "0.28.2"' in package
    assert "createStandardPublicClientApplication" in auth
    assert "handleRedirectPromise" in auth
    assert "loginRedirect" in auth
    assert "acquireTokenSilent" in auth
    assert 'cacheLocation: "sessionStorage"' in auth
    assert "localStorage" not in auth
    assert "clientSecret" not in auth
    assert "must_use_https_outside_loopback" in auth
    assert "must_not_contain_credentials_query_or_fragment" in auth
    assert 'Authorization: "Bearer " + token' in source


def test_browser_auth_runtime_configuration_contains_only_public_values() -> None:
    template = (
        ROOT / "apps/dashboard/auth-config.json.template"
    ).read_text(encoding="utf-8")
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    for key in (
        "NEXORA_DASHBOARD_AUTH_ENABLED",
        "NEXORA_ENTRA_BROWSER_CLIENT_ID",
        "NEXORA_ENTRA_TENANT_ID",
        "NEXORA_ENTRA_CRM_API_SCOPE",
        "NEXORA_DASHBOARD_REDIRECT_URI",
        "NEXORA_DASHBOARD_LOGOUT_REDIRECT_URI",
    ):
        assert key in template
        line = next(item for item in env.splitlines() if item.startswith(key + "="))
        assert line == key + "=" or line == key + "=false"
    assert "clientSecret" not in template


def test_proxy_builds_msalauth_bundle_and_keeps_runtime_configuration_ephemeral() -> None:
    dockerfile = (ROOT / "deploy/proxy/Dockerfile").read_text(encoding="utf-8")
    nginx = (ROOT / "deploy/proxy/nginx.conf").read_text(encoding="utf-8")
    compose = (ROOT / "compose.proxy.yaml").read_text(encoding="utf-8")
    assert "npm audit --audit-level=high" in dockerfile
    assert "npm run build" in dockerfile
    assert "auth-config.json.template" in dockerfile
    assert "NGINX_ENVSUBST_OUTPUT_DIR: /tmp" in compose
    assert "alias /tmp/auth-config.json;" in nginx
    assert "https://login.microsoftonline.com" in nginx
    assert "location = /webhooks/engineering/github" in nginx
    assert "zone=engineering_webhooks" in nginx
    assert "script-src 'self'" in nginx
