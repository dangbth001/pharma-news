"""Tìm ngày đăng / ngày cập nhật của tin trên trang gốc."""
import json
import re
from datetime import date

from bs4 import BeautifulSoup

MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def _ok(y, m, d) -> str | None:
    try:
        dt = date(int(y), int(m), int(d))
    except ValueError:
        return None
    return dt.isoformat() if 1990 <= dt.year <= date.today().year + 1 else None


def from_text(text: str, us: bool = False) -> str | None:
    """Ngày đầu tiên tìm thấy trong đoạn chữ. us=True: dạng M/D/YYYY (FDA); ngược lại D/M/YYYY."""
    if not text:
        return None
    m = re.search(r"\b(20\d\d)-(\d\d)-(\d\d)", text)
    if m:
        return _ok(*m.groups())
    m = re.search(r"\b(\d{1,2})\s+([A-Za-z]{3,9})\.?,?\s+(20\d\d)\b", text)  # 11 Dec 2026
    if m and m.group(2)[:3].lower() in MONTHS:
        return _ok(m.group(3), MONTHS[m.group(2)[:3].lower()], m.group(1))
    m = re.search(r"\b([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(20\d\d)\b", text)  # December 7, 2026
    if m and m.group(1)[:3].lower() in MONTHS:
        return _ok(m.group(3), MONTHS[m.group(1)[:3].lower()], m.group(2))
    m = re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](20\d\d)\b", text)  # 12/7/2026 hoặc 07/12/2026
    if m:
        a, b, y = m.groups()
        return _ok(y, a, b) if us else _ok(y, b, a)
    m = re.search(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(20\d\d)", text, re.I)
    if m:
        return _ok(m.group(3), m.group(2), m.group(1))
    return None


def from_url(url: str) -> str | None:
    m = re.search(r"/(\d{2})-(\d{2})-(20\d\d)-", url)  # who.int/news/item/03-07-2026-...
    if m:
        return _ok(m.group(3), m.group(2), m.group(1))
    m = re.search(r"/(20\d\d)/(\d\d)/(\d\d)/", url)
    if m:
        return _ok(*m.groups())
    return None


PUB_META = ["article:published_time", "datePublished", "dcterms.date", "dcterms.created", "DC.date",
            "citation_publication_date", "date", "pubdate", "publish-date", "og:published_time"]
MOD_META = ["article:modified_time", "dateModified", "dcterms.modified", "og:updated_time", "last-modified"]


def from_page(html: str, us: bool = False) -> tuple[str | None, str | None]:
    """(ngày đăng, ngày cập nhật) từ metadata của trang."""
    soup = BeautifulSoup(html, "lxml")
    pub = mod = None

    def meta(names):
        for n in names:
            tag = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n}) \
                or soup.find("meta", attrs={"itemprop": n})
            if tag and tag.get("content"):
                d = from_text(tag["content"], us=True)
                if d:
                    return d
        return None

    pub, mod = meta(PUB_META), meta(MOD_META)
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            blob = json.dumps(json.loads(s.string or ""))
        except Exception:
            continue
        if not pub:
            m = re.search(r'"datePublished":\s*"([^"]+)"', blob)
            pub = from_text(m.group(1)) if m else None
        if not mod:
            m = re.search(r'"dateModified":\s*"([^"]+)"', blob)
            mod = from_text(m.group(1)) if m else None
    if not pub:
        t = soup.find("time", attrs={"datetime": True})
        pub = from_text(t["datetime"]) if t else None
    text = soup.get_text(" ", strip=True)
    if not mod:  # FDA: "Content current as of: 12/05/2026"
        m = re.search(r"(?:Content current as of|Last updated|Page last updated|Updated)\s*:?\s*([^|]{6,30})", text, re.I)
        mod = from_text(m.group(1), us=us) if m else None
    if not pub:
        m = re.search(r"(?:Published|Publication date|Date|Ngày đăng|Ngày ban hành)\s*:?\s*([^|]{6,30})", text, re.I)
        pub = from_text(m.group(1), us=us) if m else None
    if pub and mod and mod < pub:
        mod = None
    return pub, mod
