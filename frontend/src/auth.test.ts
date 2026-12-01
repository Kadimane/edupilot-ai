import { afterEach, describe, expect, it, vi } from "vitest";
import { completeSignIn, createLogoutUrl, refreshAccessToken, type OidcSession } from "./auth";

const issuer = "https://identity.example/realms/edupilot";
const settings = {
  issuer,
  clientId: "edupilot-frontend",
  audience: "edupilot-api",
  redirectUri: "http://localhost:5173",
  scope: "openid profile email",
};

afterEach(() => {
  sessionStorage.clear();
  window.history.replaceState({}, "", "/");
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("OIDC session handling", () => {
  it("exchanges a validated authorization callback for an access and ID token", async () => {
    vi.stubEnv("VITE_OIDC_ISSUER", issuer);
    vi.stubEnv("VITE_OIDC_CLIENT_ID", settings.clientId);
    vi.stubEnv("VITE_OIDC_AUDIENCE", settings.audience);
    window.history.replaceState({}, "", "/?code=authorization-code&state=expected-state");
    sessionStorage.setItem("edupilot.oidc.state", "expected-state");
    sessionStorage.setItem("edupilot.oidc.verifier", "pkce-verifier");
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({
          issuer,
          authorization_endpoint: `${issuer}/protocol/openid-connect/auth`,
          token_endpoint: `${issuer}/protocol/openid-connect/token`,
          end_session_endpoint: `${issuer}/protocol/openid-connect/logout`,
        })),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({
          access_token: "access-token",
          id_token: "id-token",
          refresh_token: "refresh-token",
          expires_in: 300,
          token_type: "Bearer",
        })),
      );
    vi.stubGlobal("fetch", fetchMock);

    const firstAttempt = completeSignIn();
    const replayedAttempt = completeSignIn();
    expect(firstAttempt).toBe(replayedAttempt);
    const result: OidcSession | null = await firstAttempt;

    expect(result).toMatchObject({
      accessToken: "access-token",
      idToken: "id-token",
      refreshToken: "refresh-token",
    });
    expect(result?.expiresAt).toBeGreaterThan(Date.now());
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(String(fetchMock.mock.calls[1]?.[1]?.body)).toContain("code_verifier=pkce-verifier");
    expect(window.location.search).toBe("");
    expect(sessionStorage.getItem("edupilot.oidc.state")).toBeNull();
    expect(sessionStorage.getItem("edupilot.oidc.verifier")).toBeNull();
  });

  it("clears an invalid callback so stale authorization codes cannot be retried", async () => {
    window.history.replaceState({}, "", "/?code=expired-code&state=wrong-state");
    sessionStorage.setItem("edupilot.oidc.state", "expected-state");
    sessionStorage.setItem("edupilot.oidc.verifier", "pkce-verifier");

    await expect(completeSignIn()).rejects.toThrow("sign-in state could not be verified");

    expect(window.location.search).toBe("");
    expect(sessionStorage.getItem("edupilot.oidc.state")).toBeNull();
    expect(sessionStorage.getItem("edupilot.oidc.verifier")).toBeNull();
  });

  it("renews an expiring access token with the stored refresh token", async () => {
    vi.stubEnv("VITE_OIDC_ISSUER", issuer);
    vi.stubEnv("VITE_OIDC_CLIENT_ID", settings.clientId);
    vi.stubEnv("VITE_OIDC_AUDIENCE", settings.audience);
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({
          issuer,
          authorization_endpoint: `${issuer}/protocol/openid-connect/auth`,
          token_endpoint: `${issuer}/protocol/openid-connect/token`,
        })),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({
          access_token: "renewed-access-token",
          refresh_token: "rotated-refresh-token",
          expires_in: 300,
          token_type: "Bearer",
        })),
      );
    vi.stubGlobal("fetch", fetchMock);

    const result = await refreshAccessToken("current-refresh-token");

    expect(result).toMatchObject({
      accessToken: "renewed-access-token",
      refreshToken: "rotated-refresh-token",
    });
    expect(result.expiresAt).toBeGreaterThan(Date.now());
    expect(String(fetchMock.mock.calls[1]?.[1]?.body)).toContain("grant_type=refresh_token");
    expect(String(fetchMock.mock.calls[1]?.[1]?.body)).toContain("refresh_token=current-refresh-token");
  });

  it("builds a provider logout URL with the session hint and exact return URI", () => {
    const url = new URL(createLogoutUrl(
      { issuer, authorization_endpoint: `${issuer}/auth`, token_endpoint: `${issuer}/token`, end_session_endpoint: `${issuer}/logout` },
      settings,
      "id-token-value",
    ));

    expect(url.searchParams.get("client_id")).toBe("edupilot-frontend");
    expect(url.searchParams.get("id_token_hint")).toBe("id-token-value");
    expect(url.searchParams.get("post_logout_redirect_uri")).toBe("http://localhost:5173");
  });
});
