import React, { useState } from "react";
import { api, ApiError, setStoredAdminKey } from "../api";
import { Button } from "./Button";
import { Input } from "./Input";
import { LogoMark } from "./LogoMark";

interface AuthGateProps {
  initialMessage?: string;
  onAuthenticated: () => void;
}

export function AuthGate({ initialMessage = "", onAuthenticated }: AuthGateProps) {
  const [rawKey, setRawKey] = useState("");
  const [error, setError] = useState(initialMessage);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = rawKey.trim();
    if (!trimmed) {
      setError("Enter an admin API key.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      await api.verifyAdminKey(trimmed);
      setStoredAdminKey(trimmed);
      setRawKey("");
      onAuthenticated();
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError("An admin-role API key is required for the dashboard.");
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Cannot reach the AegisFlow backend at http://127.0.0.1:8000.");
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <div
      className="min-h-screen flex items-center justify-center p-4"
      style={{ backgroundColor: "var(--bg-page)" }}
    >
      <div
        className="w-full max-w-sm p-6"
        style={{
          backgroundColor: "var(--bg-surface)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-panel)",
        }}
      >
        <div className="mb-5">
          <LogoMark />
          <h1
            className="mt-4 font-semibold"
            style={{ fontSize: "20px", color: "var(--text-primary)" }}
          >
            Sign in
          </h1>
          <p className="mt-1 text-[13px]" style={{ color: "var(--text-secondary)" }}>
            Enter an admin API key. It stays in this browser tab session only.
          </p>
        </div>

        <form onSubmit={handleSubmit} className="flex flex-col gap-3">
          <Input
            label="Admin API key"
            type="password"
            value={rawKey}
            onChange={(e) => setRawKey(e.target.value)}
            placeholder="Paste X-API-Key"
            autoComplete="off"
            autoFocus
          />

          {error && (
            <p className="text-[12px]" style={{ color: "var(--block-fg)" }} role="alert">
              {error}
            </p>
          )}

          <Button type="submit" variant="primary" disabled={loading} className="w-full mt-1">
            {loading ? "Checking key..." : "Continue"}
          </Button>
        </form>
      </div>
    </div>
  );
}
