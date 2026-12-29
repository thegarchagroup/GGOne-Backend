"""HR documents read live from Dropbox: published SOPs (HR hub → SOP) and the weekly org charts.

SOPs:  /10 - cluster operations/10. sop - notices - job aids/1. SOPs_Garcha Group Published on Infotech/<DEPT>/…
       One folder per department (BRAND, FO, HR, …). Files are named "<CODE>-<title>", e.g. "HR-002-Leave Application.pdf";
       attachments carry ATT: "HR-BEN-001-ATT1.1-Referral Incentive Form.pdf" and are shown under their SOP.
       "0. Index All SOP", "1. Q&D - Cards" and "2. Trivia Qs" are shown as their own groups. Legacy folders are skipped.
Org charts: files with "org chart" in the name inside that folder's HR sub-folder (e.g. "1. HR-000 - … Org Chart Dec 2026.pdf").
       Each PDF page is turned into a picture for the website; pictures are cached until the file changes.
Nothing is ever written to Dropbox.
"""
import hashlib
import json
import re
import threading
import time
from pathlib import Path

from services import roster_dropbox
from services.property_roster_services import roster_dropbox_list
from utils.config import settings

DIR: Path = settings.HR_DOCS_DIR
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "entries": None}

DEPT_NAMES = {
    "BRAND": "Brand standards", "CRM": "Guest relations (CRM)", "CUL": "Culinary", "ENG": "Engineering",
    "FIN": "Finance", "FNB": "Food & Beverage", "FO": "Front Office", "HR": "Human Resources",
    "HSKP": "Housekeeping", "MARRIOTT": "Marriott", "MKT": "Marketing", "PROC": "Procurement",
    "RNR": "Reservations", "SALES": "Sales",
}
_SPECIAL = [  # (folder name pattern, key, label)
    (re.compile(r"index", re.I), "INDEX", "Master indexes"),
    (re.compile(r"q\s*&\s*d", re.I), "QD", "Q&D cards"),
    (re.compile(r"trivia|quiz", re.I), "QUIZ", "Training quizzes"),
]
_SKIP = re.compile(r"legacy|archive|old\b|draft", re.I)
_DOC_EXT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|jpe?g|png)$", re.I)
_CODE = re.compile(                                          # HR-002, HR-BEN-001, FIN-A-05 (+ ATT1 / ATT1.1 / -A / -B1)
    r"^(?P<base>[A-Z]{2,8}(?:-[A-Z]{1,5})?\s*-\s*\d{2,4})"
    r"(?:\s*[-–_]?\s*(?P<att>(?i:att)\s*\d+(?:\.\d+)?|[A-Z]\d?(?=\s*[-–_])))?\s*[-–:_]?\s*(?P<title>.*)$")
_ATT_INSIDE = re.compile(r"(?:^|[_\s-])(att\s*\d+(?:\.\d+)?)(?:[_\s-]|$)", re.I)   # "ServiceStandard_Att1_CoreStandards"
_DATE_SUFFIX = re.compile(r"[_\s-]*(\d{1,2}\s?[A-Za-z]{3,9}\s?(?:\d{4}|\d{2})|\d{4}[.-]\d{2}[.-]\d{2}|\d{8})$")
_ORG = re.compile(r"org\s*chart", re.I)


def _id(path: str) -> str:
    return hashlib.sha1(path.lower().encode()).hexdigest()[:14]


# ───────────────────────── reading the folder ─────────────────────────

def _entries(force: bool = False) -> list[dict]:
    """All files under the SOP folder (cached for HR_DOCS_CACHE_SECONDS)."""
    with _lock:
        if not force and _cache["entries"] is not None and time.time() - _cache["at"] < settings.HR_DOCS_CACHE_SECONDS:
            return _cache["entries"]
        entries = [e for e in roster_dropbox_list(settings.SOP_DROPBOX_PATH, recursive=True) if e[".tag"] == "file"]
        _cache.update(at=time.time(), entries=entries)
        return entries


def _rel(e: dict) -> list[str]:
    """Folders between the SOP folder and the file, e.g. ['HR'] or ['BRAND', 'Legacy']."""
    base = settings.SOP_DROPBOX_PATH.rstrip("/").lower()
    parts = e["path_display"].split("/")
    n = len(base.split("/"))
    return parts[n:-1] if e["path_lower"].startswith(base + "/") else parts[1:-1]


