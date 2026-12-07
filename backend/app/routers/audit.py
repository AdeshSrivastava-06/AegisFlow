from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth import require_admin
from backend.app.database import ensure_utc, get_db
from backend.app.models import ApiKey, AuditLog
from backend.app.schemas import AuditLogResponse

router = APIRouter(prefix="/v1/audit", tags=["audit"])


@router.get("", response_model=list[AuditLogResponse])
def list_audit_logs(
    trace_id: Optional[str] = Query(default=None),
    chain_id: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(AuditLog).filter(AuditLog.workspace_id == admin_key.workspace_id)
    if trace_id is not None:
        query = query.filter(AuditLog.trace_id == trace_id)
    if chain_id is not None:
        query = query.filter(AuditLog.chain_id == chain_id)

    rows = (
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )
    return [
        AuditLogResponse(
            id=row.id,
            workspace_id=row.workspace_id,
            trace_id=row.trace_id,
            chain_id=row.chain_id,
            actor=row.actor,
            event_type=row.event_type,
            result=row.result,
            details=row.details_json or {},
            created_at=ensure_utc(row.created_at),
        )
        for row in rows
    ]
