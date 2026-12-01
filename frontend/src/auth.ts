interface OidcMetadata {
  issuer: string;
  authorization_endpoint: string;
  token_endpoint: string;
  end_session_endpoint?: string;
}

interface TokenResponse {
  access_token: string;
  token_type: string;
  id_token?: string;
  refresh_token?: string;
  expires_in?: number;
}

export interface OidcSession {
  accessToken: string;
  idToken: string;
  refreshToken: string;
  expiresAt: number;
}

export interface RefreshedOidcSession {
  accessToken: string;
  refreshToken: string;
  expiresAt: number;
}

interface OidcSettings {
  issuer: string;
  clientId: string;
  audience: string;
  redirectUri: string;
  scope: string;
}

const stateKey = "edupilot.oidc.state";
const verifierKey = "edupilot.oidc.verifier";
let callbackExchange: { url: string; result: Promise<OidcSession | null> } | null = null;

export class OidcSetupError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "OidcSetupError";
  }
}

export function oidcSettings(): OidcSettings | null {
  const { VITE_OIDC_ISSUER, VITE_OIDC_CLIENT_ID, VITE_OIDC_AUDIENCE } = import.meta.env;
  if (!VITE_OIDC_ISSUER || !VITE_OIDC_CLIENT_ID || !VITE_OIDC_AUDIENCE) return null;
  const issuer = VITE_OIDC_ISSUER;
  try {
    if (new URL(issuer).protocol !== "https:") return null;
  } catch {
    return null;
  }
  return {
    issuer,
    clientId: VITE_OIDC_CLIENT_ID,
    audience: VITE_OIDC_AUDIENCE,
    redirectUri: import.meta.env.VITE_OIDC_REDIRECT_URI || window.location.origin,
    scope: import.meta.env.VITE_OIDC_SCOPE || "openid profile email",
  };
}

async function loadMetadata(settings: OidcSettings): Promise<OidcMetadata> {
  let response: Response;
  try {
    response = await fetch(`${settings.issuer.replace(/\/$/, "")}/.well-known/openid-configuration`, {
      headers: { Accept: "application/json" },
    });
  } catch {
    throw new OidcSetupError("Could not reach the OIDC provider discovery endpoint.");
  }
  if (!response.ok) {
    throw new OidcSetupError(`OIDC discovery failed (${response.status}).`);
  }
  const metadata: unknown = await response.json();
  if (
    typeof metadata !== "object" ||
    metadata === null ||
    !("issuer" in metadata) ||
    !("authorization_endpoint" in metadata) ||
    !("token_endpoint" in metadata) ||
    metadata.issuer !== settings.issuer ||
    typeof metadata.authorization_endpoint !== "string" ||
    typeof metadata.token_endpoint !== "string"
  ) {
    throw new OidcSetupError("The OIDC provider returned invalid discovery metadata.");
  }
  const authorizationEndpoint = new URL(metadata.authorization_endpoint);
  const tokenEndpoint = new URL(metadata.token_endpoint);
  if (authorizationEndpoint.protocol !== "https:" || tokenEndpoint.protocol !== "https:") {
    throw new OidcSetupError("OIDC authorization and token endpoints must use HTTPS.");
  }
  if ("end_session_endpoint" in metadata && metadata.end_session_endpoint !== undefined) {
    if (typeof metadata.end_session_endpoint !== "string") {
      throw new OidcSetupError("The OIDC provider returned an invalid logout endpoint.");
    }
    if (new URL(metadata.end_session_endpoint).protocol !== "https:") {
      throw new OidcSetupError("The OIDC logout endpoint must use HTTPS.");
    }
  }
  return metadata as OidcMetadata;
}

export function createLogoutUrl(
  metadata: OidcMetadata,
  settings: OidcSettings,
  idToken: string,
): string {
  if (!metadata.end_session_endpoint) {
    throw new OidcSetupError("The OIDC provider does not support sign-out.");
  }
  const logout = new URL(metadata.end_session_endpoint);
  logout.searchParams.set("client_id", settings.clientId);
  logout.searchParams.set("id_token_hint", idToken);
  logout.searchParams.set("post_logout_redirect_uri", settings.redirectUri);
  return logout.toString();
}

function clearCallbackUrl(): void {
  window.history.replaceState({}, "", window.location.pathname);
}