def _nice_title(t: str) -> str:
    joined = " " not in t.strip()
    t = t.replace("_", " ").replace("FandB", " F&B ").strip(" -–")
    t = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])|(?<=[A-Z])(?=[A-Z][a-z]{2})", " ", t)  # "RedemptionCertificate", "DBSMaxPay"
    if joined:
        t = re.sub(r"\s*-\s*", " - ", t)                    # "ExtraPersonCharge-RoyalMaharani"
    t = re.sub(r"\bInfo Tech\b", "InfoTech", t)               # the HR system's name
    return re.sub(r"\s+", " ", t).strip(" -–")


def parse_name(filename: str) -> dict:
    """'HR-BEN-001-ATT1.1-Referral Incentive Form.pdf' -> code HR-BEN-001, att ATT1.1, title 'Referral Incentive Form'."""
    stem = re.sub(r"\.[^.]+$", "", filename).strip()
    stem = re.sub(r"^\d+\.\s*", "", stem)                    # "1. HR-000 - …"
    stem = re.sub(r"\s+copy(\s*\d+)?$", "", stem, flags=re.I)   # "… copy", "… copy 3"
    version = None
    m = _DATE_SUFFIX.search(stem)
    if m and len(stem) - len(m.group(0)) > 3:
        version, stem = m.group(1), stem[:m.start()]
    m = _CODE.match(stem)
    if not m:
        return {"code": None, "att": None, "title": _nice_title(stem), "version": version}
    code = re.sub(r"\s+", "", m.group("base"))
    att = re.sub(r"\s+", "", m.group("att")).upper() if m.group("att") else None
    title = m.group("title")
    inside = _ATT_INSIDE.search(title) if not att else None
    if inside:                                                # "ServiceStandard_Att1_CoreStandards" -> ATT1 "Core Standards"
        att = re.sub(r"\s+", "", inside.group(1)).upper()
        after = title[inside.end():].strip(" _-")
        title = after or title[:inside.start()]
    return {"code": code, "att": att, "title": _nice_title(title) or code, "version": version}


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _file(e: dict, info: dict) -> dict:
    return {"id": _id(e["path_display"]), "name": e["name"], "type": _ext(e["name"]), "title": info["title"],
            "att": info["att"], "modified": (e.get("server_modified") or "")[:10], "size": e.get("size", 0)}


def list_sops(force: bool = False) -> dict:
    """Departments with their SOPs; each SOP has its attachments and any older copies."""
    groups: dict[str, dict] = {}
    for e in _entries(force):
        if not _DOC_EXT.search(e["name"]) or e["name"].startswith("~$"):
            continue
        rel = _rel(e)
        if not rel or any(_SKIP.search(p) for p in rel):
            continue
        top = rel[0]
        special = next(((k, label) for rx, k, label in _SPECIAL if rx.search(top)), None)
        if special:
            key, label = special
        else:
            key = re.sub(r"^\d+\.\s*", "", top).strip().upper()
            label = DEPT_NAMES.get(key, top.strip().title())
        g = groups.setdefault(key, {"key": key, "label": label, "special": bool(special), "sops": {}})
        info = parse_name(e["name"])
        org = bool(_ORG.search(e["name"]))                    # each org chart stays its own entry
        doc_key = f"file:{e['path_lower']}" if org or not info["code"] else info["code"]
        sop = g["sops"].setdefault(doc_key, {"code": info["code"], "main": None, "attachments": [], "copies": []})
        f = _file(e, info)
        if info["att"]:
            sop["attachments"].append(f)
        elif sop["main"] is None:
            sop["main"] = f
        elif f["modified"] > sop["main"]["modified"]:
            sop["copies"].append(sop["main"])
            sop["main"] = f
        else:
            sop["copies"].append(f)

    def natural(code):
        return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", code or "~")]

    depts = []
    for g in groups.values():
        sops = []
        for s in g["sops"].values():
            s["attachments"].sort(key=lambda f: natural(f["att"]))
            main = s["main"] or (s["attachments"].pop(0) if s["attachments"] else None)
            if not main:
                continue
            sops.append({"code": s["code"], "title": main["title"], "file": main, "attachments": s["attachments"],
                         "copies": s["copies"],
                         "modified": max([main["modified"]] + [a["modified"] for a in s["attachments"]])})
        sops.sort(key=lambda s: (natural(s["code"]), s["title"].lower()))
        depts.append({"key": g["key"], "label": g["label"], "special": g["special"], "sops": sops})
    depts.sort(key=lambda d: (d["special"], d["label"].lower()))
    return {"folder": settings.SOP_DROPBOX_PATH, "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_cache["at"])),
            "departments": depts, "total": sum(len(d["sops"]) for d in depts)}


