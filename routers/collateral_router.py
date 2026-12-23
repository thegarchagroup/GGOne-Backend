"""Operations → On-site collateral. Open to everyone; refresh and edits need an admin sign-in."""
from datetime import date

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, field_validator

from services import collateral_services as col
from services import roster_dropbox
from utils.config import settings

router = APIRouter(tags=["Collateral"])


def admin_name(authorization: str | None = Header(default=None)) -> str:
    """Any valid admin sign-in token (the same one the admin pages use). Returns who is signed in."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in as admin first")
    try:
        data = jwt.decode(authorization.split(" ", 1)[1], settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your sign-in has expired. Sign in again.")
    return str(data.get("username") or data.get("name") or data.get("sub") or "admin")


def _optional_admin(authorization: str | None = Header(default=None)) -> str | None:
    try:
        return admin_name(authorization)
    except HTTPException:
        return None


# ── open ──

@router.get("/collateral")
def list_collateral(all: bool = False, who: str | None = Depends(_optional_admin)):
    """What the hub shows. Admins can ask for all=true to also see hidden and ended items."""
    return col.list_items(include_all=all and who is not None)


@router.get("/collateral/activity")
def collateral_activity():
    return col.activity()


@router.get("/collateral/items/{item_id}/cover")
def cover(item_id: str):
    p = col.cover_path(item_id)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No cover")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "public, max-age=3600"})


def _pdf(item_id: str, version: str, n: int | None, download: bool):
    try:
        got = col.file_bytes(item_id, version, n)
    except roster_dropbox.DropboxError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))
    if not got:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found. It may have been moved in Dropbox.")
    data, name = got
    safe = name.encode("ascii", "ignore").decode().replace('"', "") or "file.pdf"
    disp = "attachment" if download else "inline"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'{disp}; filename="{safe}"', "Cache-Control": "private, max-age=600"})


@router.get("/collateral/items/{item_id}/file")
def item_file(item_id: str, version: str = "view", download: bool = False):
    """version=view (digital) or print (print-ready version, if there is one)."""
    return _pdf(item_id, version, None, download)


@router.get("/collateral/items/{item_id}/files/{n}")
def set_file(item_id: str, n: int, download: bool = False):
    """One piece of a set (e.g. one breakfast tag)."""
    return _pdf(item_id, "view", n, download)


# ── admin ──

@router.get("/admin/collateral/status")
def sync_status(who: str = Depends(admin_name)):
    return col.status()


@router.post("/admin/collateral/refresh")
def refresh(who: str = Depends(admin_name)):
    """Re-read Dropbox now (runs in the background; poll /admin/collateral/status)."""
    return col.sync_in_background(who)


class ItemEdit(BaseModel):
    title: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    hidden: bool | None = None

    @field_validator("valid_from", "valid_to")
    @classmethod
    def _iso(cls, v):
        if v:
            date.fromisoformat(v)
        return v


@router.patch("/admin/collateral/items/{item_id}")
def edit(item_id: str, body: ItemEdit, who: str = Depends(admin_name)):
    try:
        out = col.update_item(item_id, body.model_dump(exclude_unset=True), who)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if not out:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return out


@router.delete("/admin/collateral/items/{item_id}/edits")
def reset(item_id: str, who: str = Depends(admin_name)):
    out = col.reset_item(item_id, who)
    if not out:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return out