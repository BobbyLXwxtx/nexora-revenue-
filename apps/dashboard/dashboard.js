(() => {
  const tabs = [...document.querySelectorAll('[data-view]')];
  const panels = [...document.querySelectorAll('.panel')];
  function selectView(name) {
    for (const tab of tabs) tab.setAttribute('aria-selected', String(tab.dataset.view === name));
    for (const panel of panels) panel.classList.toggle('active', panel.id === 'view-' + name);
  }
  for (const tab of tabs) tab.addEventListener('click', () => selectView(tab.dataset.view));
  const refresh = document.getElementById('refresh-metrics');
  const state = document.getElementById('metrics-state');
  const fields = {total:'metric-total',needs_review:'metric-review',in_progress:'metric-progress',qualified:'metric-qualified',closed:'metric-closed',unassigned:'metric-unassigned'};
  refresh.addEventListener('click', async () => {
    refresh.disabled = true;
    state.classList.remove('ok');
    state.textContent = 'Requesting protected CRM aggregates…';
    try {
      const response = await fetch('/api/crm/metrics', {method:'GET',headers:{Accept:'application/json'},credentials:'same-origin',cache:'no-store'});
      if (response.status === 401) { state.textContent = 'Authentication required. Entra browser sign-in is not configured; no metrics were disclosed.'; return; }
      if (response.status === 503) { state.textContent = 'CRM API is disabled in this environment. No operational metrics are available.'; return; }
      if (!response.ok) throw new Error('request_failed');
      const data = await response.json();
      for (const [key, elementId] of Object.entries(fields)) {
        const value = data[key];
        if (!Number.isSafeInteger(value) || value < 0) throw new Error('invalid_metrics_schema');
        document.getElementById(elementId).textContent = value.toLocaleString();
      }
      state.classList.add('ok');
      state.textContent = 'Authenticated aggregate metrics refreshed. No personal lead data returned.';
    } catch { state.textContent = 'Metrics could not be loaded. Check proxy/API availability; no fallback figures are shown.'; }
    finally { refresh.disabled = false; }
  });
})();
