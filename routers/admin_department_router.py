from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from db.database import get_db
from models import User
from schemas.department_schemas import DepartmentCreate, DepartmentOut, DepartmentUpdate
from services import activity_services, department_services

router = APIRouter(prefix="/admin/departments", tags=["Admin · Departments"])


@router.get("", response_model=list[DepartmentOut])
def list_all_departments(db: Session = Depends(get_db), _: User = Depends(require_admin)):
    """Every department, hidden ones included, with total service counts."""
    return [department_services.to_out(db, d, False) for d in department_services.list_departments(db, include_hidden=True)]


@router.post("", response_model=DepartmentOut, status_code=status.HTTP_201_CREATED)
def create_department(body: DepartmentCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    dept = department_services.create_department(db, body)
    activity_services.log(db, admin, "created", "department", dept.name)
    return department_services.to_out(db, dept, False)


@router.put("/{dept_id}", response_model=DepartmentOut)
def update_department(dept_id: int, body: DepartmentUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    dept = department_services.update_department(db, dept_id, body)
    activity_services.log(db, admin, "updated", "department", dept.name, activity_services.changed_fields(body))
    return department_services.to_out(db, dept, False)


@router.delete("/{dept_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(dept_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    dept = department_services.get_department(db, dept_id)
    name, n = dept.name, len(dept.services)
    department_services.delete_department(db, dept_id)
    activity_services.log(db, admin, "deleted", "department", name, f"With {n} service(s)")