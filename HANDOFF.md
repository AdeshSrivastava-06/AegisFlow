# AegisFlow Handoff

## What This Project Is
- AegisFlow is a zero-trust control plane between AI agents and their tools that evaluates every action (`ALLOW`, `PAUSE`, or `BLOCK`), records state snapshots, manages approvals and delayed holds, and supports rollback or compensation.
- Backend: Python 3.13, FastAPI, SQLAlchemy, SQLite WAL (PostgreSQL-portable), plus an optional local open-source injection detector (`protectai_v2`) and offline evaluation harness.
- Frontend: React + Vite + Tailwind in `frontend/` (`/` public landing page, `/app` session-key gated operator dashboard).

## Working Rules
- Run all backend commands and tests from the project root using `backend.app...` imports; never put secrets or keys in code or commits (keep them in `.env` / `sessionStorage`).
- Work strictly one phase at a time, keep existing behavior and defaults intact, never load real models or datasets in unit tests (`tests/conftest.py` forces `USE_ML_INJECTION=false` before importing `backend.app.config`), and wait for the user to run PowerShell commands locally and paste real output before proceeding.
- On Windows, use `npm.cmd` (not `npm`) inside `frontend/`.

## Done
- **Steps 1–6:** Core gateway (`workspaces`, `api_keys` admin/agent roles, `agents`, `action_registry`, generic `policies`, `/evaluate`, `/approvals`, `/holds`, `/complete`, single & reverse-order `/rollback`, `/rollback/confirm`, `/chains/{id}`, `/stats`, `/traces`, pluggable ML injection signal `protectai_v2` with heuristic + fallback rules).
- **Step 7a–7c:** Synthetic system evals (200/200 chain store hash restore, latency benchmarks with `X-Process-Time-Ms`), public injection evals (`deepset`, `InjecAgent`, `AgentDojo`, `AgentHarm`) with cached ML scores, dev-only threshold analysis, `v1` named profile (`backend/app/profiles/v1.json`), and saved `v0` vs `v1` comparison endpoint (`GET /v1/evals/comparison`).
- **Frontend (Part 1 + Landing Polish):** Design tokens, app shell, sign-in gate, `Live Guard` tab, public `/` landing page (`GatewayFlowDiagram`, `LiveGuardPreview`, `Action classes` table, verified `Proof` numerals), `/app` upfront key verification, and static host rewrites (`vercel.json`, `_redirects`).
- **Phase B1 (Dashboard Support):** `GET /v1/chains`, `GET /v1/audit`, `POST /v1/keys/{id}/deactivate` (409 on last active admin key, non-secret audit entries), `GET /v1/traces` `status` + URL-safe base64 `cursor`/`X-Next-Cursor` pagination (tie-break by `trace_id`), `seconds_remaining` + read-only hold state parity across holds/traces/approvals (zero DB writes on read/auth paths), `GET /v1/stats?window=1h|24h` (5m / 1h buckets), `ALLOWED_ORIGINS` CORS (`X-Next-Cursor`, `X-Process-Time-Ms` exposed, no `*`), and `tests/test_b1_dashboard_support.py`.
- **Phase B2 (SDK & Integration):** Standalone `sdk/aegisflow_sdk` (`httpx` only, zero `backend` imports, `X-Client` header): `AegisFlowClient` & `AsyncAegisFlowClient`, `@guard`, `wrap_tools`, `chain()` context manager, per-call idempotency reused across network retries, `AEGIS_FAIL_OPEN_ACTIONS` fail-closed default, `PAUSE` backoff wait/raise/cancel/reject/timeout, `rollback_chain()` reverse restore + verify hook + `/rollback/confirm`, `sdk/INTEGRATION.md`, and `tests/test_b2_sdk.py` (function-calling loop & tool-owning class).
- **Phase B3 (Step 9 E2E & Live Demo):** `scripts/run_demo.py` (uses `aegisflow_sdk` over HTTP with `support-agent` & `ops-agent`, `--auto-approve` default and `--wait-for-dashboard` UI mode, safe lookup, blocked injected 85k refund, >5k paused refund, held & cancelled `send_email`, 3-step failing chain with store SHA-256 rollback verification), `tests/test_b3_e2e_demo.py`, and `Quick start` in `README.md`.
- **Phase B5 (Policy Suite Runner):** `evals/run_policy_suite.py` (`python -m evals.run_policy_suite` validating `evals/datasets/policy_suite.jsonl`, running in-process real decision logic with fixed profile, per-decision accuracy, 3x3 confusion matrix, binary FPR/FNR with Wilson 95% CIs, mismatch listing, `hand-written, n=..` label, `"0 hand-written cases, not run"` when empty) and `tests/test_b5_policy_suite.py`.

## Pending
- **Backend Phases:**
  - **B4:** Step 7d Meta detector (`Llama-Prompt-Guard-2-86M` dev-split calibration + one test-split run vs `v0`, named profile).
  - **B6:** Hardening & final README (payload/context size limits 413/422, structured JSON logs, consistent error JSON shape, PostgreSQL test run, final README & Known limitations).
- **Frontend Pending (after landing screenshots/approval):** `Live Guard` polish (segmented mix bar, decision chips, compact pending queue), then `Rollback`, `Evals`, and `Keys and Test` tabs.

## Run Commands (from project root)
```powershell
pip install -e ./sdk
python -m pytest -q
uvicorn backend.app.main:app --reload
python -m scripts.run_demo --auto-approve
python -m evals.run_policy_suite
python -m scripts.seed_demo_data
cd frontend; npm.cmd run build; npm.cmd run dev
```
