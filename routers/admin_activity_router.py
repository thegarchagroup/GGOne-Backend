"""Admin → Activity Log."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from db.database import get_db
from models import User
from schemas.credential_schemas import ActivityOut
from services import activity_services

router = APIRouter(prefix="/admin/activity", tags=["Admin · Activity Log"])


@router.get("", response_model=list[ActivityOut])
def list_activity(entity_type: str | None = None, limit: int = 300,
                  db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return activity_services.list_activity(db, entity_type, limit)