# AegisFlow

**AegisFlow is a zero-trust control plane for AI agents.** It evaluates proposed tool actions against agent identity, workspace policy, risk signals, and optional prompt-injection detection before an agent executes them. It also records execution traces and supports approvals, delayed holds, and rollback or compensation workflows.

The repository contains a FastAPI backend, a React + TypeScript dashboard, and scripts for system and injection evaluations.

## Contents

- `backend/app/` — API, policy and risk evaluation, persistence, and lifecycle services.
- `frontend/` — operator dashboard built with React, Vite, and TypeScript.
- `tests/` — backend API, lifecycle, and evaluation tests.
- `evals/` — reproducible system and injection evaluation runners and dataset adapters.
- `scripts/` — development utilities such as demo-data seeding.

## Features

- Register agents and issue scoped API keys.
- Evaluate proposed actions using policy rules and injection heuristics, with an optional Hugging Face classifier.
- Require approval or place actions on a delayed hold before execution.
- Record traces, action outcomes, and rollback or compensation requests.
- Confirm when an external agent has applied a rollback; AegisFlow returns restoration data but does not directly mutate an agent's systems.
- Inspect health, traces, approvals, policies, holds, and evaluation results through the dashboard and API.

## Requirements

- Python 3.10 or newer.
- Node.js 18 or newer and npm.
- Git.

The default database is SQLite. PostgreSQL can be configured with `DATABASE_URL` and the included `psycopg` driver.

## Quick start

1. Install backend and SDK dependencies from the project root:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r backend/requirements.txt
   pip install -e ./sdk
   ```
2. Copy `.env.example` to `.env`, set `DEMO_ADMIN_KEY`, and run tests:
   ```powershell
   Copy-Item .env.example .env
   python -m pytest -v
   ```
3. Start the gateway in terminal 1 and run the SDK end-to-end demo in terminal 2:
   ```powershell
   # Terminal 1
   uvicorn backend.app.main:app --reload

   # Terminal 2
   python -m scripts.run_demo
   ```

## Run locally

Open two terminals from the repository root.

### 1. Configure the backend

```powershell
Copy-Item .env.example .env
```

Set `DEMO_ADMIN_KEY` in `.env` to a private development key. Keep `.env` local; it is ignored by Git. Note that `DEMO_ADMIN_KEY` from `.env` is re-activated (`is_active=true`) on every backend startup if it was deactivated.

Install Python dependencies and start the API:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
uvicorn backend.app.main:app --reload
```

The API is available at `http://127.0.0.1:8000`. Check `http://127.0.0.1:8000/health` for health status and `http://127.0.0.1:8000/docs` for the interactive OpenAPI reference.

### 2. Start the dashboard

```powershell
cd frontend
npm ci
npm run dev
```

Open the Vite URL shown in the terminal (normally `http://localhost:5173`) and authenticate with the `DEMO_ADMIN_KEY` value configured above. The Vite development server proxies API requests to the backend on port 8000.

To create sample data, run this from the repository root while the backend environment is active:

```powershell
python scripts/seed_demo_data.py
```

## Configuration

Copy `.env.example` to `.env` and adjust values as needed:

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_URL` | SQLAlchemy database connection URL | Local SQLite database |
| `DEMO_ADMIN_KEY` | Development administrator key used by the dashboard | Empty; set before use |
| `USE_ML_INJECTION` | Enable the optional ML injection detector | `true` in the example configuration |
| `DETECTOR` | Detector name: `protectai_v2`, `prompt_guard_2_86m`, or `piguard` | `protectai_v2` |
| `DETECTOR_MODEL_ID` | Optional Hugging Face model ID override for the selected detector | Empty |
| `ML_MAX_CONTRIBUTION` | Maximum risk contribution from the ML signal | `60` |
| `ML_MIN_RAW_SCORE` | Minimum raw classifier score used by the ML signal | `0.0` |
| `AEGIS_PROFILE` | Optional named profile under `backend/app/profiles/` | Empty |
| `DEFAULT_HOLD_DELAY_SECONDS` | Default delay for held actions | `60` |
| `AEGIS_ALLOW_EVAL_FLAGS` | Allow evaluation-only request flags | `false` |

The ML classifier downloads its model from Hugging Face on first use and may require the optional `torch` and `transformers` packages, which are not installed by the base backend requirements. The default policy and heuristic signals can run without those packages; if ML loading fails, the service reports the fallback in health status and uses the available signals. Some detector models may require Hugging Face access or have separate model terms.

## Action lifecycle and rollback

AegisFlow evaluates and records actions; the calling agent remains responsible for executing approved actions and applying rollback data.

- `POST /v1/actions/evaluate` returns a decision and trace for a proposed action.
- The caller reports execution with `POST /v1/actions/{trace_id}/complete`.
- `POST /v1/actions/{trace_id}/rollback` returns snapshot restore data or a compensating action and payload. A `ROLLED_BACK` or `COMPENSATED` result means restore instructions were issued, not that the external system applied them.
- After applying the restore, the caller can record confirmation with `POST /v1/actions/{trace_id}/rollback/confirm`.
- An irreversible action still in `HELD` status can be cancelled. Once executed, it cannot be rolled back by AegisFlow.

All routes are listed in the interactive API documentation at `/docs`.

## Tests

From the repository root, install the backend requirements and run:

```powershell
python -m pytest
```

Tests use isolated temporary databases; the local development database is not needed for the test suite.

## Evaluation runners

System evaluations use synthetic workflows against a local fake store. They assess rollback behavior and request latency; their results are not a model-accuracy benchmark or production SLA.

Run a short system evaluation:

```powershell
python -m evals.run_system_evals --quick
```

Run injection evaluations (datasets and models may need to be downloaded):

```powershell
python -m evals.run_injection_evals --dataset deepset --limit 50 --fetch
```

The injection runner supports `deepset`, `injecagent`, `agentdojo`, and `agentharm`. The InjecAgent source and dataset files are included under `InjecAgent/` for reproducibility. That upstream project is MIT licensed; its `LICENCE` notice is included with the files. The upstream checkout's Git metadata is not included.

Other datasets are obtained through their dataset adapters; `--fetch` enables downloads where supported. Evaluation caches, databases, and generated result files are local artifacts and are not committed. Public benchmark numbers depend on dataset adapters, model versions, hardware, and split selection; review the evaluation code and dataset terms before interpreting or redistributing results. The runner reports source and leakage notes where available.

## Data and repository hygiene

Do not commit `.env`, API keys, local SQLite databases, Python environments, dependency installation directories, downloaded dataset caches, or generated evaluation outputs. These paths are excluded in `.gitignore`. Use `.env.example` as the shareable configuration template.
