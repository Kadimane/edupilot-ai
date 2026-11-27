interface OidcMetadata {
  issuer: string;
  authorization_endpoint: string;
  token_endpoint: string;
}

interface TokenResponse {
  access_token: string;
  token_type: string;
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
  return metadata as OidcMetadata;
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

export async function completeSignIn(): Promise<string | null> {
  const query = new URLSearchParams(window.location.search);
  const code = query.get("code");
  const providerError = query.get("error");
  if (!code && !providerError) return null;
  if (providerError) {
    const description = query.get("error_description");
    window.history.replaceState({}, "", window.location.pathname);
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
  window.history.replaceState({}, "", window.location.pathname);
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
    token.token_type.toLowerCase() !== "bearer"
  ) {
    throw new OidcSetupError("The OIDC provider did not return a bearer access token.");
  }
  return (token as TokenResponse).access_token;
}
