import {
  getAuthState,
  getCrmAccessToken,
  initializeAuth,
  signIn,
  signOut
} from "./auth.js";

(() => {
  const tabs = [...document.querySelectorAll("[data-view]")];
  const panels = [...document.querySelectorAll(".panel")];
  const signInButton = document.getElementById("sign-in");
  const signOutButton = document.getElementById("sign-out");
  const authStatus = document.getElementById("auth-status");

  function selectView(name) {
    for (const tab of tabs) {
      tab.setAttribute("aria-selected", String(tab.dataset.view === name));
    }
    for (const panel of panels) {
      panel.classList.toggle("active", panel.id === "view-" + name);
    }
  }

  for (const tab of tabs) {
    tab.addEventListener("click", () => selectView(tab.dataset.view));
  }

  function renderAuth(state) {
    signInButton.hidden = !state.configured || state.signedIn;
    signOutButton.hidden = !state.configured || !state.signedIn;
    signInButton.disabled = !state.configured;
    authStatus.textContent = !state.configured
      ? "Entra sign-in not configured"
      : state.signedIn
        ? "Signed in"
        : "Signed out";
  }

  signInButton.addEventListener("click", async () => {
    signInButton.disabled = true;
    authStatus.textContent = "Redirecting to Microsoft sign-in…";
    try {
      await signIn();
    } catch {
      authStatus.textContent = "Sign-in could not start. Check approved Entra configuration.";
      signInButton.disabled = false;
    }
  });

  signOutButton.addEventListener("click", async () => {
    signOutButton.disabled = true;
    try {
      await signOut();
    } catch {
      authStatus.textContent = "Sign-out could not be completed.";
      signOutButton.disabled = false;
    }
  });

  const refresh = document.getElementById("refresh-metrics");
  const state = document.getElementById("metrics-state");
  const fields = {
    total: "metric-total",
    needs_review: "metric-review",
    in_progress: "metric-progress",
    qualified: "metric-qualified",
    closed: "metric-closed",
    unassigned: "metric-unassigned"
  };

  refresh.addEventListener("click", async () => {
    refresh.disabled = true;
    state.classList.remove("ok");
    state.textContent = "Requesting protected CRM aggregates…";
    try {
      const token = await getCrmAccessToken();
      if (!token) {
        state.textContent = "Sign in with your approved NEXORA account to view authorized CRM metrics.";
        return;
      }
      const response = await fetch("/api/crm/metrics", {
        method: "GET",
        headers: {
          Accept: "application/json",
          Authorization: "Bearer " + token
        },
        credentials: "same-origin",
        cache: "no-store"
      });
      if (response.status === 401) {
        state.textContent = "The CRM API rejected this identity. Verify tenant, audience, allowed client and app-role assignments.";
        return;
      }
      if (response.status === 403) {
        state.textContent = "Your NEXORA role does not allow this CRM summary.";
        return;
      }
      if (response.status === 503) {
        state.textContent = "CRM API is disabled in this environment. No operational metrics are available.";
        return;
      }
      if (!response.ok) throw new Error("request_failed");
      const data = await response.json();
      for (const [key, elementId] of Object.entries(fields)) {
        const value = data[key];
        if (!Number.isSafeInteger(value) || value < 0) {
          throw new Error("invalid_metrics_schema");
        }
        document.getElementById(elementId).textContent = value.toLocaleString();
      }
      state.classList.add("ok");
      state.textContent = "Authenticated aggregate metrics refreshed. No personal lead data returned.";
    } catch {
      state.textContent = "Metrics could not be loaded. Check authentication and API availability; no fallback figures are shown.";
    } finally {
      refresh.disabled = false;
    }
  });

  initializeAuth()
    .then(renderAuth)
    .catch(() => {
      renderAuth({ configured: false, signedIn: false });
      authStatus.textContent = "Entra sign-in configuration could not be loaded";
    });

  // Re-render state after the MSAL redirect response has been handled.
  window.addEventListener("pageshow", () => renderAuth(getAuthState()));
})();
