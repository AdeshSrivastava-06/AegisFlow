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
import { EvalsTab } from "./tabs/EvalsTab";
import { KeysTestTab } from "./tabs/KeysTestTab";
import { LiveGuardTab } from "./tabs/LiveGuardTab";
import { RollbackTab } from "./tabs/RollbackTab";

export function App() {
  const [hasKey, setHasKey] = useState<boolean>(() => Boolean(getStoredAdminKey()));
  const [authMessage, setAuthMessage] = useState<string>("");
  const [activeTab, setActiveTab] = useState<NavTab>("live");
  const [agents, setAgents] = useState<AgentItem[]>([]);
  const [selectedAgent, setSelectedAgent] = useState<string>("");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<boolean>(false);
  const [toast, setToast] = useState<ToastMessage | null>(null);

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
    });
    return () => setUnauthorizedHandler(null);
  }, []);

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
    if (!hasKey) return;
    loadShellData();
    const timer = window.setInterval(() => {
      if (!document.hidden) loadShellData();
    }, 8000);
    return () => window.clearInterval(timer);
  }, [hasKey, loadShellData]);

  function handleSignOut() {
    clearStoredAdminKey();
    setHasKey(false);
    setAuthMessage("");
  }

  if (!hasKey) {
    return (
      <AuthGate
        initialMessage={authMessage}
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
