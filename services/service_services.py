"""Service (linked web app) CRUD and what the open portal shows."""
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from models import Department, Service, ServiceLink
from schemas.service_schemas import ServiceCreate, ServiceLinkIn, ServiceLinkOut, ServiceOut, ServiceUpdate
from services import department_services, upload_services


def to_out(svc: Service) -> ServiceOut:
    out = ServiceOut.model_validate(svc)
    out.department_name = svc.department.name if svc.department else ""
    # Open-view tiles first, the back-end row last
    out.links = [ServiceLinkOut.model_validate(l) for l in sorted(svc.links, key=lambda l: (l.kind == "backend", l.sort_order))]
    return out


def _with_relations(stmt):
    return stmt.options(joinedload(Service.department), selectinload(Service.links))


def list_portal_services(db: Session, dept_id: int) -> list[Service]:
    """Every active service of an active department. Everyone sees the same thing."""
    department_services.get_public_department(db, dept_id)
    stmt = _with_relations(select(Service)).where(Service.department_id == dept_id, Service.is_active.is_(True))
    return list(db.scalars(stmt.order_by(Service.sort_order, Service.name)))


def list_all(db: Session, department_id: int | None = None) -> list[Service]:
    stmt = _with_relations(select(Service)).join(Department).order_by(
        Department.sort_order, Service.sort_order, Service.name)
    if department_id:
        stmt = stmt.where(Service.department_id == department_id)
    return list(db.scalars(stmt))


def get_service(db: Session, service_id: int) -> Service:
    svc = db.get(Service, service_id)
    if not svc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    return svc


def get_portal_service(db: Session, service_id: int) -> Service:
    svc = get_service(db, service_id)
    if not svc.is_active or not svc.department.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Service not found")
    return svc


def _build_links(links: list[ServiceLinkIn]) -> list[ServiceLink]:
    return [
        ServiceLink(kind=l.kind, code=l.code.strip().upper(), label=l.label.strip(), url=l.url,
                    admin_only=False, sort_order=i)
        for i, l in enumerate(links)
    ]


def _sync_primary_url(svc: Service) -> None:
    first_open = next((l for l in svc.links if l.kind == "property"), None)
    svc.url = first_open.url if first_open else ""


def create_service(db: Session, data: ServiceCreate) -> Service:
    department_services.get_department(db, data.department_id)
    fields = data.model_dump(exclude={"links"})
    svc = Service(**fields, admin_only=False)
    svc.name, svc.description = svc.name.strip(), svc.description.strip()
    svc.image_url = svc.image_url or None
    svc.links = _build_links(data.links)
    _sync_primary_url(svc)
    db.add(svc)
    db.commit()
    db.refresh(svc)
    return svc


def update_service(db: Session, service_id: int, data: ServiceUpdate) -> Service:
    svc = get_service(db, service_id)
    fields = data.model_dump(exclude_unset=True, exclude={"links"})
    if fields.get("department_id") is not None:
        department_services.get_department(db, fields["department_id"])
    if "image_url" in fields:
        new_img = fields.pop("image_url") or None
        if new_img != svc.image_url:
            upload_services.delete_if_local(svc.image_url)
            svc.image_url = new_img
    for key, value in fields.items():
        if value is not None:
            setattr(svc, key, value.strip() if isinstance(value, str) and key in ("name", "description") else value)
    if data.links is not None:
        svc.links = _build_links(data.links)
        _sync_primary_url(svc)
    db.commit()
    db.refresh(svc)
    return svc


def delete_service(db: Session, service_id: int) -> None:
    svc = get_service(db, service_id)
    img = svc.image_url
    db.delete(svc)
    db.commit()
    upload_services.delete_if_local(img)