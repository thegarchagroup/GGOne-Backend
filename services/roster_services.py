"""Reservations roster: read the Excel file from Dropbox and turn it into {date: {person: shift}}.

The sheet is laid out in weekly blocks:
    (blank) | 5-Jan-26 | 6-Jan-26 | … | 11-Jan-26      ← date row (columns B–H)
    Zubaidah| 09:00-18:00 | …                          ← one row per person
    (blank row)                                        ← end of block
Month headers, the key/notes on the right (column J onwards) and empty template blocks are ignored.
"""
import io
import posixpath
import re
import threading
import time
from datetime import date, datetime

from openpyxl import load_workbook

from services import roster_dropbox
from utils.config import settings

DAY_COLS = range(1, 8)        # B..H = Monday..Sunday
_cache = {"at": 0.0, "data": None}
_lock = threading.Lock()
_SKIP_NAMES = {"name", "january", "february", "march", "april", "may", "june", "july", "august",
               "september", "october", "november", "december", "monday", "key"}


def _as_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        s = v.strip()
        for fmt in ("%d-%b-%y", "%d-%b-%Y", "%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                pass
    return None


def _as_text(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%H:%M") if v.date() == date(1899, 12, 30) or v.year < 1901 else v.strftime("%d/%m/%Y")
    if hasattr(v, "strftime"):              # datetime.time
        return v.strftime("%H:%M")
    return re.sub(r"\s+", " ", str(v)).strip()


def parse_workbook(data: bytes) -> dict:
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    days: dict[str, dict[str, str]] = {}
    seen: dict[str, tuple[str, int]] = {}   # person -> (latest date they appear, row number there)
    rownum = 0
    for ws in wb.worksheets:
        dates: list[date | None] = []
        for row in ws.iter_rows(max_col=8, values_only=True):
            rownum += 1
            row = list(row) + [None] * (8 - len(row))
            cells = [row[c] for c in DAY_COLS]
            found = [_as_date(c) for c in cells]
            if any(found) and all(d is not None or c in (None, "") for d, c in zip(found, cells)):
                dates = found                                    # a new week starts
                continue
            first = _as_text(row[0])
            if not first and not any(_as_text(c) for c in cells):
                dates = []                                       # blank row ends the block
                continue
            if not dates or not first or first.lower() in _SKIP_NAMES:
                continue
            name = first.title() if first.isupper() else first
            for d, c in zip(dates, cells):
                val = _as_text(c)
                if d and val:
                    days.setdefault(d.isoformat(), {})[name] = val
                    if name not in seen or d.isoformat() >= seen[name][0]:
                        seen[name] = (d.isoformat(), rownum)
    wb.close()
    # current team first (latest weeks), in the sheet's row order; past staff after
    people = sorted(seen, key=lambda n: (seen[n][0][:7], -seen[n][1]), reverse=True)
    return {"days": dict(sorted(days.items())), "people": people}


def get_roster(force: bool = False) -> dict:
    """Roster from Dropbox, cached for ROSTER_CACHE_SECONDS. `force` re-reads it now."""
    with _lock:
        fresh = _cache["data"] and time.time() - _cache["at"] < settings.ROSTER_CACHE_SECONDS
        if fresh and not force:
            return _cache["data"]
        path = settings.ROSTER_DROPBOX_PATH
        try:
            content, meta = roster_dropbox.download(path)
        except roster_dropbox.DropboxError as e:
            if "not_found" not in str(e):
                raise
            found = roster_dropbox.find_file(posixpath.basename(path))     # file was moved: look for it by name
            if not found:
                raise roster_dropbox.DropboxError(f"Roster file not found in Dropbox: {path}")
            content, meta = roster_dropbox.download(found)
        parsed = parse_workbook(content)
        parsed["source"] = {
            "file": meta.get("name") or posixpath.basename(path),
            "path": meta.get("path_display") or path,
            "modified": meta.get("server_modified"),
            "fetched": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        }
        _cache.update(at=time.time(), data=parsed)
        return parsed