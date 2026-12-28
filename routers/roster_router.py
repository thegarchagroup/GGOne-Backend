"""Rosters from Dropbox: Reservations and each hotel's master roster. Open portal, but rosters need the PIN."""
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Header, HTTPException, Request, status
from pydantic import BaseModel

from services import property_roster_services, roster_dropbox, roster_services
from utils.config import settings

router = APIRouter(prefix="/hr/roster", tags=["Roster"])

# Slow down PIN guessing: 5 wrong tries per address per 5 minutes
_fails: dict[str, deque] = defaultdict(deque)
WINDOW, MAX_FAILS = 300, 5


def _check_pin(request: Request, pin: str | None) -> None:
    ip = request.client.host if request.client else "?"
    q = _fails[ip]
    while q and time.time() - q[0] > WINDOW:
        q.popleft()
    if len(q) >= MAX_FAILS:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong PINs. Try again in a few minutes.")
    if not pin or pin != settings.ROSTER_PIN:
        q.append(time.time())
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong PIN")


class PinBody(BaseModel):
    pin: str


@router.post("/unlock")
def unlock(body: PinBody, request: Request):
    _check_pin(request, body.pin)
    return {"ok": True}


@router.get("")
def get_roster(request: Request, refresh: bool = False, x_roster_pin: str | None = Header(default=None)):
    _check_pin(request, x_roster_pin)
    try:
        return roster_services.get_roster(force=refresh)
    except roster_dropbox.DropboxError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))


# ── hotel rosters (FO, Housekeeping, Engineering, F&B, Culinary) ──

@router.get("/properties")
def list_properties(request: Request, x_roster_pin: str | None = Header(default=None)):
    """The hotels that have a master roster (tabs on the roster page)."""
    _check_pin(request, x_roster_pin)
    return [{"no": h["no"], "name": h["name"]} for h in property_roster_services.hotels()]


@router.get("/property/{no}")
def get_property_roster(no: str, request: Request, refresh: bool = False,
                        x_roster_pin: str | None = Header(default=None)):
    """One hotel's roster: weeks (from 8 weeks ago), each with days, hotel numbers, departments and people."""
    _check_pin(request, x_roster_pin)
    try:
        return property_roster_services.get_property_roster(no, force=refresh)
    except KeyError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No roster for that hotel")
    except roster_dropbox.DropboxError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))