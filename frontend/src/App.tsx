import { useCallback, useEffect, useState } from "react";
import {
  AgentItem,
  api,
  clearStoredAdminKey,
  getStoredAdminKey,
  HealthResponse,
  setUnauthorizedHandler,
} from "./api";
import { AppShell, NavTab } from "./components/AppShell";
import { AuthGate } from "./components/AuthGate";
import { Toast, ToastMessage } from "./components/Toast";
import { LandingPage } from "./pages/LandingPage";
import { EvalsTab } from "./tabs/EvalsTab";
import { KeysTestTab } from "./tabs/KeysTestTab";
import { LiveGuardTab } from "./tabs/LiveGuardTab";
import { RollbackTab } from "./tabs/RollbackTab";

type AppRoute = "/" | "/app";

function normalizeRoute(pathname: string): AppRoute {
  const cleaned = pathname.replace(/\/+$/, "") || "/";
  if (cleaned === "/app" || cleaned.startsWith("/app/")) {
    return "/app";
  }
  return "/";
}

export function App() {
  const [route, setRoute] = useState<AppRoute>(() => normalizeRoute(window.location.pathname));
  const [hasKey, setHasKey] = useState<boolean>(() => Boolean(getStoredAdminKey()));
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
    setRoute(normalized);
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const initial = normalizeRoute(window.location.pathname);
    if (window.location.pathname !== initial) {
      window.history.replaceState(null, "", initial);
    }
    const handlePop = () => {
      setRoute(normalizeRoute(window.location.pathname));
    };
    window.addEventListener("popstate", handlePop);
    return () => window.removeEventListener("popstate", handlePop);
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
      setHasKey(false);
      setAuthMessage("Session key rejected (401). Sign in again.");
      navigate("/app");
    });
    return () => setUnauthorizedHandler(null);
  }, [navigate]);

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
    if (route !== "/app" || !hasKey) return;
    loadShellData();
    const timer = window.setInterval(() => {
      if (!document.hidden) loadShellData();
    }, 8000);
    return () => window.clearInterval(timer);
  }, [route, hasKey, loadShellData]);

  function handleSignOut() {
    clearStoredAdminKey();
    setHasKey(false);
    setAuthMessage("");
  }

  if (route === "/") {
    return <LandingPage onOpenDashboard={() => navigate("/app")} />;
  }

  if (!hasKey) {
    return (
      <AuthGate
        initialMessage={authMessage}
        onBackToLanding={() => navigate("/")}
        onAuthenticated={() => {
          setAuthMessage("");
          setHasKey(true);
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
        {activeTab === "rollback" && <RollbackTab />}
        {activeTab === "evals" && <EvalsTab />}
        {activeTab === "keys" && <KeysTestTab />}
      </AppShell>
    </>
  );
}

export default App;
