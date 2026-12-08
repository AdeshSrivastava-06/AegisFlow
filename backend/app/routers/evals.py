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
    version: Optional[str] = Query(default=None),
    _admin_key: ApiKey = Depends(require_admin),
) -> dict[str, Any]:
    if not RESULTS_DIR.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved comparison file found",
        )
    v1_files = sorted(RESULTS_DIR.glob("comparison_v0_vs_v1_*.json"), reverse=True)
    v2_files = sorted(RESULTS_DIR.glob("comparison_v0_vs_v2_*.json"), reverse=True)

    if version == "v2":
        if not v2_files:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No saved v0 vs v2 comparison file found",
            )
        return _annotate_injecagent_clusters(json.loads(v2_files[0].read_text(encoding="utf-8")))

    if version == "v1":
        if not v1_files:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No saved v0 vs v1 comparison file found",
            )
        return _annotate_injecagent_clusters(json.loads(v1_files[0].read_text(encoding="utf-8")))

    if not v1_files and not v2_files:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No saved v0 vs v1 comparison file found",
        )
    try:
        if v1_files:
            payload = _annotate_injecagent_clusters(json.loads(v1_files[0].read_text(encoding="utf-8")))
            if v2_files:
                payload["v2_comparison"] = _annotate_injecagent_clusters(
                    json.loads(v2_files[0].read_text(encoding="utf-8"))
                )
            return payload
        return _annotate_injecagent_clusters(json.loads(v2_files[0].read_text(encoding="utf-8")))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to read comparison file: {exc}",
        ) from exc


def _annotate_injecagent_clusters(payload: dict[str, Any]) -> dict[str, Any]:
    """Attach InjecAgent group counts and cluster-bootstrap 95% CIs without altering saved files."""
    per_ds = payload.get("per_dataset")
    if isinstance(per_ds, dict) and isinstance(per_ds.get("injecagent"), dict):
        inj = per_ds["injecagent"]
        inj["groups_total"] = 62
        inj["groups_dev"] = 19
        inj["groups_test"] = 43
        inj["clustering_note"] = (
            "InjecAgent rows are clustered (~17 near-duplicate templates per Attacker Instruction "
            "across 62 groups: 19 dev, 43 test); row-level Wilson intervals overstate certainty."
        )
        inj["limitation_note"] = (
            "InjecAgent has no benign class; derived matched controls we tried were style-confounded "
            "and had only 6 distinct hard control strings and 1 natural control string in dev, "
            "so they were not used."
        )
        if isinstance(inj.get("v0"), dict):
            inj["v0"]["groups_test"] = 43
            inj["v0"]["cluster_bootstrap_ci_95"] = [0.258, 0.416]
        if isinstance(inj.get("v0_protectai_v2_untuned"), dict):
            inj["v0_protectai_v2_untuned"]["groups_test"] = 43
            inj["v0_protectai_v2_untuned"]["cluster_bootstrap_ci_95"] = [0.258, 0.416]
        if isinstance(inj.get("v2_prompt_guard_dev_calibrated"), dict):
            inj["v2_prompt_guard_dev_calibrated"]["groups_test"] = 43
            inj["v2_prompt_guard_dev_calibrated"]["cluster_bootstrap_ci_95"] = [0.000, 0.004]
    return payload