def _by_id(file_id: str) -> dict | None:
    return next((e for e in _entries() if _id(e["path_display"]) == file_id), None)


def file_bytes(file_id: str) -> tuple[bytes, str] | None:
    """The file itself (cached on disk until it changes in Dropbox)."""
    e = _by_id(file_id)
    if not e:
        return None
    h = e.get("content_hash") or _id(e["path_display"] + e.get("rev", ""))
    cached = DIR / "files" / f"{h}.{_ext(e['name']) or 'bin'}"
    if cached.exists():
        return cached.read_bytes(), e["name"]
    data, _ = roster_dropbox.download(e["path_display"])
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    return data, e["name"]


# ───────────────────────── org charts ─────────────────────────

def _org_files() -> list[dict]:
    out = []
    for e in _entries():
        rel = _rel(e)
        if rel and rel[0].strip().upper() == "HR" and len(rel) == 1 and _ORG.search(e["name"]) \
                and re.search(r"\.(pdf|png|jpe?g)$", e["name"], re.I):
            out.append(e)
    return sorted(out, key=lambda e: e["name"].lower())


def _org_title(name: str) -> str:
    t = re.sub(r"\.[^.]+$", "", name)
    t = re.sub(r"^\d+\.\s*", "", t)
    t = re.sub(r"^HR-\d+\s*-\s*", "", t, flags=re.I)
    t = re.sub(r"^The Garcha Group\s*", "", t, flags=re.I)
    return t.strip(" -") or name


def _pages(e: dict) -> list[Path]:
    """Pictures of each page (PDF) or the picture itself (PNG/JPG), cached by content."""
    h = e.get("content_hash") or _id(e["path_display"] + e.get("server_modified", ""))
    folder = DIR / "org" / h
    done = folder / "pages.json"
    if done.exists():
        return [folder / n for n in json.loads(done.read_text())]
    data, _ = roster_dropbox.download(e["path_display"])
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    if _ext(e["name"]) == "pdf":
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(data)
        try:
            for i in range(len(pdf)):
                page = pdf[i]
                scale = min(3.0, 3000 / max(page.get_width(), 1))   # about 3000 px wide: sharp when zoomed
                img = page.render(scale=scale).to_pil().convert("RGB")
                n = f"page-{i + 1}.png"
                img.save(folder / n, "PNG")
                names.append(n)
        finally:
            pdf.close()
        (folder / "source.pdf").write_bytes(data)
    else:
        n = f"page-1.{_ext(e['name'])}"
        (folder / n).write_bytes(data)
        names.append(n)
    done.write_text(json.dumps(names))
    return [folder / n for n in names]


def list_org_charts(force: bool = False) -> dict:
    if force:
        _entries(force=True)
    charts = []
    for e in _org_files():
        try:
            pages = len(_pages(e))
        except Exception as err:  # keep the others working if one file is broken
            charts.append({"id": _id(e["path_display"]), "title": _org_title(e["name"]), "file": e["name"],
                           "modified": e.get("server_modified"), "pages": 0, "error": str(err)[:200]})
            continue
        charts.append({"id": _id(e["path_display"]), "title": _org_title(e["name"]), "file": e["name"],
                       "type": _ext(e["name"]), "modified": e.get("server_modified"), "pages": pages})
    return {"folder": settings.SOP_DROPBOX_PATH.rstrip("/") + "/HR", "charts": charts,
            "fetched": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(_cache["at"]))}


def org_page(chart_id: str, n: int) -> Path | None:
    e = next((x for x in _org_files() if _id(x["path_display"]) == chart_id), None)
    if not e:
        return None
    pages = _pages(e)
    return pages[n - 1] if 1 <= n <= len(pages) else None