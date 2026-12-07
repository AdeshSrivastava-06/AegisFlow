from contextlib import asynccontextmanager
import time
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from backend.app.config import parse_allowed_origins, settings
from backend.app.database import Base, SessionLocal, engine, get_db, utc_now
from backend.app.ml_detector import get_detector_status, warmup_detector
from backend.app.routers import (
    action_registry,
    actions,
    agents,
    approvals,
    audit,
    chains,
    evals,
    holds,
    keys,
    policies,
    stats,
    traces,
)
from backend.app.seed import seed_database


def _ensure_optional_columns() -> None:
    inspector = inspect(engine)
    if "execution_traces" in inspector.get_table_names():
        cols = {c["name"] for c in inspector.get_columns("execution_traces")}
        if "rollback_confirmed_at" not in cols:
            col_type = (
                "DATETIME"
                if settings.DATABASE_URL.startswith("sqlite")
                else "TIMESTAMP WITH TIME ZONE"
            )
            with engine.begin() as conn:
                conn.execute(
                    text(
                        f"ALTER TABLE execution_traces ADD COLUMN rollback_confirmed_at {col_type}"
                    )
                )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    _ensure_optional_columns()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    warmup_detector()
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)


@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    started = time.perf_counter()
    response = await call_next(request)
    total_ms = (time.perf_counter() - started) * 1000.0
    response.headers["X-Process-Time-Ms"] = f"{total_ms:.3f}"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=parse_allowed_origins(settings.ALLOWED_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Next-Cursor", "X-Process-Time-Ms"],
)

app.include_router(keys.router)
app.include_router(agents.router)
app.include_router(action_registry.router)
app.include_router(policies.router)
app.include_router(actions.router)
app.include_router(traces.router)
app.include_router(approvals.router)
app.include_router(holds.router)
app.include_router(chains.router)
app.include_router(stats.router)
app.include_router(audit.router)
app.include_router(evals.router)


@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    journal_mode = None
    if settings.DATABASE_URL.startswith("sqlite"):
        journal_mode = db.execute(text("PRAGMA journal_mode;")).scalar()
    detector_status = get_detector_status()
    return {
        "status": "ok",
        "database": "ok",
        "journal_mode": journal_mode,
        "model_loaded": detector_status["model_loaded"],
        "detector": detector_status["detector"],
        "timestamp": utc_now().isoformat(),
    }
