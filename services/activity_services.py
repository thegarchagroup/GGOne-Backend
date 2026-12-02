"""Activity Log: records structural changes to the portal. Never pass passwords in here."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from models import ActivityLog, User


def log(db: Session, actor: User | None, action: str, entity_type: str, entity_name: str = "", details: str = "") -> None:
    db.add(ActivityLog(
        actor=actor.username if actor else "system", action=action,
        entity_type=entity_type, entity_name=(entity_name or "")[:255], details=details,
    ))
    db.commit()


def changed_fields(body) -> str:
    """'Changed: name, links' from a Pydantic update body (only fields actually sent)."""
    names = [k.replace("_", " ") for k in body.model_dump(exclude_unset=True)]
    return ("Changed: " + ", ".join(names)) if names else ""


def list_activity(db: Session, entity_type: str | None = None, limit: int = 300) -> list[ActivityLog]:
    stmt = select(ActivityLog).order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc()).limit(min(limit, 1000))
    if entity_type:
        stmt = stmt.where(ActivityLog.entity_type == entity_type)
    return list(db.scalars(stmt))