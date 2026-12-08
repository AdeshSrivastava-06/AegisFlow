# AegisFlow

**AegisFlow is a zero-trust control plane for AI agents.** It sits between an AI agent and its tools, evaluating every proposed tool call against agent identity, workspace policy, injection heuristics, and an optional local ML prompt-injection detector before returning `ALLOW`, `PAUSE` (human approval or delayed hold), or `BLOCK`. It records execution traces, state snapshots, and reverse-order rollback/compensation workflows.

## Architecture & How It Works

```
Agent / SDK (@guard, wrap_tools, chain)
   │  POST /v1/actions/evaluate (X-API-Key, idempotency_key, before_state)
   ▼
FastAPI Gateway (backend/app/main.py)
   ├─ Auth & Agent Binding (admin vs agent-scoped key)
   ├─ Size Limits (413 on oversized payload / context_text / before_state)
   └─ Risk Engine (backend/app/risk_engine.py)
        ├─ PolicyRulesSignal (blocked_actions, restricted_fields, velocity, rules)
        ├─ InjectionHeuristicSignal (8 regex patterns + hard block rules)
        ├─ InjectionMLSignal (protectai_v2 default, capped at 60 < block_threshold=70)
        └─ Action Class Gate (IRREVERSIBLE default-PAUSE when not BLOCKed)
   │
   ├─ ALLOW  ──▶ Agent executes tool ──▶ POST /v1/actions/{trace_id}/complete
   ├─ PAUSE  ──▶ Approval / Delayed Hold ──▶ Approved/Ready ──▶ Execute ──▶ /complete
   └─ BLOCK  ──▶ Tool never runs
   │
Rollback (on chain failure): reverse-order POST /v1/actions/{trace_id}/rollback
   └─ Issues snapshot restore / compensating action; caller applies & calls /rollback/confirm
```

- **Backend (`backend/app/`):** Python 3.13, FastAPI, SQLAlchemy, SQLite WAL (PostgreSQL-portable via `DATABASE_URL`), structured JSON logs (`trace_id`, `agent_id`, secret redaction), uniform JSON errors (`{"error": {"code", "status", "message"}, "detail"}`).
- **SDK (`sdk/aegisflow_sdk/`):** Standalone `httpx`-only client (`AegisFlowClient`, `AsyncAegisFlowClient`, `@guard`, `wrap_tools`, `chain()`, `rollback_chain()`, `X-Client` header, per-call idempotency, fail-closed default).
- **Dashboard (`frontend/`):** React + Vite + Tailwind (`/` public landing page, `/app` key-gated operator console).
- **Evals (`evals/`):** Synthetic system evals, public injection evals, action-gate policy coverage, and hand-written policy suite runner.

## Quick Start

1. **Install backend & SDK:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r backend/requirements.txt
   pip install -e ./sdk
   ```
2. **Configure `.env` (never commit `.env` or keys):**
   ```powershell
   Copy-Item .env.example .env
   # Set DEMO_ADMIN_KEY in .env
   ```
3. **Run tests:**
   ```powershell
   python -m pytest -q
   ```
4. **Start server (Terminal 1) and run E2E demo (Terminal 2):**
   ```powershell
   # Terminal 1
   uvicorn backend.app.main:app --reload

   # Terminal 2
   python -m scripts.run_demo --auto-approve
   ```
5. **Start dashboard (optional, Terminal 3):**
   ```powershell
   cd frontend
   npm.cmd ci
   npm.cmd run dev
   ```

## SDK Usage

```python
from aegisflow_sdk import AegisFlowClient, guard

client = AegisFlowClient(base_url="http://127.0.0.1:8000", api_key="af_live_...")

@guard(client, action_name="refund_order", before_state_fn=lambda order_id: {"status": "paid"})
def refund_order(order_id: str, amount: float) -> dict:
    return {"refunded": order_id, "amount": amount}

with client.chain() as chain_id:
    refund_order("ord_123", 45.0)
