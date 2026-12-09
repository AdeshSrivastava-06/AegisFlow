import React, { useEffect, useRef, useState } from "react";
import { BarChart3, KeyRound, LogOut, RotateCcw, ShieldCheck, User } from "lucide-react";
import { AgentItem, HealthResponse } from "../api";
import { Button } from "./Button";
import { LogoMark } from "./LogoMark";
import { Select } from "./Select";
import { ThemeToggle } from "./ThemeToggle";

export type NavTab = "live" | "rollback" | "evals" | "keys";

const NAV_ITEMS: { id: NavTab; label: string; shortLabel: string; icon: React.ComponentType<{ size?: number }> }[] = [
  { id: "live", label: "Live Guard", shortLabel: "Guard", icon: ShieldCheck },
  { id: "rollback", label: "Rollback", shortLabel: "Rollback", icon: RotateCcw },
  { id: "evals", label: "Evals", shortLabel: "Evals", icon: BarChart3 },
  { id: "keys", label: "Keys and Test", shortLabel: "Keys", icon: KeyRound },
];

interface AppShellProps {
  activeTab: NavTab;
  onTabChange: (tab: NavTab) => void;
  agents: AgentItem[];
  selectedAgent: string;
  onAgentChange: (agentId: string) => void;
  health: HealthResponse | null;
  healthError: boolean;
  onSignOut: () => void;
  onGoHome?: () => void;
  children: React.ReactNode;
}

