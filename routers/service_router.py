"""Open: a single service, used by the in-portal viewer."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from auth.dependencies import is_admin_viewer
from db.database import get_db
from schemas.service_schemas import ServiceOut
from services import service_services

router = APIRouter(prefix="/services", tags=["Services"])


@router.get("/{service_id}", response_model=ServiceOut)
def get_service(service_id: int, is_admin: bool = Depends(is_admin_viewer), db: Session = Depends(get_db)):
    svc = service_services.get_portal_service(db, service_id, is_admin)
    return service_services.to_out(svc, show_admin_only=is_admin)