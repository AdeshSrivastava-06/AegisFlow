from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.auth import require_admin
from backend.app.config import ROOT_DIR
from backend.app.database import ensure_utc, get_db
from backend.app.models import ApiKey, EvalRun
from backend.app.schemas import EvalRunResponse

router = APIRouter(prefix="/v1/evals", tags=["evals"])
RESULTS_DIR = ROOT_DIR / "evals" / "results"


@router.get("", response_model=list[EvalRunResponse])
def list_eval_runs(
    run_type: Optional[str] = Query(default=None),
    include_files: bool = Query(default=True),
    _admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(EvalRun)
    if run_type:
        query = query.filter(EvalRun.run_type == run_type)
    db_runs = query.order_by(EvalRun.created_at.desc()).all()

    seen_ids: set[str] = set()
    results: list[EvalRunResponse] = []
    for row in db_runs:
        seen_ids.add(row.id)
        results.append(
            EvalRunResponse(
                id=row.id,
                run_type=row.run_type,
                dataset_name=row.dataset_name,
                source=row.source,
                data_origin=row.data_origin,
                sample_count=row.sample_count,
                possible_leakage=row.possible_leakage,
                metrics_json=row.metrics_json or {},
                created_at=ensure_utc(row.created_at),
            )
        )

    if include_files and RESULTS_DIR.exists():
        for json_file in sorted(RESULTS_DIR.glob("*.json"), reverse=True):
            try:
                payload = json.loads(json_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            run_id = payload.get("id")
            if not run_id or run_id in seen_ids:
                continue
            if run_type and payload.get("run_type") != run_type:
                continue
            created_raw = payload.get("created_at")
            try:
                created_dt = (
                    datetime.fromisoformat(created_raw)
                    if created_raw
                    else datetime.fromtimestamp(json_file.stat().st_mtime, tz=timezone.utc)
                )
            except ValueError:
                created_dt = datetime.fromtimestamp(json_file.stat().st_mtime, tz=timezone.utc)
            seen_ids.add(run_id)
            results.append(
                EvalRunResponse(
                    id=run_id,
                    run_type=payload.get("run_type", "unknown"),
                    dataset_name=payload.get("dataset_name", "unknown"),
                    source=payload.get("source", str(json_file.name)),
                    data_origin=payload.get("data_origin", "synthetic-system"),
                    sample_count=int(payload.get("sample_count", 0)),
                    possible_leakage=bool(payload.get("possible_leakage", False)),
                    metrics_json=payload.get("metrics_json", {}),
                    created_at=ensure_utc(created_dt),
                )
            )

    results.sort(key=lambda item: item.created_at, reverse=True)
    return results


@router.get("/comparison")
def get_eval_comparison(
    _admin_key: ApiKey = Depends(require_admin),
) -> dict[str, Any]:
    if not RESULTS_DIR.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved v0 vs v1 comparison file found",
        )
    files = sorted(RESULTS_DIR.glob("comparison_v0_vs_v1_*.json"), reverse=True)
    if not files:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved v0 vs v1 comparison file found",
        )
    try:
        return json.loads(files[0].read_text(encoding="utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read comparison file: {exc}",
        ) from exc
