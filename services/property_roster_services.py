"""Hotel rosters (FO, Housekeeping, Engineering, F&B, Culinary) read from each hotel's master roster in Dropbox.

Where: /<n> - <hotel> operations/7a - roster/…  — the newest Excel file whose name contains the hotel's pattern
(e.g. "use this" for "USE THIS! MASTER ROSTER VB.xls"). Folders like "past roster", "legacy", "template" are skipped.

The workbook has one tab per week. Each tab:
    row with 7 dates (Mon..Sun), one column per day, the column next to it may hold the hours
    Arrivals / Departures / Stayover / Occupancy %            ← hotel numbers for each day
    FRONT OFFICE                                             ← department heading
    Patricia (FOM) | 07:00 - 1900H | … | OFF* | PH Xmas | SH  ← one row per person
    NIGHT ESCALATION | For guest complaints …: Ravi 93502289  ← contact line
    RSVP Forcast | 41/0/29/0 …    PT Breakfast | 1 …         ← F&B information rows
Tabs are matched to weeks by the dates written in them (not by the tab name). Hidden tabs are ignored.
"""
import io
import re
import threading
import time
from datetime import date, datetime, timedelta

from openpyxl import load_workbook

from services import roster_dropbox
from utils.config import settings

_cache: dict[str, dict] = {}
_lock = threading.Lock()

DEPARTMENTS = [  # (key, label, words that mark the heading)
    ("fo", "Front Office", r"front\s*office|\bfo\b|reception"),
    ("hk", "Housekeeping", r"house\s*keeping|\bhskp\b|\bhk\b"),
    ("eng", "Engineering", r"engin|maintenance|\beng\b"),
    ("fb", "Food & Beverage", r"food\s*&?\s*(and\s*)?beverage|\bf\s*&\s*b\b|\bfnb\b|service"),
    ("culinary", "Culinary", r"culinary|kitchen"),
    ("security", "Security", r"security"),
    ("spa", "Spa", r"\bspa\b"),
]
_ESCALATION = re.compile(r"night\s*escalation|escalation|off\s*hours", re.I)
_METRICS = {"arrivals": r"^arrivals?", "departures": r"^departures?", "stayovers": r"^stay\s*overs?",
            "occupancy": r"^occ(upancy)?"}
_INFO = re.compile(r"rsvp|fore?cast|forcast|projected|^pt\b|part[\s-]*tim\w*\s+(breakfast|lunch|dinner)|\bpax\b|covers|\bocc\b|^events?$", re.I)
_INFO_VALUE = re.compile(r"\bpax\b|\d\s*pax|^closed$|\bX\s*\d+\s*$|\bgst\b|^ny (eve|day)$", re.I)
_WEEKDAYS = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
_SKIP_FOLDERS = re.compile(r"past|legacy|archive|template|outsourc|pdf", re.I)


# ───────────────────────── reading one cell ─────────────────────────

_T_HHMM = r"(\d{1,2})[:.](\d{2})\s*(am|pm|h(?:rs?)?)?"
_T_4 = r"(?<![\d:.])(\d{2})(\d{2})\s*(h(?:rs?)?)?(?![\d])"
_T_H = r"(?<![\d:.])(\d{1,2})\s*(am|pm)\b"                      # 9AM, 11pm
_TIME = re.compile(rf"{_T_HHMM}|{_T_4}|{_T_H}", re.I)
_PROPS = {"SH": "The Serangoon House", "VB": "The Vagabond Club", "MX": "The Maxwell Reserve", "MR": "The Maxwell Reserve",
          "SERANGOON": "The Serangoon House", "VAGABOND": "The Vagabond Club", "MAXWELL": "The Maxwell Reserve"}
_RX_PLACE = re.compile(r"\b(SH|VB|MX|MR|SERANGOON|VAGABOND|MAXWELL)\b")


def _minutes(m: re.Match, is_start: bool = False) -> int | None:
    if m.group(1) is not None:
        h, mi, suf = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
    elif m.group(4) is not None:
        h, mi, suf = int(m.group(4)), int(m.group(5)), (m.group(6) or "").lower()
    else:
        h, mi, suf = int(m.group(7)), 0, (m.group(8) or "").lower()
    if suf == "pm" and h < 12:
        h += 12
    if suf == "am" and h == 12 and not is_start:   # "2.30PM-12AM" ends at midnight; "12.00am-21:00pm" starts at noon
        h = 0
    if h > 24 or mi > 59:
        return None
    return h * 60 + mi


