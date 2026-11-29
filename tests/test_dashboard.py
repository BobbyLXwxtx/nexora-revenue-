from pathlib import Path


def test_executive_dashboard_is_interactive_and_discloses_unavailable_live_data() -> None:
    dashboard = Path("apps/dashboard/index.html").read_text(encoding="utf-8")
    script = Path("apps/dashboard/dashboard.js").read_text(encoding="utf-8")
    assert "Executive control dashboard" in dashboard
    assert "LIVE SYSTEMS DISABLED" in dashboard
    assert "operational CRM metrics remain unavailable" in dashboard
    assert "No Azure resources provisioned" in dashboard
    assert "No customer records" in dashboard
    assert "payments" in dashboard.lower()
    assert 'data-view="crm"' in dashboard
    assert 'src="/dashboard.js"' in dashboard
    assert 'fetch("/api/crm/metrics"' in script
    assert "CRM API rejected this identity" in script
    assert "no fallback figures" in script
    assert "Authorization" in script
    assert 'from "./auth.js"' in script
