from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from db.database import get_db
from models import User
from schemas.user_schemas import UserCreate, UserOut, UserUpdate
from services import activity_services, user_services

router = APIRouter(prefix="/admin/users", tags=["Admin · Admin accounts"])


@router.get("", response_model=list[UserOut])
def list_users(search: str | None = None, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return user_services.list_users(db, search)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    user = user_services.create_user(db, body)
    activity_services.log(db, admin, "created", "admin", user.username)
    return user


@router.put("/{user_id}", response_model=UserOut)
def update_user(user_id: int, body: UserUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    user = user_services.update_user(db, user_id, body, admin)
    activity_services.log(db, admin, "updated", "admin", user.username, activity_services.changed_fields(body))
    return user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    username = user_services.get_user(db, user_id).username
    user_services.delete_user(db, user_id, admin)
    activity_services.log(db, admin, "deleted", "admin", username)