def read_cell(raw) -> dict | None:
    """'07:00 - 1900H (BUDDY)' -> {text, kind, segments:[[420, 1140]], note:'Buddy'}; kinds: shift, off, ph, leave,
    oil, mc, away (working at another hotel), other."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return None
    text = re.sub(r"\s+", " ", str(raw)).strip()
    if not text:
        return None
    up = text.upper()
    star = "*" in text
    notes = [n.strip() for n in re.findall(r"\(([^)]*)\)", text) if n.strip()]
    base = re.sub(r"\([^)]*\)", " ", up).replace("*", " ").strip()

    segments = []
    bare = re.sub(r"\([^)]*\)", " ", text)
    if not _TIME.search(bare) and re.match(r"^\s*(FHC|FSC|COURSE|TRAINING|OJT)\b", up):
        bare = text.replace("(", " ").replace(")", " ")     # "FHC (9AM-5PM)": the course times are in brackets
    found = list(_TIME.finditer(bare))
    times = [(m.start(), m.end(), _minutes(m, is_start=(k % 2 == 0))) for k, m in enumerate(found)]
    times = [t for t in times if t[2] is not None]
    i = 0
    while i < len(times):
        start = times[i][2]
        if i + 1 < len(times):
            between = bare[times[i][1]:times[i + 1][0]]
            if re.fullmatch(r"\s*(-|–|—|to)\s*", between, re.I):
                end = times[i + 1][2]
                if end <= start:
                    end += 24 * 60                         # overnight, e.g. 22:00 - 07:30
                segments.append([start, end])
                i += 2
                continue
        segments.append([start, None])                     # start time only, e.g. "08:30 (VB)"
        i += 1

    pm = _RX_PLACE.search(up)
    place = _PROPS[pm.group(1)] if pm else None
    if segments and re.match(r"^(FHC|FSC|COURSE|TRAINING|OJT)\b", base):
        kind = "training"
    elif segments:
        kind = "shift"
    elif re.match(r"^(OFF|C/OFF|DAY OFF|RDO|REST|RD)\b", base):
        kind = "off"
    elif re.match(r"^(PH\s*OIL|OIL)", base):
        kind = "oil"
    elif re.match(r"^PH", base):
        kind = "ph"
    elif re.match(r"^(MC|ML|HL)\b", base):
        kind = "mc"
    elif re.match(r"^(AL\d*|UL|UPL|NPL|CCL\s*\d*|CL|LEAVE)\b", base):
        kind = "leave"
    elif pm and (pm.start() == 0 or re.match(r"^AT\s", base)):
        kind = "away"
    elif re.search(r"COURSE|TRAINING|OJT|\bERT\b|\bFHC\b", base):
        kind = "training"
    elif re.match(r"^NIGHT\s*SHIFT", base):
        kind, segments = "shift", [[22 * 60, None]]       # "Night Shift" with no times: show as from 22:00
    else:
        kind = "other"
    if kind == "off" and re.match(r"^(RDO|REST|RD)\b", base):
        notes.insert(0, "Rest day")
    label = {"off": "Off", "ph": "Public holiday", "oil": "Off in lieu", "mc": "Medical leave", "training": "Training",
             "leave": "Annual leave" if base.startswith("AL") else ("Childcare leave" if base.startswith("CCL") else "Leave")}.get(kind)
    extra = re.sub(r"^(AT\s+)?(RDO|REST|RD|C/OFF|DAY OFF|OFF|PH\s*OIL|OIL|PH|MC|ML|HL|AL\d*|UL|UPL|NPL|CCL\s*\d*|CL|LEAVE|SH|VB|MX|MR|SERANGOON|VAGABOND|MAXWELL)\b",
                   "", base).strip(" -/")
    if kind == "away":
        extra = _RX_PLACE.sub("", extra).replace("AT ", "").strip(" -/")
    if segments:
        notes = [n for n in notes if not _TIME.search(n)]   # "FHC (9AM-5PM)": the times are already shown
    if kind in ("ph", "off", "oil", "leave", "mc", "away") and extra:
        notes.insert(0, extra if len(extra) <= 3 else extra.title())                     # "PH Xmas" -> note "Xmas", "VB HALF DAY" -> "Half Day"
    return {"text": text, "kind": kind, "segments": segments, "label": label, "place": place,
            "note": ", ".join(n if len(n) <= 4 else (n.title() if n.isupper() else n) for n in notes), "star": star}


# ───────────────────────── reading a weekly tab ─────────────────────────

def _as_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):                                  # "31/12/2026 \nNEW YEAR EVE"
        m = re.match(r"\s*(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b", v)
        if m:
            try:
                return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            except ValueError:
                return None
    return None


def _txt(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip() if v is not None else ""


def _person(label: str) -> dict:
    """'Patricia (FOM)' / 'Muru\\n83709864' / 'Omar     88663761' -> name, role, phone."""
    raw = re.sub(r"\s+", " ", label).strip()
    phone = None
    m = re.search(r"(?:\bHP\s*:?\s*)?(\+?\d[\d ]{6,}\d)", raw, re.I)
    if m:
        phone = re.sub(r"\D", "", m.group(1))
        raw = (raw[:m.start()] + raw[m.end():]).strip()
    role = None
    r = re.search(r"\(([^)]*)\)", raw)
    if r and r.group(1).strip():
        role = r.group(1).strip()
    raw = re.sub(r"\([^)]*\)?", "", raw).strip()
    m = re.match(r"^([A-Z][A-Z&/.]{1,7}(?:\s[A-Z]{2,4})?)\s*[-:]\s*(.+)$", raw)       # "AFOM - Azraei", "GG RA: RAVANES"
    if m:
        role, raw = (f"{m.group(1)} · {role}" if role else m.group(1)), m.group(2)
    else:
        m = re.match(r"^(.+?)\s*-\s*([A-Z]{2,7}(?:\s[A-Z]{2,5})?)$", raw)          # "Iman -SNR SUP", "Vimalan -GSE"
        if m:
            raw, role = m.group(1), (f"{m.group(2)} · {role}" if role else m.group(2))
    return {"name": raw.strip(" -,:"), "role": role, "phone": phone}


def _dept_of(label: str) -> tuple[str, str] | None:
    low = label.lower()
    for key, name, rx in DEPARTMENTS:
        if re.search(rx, low):
            return key, name
    return None


def parse_sheet(ws) -> dict | None:
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    # 1. the row with the week's dates
    head = None
    for i, r in enumerate(rows[:10]):
        cols = [(j, _as_date(v)) for j, v in enumerate(r) if _as_date(v)]
        if len(cols) >= 5:
            head = (i, cols[:7])
            break
    if not head:
        return None
    hrow, dcols = head
    days = [d for _, d in dcols]
    if len(days) < 7:                                      # fill gaps so we always have Mon..Sun
        mon = days[0] - timedelta(days=days[0].weekday())
        days = [mon + timedelta(days=k) for k in range(7)]
    namecol = max(0, dcols[0][0] - 1)
    daycols = [c for c, _ in dcols]
    step = daycols[1] - daycols[0] if len(daycols) > 1 else 1

    week = {"monday": (days[0] - timedelta(days=days[0].weekday())).isoformat(),
            "days": [d.isoformat() for d in days[:7]], "metrics": {}, "departments": [], "notes": []}
    dept = None
    group = None
    # a department heading above the date row (Maxwell: "Front Office Roster" in A1)
    for r in rows[:hrow]:
        lab = _txt(r[namecol] if len(r) > namecol else None) or _txt(r[0] if r else None)
        dd = _dept_of(lab) if lab else None
        if dd:
            dept = {"key": dd[0], "label": dd[1], "people": [], "info": []}
    if dept:
        week["departments"].append(dept)
    for r in rows[hrow + 1:]:
        r = r + [None] * (max(daycols) + 2 - len(r))
        label = _txt(r[namecol])
        cells = [r[c] for c in daycols]
        hours = [r[c + 1] if step == 2 else None for c in daycols]
        texts = [_txt(c) for c in cells]
        has_values = any(t for t in texts)
        if not label and not has_values:
            continue
        if label.lower().rstrip(":") in _WEEKDAYS or sum(1 for c in cells if _as_date(c)) >= 3 \
                or (has_values and all(t.lower()[:3] in {w[:3] for w in _WEEKDAYS} for t in texts if t)):
            continue                                       # repeated date / weekday rows inside the tab
        # hotel numbers
        mkey = next((k for k, rx in _METRICS.items() if re.match(rx, label, re.I)), None)
        if mkey and not week["metrics"].get(mkey) and not (dept and dept["people"]):
            vals = []
            for c in cells:
                try:
                    c = float(str(c).strip().rstrip("%")) if c not in (None, "") and not isinstance(c, (int, float)) else c
                except ValueError:
                    c = None
                if isinstance(c, (int, float)) and not isinstance(c, bool):
                    vals.append(round(c * 100) if mkey == "occupancy" and c <= 1.5 else round(c, 1))
                else:
                    vals.append(None)
            week["metrics"][mkey] = vals
            continue
        # night escalation / contact lines
        joined = " ".join(t for t in texts if t)
        if _ESCALATION.search(label) or re.search(r"complaint|emergency call", joined, re.I):
            heading_only = re.fullmatch(r"\s*(night\s*)?escalation\s*:?\s*", label, re.I)
            who = re.sub(r"\s*-?\s*\(?off\s*hours\)?", "", label, flags=re.I).strip(" -:")
            line = (joined if heading_only or not who else f"{who}: {joined}").strip(" :")
            if line:
                week["notes"].append(line)
            continue
        # department heading
        d = _dept_of(label) if label and (label.isupper() or not has_values) else None
        if d and dept and dept["key"] == d[0] and dept["people"] and not has_values:
            group = label.title() if label.isupper() and len(label) > 3 else label
            continue
        if d and not any(read_cell(c) and read_cell(c)["kind"] == "shift" for c in cells):
            if not (dept and dept["key"] == d[0] and not dept["people"]):
                dept = {"key": d[0], "label": d[1], "people": [], "info": []}
                week["departments"].append(dept)
            group = None
            continue
        if dept is None or not label:
            continue
        if not has_values:                                 # sub-heading: "Receptionists", "GSE", "POLO BAR"
            group = label.title() if label.isupper() and len(label) > 3 else label
            continue
        # information rows (RSVP forecast, part-timer counts)
        numeric = all(t == "" or isinstance(c, (int, float)) for c, t in zip(cells, texts))
        infoish = sum(1 for t in texts if t and _INFO_VALUE.search(t)) >= max(1, sum(1 for t in texts if t) // 2)
        if _INFO.search(label) or (numeric and has_values) or infoish:
            if group and not _INFO.search(label):
                label = f"{group} · {label}"
            dept["info"].append({"label": label, "values": [t or None for t in texts]})
            continue
            dept["info"].append({"label": label, "values": [t or None for t in texts]})
            continue
        if label.isupper() and not has_values and len(label) > 3:
            continue                                       # stray heading we do not know
        person = _person(label)
        if not person["name"]:
            continue
        if person["name"].isupper() and len(person["name"]) > 3:
            person["name"] = person["name"].title()          # "HITESH" -> "Hitesh"
        person["group"] = group
        shifts = [read_cell(c) for c in cells]
        hrs = []
        for h in hours:
            if isinstance(h, str) and re.fullmatch(r"\s*\d+(\.\d+)?\s*", h):
                h = float(h)
            if isinstance(h, (int, float)) and not isinstance(h, bool):
                hrs.append(round(float(h), 2))
            elif hasattr(h, "hour"):                       # 09:30 typed as a time
                hrs.append(round(h.hour + h.minute / 60, 2))
            else:
                hrs.append(None)
        person.update(shifts=shifts, hours=hrs)
        dept["people"].append(person)
    week["departments"] = [d for d in week["departments"] if d["people"] or d["info"]]
    return week if week["departments"] or week["metrics"] else None


def parse_workbook(data: bytes, keep_from: date | None = None) -> dict:
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
    except Exception as e:  # a real old .xls (Excel 97-2003) cannot be read by openpyxl
        raise roster_dropbox.DropboxError(
            "The roster file could not be read. If it is an old Excel 97-2003 file, open it and save it as .xlsx. "
            f"({e.__class__.__name__})")
    weeks: dict[str, dict] = {}
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        w = parse_sheet(ws)
        if not w or (keep_from and w["monday"] < keep_from.isoformat()):
            continue
        w["tab"] = ws.title
        if w["monday"] in weeks:                           # two tabs for one week
            old = weeks[w["monday"]]
            day = str(int(w["days"][0][8:]))
            names_day = lambda t: bool(re.search(rf"(?<!\d){day}(?!\d)", t))
            keep, drop = (w, old) if names_day(w["tab"]) and not names_day(old["tab"]) else (old, w)
            keep.setdefault("warnings", []).append(
                f"Two tabs hold this week: “{keep['tab']}” (shown) and “{drop['tab']}”. Delete or fix the other one.")
            weeks[w["monday"]] = keep
            continue
        weeks[w["monday"]] = w
    wb.close()
    return {"weeks": dict(sorted(weeks.items()))}


# ───────────────────────── finding the file in Dropbox ─────────────────────────

def hotels() -> list[dict]:
    """PROPERTY_ROSTERS = "1=The Vagabond Club=use this;2=The Maxwell Reserve=master;3=The Serangoon House=use this"."""
    out = []
    for part in settings.PROPERTY_ROSTERS.split(";"):
        bits = [b.strip() for b in part.split("=")]
        if len(bits) >= 3:
            out.append({"no": bits[0], "name": bits[1], "match": bits[2].lower()})
    return out


def _find_file(h: dict) -> dict:
    root = next((e for e in roster_dropbox_list("") if e[".tag"] == "folder"
                 and re.match(rf"^\s*{re.escape(h['no'])}\s*[-.]", e["name"])), None)
    if not root:
        raise roster_dropbox.DropboxError(f"No Dropbox folder starting with '{h['no']} -' for {h['name']}")
    rfolder = next((e for e in roster_dropbox_list(root["path_display"]) if e[".tag"] == "folder"
                    and re.match(r"^\s*7a\b", e["name"], re.I)), None)
    if not rfolder:
        raise roster_dropbox.DropboxError(f"No '7a - roster' folder in {root['path_display']}")
    base = rfolder["path_display"]
    files = []
    for e in roster_dropbox_list(base, recursive=True):
        if e[".tag"] != "file" or not re.search(r"\.xls[xm]?$", e["name"], re.I):
            continue
        inside = e["path_display"][len(base):].split("/")[1:-1]
        if any(_SKIP_FOLDERS.search(p) for p in inside) or e["name"].startswith("~$"):
            continue
        if h["match"] in e["name"].lower():
            files.append(e)
    if not files:
        raise roster_dropbox.DropboxError(f"No roster file with '{h['match']}' in its name under {base}")
    return max(files, key=lambda e: e.get("server_modified", ""))


def roster_dropbox_list(path: str, recursive: bool = False) -> list[dict]:
    import json
    hdr = roster_dropbox._headers({"Content-Type": "application/json"})
    raw, _ = roster_dropbox._call("https://api.dropboxapi.com/2/files/list_folder", hdr,
                                  json.dumps({"path": path, "recursive": recursive, "limit": 2000}).encode())
    data = json.loads(raw)
    entries = data.get("entries", [])
    while data.get("has_more"):
        raw, _ = roster_dropbox._call("https://api.dropboxapi.com/2/files/list_folder/continue",
                                      roster_dropbox._headers({"Content-Type": "application/json"}),
                                      json.dumps({"cursor": data["cursor"]}).encode())
        data = json.loads(raw)
        entries += data.get("entries", [])
    return entries


def get_property_roster(no: str, force: bool = False) -> dict:
    """One hotel's roster (cached for ROSTER_CACHE_SECONDS). Weeks from 8 weeks ago onwards."""
    h = next((x for x in hotels() if x["no"] == no), None)
    if not h:
        raise KeyError(no)
    with _lock:
        c = _cache.get(no)
        if c and not force and time.time() - c["at"] < settings.ROSTER_CACHE_SECONDS:
            return c["data"]
        f = _find_file(h)
        content, meta = roster_dropbox.download(f["path_display"])
        parsed = parse_workbook(content, keep_from=date.today() - timedelta(weeks=8))
        parsed["hotel"] = {"no": h["no"], "name": h["name"]}
        parsed["source"] = {"file": f["name"], "path": f["path_display"],
                            "modified": meta.get("server_modified") or f.get("server_modified"),
                            "fetched": datetime.utcnow().isoformat(timespec="seconds") + "Z"}
        _cache[no] = {"at": time.time(), "data": parsed}
        return parsed