import json
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


def log(
    db: Session,
    *,
    entity_type: str,
    entity_id: int | None,
    action: str,
    user_id: int | None = None,
    previous_value: dict | None = None,
    new_value: dict | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> AuditLog:
    """
    Append an immutable audit record. Never update or delete these rows.
    previous_value / new_value are dicts serialised to JSON strings.
    """
    entry = AuditLog(
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        user_id=user_id,
        previous_value=json.dumps(previous_value) if previous_value else None,
        new_value=json.dumps(new_value) if new_value else None,
        ip_address=ip_address,
        user_agent=user_agent,
    )
    db.add(entry)
    db.flush()   # write within the current transaction; caller commits
    return entry


def get_logs(
    db: Session,
    entity_type: str | None = None,
    entity_id: int | None = None,
    since: datetime | None = None,
    skip: int = 0,
    limit: int = 50,
) -> tuple[list[AuditLog], int]:
    q = db.query(AuditLog)
    if entity_type:
        q = q.filter(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        q = q.filter(AuditLog.entity_id == entity_id)
    if since is not None:
        q = q.filter(AuditLog.created_at >= since - timedelta(seconds=1))
    q = q.order_by(AuditLog.created_at.desc())
    total = q.count()
    return q.offset(skip).limit(limit).all(), total
