"""Open: departments and their services. No login needed.
Admin-only services and links also appear when the request carries an admin token."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from auth.dependencies import is_admin_viewer
from db.database import get_db
from schemas.department_schemas import DepartmentOut
from schemas.service_schemas import ServiceOut
from services import department_services, service_services

router = APIRouter(prefix="/departments", tags=["Departments"])


@router.get("", response_model=list[DepartmentOut])
def list_departments(is_admin: bool = Depends(is_admin_viewer), db: Session = Depends(get_db)):
    return [department_services.to_out(db, d, active_services_only=True, include_admin_only=is_admin)
            for d in department_services.list_departments(db)]


@router.get("/{dept_id}", response_model=DepartmentOut)
def department(dept_id: int, is_admin: bool = Depends(is_admin_viewer), db: Session = Depends(get_db)):
    dept = department_services.get_public_department(db, dept_id)
    return department_services.to_out(db, dept, active_services_only=True, include_admin_only=is_admin)


@router.get("/{dept_id}/services", response_model=list[ServiceOut])
def department_services_list(dept_id: int, is_admin: bool = Depends(is_admin_viewer), db: Session = Depends(get_db)):
    return [service_services.to_out(s, show_admin_only=is_admin)
            for s in service_services.list_portal_services(db, dept_id, is_admin)]