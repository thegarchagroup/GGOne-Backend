"""Small shared validation helpers."""
import re
from urllib.parse import urlparse


def validate_http_url(value: str) -> str:
    """Only allow http(s) links so a service URL can never be javascript: or data:."""
    value = (value or "").strip()
    parsed = urlparse(value)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL must start with http:// or https://")
    return value


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
