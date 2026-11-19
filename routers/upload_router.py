from fastapi import APIRouter, Depends, File, UploadFile

from auth.dependencies import require_admin
from models import User
from services import upload_services

router = APIRouter(prefix="/admin/uploads", tags=["Admin · Uploads"])


@router.post("/image")
async def upload_image(file: UploadFile = File(...), _: User = Depends(require_admin)):
    """Upload a card picture. Returns the URL to save on the department / service."""
    return {"url": await upload_services.save_image(file)}