function randomVerifier(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

async function challengeFor(verifier: string): Promise<string> {
  const bytes = new TextEncoder().encode(verifier);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return btoa(String.fromCharCode(...new Uint8Array(digest)))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replace(/=+$/, "");
}

export async function beginSignIn(): Promise<void> {
  const settings = oidcSettings();
  if (!settings) {
    throw new OidcSetupError("Set VITE_OIDC_ISSUER, VITE_OIDC_CLIENT_ID, and VITE_OIDC_AUDIENCE.");
  }
  const metadata = await loadMetadata(settings);
  const state = randomVerifier();
  const verifier = randomVerifier();
  sessionStorage.setItem(stateKey, state);
  sessionStorage.setItem(verifierKey, verifier);
  const authorize = new URL(metadata.authorization_endpoint);
  authorize.search = new URLSearchParams({
    client_id: settings.clientId,
    redirect_uri: settings.redirectUri,
    response_type: "code",
    scope: settings.scope,
    state,
    code_challenge: await challengeFor(verifier),
    code_challenge_method: "S256",
    audience: settings.audience,
  }).toString();
  window.location.assign(authorize.toString());
}

export function completeSignIn(): Promise<OidcSession | null> {
  const callbackUrl = window.location.href;
  const query = new URLSearchParams(window.location.search);
  if (!query.has("code") && !query.has("error")) return Promise.resolve(null);
  if (callbackExchange?.url === callbackUrl) return callbackExchange.result;
  const result = Promise.resolve().then(completeSignInCallback);
  callbackExchange = { url: callbackUrl, result };
  return result;
}

async function completeSignInCallback(): Promise<OidcSession> {
  const query = new URLSearchParams(window.location.search);
  const code = query.get("code");
  const providerError = query.get("error");
  if (providerError) {
    const description = query.get("error_description");
    clearCallbackUrl();
    sessionStorage.removeItem(stateKey);
    sessionStorage.removeItem(verifierKey);
    throw new OidcSetupError(description || "The OIDC provider could not sign you in.");
  }

  const settings = oidcSettings();
  if (!settings) throw new OidcSetupError("OIDC frontend configuration is incomplete.");
  const state = sessionStorage.getItem(stateKey);
  const verifier = sessionStorage.getItem(verifierKey);
  sessionStorage.removeItem(stateKey);
  sessionStorage.removeItem(verifierKey);
  if (!state || !verifier || query.get("state") !== state) {
    clearCallbackUrl();
    throw new OidcSetupError("The OIDC sign-in state could not be verified. Please try again.");
  }

  const metadata = await loadMetadata(settings);
  const response = await fetch(metadata.token_endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({
      grant_type: "authorization_code",
      client_id: settings.clientId,
      redirect_uri: settings.redirectUri,
      code: code ?? "",
      code_verifier: verifier,
    }),
  });
  clearCallbackUrl();
  if (!response.ok) {
    throw new OidcSetupError(`OIDC token exchange failed (${response.status}).`);
  }
  const token: unknown = await response.json();
  if (
    typeof token !== "object" ||
    token === null ||
    !("access_token" in token) ||
    typeof token.access_token !== "string" ||
    !token.access_token ||
    !("token_type" in token) ||
    typeof token.token_type !== "string" ||
    token.token_type.toLowerCase() !== "bearer" ||
    !("id_token" in token) ||
    typeof token.id_token !== "string" ||
    !token.id_token ||
    !("refresh_token" in token) ||
    typeof token.refresh_token !== "string" ||
    !token.refresh_token ||
    !("expires_in" in token) ||
    typeof token.expires_in !== "number" ||
    !Number.isFinite(token.expires_in) ||
    token.expires_in <= 0
  ) {
    throw new OidcSetupError("The OIDC provider did not return a renewable sign-in session.");
  }
  const session = token as TokenResponse;
  return {
    accessToken: session.access_token,
    idToken: session.id_token!,
    refreshToken: session.refresh_token!,
    expiresAt: Date.now() + session.expires_in! * 1000,
  };
}

export async function refreshAccessToken(refreshToken: string): Promise<RefreshedOidcSession> {
  const settings = oidcSettings();
  if (!settings) throw new OidcSetupError("OIDC frontend configuration is incomplete.");
  const metadata = await loadMetadata(settings);

  let response: Response;
  try {
    response = await fetch(metadata.token_endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        grant_type: "refresh_token",
        client_id: settings.clientId,
        refresh_token: refreshToken,
      }),
    });
  } catch {
    throw new OidcSetupError("Could not reach the organization token endpoint to renew sign-in.");
  }
  if (!response.ok) {
    throw new OidcSetupError(`Organization sign-in renewal failed (${response.status}). Please sign in again.`);
  }

  const token: unknown = await response.json();
  if (
    typeof token !== "object" ||
    token === null ||
    !("access_token" in token) ||
    typeof token.access_token !== "string" ||
    !token.access_token ||
    !("token_type" in token) ||
    typeof token.token_type !== "string" ||
    token.token_type.toLowerCase() !== "bearer" ||
    !("expires_in" in token) ||
    typeof token.expires_in !== "number" ||
    !Number.isFinite(token.expires_in) ||
    token.expires_in <= 0
  ) {
    throw new OidcSetupError("The organization returned an invalid renewed access token.");
  }
  const expiresIn = token.expires_in;
  const session = token as TokenResponse;
  return {
    accessToken: session.access_token,
    refreshToken:
      typeof session.refresh_token === "string" && session.refresh_token
        ? session.refresh_token
        : refreshToken,
    expiresAt: Date.now() + expiresIn * 1000,
  };
}

export async function beginSignOut(idToken: string): Promise<void> {
  const settings = oidcSettings();
  if (!settings) {
    throw new OidcSetupError("OIDC frontend configuration is incomplete.");
  }
  const metadata = await loadMetadata(settings);
  window.location.assign(createLogoutUrl(metadata, settings, idToken));
}
