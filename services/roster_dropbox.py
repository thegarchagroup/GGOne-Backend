"""Minimal Dropbox client for the roster: refresh-token login + file download from the team space."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from utils.config import settings

_token = {"value": "", "expires": 0.0}


class DropboxError(Exception):
    pass


def _check_config():
    missing = [k for k in ("DROPBOX_APP_KEY", "DROPBOX_APP_SECRET", "DROPBOX_REFRESH_TOKEN") if not getattr(settings, k)]
    if missing:
        raise DropboxError(f"Dropbox is not set up on the server: {', '.join(missing)} missing in .env")


def _access_token() -> str:
    """Short-lived access token from the long-lived refresh token (cached until shortly before it expires)."""
    if _token["value"] and time.time() < _token["expires"] - 60:
        return _token["value"]
    _check_config()
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token", "refresh_token": settings.DROPBOX_REFRESH_TOKEN,
        "client_id": settings.DROPBOX_APP_KEY, "client_secret": settings.DROPBOX_APP_SECRET,
    }).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request("https://api.dropbox.com/oauth2/token", data=body), timeout=20) as r:
            data = json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise DropboxError(f"Dropbox login failed ({e.code}): {e.read()[:200].decode(errors='ignore')}")
    except urllib.error.URLError as e:
        raise DropboxError(f"Cannot reach Dropbox: {e.reason}")
    _token["value"] = data["access_token"]
    _token["expires"] = time.time() + int(data.get("expires_in", 14400))
    return _token["value"]


def _headers(extra: dict | None = None) -> dict:
    h = {"Authorization": f"Bearer {_access_token()}"}
    if settings.DROPBOX_ROOT_NAMESPACE_ID:
        # paths are then relative to the team space ("The Garcha Group Dropbox"), not the user's own folder
        h["Dropbox-API-Path-Root"] = json.dumps({".tag": "root", "root": settings.DROPBOX_ROOT_NAMESPACE_ID})
    h.update(extra or {})
    return h


def _call(url: str, headers: dict, data: bytes | None) -> tuple[bytes, dict]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method="POST"), timeout=60) as r:
            return r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        raise DropboxError(f"Dropbox error {e.code}: {e.read()[:300].decode(errors='ignore')}")
    except urllib.error.URLError as e:
        raise DropboxError(f"Cannot reach Dropbox: {e.reason}")


def download(path: str) -> tuple[bytes, dict]:
    """Returns (file bytes, metadata). Metadata has server_modified, name, path_display."""
    arg = json.dumps({"path": path}, ensure_ascii=True)
    content, headers = _call("https://content.dropboxapi.com/2/files/download",
                             _headers({"Dropbox-API-Arg": arg}), None)
    meta = json.loads(headers.get("Dropbox-API-Result") or headers.get("dropbox-api-result") or "{}")
    return content, meta


def find_file(filename: str) -> str | None:
    """Fallback when the path moved: search the team space for the file name."""
    body = json.dumps({"query": filename, "options": {"filename_only": True, "max_results": 20}}).encode()
    raw, _ = _call("https://api.dropboxapi.com/2/files/search_v2", _headers({"Content-Type": "application/json"}), body)
    for m in json.loads(raw).get("matches", []):
        md = m.get("metadata", {}).get("metadata", {})
        if md.get(".tag") == "file" and md.get("name", "").lower() == filename.lower():
            return md.get("path_lower") or md.get("path_display")
    return None