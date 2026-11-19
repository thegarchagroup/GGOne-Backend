"""Service (linked web app) CRUD and public listing."""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from models import Department, Service
from schemas.service_schemas import ServiceCreate, ServiceOut, ServiceUpdate
from services import department_services, upload_services


def to_out(svc: Service) -> ServiceOut:
    out = ServiceOut.model_validate(svc)
    out.department_name = svc.department.name if svc.department else ""
    return out


def list_public_for_department(db: Session, dept_id: int) -> list[Service]:
    department_services.get_public_department(db, dept_id)
    stmt = (
        select(Service).options(joinedload(Service.department))
        .where(Service.department_id == dept_id, Service.is_active.is_(True))
        .order_by(Service.sort_order, Service.name)
    )
    return list(db.scalars(stmt))


def list_all(db: Session, department_id: int | None = None) -> list[Service]:
    stmt = (
        select(Service).options(joinedload(Service.department))
        .join(Department).order_by(Department.sort_order, Service.sort_order, Service.name)
    )
    if department_id:
        stmt = stmt.where(Service.department_id == department_id)
    return list(db.scalars(stmt))


def get_service(db: Session, service_id: int) -> Service:
    svc = db.get(Service, service_id)
    if not svc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    return svc


def get_public_service(db: Session, service_id: int) -> Service:
    svc = get_service(db, service_id)
    if not svc.is_active or not svc.department.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    return svc


def create_service(db: Session, data: ServiceCreate) -> Service:
    department_services.get_department(db, data.department_id)
    svc = Service(**data.model_dump())
    svc.name, svc.description = svc.name.strip(), svc.description.strip()
    svc.image_url = svc.image_url or None
    db.add(svc)
    db.commit()
    db.refresh(svc)
    return svc


def update_service(db: Session, service_id: int, data: ServiceUpdate) -> Service:
    svc = get_service(db, service_id)
    fields = data.model_dump(exclude_unset=True)
    if fields.get("department_id") is not None:
        department_services.get_department(db, fields["department_id"])
    if "image_url" in fields and fields["image_url"] != svc.image_url:
        upload_services.delete_if_local(svc.image_url)
        svc.image_url = fields.pop("image_url") or None
    fields.pop("image_url", None)
    for key, value in fields.items():
        if value is not None:
            setattr(svc, key, value.strip() if isinstance(value, str) and key in ("name", "description") else value)
    db.commit()
    db.refresh(svc)
    return svc


def delete_service(db: Session, service_id: int) -> None:
    svc = get_service(db, service_id)
    img = svc.image_url
    db.delete(svc)
    db.commit()
    upload_services.delete_if_local(img)
