"""Card picture uploads, stored on disk and served from /uploads."""
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status

from utils.config import settings

# SVG is deliberately not allowed: it can carry scripts
ALLOWED_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
# First bytes of each format, so a renamed file can't pass as an image
_MAGIC = {".jpg": [b"\xff\xd8\xff"], ".png": [b"\x89PNG"], ".gif": [b"GIF8"], ".webp": [b"RIFF"]}


def ensure_dir() -> None:
    settings.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


async def save_image(file: UploadFile) -> str:
    ext = ALLOWED_TYPES.get(file.content_type or "")
    if not ext:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Only JPG, PNG, WEBP or GIF images are allowed")

    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"Image must be under {settings.MAX_UPLOAD_MB} MB")
    if not any(data.startswith(m) for m in _MAGIC[ext]):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "File does not look like a valid image")

    ensure_dir()
    name = f"{uuid.uuid4().hex}{ext}"
    (settings.UPLOAD_DIR / name).write_bytes(data)
    return f"{settings.UPLOAD_URL_PREFIX}/{name}"


def delete_if_local(image_url: str | None) -> None:
    """Remove an uploaded file we own (ignores external URLs and anything outside the upload dir)."""
    prefix = settings.UPLOAD_URL_PREFIX + "/"
    if not image_url or not image_url.startswith(prefix):
        return
    name = Path(image_url[len(prefix):]).name
    path = settings.UPLOAD_DIR / name
    if path.is_file():
        path.unlink(missing_ok=True)
