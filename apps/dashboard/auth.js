import { createStandardPublicClientApplication, InteractionRequiredAuthError } from "@azure/msal-browser";

let config = null;
let client = null;
let activeAccount = null;
let initPromise = null;

const blankState = () => ({
  configured: false,
  signedIn: false,
  status: "not_configured"
});

function safeLocalRedirect(value, name) {
  const parsed = new URL(value, window.location.origin);
  if (parsed.origin !== window.location.origin) {
    throw new Error(name + "_must_be_same_origin");
  }
  const loopback =
    parsed.hostname === "localhost" ||
    parsed.hostname === "127.0.0.1" ||
    parsed.hostname === "[::1]";
  if (
    parsed.protocol !== "https:" &&
    !(parsed.protocol === "http:" && loopback)
  ) {
    throw new Error(name + "_must_use_https_outside_loopback");
  }
  if (parsed.username || parsed.password || parsed.search || parsed.hash) {
    throw new Error(name + "_must_not_contain_credentials_query_or_fragment");
  }
  return parsed.href;
}

function validateConfig(value) {
  if (!value || value.enabled !== "true") return null;
  const required = [
    "clientId",
    "tenantId",
    "apiScope",
    "redirectUri",
    "logoutRedirectUri"
  ];
  for (const key of required) {
    if (typeof value[key] !== "string" || value[key].trim() === "") {
      throw new Error("auth_configuration_incomplete");
    }
  }
  if (
    !/^[0-9a-f-]{36}$/i.test(value.clientId) ||
    !/^[0-9a-f-]{36}$/i.test(value.tenantId)
  ) {
    throw new Error("auth_application_identifiers_invalid");
  }
  const apiScope = value.apiScope.trim();
  if (
    apiScope.length > 256 ||
    !/^api:\/\/[0-9a-f-]{36}\/access_as_user$/i.test(apiScope)
  ) {
    throw new Error("crm_api_scope_invalid");
  }
  const redirectUri = safeLocalRedirect(value.redirectUri, "redirect_uri");
  const logoutRedirectUri = safeLocalRedirect(
    value.logoutRedirectUri,
    "logout_redirect_uri"
  );
  return {
    clientId: value.clientId,
    tenantId: value.tenantId,
    authority: "https://login.microsoftonline.com/" + value.tenantId,
    apiScopes: [apiScope],
    redirectUri,
    logoutRedirectUri
  };
}

export async function initializeAuth() {
  if (initPromise) return initPromise;
  initPromise = (async () => {
    const response = await fetch("/auth-config.json", {
      method: "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" }
    });
    if (!response.ok) throw new Error("auth_configuration_unavailable");
    const raw = await response.json();
    config = validateConfig(raw);
    if (!config) return blankState();

    client = await createStandardPublicClientApplication({
      auth: {
        clientId: config.clientId,
        authority: config.authority,
        redirectUri: config.redirectUri,
        postLogoutRedirectUri: config.logoutRedirectUri,
        navigateToLoginRequestUrl: false
      },
      cache: {
        cacheLocation: "sessionStorage"
      },
      system: {
        loggerOptions: {
          piiLoggingEnabled: false,
          loggerCallback: (_level, _message, containsPii) => {
            if (containsPii) return;
          }
        }
      }
    });

    const redirectResult = await client.handleRedirectPromise();
    if (redirectResult?.account) {
      client.setActiveAccount(redirectResult.account);
    }
    const active = client.getActiveAccount();
    const accounts = client.getAllAccounts();
    activeAccount = active || (accounts.length === 1 ? accounts[0] : null);
    if (activeAccount) client.setActiveAccount(activeAccount);
    return getAuthState();
  })().catch((error) => {
    initPromise = null;
    throw error;
  });
  return initPromise;
}

export function getAuthState() {
  if (!config || !client) return blankState();
  activeAccount = client.getActiveAccount() || activeAccount;
  return {
    configured: true,
    signedIn: Boolean(activeAccount),
    status: activeAccount ? "signed_in" : "signed_out"
  };
}

export async function signIn() {
  await initializeAuth();
  if (!config || !client) throw new Error("entra_sign_in_not_configured");
  await client.loginRedirect({
    scopes: config.apiScopes,
    redirectUri: config.redirectUri
  });
}

export async function signOut() {
  await initializeAuth();
  if (!config || !client || !activeAccount) return;
  await client.logoutRedirect({
    account: activeAccount,
    postLogoutRedirectUri: config.logoutRedirectUri
  });
}

export async function getCrmAccessToken() {
  await initializeAuth();
  if (!config || !client) throw new Error("entra_sign_in_not_configured");
  activeAccount = client.getActiveAccount() || activeAccount;
  if (!activeAccount) return null;
  try {
    const result = await client.acquireTokenSilent({
      account: activeAccount,
      scopes: config.apiScopes
    });
    return result.accessToken;
  } catch (error) {
    if (error instanceof InteractionRequiredAuthError) {
      await client.acquireTokenRedirect({
        account: activeAccount,
        scopes: config.apiScopes,
        redirectUri: config.redirectUri
      });
      return null;
    }
    throw new Error("crm_token_acquisition_failed");
  }
}
