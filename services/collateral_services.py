"""On-site collateral hub: mirrors the menus and printed collateral kept in each hotel's Dropbox marketing folder.

What is read (read-only, nothing is ever written to Dropbox):
  /<n> - <hotel> operations/5 - marketing/
      5. Menus & Collaterals/...            -> hotel collateral, grouped by sub-folder
      <Outlet>/4. Menus & Collaterals/...   -> the outlet's menus and collateral
          1. Core Menus/                    -> regular menus (shown as "current")
          2026.12 <name>/                   -> seasonal menu or promotion (dates read from the PDF)
          other folders / loose files       -> outlet collateral
      9. Events Brochures/                  -> events brochures, matched to their outlet by name
Only PDFs are taken. Logos, archive, editable Word docs and the WhatsApp set-up folder are skipped.

State is kept in COLLATERAL_DIR (not in the database): index.json (the mirror), overrides.json (admin edits),
activity.json (the hub's Activity Log), covers/ (JPEG covers) and files/ (cached PDFs).
"""
import hashlib
import json
import logging
import re
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from services import roster_dropbox as dbx
from services.collateral_dates import find_dates, label as date_label
from utils.config import settings

log = logging.getLogger("collateral")

DIR: Path = settings.COLLATERAL_DIR
COVERS, FILES = DIR / "covers", DIR / "files"
SET_MIN = 10            # a folder with this many pieces or more shows as one "set" card (tags, vouchers, ...)
MAX_ACTIVITY = 500

_RE_MENUS = re.compile(r"menus?\s*(&|and)\s*collaterals?", re.I)
_RE_BROCHURES = re.compile(r"events?\s*brochure", re.I)
_RE_CORE = re.compile(r"core\s*menus?", re.I)
_RE_SKIP = re.compile(r"logo|archive|editable|whatsapp|copywriting", re.I)
_RE_DATED = re.compile(r"^\s*(\d{4})[.\-_](\d{1,2})(?:[.\-_](\d{1,2}))?\b[\s.\-_]*(.*)$")
_RE_PRINT = re.compile(r"\bprint\b", re.I)
_RE_SIZE = re.compile(r"\b(A[0-7])\b", re.I)
_RE_BRACKET = re.compile(r"\[([^\]]+)\]")

_lock = threading.Lock()          # one sync at a time
_state_lock = threading.Lock()    # reading/writing the JSON files
_status = {"running": False, "started_at": None, "finished_at": None, "ok": None, "error": None,
           "items": 0, "message": "Not synced yet"}


# ───────────────────────── small helpers ─────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today() -> date:
    return datetime.now(ZoneInfo(settings.COLLATERAL_TIMEZONE)).date()


def _id(path: str) -> str:
    return hashlib.sha1(path.lower().encode()).hexdigest()[:14]


def _read(name: str, default):
    p = DIR / name
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text("utf-8"))
    except (OSError, ValueError):
        log.exception("collateral: cannot read %s", p)
        return default


