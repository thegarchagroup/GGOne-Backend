"""Saved logins (Admin → Logins). Passwords are encrypted at rest and only decrypted on request."""
from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import Credential
from schemas.credential_schemas import CredentialCreate, CredentialUpdate
from utils import crypto


def list_credentials(db: Session, search: str | None = None) -> list[Credential]:
    stmt = select(Credential).order_by(func.lower(Credential.app_name), Credential.sort_order, Credential.id)
    if search:
        like = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            func.lower(Credential.app_name).like(like) | func.lower(Credential.role).like(like)
            | func.lower(Credential.username).like(like) | func.lower(Credential.notes).like(like)
        )
    return list(db.scalars(stmt))


def get_credential(db: Session, cred_id: int) -> Credential:
    cred = db.get(Credential, cred_id)
    if not cred:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Login not found")
    return cred


def reveal_password(db: Session, cred_id: int) -> str:
    cred = get_credential(db, cred_id)
    try:
        return crypto.decrypt(cred.password_encrypted)
    except ValueError as e:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(e))


def _clean(data: dict) -> dict:
    return {k: v.strip() if isinstance(v, str) and k != "password" else v for k, v in data.items()}


def create_credential(db: Session, data: CredentialCreate, commit: bool = True) -> Credential:
    fields = _clean(data.model_dump())
    password = fields.pop("password")
    cred = Credential(**fields, password_encrypted=crypto.encrypt(password))
    db.add(cred)
    if commit:
        db.commit()
        db.refresh(cred)
    return cred


def update_credential(db: Session, cred_id: int, data: CredentialUpdate) -> Credential:
    cred = get_credential(db, cred_id)
    fields = _clean(data.model_dump(exclude_unset=True))
    password = fields.pop("password", None)
    if password:
        cred.password_encrypted = crypto.encrypt(password)
    for key, value in fields.items():
        if value is not None:
            setattr(cred, key, value)
    db.commit()
    db.refresh(cred)
    return cred


def delete_credential(db: Session, cred_id: int) -> Credential:
    cred = get_credential(db, cred_id)
    db.delete(cred)
    db.commit()
    return cred


def import_credentials(db: Session, items: list[CredentialCreate]) -> tuple[int, int]:
    """Adds each item unless the same app + role + username already exists. Returns (added, skipped)."""
    existing = {(c.app_name.lower(), c.role.lower(), c.username.lower()) for c in db.scalars(select(Credential))}
    added = skipped = 0
    for item in items:
        key = (item.app_name.strip().lower(), item.role.strip().lower(), item.username.strip().lower())
        if key in existing:
            skipped += 1
            continue
        create_credential(db, item, commit=False)
        existing.add(key)
        added += 1
    db.commit()
    return added, skipped