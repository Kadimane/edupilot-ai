import { useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import {
  beginSignIn,
  beginSignOut,
  completeSignIn,
  oidcSettings,
  refreshAccessToken,
} from "./auth";
import { Approvals } from "./components/Approvals";
import { Assistant } from "./components/Assistant";
import { AuditHistory } from "./components/AuditHistory";
import { Dashboard } from "./components/Dashboard";
import { Icon } from "./components/Icon";
import { Records } from "./components/Records";
import type { Membership, School } from "./types";

type Screen = "dashboard" | "assistant" | "approvals" | "records" | "audit";
type AuthState = "checking" | "setup" | "signed_out" | "error" | "authenticated";

const navigation: { id: Screen; label: string; icon: "grid" | "spark" | "inbox" | "users" | "history" }[] = [
  { id: "dashboard", label: "Dashboard", icon: "grid" },
  { id: "assistant", label: "AI Assistant", icon: "spark" },
  { id: "approvals", label: "Approval inbox", icon: "inbox" },
  { id: "records", label: "Students & classes", icon: "users" },
  { id: "audit", label: "Audit history", icon: "history" },
];

export default function App() {
  const [authState, setAuthState] = useState<AuthState>("checking");
  const [authError, setAuthError] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [idToken, setIdToken] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState<string | null>(null);
  const [tokenExpiresAt, setTokenExpiresAt] = useState<number | null>(null);
  const [schools, setSchools] = useState<School[]>([]);
  const [schoolId, setSchoolId] = useState("");
  const [membership, setMembership] = useState<Membership | null>(null);
  const [schoolLoading, setSchoolLoading] = useState(false);
  const [schoolError, setSchoolError] = useState<string | null>(null);
  const [screen, setScreen] = useState<Screen>("dashboard");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    let active = true;
    async function initialize() {
      try {
        if (!oidcSettings()) {
          if (active) setAuthState("setup");
          return;
        }
        const accessToken = await completeSignIn();
        if (active) {
          if (accessToken) {
            setToken(accessToken.accessToken);
            setIdToken(accessToken.idToken);
            setRefreshToken(accessToken.refreshToken);
            setTokenExpiresAt(accessToken.expiresAt);
            setAuthState("authenticated");
          } else {
            setAuthState("signed_out");
          }
        }
      } catch (reason) {
        if (!active) return;
        setAuthError(reason instanceof Error ? reason.message : "Sign-in could not be completed.");
        setAuthState("error");
      }
    }
    void initialize();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!refreshToken || tokenExpiresAt === null) return;
    let active = true;
    const refreshDelay = Math.max(tokenExpiresAt - Date.now() - 60_000, 0);
    const timer = window.setTimeout(() => {
      void refreshAccessToken(refreshToken)
        .then((session) => {
          if (!active) return;
          setToken(session.accessToken);
          setRefreshToken(session.refreshToken);
          setTokenExpiresAt(session.expiresAt);
        })
        .catch(() => {
          if (!active) return;
          setToken(null);
          setIdToken(null);
          setRefreshToken(null);
          setTokenExpiresAt(null);
          setSchools([]);
          setSchoolId("");
          setMembership(null);
          setAuthError("Your organization session expired or could not be renewed. Please sign in again.");
          setAuthState("error");
        });
    }, refreshDelay);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [refreshToken, tokenExpiresAt]);

  useEffect(() => {
    if (!token) return;
    let active = true;
    async function loadSchools() {
      setSchoolLoading(true);
      setSchoolError(null);
      try {
        const availableSchools = await api.schools(token!);
        if (!active) return;
        setSchools(availableSchools);
        setSchoolId((current) =>
          current && availableSchools.some((school) => school.id === current)
            ? current
            : (availableSchools[0]?.id ?? ""),
        );
      } catch (reason) {
        if (!active) return;
        setSchoolError(reason instanceof Error ? reason.message : "Schools could not be loaded.");
      } finally {
        if (active) setSchoolLoading(false);
      }
    }
    void loadSchools();
    return () => {
      active = false;
    };
  }, [token]);

  useEffect(() => {
    if (!token || !schoolId) {
      return;
    }
    let active = true;
    async function loadMembership() {
      try {
        const currentMembership = await api.membership(token!, schoolId);
        if (active) setMembership(currentMembership);
      } catch (reason) {
        if (!active) return;
        setSchoolError(reason instanceof Error ? reason.message : "School access could not be verified.");
      }
    }
    void loadMembership();
    return () => {
      active = false;
    };
  }, [schoolId, token]);

  const activeMembership = membership?.school_id === schoolId ? membership : null;

  async function signIn() {
    setAuthError(null);
    try {
      await beginSignIn();
    } catch (reason) {
      setAuthError(reason instanceof Error ? reason.message : "The OIDC sign-in could not start.");
    }
  }

  function signOut() {
    const sessionIdToken = idToken;
    setToken(null);
    setIdToken(null);
    setRefreshToken(null);
    setTokenExpiresAt(null);
    setSchools([]);
    setSchoolId("");
    setMembership(null);
    setScreen("dashboard");
    setAuthError(null);
    setAuthState(oidcSettings() ? "signed_out" : "setup");
    sessionStorage.removeItem("edupilot.oidc.state");
    sessionStorage.removeItem("edupilot.oidc.verifier");
    if (sessionIdToken) {
      void beginSignOut(sessionIdToken).catch((reason: unknown) => {
        setAuthError(reason instanceof Error ? reason.message : "The organization sign-out could not complete.");
      });
    }
  }

  if (authState !== "authenticated" || !token) {
    return (
      <SignInScreen
        error={authError}
        onSignIn={() => void signIn()}
        state={authState}
      />
    );
  }

  if (schoolLoading || (schoolId && !activeMembership && !schoolError)) {
    return <CenteredState><span className="loader" />Loading your school workspace…</CenteredState>;
  }

  if (schoolError) {
    return (
      <SignInScreen
        error={schoolError}
        onSignIn={signOut}
        state="error"
        title="We couldn’t connect to your school"
        buttonLabel="Sign out"
      />
    );
  }

  if (!schools.length) {
    return (
      <SignInScreen
        error={null}
        onSignIn={signOut}
        state="error"
        title="No school access found"
        description="This identity is authenticated, but it does not have an active school membership. Ask a school administrator to provision access."
        buttonLabel="Sign out"
      />
    );
  }

  const currentSchool = schools.find((school) => school.id === schoolId);
  if (!currentSchool || !activeMembership) {
    return <CenteredState><span className="loader" />Verifying school access…</CenteredState>;
  }

  function selectScreen(next: Screen) {
    setScreen(next);
    setMobileNavOpen(false);
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNavOpen ? "sidebar-open" : ""}`}>
        <a aria-label="EduPilot home" className="brand-lockup" href="#" onClick={(event) => { event.preventDefault(); selectScreen("dashboard"); }}>
          <span className="brand-mark"><Icon name="school" /></span>
          <span className="brand-name">edu<span>pilot</span><small>AI SCHOOL OPERATIONS</small></span>
        </a>
        <div className="school-switcher">
          <span className="school-mark"><Icon name="school" /></span>
          <label>
            <small>WORKSPACE</small>
            <select
              aria-label="Select school"
              onChange={(event) => {
                setMembership(null);
                setSchoolError(null);
                setSchoolId(event.target.value);
              }}
              value={schoolId}
            >
              {schools.map((school) => <option key={school.id} value={school.id}>{school.name}</option>)}
            </select>
          </label>
          <Icon className="switcher-chevron" name="chevron" />
        </div>
        <nav aria-label="Main navigation" className="main-navigation">
          <span className="nav-section-label">WORKSPACE</span>
          {navigation.map((item) => (
            <button
              aria-current={screen === item.id ? "page" : undefined}
              className={`nav-item ${screen === item.id ? "nav-active" : ""}`}
              key={item.id}
              onClick={() => selectScreen(item.id)}
              type="button"
            >
              <Icon name={item.icon} />
              <span>{item.label}</span>
              {item.id === "approvals" && activeMembership.role === "school_admin" && <span className="nav-role-dot" aria-label="Administrator feature" />}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="security-note"><Icon name="shield" /><span>School-scoped access<br /><small>Protected by your organization</small></span></div>
          <div className="user-profile">
            <span className="profile-avatar">ED</span>
            <span className="profile-copy"><strong>School account</strong><small>{activeMembership.role.replaceAll("_", " ")}</small></span>
            <button aria-label="Sign out" className="signout-button" onClick={signOut} title="Sign out" type="button"><Icon name="arrow" /></button>
          </div>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <button aria-expanded={mobileNavOpen} aria-label="Toggle navigation" className="mobile-menu" onClick={() => setMobileNavOpen((open) => !open)} type="button"><Icon name="menu" /></button>
          <div className="breadcrumb"><span>{currentSchool.name}</span><Icon name="chevron" /><strong>{navigation.find((item) => item.id === screen)?.label}</strong></div>
          <div className="topbar-right">
            <span className="role-pill"><span />{activeMembership.role.replaceAll("_", " ")}</span>
            <span className="topbar-avatar">ED</span>
          </div>
        </header>
        <main className="content-area">
          {screen === "dashboard" && <Dashboard key={schoolId} membership={activeMembership} schoolId={schoolId} token={token} />}
          {screen === "assistant" && <Assistant schoolId={schoolId} token={token} />}
          {screen === "approvals" && <Approvals key={schoolId} membership={activeMembership} schoolId={schoolId} token={token} />}
          {screen === "records" && <Records schoolId={schoolId} token={token} />}
          {screen === "audit" && <AuditHistory key={schoolId} membership={activeMembership} schoolId={schoolId} token={token} />}
        </main>
      </div>
      {mobileNavOpen && <button aria-label="Close navigation" className="mobile-scrim" onClick={() => setMobileNavOpen(false)} type="button" />}
    </div>
  );
}

function SignInScreen({
  state,
  error,
  onSignIn,
  title,
  description,
  buttonLabel,
}: {
  state: AuthState;
  error: string | null;
  onSignIn: () => void;
  title?: string;
  description?: string;
  buttonLabel?: string;
}) {
  const configured = Boolean(oidcSettings());
  const message = state === "checking"
    ? "Checking secure sign-in configuration…"
    : description ??
      (state === "setup"
        ? "Connect your trusted identity provider to securely access school operations."
        : "Sign in with your organization account to continue.");

  return (
    <main className="auth-page">
      <div className="auth-decoration"><span /><span /><span /></div>
      <section className="auth-card">
        <a aria-label="EduPilot AI" className="auth-brand" href="#" onClick={(event) => event.preventDefault()}>
          <span className="brand-mark"><Icon name="school" /></span>
          <span className="brand-name">edu<span>pilot</span><small>AI SCHOOL OPERATIONS</small></span>
        </a>
        <div className="auth-emblem"><Icon name="shield" /></div>
        <span className="eyebrow">SECURE SCHOOL WORKSPACE</span>
        <h1>{title ?? (state === "setup" ? "Connect your identity provider" : "Welcome back")}</h1>
        <p>{message}</p>
        {error && <div className="auth-error" role="alert">{error}</div>}
        {state === "setup" && !configured && (
          <div className="setup-instructions">
            <strong>Configuration required</strong>
            <p>Set <code>VITE_OIDC_ISSUER</code>, <code>VITE_OIDC_CLIENT_ID</code>, and <code>VITE_OIDC_AUDIENCE</code> in <code>frontend/.env</code>. Register this app as a public Authorization Code + PKCE client with the redirect URI shown there.</p>
          </div>
        )}
        {configured && state !== "checking" ? (
          <button className="button button-primary auth-button" onClick={onSignIn} type="button">
            {buttonLabel ?? "Continue with organization"}<Icon name="arrow" />
          </button>
        ) : state === "checking" ? (
          <div className="auth-check"><span className="loader" />Checking configuration…</div>
        ) : null}
        <div className="auth-footer"><Icon name="shield" />Authentication is verified by your organization</div>
      </section>
      <footer className="auth-legal">EduPilot AI <span>·</span> School operations, thoughtfully connected.</footer>
    </main>
  );
}

function CenteredState({ children }: { children: ReactNode }) {
  return <main className="centered-state">{children}</main>;
}
