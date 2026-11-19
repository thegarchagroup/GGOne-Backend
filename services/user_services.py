"""Admin accounts: CRUD and login. The portal is open; only the admin console needs an account."""
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from auth.security import hash_password, verify_password
from models import User
from schemas.user_schemas import UserCreate, UserUpdate


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = db.scalar(select(User).where(func.lower(User.username) == username.strip().lower()))
    if not user or not user.is_active or not user.is_admin or not verify_password(password, user.hashed_password):
        return None
    user.last_login = datetime.now(timezone.utc)
    db.commit()
    return user


def list_users(db: Session, search: str | None = None) -> list[User]:
    stmt = select(User).where(User.is_admin.is_(True)).order_by(User.username)
    if search:
        like = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(User.username).like(like)
            | func.lower(User.full_name).like(like)
            | func.lower(User.email).like(like)
        )
    return list(db.scalars(stmt))


def get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Admin not found")
    return user


def _ensure_username_free(db: Session, username: str, exclude_id: int | None = None):
    stmt = select(User.id).where(func.lower(User.username) == username.lower())
    if exclude_id:
        stmt = stmt.where(User.id != exclude_id)
    if db.scalar(stmt):
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already exists")


def create_user(db: Session, data: UserCreate) -> User:
    _ensure_username_free(db, data.username)
    user = User(
        username=data.username.strip(),
        full_name=data.full_name.strip(),
        email=data.email.strip(),
        hashed_password=hash_password(data.password),
        is_admin=True,
        is_active=data.is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user(db: Session, user_id: int, data: UserUpdate, acting_admin: User) -> User:
    user = get_user(db, user_id)
    fields = data.model_dump(exclude_unset=True)

    if user.id == acting_admin.id and fields.get("is_active") is False:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot disable your own account")

    if fields.get("username"):
        _ensure_username_free(db, fields["username"], exclude_id=user.id)
        user.username = fields["username"].strip()
    if fields.get("password"):
        user.hashed_password = hash_password(fields["password"])
    for key in ("full_name", "email"):
        if fields.get(key) is not None:
            setattr(user, key, fields[key].strip())
    if fields.get("is_active") is not None:
        user.is_active = fields["is_active"]

    db.commit()
    db.refresh(user)
    return user


def delete_user(db: Session, user_id: int, acting_admin: User) -> None:
    user = get_user(db, user_id)
    if user.id == acting_admin.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot delete your own account")
    db.delete(user)
    db.commit()


def change_password(db: Session, user: User, current: str, new: str) -> None:
    if not verify_password(current, user.hashed_password):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    user.hashed_password = hash_password(new)
    db.commit()
