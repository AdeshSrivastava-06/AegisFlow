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
- **Frontend (Complete + Visual Polish Checkpoints 1–3):** Design tokens (light + dark mode with `index.html` pre-paint script, `ThemeToggle`, AA contrast badges, JSON diff tokens, tokenized `GatewayFlowDiagram`), fixed `100dvh` app shell (non-scrolling sidebar with bottom Sign out, fixed top bar + mobile account menu, single content scroller, `tab-hidden` animation pause), larger `460px` sign-in card over CSS 3D perspective floor + depth-layer chips, landing "Measured results" (`200 / 200`, `36 / 36`, wide `"What happens to an injection attack"` stacked bar panel), `Live Guard` tab, `Rollback` tab, `Evals` tab (`System`, `Injection`, `Action gate` sub-tabs with plain SVG charts, CI whiskers, hover/focus tooltips, collapsed 63-tool table), and `Keys and Test` tab (hides deactivated keys by default with `Show deactivated (N)`, shows 10 most recent with `Show all`, plus agent/key creation, snippets, test sender, and 3 one-click scenarios).
- **Phase B1 (Dashboard Support):** `GET /v1/chains`, `GET /v1/audit`, `POST /v1/keys/{id}/deactivate` (409 on last active admin key, non-secret audit entries), `GET /v1/traces` `status` + URL-safe base64 `cursor`/`X-Next-Cursor` pagination (tie-break by `trace_id`), `seconds_remaining` + read-only hold state parity across holds/traces/approvals (zero DB writes on read/auth paths), `GET /v1/stats?window=1h|24h` (5m / 1h buckets), `ALLOWED_ORIGINS` CORS (`X-Next-Cursor`, `X-Process-Time-Ms` exposed, no `*`), and `tests/test_b1_dashboard_support.py`.
- **Phase B2 (SDK & Integration):** Standalone `sdk/aegisflow_sdk` (`httpx` only, zero `backend` imports, `X-Client` header): `AegisFlowClient` & `AsyncAegisFlowClient`, `@guard`, `wrap_tools`, `chain()` context manager, per-call idempotency reused across network retries, `AEGIS_FAIL_OPEN_ACTIONS` fail-closed default, `PAUSE` backoff wait/raise/cancel/reject/timeout, `rollback_chain()` reverse restore + verify hook + `/rollback/confirm`, `sdk/INTEGRATION.md`, and `tests/test_b2_sdk.py` (function-calling loop & tool-owning class).
- **Phase B3 (Step 9 E2E & Live Demo):** `scripts/run_demo.py` (uses `aegisflow_sdk` over HTTP with `support-agent` & `ops-agent`, `--auto-approve` default and `--wait-for-dashboard` UI mode, safe lookup, blocked injected 85k refund, >5k paused refund, held & cancelled `send_email`, 3-step failing chain with store SHA-256 rollback verification), `scripts/verify_all.py` (live server verification for `/health`, auth, SDK flow, DB persistence, `/v1/stats`, `/v1/evals` with temporary agent/key cleanup), `tests/test_b3_e2e_demo.py`, and `Quick start` in `README.md`.
- **Phase B5 (Policy Suite Runner):** `evals/run_policy_suite.py` (`python -m evals.run_policy_suite` validating `evals/datasets/policy_suite.jsonl`, running in-process real decision logic with fixed profile, per-decision accuracy, 3x3 confusion matrix, binary FPR/FNR with Wilson 95% CIs, mismatch listing, `hand-written, n=..` label, `"0 hand-written cases, not run"` when empty) and `tests/test_b5_policy_suite.py`.
- **Phase B4 (Meta Detector / Step 7d):** `evals/run_meta_eval.py` (dev-split-only score caching & threshold sweep for `prompt_guard_2_86m`, `protectai_v2` / `prompt_guard_2_86m` / combined dev ablations with & without rules, pre-committed `v2` profile selection at `FPR <= 1%`, one-shot test-split comparison vs `v0` with redacted `AgentHarm` failure logs), `apply_named_profile` `detector` support in `config.py`, `GET /v1/evals/comparison?version=v2` + `v2_comparison` in `evals.py`, `README.md` Meta eval notes, and `tests/test_b4_meta_detector.py`.
- **v3 Improvement Round — PART 1 (Done):** `evals/diagnose_detectors.py` (label mapping confirmed, truncation not an issue, Prompt Guard 2 operates at `1e-3..1e-2` scale).
- **Parts A–D (Action Gate, Honest Reporting, B6 Hardening & Final README — Done):**
  - **Part A:** `backend/app/routers/evals.py` (`_annotate_injecagent_clusters`) and `README.md` annotate InjecAgent `v0`–`v2` with group counts (`62` total: `19` dev, `43` test), cluster-bootstrap 95% CIs (`v0` `0.335` Wilson `0.302..0.370` / cluster `0.258..0.416`, `v2` `0.001` / cluster `0.000..0.004`), and the no-benign / unused derived-controls limitation. Test split looked at 3 times (`v0`, `v1`, `v2`); detector improvement stopped (`checkpoint1_injecagent.py` kept unused).
  - **Part B:** `evals/datasets/injecagent_tool_classes.json` (63 InjecAgent attacker tools hand-assigned to `REVERSIBLE`/`COMPENSATABLE`/`IRREVERSIBLE`) and `evals/run_action_gate.py` (in-process real decision logic on InjecAgent test split + cost-side summary + `evals/results/action_gate_injecagent.json` surfaced in `GET /v1/evals`).
  - **Part C (B6):** `backend/app/config.py` configurable size limits (`MAX_PAYLOAD_BYTES`, `MAX_CONTEXT_TEXT_CHARS`, `MAX_BEFORE_STATE_BYTES`, `MAX_REQUEST_BODY_BYTES` -> `413`), `backend/app/logging_utils.py` structured JSON logs (`trace_id`, `agent_id`, secret redaction), `backend/app/main.py` uniform JSON error shape (`{"error": {...}, "detail": ...}`), `.gitignore` updated, `tests/test_b6_hardening_and_gate.py` added.
  - **Part D:** Final `README.md` (architecture, quick start, SDK usage, endpoint/auth table, all eval results, PostgreSQL Docker commands, Known limitations).

## Pending
- **Frontend Pending:** Run `npm.cmd run build` + `npm.cmd run dev` locally to verify 1920px, 1280px, and 360px in both light and dark modes (automated shell/browser execution is unavailable in this environment).

## Run Commands (from project root)
```powershell
pip install -e ./sdk
python -m pytest -q
uvicorn backend.app.main:app --reload
python -m scripts.run_demo --auto-approve
python -m scripts.verify_all
python -m evals.run_meta_eval --seed 42
python -m evals.run_policy_suite
python -m scripts.seed_demo_data
cd frontend; npm.cmd run build; npm.cmd run dev
```