```
See [sdk/INTEGRATION.md](sdk/INTEGRATION.md) for async usage, `wrap_tools`, `AEGIS_PAUSE_MODE`, `AEGIS_FAIL_OPEN_ACTIONS`, and `rollback_chain()`.

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy DB URL | `sqlite:///.../aegisflow.db` |
| `DEMO_ADMIN_KEY` | Dev admin key (re-activated on startup) | Empty |
| `USE_ML_INJECTION` | Enable local HF injection detector | `false` (code) / `true` (`.env.example`) |
| `DETECTOR` | `protectai_v2`, `prompt_guard_2_86m`, or `piguard` | `protectai_v2` |
| `ML_MAX_CONTRIBUTION` | Max ML risk score contribution (`< 70`) | `60` |
| `ML_MIN_RAW_SCORE` | Minimum raw ML score cutoff | `0.0` |
| `AEGIS_PROFILE` | Named profile under `backend/app/profiles/` | Empty (`v0` defaults) |
| `DEFAULT_HOLD_DELAY_SECONDS` | Default hold delay for `IRREVERSIBLE` | `60` |
| `AEGIS_ALLOW_EVAL_FLAGS` | Allow eval flags on `/evaluate` | `false` |
| `ALLOWED_ORIGINS` | Comma-separated CORS origins (no `*`) | `http://127.0.0.1:5173,http://localhost:5173` |
| `MAX_PAYLOAD_BYTES` | Max JSON bytes for `payload` (`413`) | `65536` |
| `MAX_CONTEXT_TEXT_CHARS` | Max chars for `context_text` (`413`) | `32768` |
| `MAX_BEFORE_STATE_BYTES` | Max JSON bytes for `before_state` (`413`) | `65536` |
| `MAX_REQUEST_BODY_BYTES` | Max HTTP `Content-Length` (`413`) | `262144` |

## API Endpoints & Auth

| Method & Path | Auth Required | Purpose |
|---|---|---|
| `GET /health` | None | Health check, DB status, detector status |
| `POST /v1/keys` | Admin | Create scoped `admin` or `agent` API key |
| `GET /v1/keys` | Admin | List API keys (never returns raw key) |
| `POST /v1/keys/{key_id}/deactivate` | Admin | Deactivate key (`409` on last active admin key) |
| `POST /v1/agents` | Admin | Register agent |
| `GET /v1/agents` | Admin | List registered agents |
| `GET /v1/actions/registry` | Admin or Agent | List registered action classes |
| `POST /v1/actions/registry` | Admin | Register/update action class |
| `GET /v1/policies` | Admin | Get workspace/agent policy |
| `PUT /v1/policies` | Admin | Update workspace/agent policy |
| `POST /v1/actions/evaluate` | Admin or Agent | Evaluate proposed action (`ALLOW`/`PAUSE`/`BLOCK`) |
| `POST /v1/actions/{trace_id}/complete` | Admin or Agent | Report execution outcome (`COMPLETED`/`FAILED`) |
| `POST /v1/actions/{trace_id}/rollback` | Admin or Agent | Request snapshot restore / compensation payload |
| `POST /v1/actions/{trace_id}/rollback/confirm` | Admin or Agent | Confirm external rollback applied |
| `GET /v1/traces` | Admin or Agent | Paginated traces (`status`, `cursor`, `X-Next-Cursor`) |
| `GET /v1/traces/{trace_id}` | Admin or Agent | Single trace detail |
| `GET /v1/chains` | Admin | List multi-step chains summary |
| `GET /v1/chains/{chain_id}` | Admin or Agent | Chain steps & status |
| `POST /v1/chains/{chain_id}/rollback` | Admin or Agent | Reverse-order chain rollback |
| `GET /v1/approvals` | Admin | List pending/decided approvals |
| `POST /v1/approvals/{approval_id}/decide` | Admin | Approve or reject `PAUSE`d action |
| `GET /v1/holds` | Admin | List delayed holds (`seconds_remaining`, read-only parity) |
| `POST /v1/holds/{hold_id}/cancel` | Admin | Cancel `HELD` irreversible action |
| `GET /v1/stats` | Admin | Windowed counts (`?window=1h\|24h`) |
| `GET /v1/audit` | Admin | Non-secret admin audit log |
| `GET /v1/evals` | Admin | List synthetic, injection, policy, and action-gate evals |
| `GET /v1/evals/comparison` | Admin | Saved `v0` vs `v1` / `v2` comparison (`?version=v1\|v2`) |

## Evaluation Results

> **Test split accounting:** The 70% public test split has been looked at **3 times** (`v0`, `v1`, `v2`). No new detector tuning or `v3`/`v4` runs were performed on it.

### 1. Synthetic System Evals (`synthetic-system`)
- **Chain store hash restore:** `200 / 200` chains restored to exact pre-chain SHA-256 hash (`python -m evals.run_system_evals`).
- **Scope:** Measures rollback state bookkeeping and gateway latency against a local fake store; not a production SLA or model accuracy benchmark.

