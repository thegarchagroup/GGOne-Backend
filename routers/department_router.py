"""Public: departments and their services. No login needed, everyone sees everything active."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from db.database import get_db
from schemas.department_schemas import DepartmentOut
from schemas.service_schemas import ServiceOut
from services import department_services, service_services

router = APIRouter(prefix="/departments", tags=["Departments"])


@router.get("", response_model=list[DepartmentOut])
def list_departments(db: Session = Depends(get_db)):
    return [department_services.to_out(db, d, active_services_only=True)
            for d in department_services.list_departments(db)]


@router.get("/{dept_id}", response_model=DepartmentOut)
def department(dept_id: int, db: Session = Depends(get_db)):
    return department_services.to_out(db, department_services.get_public_department(db, dept_id), True)


@router.get("/{dept_id}/services", response_model=list[ServiceOut])
def department_services_list(dept_id: int, db: Session = Depends(get_db)):
    return [service_services.to_out(s) for s in service_services.list_public_for_department(db, dept_id)]
