"""Public: a single service, used by the in-portal viewer."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db.database import get_db
from schemas.service_schemas import ServiceOut
from services import service_services

router = APIRouter(prefix="/services", tags=["Services"])


@router.get("/{service_id}", response_model=ServiceOut)
def get_service(service_id: int, db: Session = Depends(get_db)):
    return service_services.to_out(service_services.get_public_service(db, service_id))
