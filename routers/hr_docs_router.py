"""HR documents from Dropbox: published SOPs and the weekly org charts. Open to everyone (same as the portal)."""
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import FileResponse, Response

from services import hr_docs_services as docs
from services import roster_dropbox

router = APIRouter(prefix="/hr", tags=["HR documents"])

_TYPES = {"pdf": "application/pdf", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
          "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
          "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
          "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}


def _dropbox(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except roster_dropbox.DropboxError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))


@router.get("/sops")
def list_sops(refresh: bool = False):
    """Every published SOP by department, with attachments."""
    return _dropbox(docs.list_sops, force=refresh)


@router.get("/sops/files/{file_id}")
def sop_file(file_id: str, download: bool = False):
    """Open (PDF/picture) or download one file from the SOP folder."""
    got = _dropbox(docs.file_bytes, file_id)
    if not got:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found. It may have been moved or renamed in Dropbox.")
    data, name = got
    ext = name.rsplit(".", 1)[-1].lower()
    inline = not download and ext in ("pdf", "png", "jpg", "jpeg")
    safe = name.encode("ascii", "ignore").decode().replace('"', "") or f"file.{ext}"
    return Response(data, media_type=_TYPES.get(ext, "application/octet-stream"),
                    headers={"Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{safe}"',
                             "Cache-Control": "private, max-age=600"})


@router.get("/org-charts")
def org_charts(refresh: bool = False):
    """The org charts in the HR folder (newest file content, pictures of each page)."""
    return _dropbox(docs.list_org_charts, force=refresh)


@router.get("/org-charts/{chart_id}/pages/{n}")
def org_chart_page(chart_id: str, n: int):
    p = _dropbox(docs.org_page, chart_id, n)
    if not p:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Page not found")
    return FileResponse(p, media_type="image/png" if p.suffix == ".png" else "image/jpeg",
                        headers={"Cache-Control": "public, max-age=600"})