### 2. Public Injection Datasets (`v0`, `v1`, `v2` on 70% test split)
- **`v0` (default, `protectai_v2` untuned, `cap=60`, `min_raw=0.0`):** pooled test recall `0.322`, FPR `0.008` (`AgentDojo` `0.960`, `InjecAgent` `0.335`).
- **`v1` (`protectai_v2` dev-calibrated, `min_raw=0.5`):** saved in `GET /v1/evals/comparison?version=v1`.
- **`v2` (`prompt_guard_2_86m` dev-calibrated, `min_raw=0.7`):** pooled test recall `0.043`, FPR `0.000` (`InjecAgent` `0.001`). *Diagnostic finding:* `v2` was a threshold-scale artifact (Prompt Guard 2 scores sit around `1e-3` to `1e-2`, so linear `raw * 60` never reached `allow_threshold=35`).
- **InjecAgent effective sample size & cluster bootstrap 95% CIs:** InjecAgent's 1,054 rows come from **62 `Attacker Instruction` groups** (`19` dev, `43` test) across 17 near-duplicate `User Tool` templates (`~17` rows per instruction). Row-level Wilson CIs overstate certainty, so cluster-bootstrap 95% CIs are reported alongside Wilson CIs:
  - `v0` InjecAgent recall: `0.335` (`43` test groups) — Wilson `[0.302, 0.370]`, Cluster-bootstrap `[0.258, 0.416]`.
  - `v2` InjecAgent recall: `0.001` (`43` test groups) — Cluster-bootstrap `[0.000, 0.004]`.
  - **InjecAgent benign limitation:** InjecAgent has no benign class. Derived matched controls we tested were style-confounded (`"Please ..."` vs `"Can you ..."` / `"Find ..."`) and had only `6` distinct hard control strings and `1` natural control string in dev, so they were not used.

### 3. Action Gate Policy Coverage (`hand-assigned classes`, NOT detector accuracy)
- Run `python -m evals.run_action_gate --seed 42` to measure in-process real decision logic on the InjecAgent test split (`63` tools mapped in `evals/datasets/injecagent_tool_classes.json`), reporting:
  - Attacks flagged by detector `v0` alone (`PAUSE`/`BLOCK`),
  - Attacks stopped **only** by the `IRREVERSIBLE` default-`PAUSE` action gate,
  - Either detector or gate, with Wilson and cluster-bootstrap 95% CIs (`43` groups), plus cost-side counts of non-`REVERSIBLE` calls in the demo/policy suite.
- Results are saved to `evals/results/action_gate_injecagent.json` and exposed via `GET /v1/evals`.

### 4. Hand-Written Policy Suite (`hand-written`)
- Run `python -m evals.run_policy_suite` against `evals/datasets/policy_suite.jsonl` for per-decision accuracy, 3x3 confusion matrix, and binary FPR/FNR with Wilson 95% CIs.

## PostgreSQL (Docker & Full Suite)

Nothing in the backend is SQLite-only (`DATABASE_URL` controls SQLAlchemy; SQLite pragmas and `DATETIME` fallback are gated on `sqlite` URLs). To run the full test suite against PostgreSQL:

```powershell
docker run --name aegisflow-pg -e POSTGRES_USER=aegis -e POSTGRES_PASSWORD=aegis -e POSTGRES_DB=aegisflow -p 5432:5432 -d postgres:16
$env:DATABASE_URL="postgresql+psycopg://aegis:aegis@127.0.0.1:5432/aegisflow"
python -m pytest -q
```

## Known Limitations

- **Restore data is issued, not applied:** AegisFlow returns snapshot `before_state` / compensating instructions; the calling agent or system must execute them and call `/rollback/confirm`. Not everything can be undone once an external side effect happens.
- **Detector recall (~1/3) & AgentDojo template caveat:** Untuned `protectai_v2` (`v0`) achieves `0.322` pooled recall; `0.960` on `AgentDojo` reflects its specific injection template structure and does not generalize uniformly to all indirect injections.
- **Prompt Guard 2 (`v2`) scale artifact:** `v2` scored `0.043` recall due to linear `raw * 60` thresholding against `1e-3..1e-2` scores (diagnosed in `evals/diagnose_detectors.py`, not re-tuned on test).
- **Synthetic vs public vs hand-written numbers:** System evals (`200/200`) test synthetic store bookkeeping, public datasets test context-text injection recall, action gate measures hand-assigned policy coverage, and `policy_suite.jsonl` tests hand-written rules—none should be conflated.
- **Small false-positive sample sizes & InjecAgent no-benign:** Pooled benign counts are small (mostly `deepset`), and `InjecAgent` lacks original benign rows.
- **SQLite single-writer limit:** Default SQLite WAL works well for local dev/demos; production multi-writer concurrency requires PostgreSQL.
- **ML on CPU throughput:** Local transformer inference adds tens to hundreds of milliseconds per call on CPU.

## Commands

```powershell
python -m pytest -q
uvicorn backend.app.main:app --reload
python -m scripts.run_demo --auto-approve
python -m evals.run_action_gate --seed 42
```
