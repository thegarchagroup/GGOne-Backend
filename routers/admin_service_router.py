from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from db.database import get_db
from models import User
from schemas.service_schemas import ServiceCreate, ServiceOut, ServiceUpdate
from services import service_services

router = APIRouter(prefix="/admin/services", tags=["Admin · Services"])


@router.get("", response_model=list[ServiceOut])
def list_services(department_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return [service_services.to_out(s) for s in service_services.list_all(db, department_id)]


@router.post("", response_model=ServiceOut, status_code=status.HTTP_201_CREATED)
def create_service(body: ServiceCreate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return service_services.to_out(service_services.create_service(db, body))


@router.put("/{service_id}", response_model=ServiceOut)
def update_service(service_id: int, body: ServiceUpdate, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return service_services.to_out(service_services.update_service(db, service_id, body))


@router.delete("/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_service(service_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    service_services.delete_service(db, service_id)
