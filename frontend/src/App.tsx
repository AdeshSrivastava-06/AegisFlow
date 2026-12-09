import { useCallback, useEffect, useState } from "react";
import {
  AgentItem,
  api,
  ApiError,
  clearStoredAdminKey,
  getStoredAdminKey,
  HealthResponse,
  setUnauthorizedHandler,
} from "./api";
import { AppShell, NavTab } from "./components/AppShell";
import { AuthGate } from "./components/AuthGate";
import { LogoMark } from "./components/LogoMark";
import { Toast, ToastMessage } from "./components/Toast";
import { LandingPage } from "./pages/LandingPage";
import { EvalsTab } from "./tabs/EvalsTab";
import { KeysTestTab } from "./tabs/KeysTestTab";
import { LiveGuardTab } from "./tabs/LiveGuardTab";
import { RollbackTab } from "./tabs/RollbackTab";

type AppRoute = "/" | "/app";
type AuthStatus = "none" | "checking" | "verified";

function normalizeRoute(pathname: string): AppRoute {
  const cleaned = pathname.replace(/\/+$/, "") || "/";
  if (cleaned === "/app" || cleaned.startsWith("/app/")) {
    return "/app";
  }
  return "/";
}

export function App() {
  const [route, setRoute] = useState<AppRoute>(() => normalizeRoute(window.location.pathname));
  const [hasStoredKey, setHasStoredKey] = useState<boolean>(() => Boolean(getStoredAdminKey()));
  const [authStatus, setAuthStatus] = useState<AuthStatus>(() =>
    getStoredAdminKey() ? "checking" : "none"
  );
  const [authMessage, setAuthMessage] = useState<string>("");
  const [activeTab, setActiveTab] = useState<NavTab>("live");
  const [agents, setAgents] = useState<AgentItem[]>([]);
  const [selectedAgent, setSelectedAgent] = useState<string>("");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<boolean>(false);
  const [toast, setToast] = useState<ToastMessage | null>(null);

  const navigate = useCallback((target: AppRoute) => {
    const normalized = normalizeRoute(target);
    if (window.location.pathname !== normalized) {
      window.history.pushState(null, "", normalized);
    }
    const stored = Boolean(getStoredAdminKey());
    setHasStoredKey(stored);
    if (normalized === "/app") {
      setAuthStatus(stored ? "checking" : "none");
    }
    setRoute(normalized);
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const initial = normalizeRoute(window.location.pathname);
    if (window.location.pathname !== initial) {
      window.history.replaceState(null, "", initial);
    }
    const handlePop = () => {
      const next = normalizeRoute(window.location.pathname);
      const stored = Boolean(getStoredAdminKey());
      setHasStoredKey(stored);
      if (next === "/app") {
        setAuthStatus(stored ? "checking" : "none");
      }
      setRoute(next);
    };
    window.addEventListener("popstate", handlePop);
    const onVisibility = () => {
      document.body.classList.toggle("tab-hidden", document.hidden);
    };
    onVisibility();
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.removeEventListener("popstate", handlePop);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, []);

  const notify = useCallback((text: string, tone: "ok" | "error" = "ok") => {
    const id = Date.now();
    setToast({ id, text, tone });
    window.setTimeout(() => {
      setToast((cur) => (cur?.id === id ? null : cur));
    }, 3000);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setHasStoredKey(false);
      setAuthStatus("none");
      setAuthMessage("Session key rejected (401). Sign in again.");
      if (window.location.pathname !== "/app") {
        window.history.pushState(null, "", "/app");
      }
      setRoute("/app");
    });
    return () => setUnauthorizedHandler(null);
  }, []);

  // Verify any stored sessionStorage key upfront whenever /app opens
  useEffect(() => {
    if (route !== "/app" || authStatus !== "checking") return;
    const stored = getStoredAdminKey();
    if (!stored) {
      setHasStoredKey(false);
      setAuthStatus("none");
      return;
    }

    let cancelled = false;
    api
      .verifyAdminKey(stored)
      .then(() => {
        if (cancelled) return;
        setHasStoredKey(true);
        setAuthMessage("");
        setAuthStatus("verified");
      })
      .catch((err) => {
        if (cancelled) return;
        clearStoredAdminKey();
        setHasStoredKey(false);
        setAuthStatus("none");
        if (err instanceof ApiError && err.status === 401) {
          setAuthMessage("Saved session key was rejected (401). Sign in again.");
        } else if (err instanceof ApiError && err.status === 403) {
          setAuthMessage("An admin-role API key is required for the dashboard.");
        } else {
          setAuthMessage("Could not verify saved session key. Sign in again.");
        }
      });

    return () => {
      cancelled = true;
    };
  }, [route, authStatus]);

  const loadShellData = useCallback(async () => {
    try {
      const h = await api.getHealth();
      setHealth(h);
      setHealthError(false);
    } catch {
      setHealthError(true);
    }
    if (getStoredAdminKey()) {
      try {
        const list = await api.getAgents();
        setAgents(list);
      } catch {
        // 401 handled globally by unauthorizedHandler
      }
    }
  }, []);

  useEffect(() => {
    if (route !== "/app" || authStatus !== "verified") return;
    loadShellData();
    const timer = window.setInterval(() => {
      if (!document.hidden) loadShellData();
    }, 8000);
    return () => window.clearInterval(timer);
  }, [route, authStatus, loadShellData]);

  function handleSignOut() {
    clearStoredAdminKey();
    setHasStoredKey(false);
    setAuthStatus("none");
    setAuthMessage("");
  }

  if (route === "/") {
    return (
      <LandingPage
        onOpenDashboard={() => navigate("/app")}
        hasStoredKey={hasStoredKey}
        onSignOut={handleSignOut}
      />
    );
  }

  if (authStatus === "checking") {
    return (
      <div
        className="relative min-h-screen flex items-center justify-center p-4"
        style={{ backgroundColor: "var(--bg-page)" }}
      >
        <div className="hero-grid-bg pointer-events-none fixed inset-0" aria-hidden="true" />
        <div
          className="relative w-full max-w-sm p-6 flex flex-col gap-3"
          style={{
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-panel)",
          }}
        >
          <LogoMark />
          <p className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
            Verifying session key...
          </p>
        </div>
      </div>
    );
  }

  if (authStatus !== "verified") {
    return (
      <AuthGate
        initialMessage={authMessage}
        onBackToLanding={() => navigate("/")}
        onAuthenticated={() => {
          setHasStoredKey(true);
          setAuthMessage("");
          setAuthStatus("verified");
        }}
      />
    );
  }

  return (
    <>
      <Toast toast={toast} onDismiss={() => setToast(null)} />
      <AppShell
        activeTab={activeTab}
        onTabChange={setActiveTab}
        agents={agents}
        selectedAgent={selectedAgent}
        onAgentChange={setSelectedAgent}
        health={health}
        healthError={healthError}
        onSignOut={handleSignOut}
        onGoHome={() => navigate("/")}
      >
        {activeTab === "live" && <LiveGuardTab selectedAgent={selectedAgent} onNotify={notify} />}
        {activeTab === "rollback" && <RollbackTab selectedAgent={selectedAgent} onNotify={notify} />}
        {activeTab === "evals" && <EvalsTab />}
        {activeTab === "keys" && (
          <KeysTestTab
            agents={agents}
            selectedAgent={selectedAgent}
            onAgentsRefresh={loadShellData}
            onNotify={notify}
          />
        )}
      </AppShell>
    </>
  );
}

export default App;
