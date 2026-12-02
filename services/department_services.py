"""Department CRUD and public listing (the portal is open: no per-user access)."""
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import Department, Service
from schemas.department_schemas import DepartmentCreate, DepartmentOut, DepartmentUpdate
from services import upload_services
from utils.validators import slugify


def to_out(db: Session, dept: Department, active_services_only: bool, include_admin_only: bool = True) -> DepartmentOut:
    """service_count counts what the viewer will actually see on the department page."""
    svc_stmt = select(func.count(Service.id)).where(Service.department_id == dept.id)
    if active_services_only:
        svc_stmt = svc_stmt.where(Service.is_active.is_(True))
    if not include_admin_only:
        svc_stmt = svc_stmt.where(Service.admin_only.is_(False))
    out = DepartmentOut.model_validate(dept)
    out.service_count = db.scalar(svc_stmt) or 0
    return out


def list_departments(db: Session, include_hidden: bool = False) -> list[Department]:
    """Everyone sees every active department; the admin console also sees hidden ones."""
    stmt = select(Department).order_by(Department.sort_order, Department.name)
    if not include_hidden:
        stmt = stmt.where(Department.is_active.is_(True))
    return list(db.scalars(stmt))


def get_department(db: Session, dept_id: int) -> Department:
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Department not found")
    return dept


def get_public_department(db: Session, dept_id: int) -> Department:
    """A department as the open portal sees it: hidden ones don't exist."""
    dept = get_department(db, dept_id)
    if not dept.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Department not found")
    return dept


def _ensure_name_free(db: Session, name: str, exclude_id: int | None = None):
    stmt = select(Department.id).where(
        (func.lower(Department.name) == name.lower()) | (Department.slug == slugify(name))
    )
    if exclude_id:
        stmt = stmt.where(Department.id != exclude_id)
    if db.scalar(stmt):
        raise HTTPException(status.HTTP_409_CONFLICT, "A department with this name already exists")


def create_department(db: Session, data: DepartmentCreate) -> Department:
    name = data.name.strip()
    _ensure_name_free(db, name)
    dept = Department(
        name=name, slug=slugify(name), description=data.description.strip(),
        image_url=data.image_url or None, sort_order=data.sort_order, is_active=data.is_active,
    )
    db.add(dept)
    db.commit()
    db.refresh(dept)
    return dept


def update_department(db: Session, dept_id: int, data: DepartmentUpdate) -> Department:
    dept = get_department(db, dept_id)
    fields = data.model_dump(exclude_unset=True)
    if fields.get("name"):
        name = fields["name"].strip()
        _ensure_name_free(db, name, exclude_id=dept.id)
        dept.name, dept.slug = name, slugify(name)
    if "image_url" in fields and fields["image_url"] != dept.image_url:
        upload_services.delete_if_local(dept.image_url)
        dept.image_url = fields["image_url"] or None
    if fields.get("description") is not None:
        dept.description = fields["description"].strip()
    for key in ("sort_order", "is_active"):
        if fields.get(key) is not None:
            setattr(dept, key, fields[key])
    db.commit()
    db.refresh(dept)
    return dept


def delete_department(db: Session, dept_id: int) -> None:
    """Deletes the department and its services."""
    dept = get_department(db, dept_id)
    images = [dept.image_url] + [s.image_url for s in dept.services]
    db.delete(dept)
    db.commit()
    for img in images:
        upload_services.delete_if_local(img)