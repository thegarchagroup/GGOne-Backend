"""Admin → Logins: saved usernames/passwords for the group's apps. Admin token required for everything."""
from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from auth.dependencies import require_admin
from db.database import get_db
from models import User
from schemas.credential_schemas import CredentialCreate, CredentialImport, CredentialOut, CredentialUpdate
from services import activity_services, credential_services

router = APIRouter(prefix="/admin/credentials", tags=["Admin · Logins"])


def _name(c) -> str:
    return " · ".join(x for x in (c.app_name, c.role or c.username) if x)


@router.get("", response_model=list[CredentialOut])
def list_credentials(search: str | None = None, db: Session = Depends(get_db), _: User = Depends(require_admin)):
    return credential_services.list_credentials(db, search)


@router.get("/{cred_id}/password")
def reveal_password(cred_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    password = credential_services.reveal_password(db, cred_id)
    activity_services.log(db, admin, "viewed password", "login", _name(credential_services.get_credential(db, cred_id)))
    return {"password": password}


@router.post("", response_model=CredentialOut, status_code=status.HTTP_201_CREATED)
def create_credential(body: CredentialCreate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    cred = credential_services.create_credential(db, body)
    activity_services.log(db, admin, "created", "login", _name(cred))
    return cred


@router.post("/import")
def import_credentials(body: CredentialImport, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    added, skipped = credential_services.import_credentials(db, body.items)
    apps = sorted({i.app_name.strip() for i in body.items})
    if added:  # nothing new = nothing changed, so nothing to log
        activity_services.log(db, admin, "imported", "login", f"{added} login(s)",
                              f"Apps: {', '.join(apps)}" + (f" · {skipped} already existed, skipped" if skipped else ""))
    return {"added": added, "skipped": skipped}


@router.put("/{cred_id}", response_model=CredentialOut)
def update_credential(cred_id: int, body: CredentialUpdate, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    cred = credential_services.update_credential(db, cred_id, body)
    sent = [k for k, v in body.model_dump(exclude_unset=True).items() if k != "password" or v]  # blank password = unchanged
    activity_services.log(db, admin, "updated", "login", _name(cred),
                          ("Changed: " + ", ".join(k.replace("_", " ") for k in sent)) if sent else "")
    return cred


@router.delete("/{cred_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_credential(cred_id: int, db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    cred = credential_services.delete_credential(db, cred_id)
    activity_services.log(db, admin, "deleted", "login", _name(cred))