"""Reads the dates printed on a menu (e.g. "24 – 31 DECEMBER 2026", "24th & 25th December 2026").

Used for seasonal menus and promotions, so the hub can show the dates on the card and hide the menu
once it has ended. Anything it cannot read is left empty; an admin can always set the dates by hand.
"""
import re
from datetime import date, timedelta

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11,
    "dec": 12, "december": 12,
    # Isabel's menus are French
    "janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
    "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12,
}
_M = r"(" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\.?"
_D = r"(\d{1,2})(?:st|nd|rd|th|er)?"
_Y = r"(?:,?\s*(\d{4}))?"
_SEP = r"\s*(?:-|–|—|&|and|to|et|au)\s*"
_UNTIL = r"\s*(?:-|–|—|to|until|till|through|au)\s*"

_PATTERNS = [
    # 24 November – 4 January 2027  /  24 Nov 2026 - 4 Jan 2027
    ("dm-dm", re.compile(_D + r"\s+" + _M + _Y + _UNTIL + _D + r"\s+" + _M + _Y, re.I)),
    # December 24 – January 4, 2027
    ("md-md", re.compile(_M + r"\s+" + _D + _Y + _UNTIL + _M + r"\s+" + _D + _Y, re.I)),
    # 24 – 31 December 2026  /  24th & 25th December 2026
    ("dd-m", re.compile(_D + _SEP + _D + r"\s+" + _M + _Y, re.I)),
    # December 24 – 31, 2026
    ("m-dd", re.compile(_M + r"\s+" + _D + _SEP + _D + _Y, re.I)),
    # 31 December 2026
    ("dm", re.compile(_D + r"\s+" + _M + _Y, re.I)),
    # December 31, 2026
    ("md", re.compile(_M + r"\s+" + _D + _Y, re.I)),
]
_FROM_WORDS = re.compile(r"(from|starting|starts|start|commencing|launching|dès|à partir du)\s*(on\s*)?$", re.I)
_TO_WORDS = re.compile(r"(until|till|through|ends|ending|valid to|valid till|valid until|jusqu'au)\s*(on\s*)?$", re.I)


def _mk(d: str, m: str, y: str | None, around: date) -> date | None:
    """Builds the date; with no year printed, takes the year that puts it nearest after the menu's month."""
    try:
        mo, dy = _MONTHS[m.lower().rstrip(".")], int(d)
        if y:
            return date(int(y), mo, dy)
        out = date(around.year, mo, dy)
        return out.replace(year=out.year + 1) if out < around - timedelta(days=62) else out
    except (ValueError, KeyError):
        return None


def find_dates(text: str, around: date) -> tuple[date | None, date | None]:
    """Returns (from, to) found in the text, or (None, None).

    around: the month the menu belongs to (from its folder name, e.g. "2026.12"). Used for menus that
    print no year and to ignore unrelated dates far away from it.
    """
    if not text:
        return None, None
    text = re.sub(r"\s+", " ", text)
    taken: list[tuple[int, int]] = []
    starts: list[date] = []
    ends: list[date] = []

    def free(a: int, b: int) -> bool:
        return all(b <= x or a >= y for x, y in taken)

    for kind, rx in _PATTERNS:
        for m in rx.finditer(text):
            if not free(m.start(), m.end()):
                continue
            g = m.groups()
            if kind == "dm-dm":
                y2 = g[5] or g[2]
                a, b = _mk(g[0], g[1], g[2] or y2, around), _mk(g[3], g[4], y2, around)
            elif kind == "md-md":
                y2 = g[5] or g[2]
                a, b = _mk(g[1], g[0], g[2] or y2, around), _mk(g[4], g[3], y2, around)
            elif kind == "dd-m":
                a, b = _mk(g[0], g[2], g[3], around), _mk(g[1], g[2], g[3], around)
            elif kind == "m-dd":
                a, b = _mk(g[1], g[0], g[3], around), _mk(g[2], g[0], g[3], around)
            else:
                d, mo = (g[0], g[1]) if kind == "dm" else (g[1], g[0])
                a = b = _mk(d, mo, g[2], around)
            if not a or not b:
                continue
            if b < a:                                # "1 Nov – 4 January 2027": the first date's year was not printed
                if kind in ("dm-dm", "md-md") and not g[2] and g[5]:
                    a = a.replace(year=b.year - 1)
                elif b.year == a.year:                 # "28 Dec – 2 Jan" with one year printed
                    b = b.replace(year=b.year + 1)
            if not (around - timedelta(days=62) <= a <= around + timedelta(days=400)):
                continue                             # unrelated date (e.g. "since 1998", a past event)
            taken.append((m.start(), m.end()))
            before = text[max(0, m.start() - 25):m.start()]
            if a == b and _FROM_WORDS.search(before):
                starts.append(a)                     # "from 1 December" = open-ended
            elif a == b and _TO_WORDS.search(before):
                ends.append(a)                       # "until 31 January"
            else:
                starts.append(a)
                ends.append(b)
    if not starts and not ends:
        return None, None
    return (min(starts) if starts else None), (max(ends) if ends else None)


def label(start: date | None, end: date | None, start_is_month: bool = False) -> str:
    """Short label for the card, e.g. "24–31 Dec 2026", "28 Dec 2026 – 2 Jan 2027", "From Dec 2026"."""
    f = lambda d, y=True: f"{d.day} {d.strftime('%b')}" + (f" {d.year}" if y else "")
    if start and end:
        if start == end:
            return f(start)
        if start.year != end.year:
            return f"{f(start)} – {f(end)}"
        if start.month == end.month:
            return f"{start.day}–{end.day} {end.strftime('%b')} {end.year}"
        return f"{f(start, False)} – {f(end)}"
    if start:
        return f"From {start.strftime('%b %Y')}" if start_is_month else f"From {f(start)}"
    if end:
        return f"Until {f(end)}"
    return ""