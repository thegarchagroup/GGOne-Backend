from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from db.database import get_db
from models import User
from schemas.service_schemas import ServiceCreate, ServiceOut, ServiceUpdate
from services import activity_services, service_services

router = APIRouter(prefix="/admin/services", tags=["Admin · Services"])


def _visibility(svc) -> str:
    return "hidden" if not svc.is_active else "admin only" if svc.admin_only else "public"


@router.get("", response_model=list[ServiceOut])
def list_services(department_id: int | None = None, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return [service_services.to_out(s) for s in service_services.list_all(db, department_id)]


@router.post("", response_model=ServiceOut, status_code=status.HTTP_201_CREATED)
def create_service(body: ServiceCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    svc = service_services.create_service(db, body)
    activity_services.log(db, admin, "created", "service", svc.name,
                          f"In {svc.department.name} · {_visibility(svc)} · {len(svc.links)} link(s)")
    return service_services.to_out(svc)


@router.put("/{service_id}", response_model=ServiceOut)
def update_service(service_id: int, body: ServiceUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    svc = service_services.update_service(db, service_id, body)
    details = activity_services.changed_fields(body)
    if {"is_active", "admin_only"} & body.model_fields_set:
        details += f" · now {_visibility(svc)}"
    activity_services.log(db, admin, "updated", "service", svc.name, details)
    return service_services.to_out(svc)


@router.delete("/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_service(service_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    svc = service_services.get_service(db, service_id)
    name, dept = svc.name, svc.department.name
    service_services.delete_service(db, service_id)
    activity_services.log(db, admin, "deleted", "service", name, f"From {dept}")