def _write(name: str, data) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = DIR / (name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(DIR / name)


def _hotels() -> list[tuple[str, str]]:
    out = []
    for part in settings.COLLATERAL_HOTELS.split(";"):
        if "=" in part:
            n, name = part.split("=", 1)
            out.append((n.strip(), name.strip()))
    return out


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip(" -–_.")


def _key(filename: str) -> str:
    """Name with 'Print' and paper size removed, so 'X A5 Print.pdf' pairs with 'X.pdf'."""
    s = Path(filename).stem
    s = _RE_PRINT.sub(" ", s)
    s = _RE_SIZE.sub(" ", s)
    s = re.sub(r"[\W_]+", " ", s)
    return _clean(s).lower()


def _title(filename: str, outlet: str | None) -> tuple[str, str | None, date | None]:
    """Display title, paper format (e.g. 'A5' or 'A1 Poster Board') and the date at the start of the name."""
    s = Path(filename).stem
    fdate = None
    m = _RE_DATED.match(s)
    if m:
        y, mo, d, rest = m.groups()
        try:
            fdate = date(int(y), int(mo), int(d or 1))
            s = rest
        except ValueError:
            pass
    fmt = None
    b = _RE_BRACKET.search(s)
    if b:
        fmt = b.group(1).strip()
        s = _RE_BRACKET.sub(" ", s)
    size = _RE_SIZE.search(s)
    if size and not fmt:
        fmt = size.group(1).upper()
    s = _RE_PRINT.sub(" ", s)
    s = _RE_SIZE.sub(" ", s)
    s = re.sub(r"\s*\(\d+\)\s*$", "", s)                 # "(1)" copies
    s = s.replace("_", " ")
    if " " not in s.strip():                             # "Maxwell-Reserve-Beverage-Menu"
        s = s.replace("-", " ")
    s = _clean(s)
    if outlet:   # "Cultivate The Spirit of Christmas Menu" under Cultivate; "Whiskey Library …" under Whiskey Library & Jazz Club
        words = outlet.split()
        for k in range(len(words), 0, -1):
            prefix = " ".join(words[:k]).rstrip(" &")
            if len(prefix) >= 5 and s.lower().startswith(prefix.lower() + " "):
                short = s[len(prefix):].strip(" -–:")
                if len(short) >= 4:
                    s = short
                break
    return s or Path(filename).stem, fmt, fdate


def _folder_date(name: str) -> tuple[date | None, str]:
    """'2026.12 The Yuletide Collection' -> (1 Dec 2026, 'The Yuletide Collection')."""
    m = _RE_DATED.match(name)
    if not m:
        return None, name
    y, mo, d, rest = m.groups()
    try:
        return date(int(y), int(mo), int(d or 1)), _clean(rest) or name
    except ValueError:
        return None, name


def _fileinfo(e: dict) -> dict:
    return {"name": e["name"], "path": e["path_display"], "hash": e.get("content_hash", ""),
            "size": e.get("size", 0), "modified": e.get("server_modified", "")}


# ───────────────────────── Dropbox listing ─────────────────────────

def _list(path: str, recursive: bool = False) -> list[dict]:
    hdr = dbx._headers({"Content-Type": "application/json"})
    raw, _ = dbx._call("https://api.dropboxapi.com/2/files/list_folder", hdr,
                       json.dumps({"path": path, "recursive": recursive, "limit": 2000}).encode())
    data = json.loads(raw)
    entries = data.get("entries", [])
    while data.get("has_more"):
        raw, _ = dbx._call("https://api.dropboxapi.com/2/files/list_folder/continue",
                           dbx._headers({"Content-Type": "application/json"}),
                           json.dumps({"cursor": data["cursor"]}).encode())
        data = json.loads(raw)
        entries += data.get("entries", [])
    return entries


# ───────────────────────── building the mirror ─────────────────────────

def _pair(files: list[dict]) -> list[tuple[dict, dict | None]]:
    """Groups a folder's PDFs into (view file, print file). A print file with no twin is its own view."""
    groups: dict[str, dict] = {}
    for f in sorted(files, key=lambda x: x["name"].lower()):
        g = groups.setdefault(_key(f["name"]), {"view": [], "print": []})
        g["print" if _RE_PRINT.search(Path(f["name"]).stem) else "view"].append(f)
    out = []
    for g in groups.values():
        views, prints = g["view"], g["print"]
        if not views:
            out.append((prints[0], None))
            out += [(p, None) for p in prints[1:]]
            continue
        out.append((views[0], prints[0] if prints else None))
        out += [(v, None) for v in views[1:]]
        out += [(p, None) for p in prints[1:]]
    return out


def _scan_hotel(no: str, hotel: str, root: dict) -> list[dict]:
    """All items for one hotel. root = the hotel's top-level Dropbox folder entry."""
    inside = _list(root["path_display"])
    mk = next((e for e in inside if e[".tag"] == "folder" and "marketing" in e["name"].lower()), None)
    if not mk:
        raise dbx.DropboxError(f"No marketing folder in {root['path_display']}")
    base = mk["path_display"]
    entries = _list(base, recursive=True)
    folders = {e["path_lower"]: e for e in entries if e[".tag"] == "folder"}
    nbase = len(base.rstrip("/").split("/"))

    # outlets = folders directly in the marketing folder that contain a "Menus & Collaterals" folder
    outlets = set()
    for e in folders.values():
        parts = e["path_display"].split("/")[nbase:]
        if len(parts) == 2 and _RE_MENUS.search(parts[1]) and not _RE_MENUS.search(parts[0]):
            outlets.add(parts[0])

    # bucket every PDF: (area, outlet, sub-folders inside the area) -> files
    buckets: dict[tuple, list[dict]] = {}
    for e in entries:
        if e[".tag"] != "file" or not e["name"].lower().endswith(".pdf"):
            continue
        parts = e["path_display"].split("/")[nbase:]
        folders_in = parts[:-1]
        if any(_RE_SKIP.search(p) for p in folders_in):
            continue
        if folders_in and _RE_MENUS.search(folders_in[0]):
            key = ("hotel", None, tuple(folders_in[1:]))
        elif folders_in and _RE_BROCHURES.search(folders_in[0]):
            name = e["name"].lower()
            outlet = next((o for o in sorted(outlets, key=len, reverse=True) if name.startswith(o.lower())), None)
            if not outlet:   # "Whiskey Library Events Brochure" -> the outlet whose name starts the same way (shortest wins)
                outlet = next((o for o in sorted(outlets, key=len) if name.split(" ")[0] == o.split(" ")[0].lower()), None)
            key = ("brochure", outlet, ())
        elif len(folders_in) >= 2 and folders_in[0] in outlets and _RE_MENUS.search(folders_in[1]):
            key = ("outlet", folders_in[0], tuple(folders_in[2:]))
        else:
            continue
        buckets.setdefault(key, []).append(_fileinfo(e))

    items: list[dict] = []

    def add(**kw):
        kw.setdefault("print", None)
        kw.setdefault("files", None)
        kw.update(hotel_no=no, hotel=hotel)
        items.append(kw)

    # folders that become one "set" card (many small pieces, e.g. breakfast tags, vouchers)
    set_folders = set()
    for (area, outlet, sub), files in buckets.items():
        if area == "brochure" or not sub:
            continue
        if area == "outlet" and len(sub) == 1 and _RE_CORE.search(sub[0]):
            continue
        if len(_pair(files)) >= SET_MIN:
            set_folders.add((area, outlet, sub))

    for (area, outlet, sub), files in sorted(buckets.items(), key=lambda kv: (kv[0][0], kv[0][1] or "", kv[0][2])):
        # where it shows on the hub
        campaign, cstart = None, None
        if area == "hotel":
            section, category = "hotel", (sub[0] if sub else "General")
        elif area == "brochure":
            section, category = "brochure", "Events brochure"
        elif sub and _RE_CORE.search(sub[0]):
            section, category = "menu", "Menus"
        elif sub and _folder_date(sub[0])[0]:
            cstart, campaign = _folder_date(sub[0])
            section, category = "seasonal", campaign
        else:
            section, category = "collateral", (sub[0] if sub else "Outlet collateral")

        folder_path = "/".join([base] + ([outlet] if outlet else []) + list(sub))
        if (area, outlet, sub) in set_folders:
            pieces = sorted(files, key=lambda f: f["name"].lower())
            add(id=_id("set:" + folder_path), kind="set", section=section, category=category, outlet=outlet,
                title=_folder_date(sub[-1])[1] if _folder_date(sub[-1])[0] else _clean(sub[-1]), fmt=None, file=pieces[0], files=pieces, campaign_start=cstart and cstart.isoformat(),
                file_date=None, folder=folder_path)
            continue
        for view, prnt in _pair(files):
            title, fmt, fdate = _title(view["name"], outlet)
            if not fmt and prnt:
                fmt = _title(prnt["name"], outlet)[1]
            add(id=_id(view["path"]), kind="file", section=section, category=category, outlet=outlet,
                title=title, fmt=fmt, file=view, print=prnt, campaign_start=cstart and cstart.isoformat(),
                file_date=fdate and fdate.isoformat(), folder=folder_path)
    return items


def _cover_and_dates(item: dict, old: dict | None) -> None:
    """Downloads the PDF (only when it changed), saves its cover and reads the printed dates."""
    f = item["file"]
    same = old and old.get("file", {}).get("hash") == f["hash"] and f["hash"]
    if same:
        item["cover"] = old.get("cover", False)
        item["read_from"], item["read_to"] = old.get("read_from"), old.get("read_to")
        return
    item["cover"], item["read_from"], item["read_to"] = False, None, None
    try:
        data, _ = dbx.download(f["path"])
    except dbx.DropboxError:
        log.exception("collateral: cannot download %s", f["path"])
        return
    if f["hash"]:
        FILES.mkdir(parents=True, exist_ok=True)
        (FILES / f"{f['hash']}.pdf").write_bytes(data)
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(data)
        try:
            page = pdf[0]
            try:  # crop to the trim box so printers' crop marks do not show on the cover
                l, b, r, t = page.get_trimbox()
                ml, mb, mr, mt = page.get_mediabox()
                crop = (max(0, l - ml), max(0, b - mb), max(0, mr - r), max(0, mt - t))
            except Exception:
                crop = (0, 0, 0, 0)
            width_pt = page.get_width() - crop[0] - crop[2]
            img = page.render(scale=480 / max(width_pt, 1), crop=crop).to_pil().convert("RGB")
            COVERS.mkdir(parents=True, exist_ok=True)
            img.save(COVERS / f"{item['id']}.jpg", "JPEG", quality=76)
            item["cover"] = True
            if item["section"] == "seasonal" and item["kind"] == "file":
                text = " ".join(pdf[i].get_textpage().get_text_range() for i in range(min(3, len(pdf))))
                around = date.fromisoformat(item["campaign_start"]) if item.get("campaign_start") else _today()
                a, b = find_dates(text, around)
                item["read_from"], item["read_to"] = a and a.isoformat(), b and b.isoformat()
        finally:
            pdf.close()
    except Exception:
        log.exception("collateral: cannot read %s", f["path"])


def sync(actor: str = "Automatic sync") -> dict:
    """Re-reads the Dropbox folders and updates the mirror. Safe to call any time; one runs at a time."""
    if not _lock.acquire(blocking=False):
        return status()
    _status.update(running=True, started_at=_now(), error=None, message="Reading Dropbox…")
    t0 = time.time()
    try:
        old = {i["id"]: i for i in _read("index.json", {}).get("items", [])}
        root = [e for e in _list("") if e[".tag"] == "folder"]
        items: list[dict] = []
        for no, hotel in _hotels():
            folder = next((e for e in root if re.match(rf"^\s*{re.escape(no)}\s*[-.]", e["name"])), None)
            if not folder:
                raise dbx.DropboxError(f"No top-level Dropbox folder starting with '{no} -' for {hotel}")
            items += _scan_hotel(no, hotel, folder)
        for n, it in enumerate(items, 1):
            _status["message"] = f"Reading covers and dates ({n}/{len(items)})"
            _cover_and_dates(it, old.get(it["id"]))
        new_ids = {i["id"] for i in items}
        added = [i for i in items if i["id"] not in old]
        removed = [i for i in old.values() if i["id"] not in new_ids]
        updated = [i for i in items if i["id"] in old and old[i["id"]]["file"].get("hash") != i["file"].get("hash")]
        with _state_lock:
            _write("index.json", {"synced_at": _now(), "items": items})
        # tidy covers of items that are gone
        for i in removed:
            (COVERS / f"{i['id']}.jpg").unlink(missing_ok=True)
        if old or items:
            if added or removed or updated:
                _log(actor, "Dropbox sync", _changes(added, removed, updated))
            elif actor != "Automatic sync":
                _log(actor, "Dropbox sync", "Refreshed from Dropbox: no changes.")
        _status.update(ok=True, items=len(items),
                       message=f"{len(items)} items · {len(added)} new, {len(updated)} updated, {len(removed)} removed")
    except Exception as e:  # keep the last good mirror; show the error to admins
        log.exception("collateral sync failed")
        _status.update(ok=False, error=str(e), message="Sync failed: " + str(e)[:200])
    finally:
        _status.update(running=False, finished_at=_now(), seconds=round(time.time() - t0, 1))
        _lock.release()
    return status()


def _changes(added, removed, updated) -> str:
    def names(lst):
        shown = ", ".join(f"{i['title']}" + (f" ({i['outlet']})" if i.get("outlet") else f" ({i['hotel']})") for i in lst[:8])
        return shown + (f" and {len(lst) - 8} more" if len(lst) > 8 else "")
    parts = []
    if added:
        parts.append(f"Added {len(added)}: {names(added)}")
    if updated:
        parts.append(f"Updated {len(updated)}: {names(updated)}")
    if removed:
        parts.append(f"Removed {len(removed)}: {names(removed)}")
    return ". ".join(parts) + "."


def sync_in_background(actor: str) -> dict:
    if not _status["running"]:
        threading.Thread(target=sync, args=(actor,), daemon=True).start()
        _status.update(running=True, message="Starting…")
    return status()


def start_scheduler() -> None:
    """First sync right after start-up, then every COLLATERAL_SYNC_MINUTES (0 = never automatically)."""
    def loop():
        time.sleep(5)
        while True:
            sync()
            if settings.COLLATERAL_SYNC_MINUTES <= 0:
                return
            time.sleep(settings.COLLATERAL_SYNC_MINUTES * 60)
    threading.Thread(target=loop, daemon=True, name="collateral-sync").start()


def status() -> dict:
    return dict(_status)


# ───────────────────────── reading for the hub ─────────────────────────

def _effective(it: dict, ov: dict, today: date) -> dict:
    """Item as the hub shows it: admin edits applied, dates worked out, current/upcoming/ended."""
    o = ov.get(it["id"], {})
    start = end = None
    start_is_month = False
    if it["section"] == "seasonal":
        start = it.get("read_from")
        end = it.get("read_to")
        if not start and it.get("campaign_start"):
            start, start_is_month = it["campaign_start"], True
    if "valid_from" in o:
        start, start_is_month = o["valid_from"] or None, False
    if "valid_to" in o:
        end = o["valid_to"] or None
    s = date.fromisoformat(start) if start else None
    e = date.fromisoformat(end) if end else None
    if e and today > e:
        state = "ended"
    elif s and today < s and not start_is_month:
        state = "upcoming"
    else:
        state = "current"
    if it["section"] == "menu" and not (s or e):
        when = "Current menu"
    elif it["section"] == "seasonal" or s or e:
        when = date_label(s, e, start_is_month)
    elif it.get("file_date"):
        when = date.fromisoformat(it["file_date"]).strftime("%b %Y")
    else:
        when = ""
    pub = {k: it.get(k) for k in ("id", "kind", "section", "category", "outlet", "hotel", "hotel_no", "fmt", "cover")}
    pub.update(
        title=o.get("title") or it["title"],
        auto_title=it["title"],
        valid_from=s and s.isoformat(), valid_to=e and e.isoformat(), when=when, state=state,
        hidden=bool(o.get("hidden")), edited=bool(o),
        has_print=bool(it.get("print")),
        file_name=it["file"]["name"], print_name=(it.get("print") or {}).get("name"),
        modified=(it["file"].get("modified") or "")[:10],
        count=len(it["files"]) if it.get("files") else None,
        files=[{"n": n, "name": f["name"]} for n, f in enumerate(it["files"])] if it.get("files") else None,
        dropbox_folder=it.get("folder"),
    )
    return pub


def list_items(include_all: bool = False) -> dict:
    with _state_lock:
        idx = _read("index.json", {})
        ov = _read("overrides.json", {})
    today = _today()
    out = [_effective(i, ov, today) for i in idx.get("items", [])]
    if not include_all:
        out = [i for i in out if not i["hidden"] and i["state"] != "ended"]
    hotels = [{"no": n, "name": h} for n, h in _hotels()]
    st = status()
    return {"synced_at": idx.get("synced_at"), "hotels": hotels, "items": out,
            "sync": {k: st.get(k) for k in ("running", "ok", "message", "finished_at")}}


def _raw(item_id: str) -> dict | None:
    with _state_lock:
        return next((i for i in _read("index.json", {}).get("items", []) if i["id"] == item_id), None)


def file_bytes(item_id: str, version: str = "view", n: int | None = None) -> tuple[bytes, str] | None:
    """PDF bytes and file name for the View / Print buttons (cached on disk by Dropbox content hash)."""
    it = _raw(item_id)
    if not it:
        return None
    if n is not None:
        files = it.get("files") or []
        if not 0 <= n < len(files):
            return None
        f = files[n]
    else:
        f = it.get("print") if version == "print" and it.get("print") else it["file"]
    cached = FILES / f"{f['hash']}.pdf" if f.get("hash") else None
    if cached and cached.exists():
        return cached.read_bytes(), f["name"]
    data, _ = dbx.download(f["path"])
    if cached:
        FILES.mkdir(parents=True, exist_ok=True)
        cached.write_bytes(data)
    return data, f["name"]


def cover_path(item_id: str) -> Path | None:
    p = COVERS / f"{re.sub(r'[^0-9a-f]', '', item_id)}.jpg"
    return p if p.exists() else None


# ───────────────────────── admin edits + activity ─────────────────────────

def update_item(item_id: str, changes: dict, actor: str) -> dict | None:
    it = _raw(item_id)
    if not it:
        return None
    with _state_lock:
        ov = _read("overrides.json", {})
        cur = dict(ov.get(item_id, {}))
        said = []
        for k in ("title", "valid_from", "valid_to", "hidden"):
            if k in changes:
                v = changes[k]
                if k == "title":
                    v = (v or "").strip()
                    if not v or v == it["title"]:
                        cur.pop("title", None)
                        said.append("title back to the file name")
                        continue
                cur[k] = v
                said.append({"title": f"title to “{v}”", "valid_from": f"start to {v or 'none'}",
                             "valid_to": f"end to {v or 'none'}", "hidden": "hidden" if v else "shown again"}[k])
        eff = _effective(it, {item_id: cur}, _today())
        if eff["valid_from"] and eff["valid_to"] and eff["valid_to"] < eff["valid_from"]:
            raise ValueError("The end date is before the start date")
        if cur:
            ov[item_id] = cur
        else:
            ov.pop(item_id, None)
        _write("overrides.json", ov)
    where = it.get("outlet") or it["hotel"]
    _log(actor, "Edited", f"{it['title']} ({where}): " + ", ".join(said) + ".")
    return _effective(it, ov, _today())


def reset_item(item_id: str, actor: str) -> dict | None:
    it = _raw(item_id)
    if not it:
        return None
    with _state_lock:
        ov = _read("overrides.json", {})
        ov.pop(item_id, None)
        _write("overrides.json", ov)
    _log(actor, "Edited", f"{it['title']} ({it.get('outlet') or it['hotel']}): back to what Dropbox and the menu say.")
    return _effective(it, ov, _today())


def _log(actor: str, action: str, details: str) -> None:
    with _state_lock:
        acts = _read("activity.json", [])
        acts.insert(0, {"at": _now(), "by": actor, "action": action, "details": details})
        _write("activity.json", acts[:MAX_ACTIVITY])


def activity() -> list[dict]:
    with _state_lock:
        return _read("activity.json", [])