export function AppShell({
  activeTab,
  onTabChange,
  agents,
  selectedAgent,
  onAgentChange,
  health,
  healthError,
  onSignOut,
  onGoHome,
  children,
}: AppShellProps) {
  const activeTitle = NAV_ITEMS.find((n) => n.id === activeTab)?.label || "Live Guard";
  const connected = !healthError && health?.status === "ok";
  const [accountOpen, setAccountOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!accountOpen) return;
    const onDocClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setAccountOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setAccountOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    window.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      window.removeEventListener("keydown", onKey);
    };
  }, [accountOpen]);

  return (
    <div
      className="h-[100dvh] overflow-hidden flex flex-col md:flex-row"
      style={{ backgroundColor: "var(--bg-page)" }}
    >
      {/* Desktop fixed sidebar (Sign out pinned at bottom) */}
      <aside
        className="hidden md:flex md:flex-col md:w-[220px] md:shrink-0 h-full border-r"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border)",
        }}
      >
        <div
          className="h-[52px] shrink-0 px-4 flex items-center border-b"
          style={{ borderColor: "var(--border)" }}
        >
          {onGoHome ? (
            <a
              href="/"
              onClick={(e) => {
                e.preventDefault();
                onGoHome();
              }}
              className="focus-ring inline-flex items-center"
              style={{ borderRadius: "var(--radius-control)" }}
            >
              <LogoMark />
            </a>
          ) : (
            <LogoMark />
          )}
        </div>

        <nav className="flex-1 min-h-0 overflow-y-auto p-2 flex flex-col gap-0.5" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = item.id === activeTab;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onTabChange(item.id)}
                className="focus-ring w-full flex items-center gap-2.5 px-3 py-2 text-[13px] font-medium text-left transition-colors duration-150"
                style={{
                  borderRadius: "var(--radius-control)",
                  backgroundColor: active ? "var(--accent-soft)" : "transparent",
                  color: active ? "var(--accent)" : "var(--text-secondary)",
                }}
              >
                <Icon size={16} />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        <div className="shrink-0 p-3 border-t" style={{ borderColor: "var(--border)" }}>
          <Button
            variant="secondary"
            size="sm"
            onClick={onSignOut}
            className="w-full justify-start"
          >
            <LogOut size={14} />
            <span>Sign out</span>
          </Button>
        </div>
      </aside>

      {/* Main area (top bar fixed, only content scrolls) */}
      <div className="flex-1 min-w-0 min-h-0 flex flex-col">
        <header
          className="shrink-0 z-20 border-b px-4 py-2 md:h-[52px] md:py-0 flex flex-col gap-2 md:flex-row md:items-center md:justify-between"
          style={{
            backgroundColor: "var(--bg-surface)",
            borderColor: "var(--border)",
          }}
        >
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <span className="md:hidden">
                {onGoHome ? (
                  <a
                    href="/"
                    onClick={(e) => {
                      e.preventDefault();
                      onGoHome();
                    }}
                    className="focus-ring inline-flex items-center"
                    style={{ borderRadius: "var(--radius-control)" }}
                  >
                    <LogoMark size={16} />
                  </a>
                ) : (
                  <LogoMark size={16} />
                )}
              </span>
              <h1
                className="hidden md:block font-semibold"
                style={{ fontSize: "20px", color: "var(--text-primary)" }}
              >
                {activeTitle}
              </h1>
            </div>

            {/* Mobile status + theme + small account menu */}
            <div className="flex items-center gap-2 md:hidden">
              <span
                className="inline-flex items-center gap-1.5 text-[12px]"
                style={{ color: "var(--text-secondary)" }}
                title={health?.detector ? `ML detector: ${health.detector}` : "ML off"}
              >
                <span
                  className="inline-block w-2 h-2 rounded-full"
                  style={{
                    backgroundColor: connected ? "var(--allow-dot)" : "var(--block-dot)",
                  }}
                />
                {connected ? "Connected" : "Offline"}
              </span>
              <ThemeToggle />
              <div className="relative" ref={menuRef}>
                <button
                  type="button"
                  onClick={() => setAccountOpen((prev) => !prev)}
                  aria-label="Account menu"
                  aria-expanded={accountOpen}
                  className="focus-ring min-h-[36px] min-w-[36px] inline-flex items-center justify-center"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    color: "var(--text-secondary)",
                    border: "1px solid var(--border)",
                    borderRadius: "var(--radius-control)",
                  }}
                >
                  <User size={16} />
                </button>
                {accountOpen && (
                  <div
                    className="absolute right-0 mt-1.5 w-40 p-1.5 z-40"
                    style={{
                      backgroundColor: "var(--bg-surface)",
                      border: "1px solid var(--border)",
                      borderRadius: "var(--radius-control)",
                      boxShadow: "var(--shadow-popover)",
                    }}
                    role="menu"
                  >
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        setAccountOpen(false);
                        onSignOut();
                      }}
                      className="focus-ring w-full flex items-center gap-2 px-2.5 py-2 text-[13px] font-medium text-left"
                      style={{
                        color: "var(--text-primary)",
                        borderRadius: "var(--radius-control)",
                      }}
                    >
                      <LogOut size={14} />
                      <span>Sign out</span>
                    </button>
                  </div>
                )}
              </div>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <div className="w-full md:w-[220px]">
              <Select
                aria-label="Filter by agent"
                value={selectedAgent}
                onChange={(e) => onAgentChange(e.target.value)}
              >
                <option value="">All agents</option>
                {agents.map((a) => (
                  <option key={a.agent_id} value={a.agent_id}>
                    {a.name} ({a.agent_id})
                  </option>
                ))}
              </Select>
            </div>

            <div
              className="hidden md:flex items-center gap-2 text-[12px] whitespace-nowrap"
              style={{ color: "var(--text-secondary)" }}
              title={
                health
                  ? `DB: ${health.database} | ML: ${health.model_loaded ? health.detector : "off"}`
                  : "Backend unreachable"
              }
            >
              <span
                className="inline-block w-2 h-2 rounded-full"
                style={{
                  backgroundColor: connected ? "var(--allow-dot)" : "var(--block-dot)",
                }}
              />
              <span>
                {connected
                  ? health?.model_loaded && health?.detector
                    ? `Online (${health.detector})`
                    : "Online"
                  : "Offline"}
              </span>
            </div>

            <div className="hidden md:flex">
              <ThemeToggle />
            </div>
          </div>
        </header>

        {/* Scrollable content area */}
        <div className="flex-1 min-h-0 overflow-y-auto">
          <div className="md:hidden px-4 pt-4">
            <h1 className="font-semibold" style={{ fontSize: "20px", color: "var(--text-primary)" }}>
              {activeTitle}
            </h1>
          </div>

          <main className="w-full max-w-[1200px] mx-auto px-4 py-4 md:px-6 md:py-6 pb-24 md:pb-8 min-w-0">
            {children}
          </main>
        </div>
      </div>

      {/* Mobile fixed bottom tab bar */}
      <nav
        className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t flex items-stretch overflow-x-auto"
        style={{
          backgroundColor: "var(--bg-surface)",
          borderColor: "var(--border)",
        }}
        aria-label="Mobile navigation"
      >
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = item.id === activeTab;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onTabChange(item.id)}
              className="focus-ring flex-1 min-w-[78px] min-h-[52px] py-1.5 px-2 flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium"
              style={{
                color: active ? "var(--accent)" : "var(--text-secondary)",
                backgroundColor: active ? "var(--accent-soft)" : "transparent",
              }}
            >
              <Icon size={16} />
              <span>{item.shortLabel}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
