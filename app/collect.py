"""Thu thập tin mới từ RSS, Federal Register API và các trang phải cào HTML."""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import feedparser
from bs4 import BeautifulSoup

from . import dates
from .common import get, item_id, now_iso

MAX_PER_SOURCE_FIRST_RUN = 15


def _clean(text: str, limit: int = 1500) -> str:
    text = BeautifulSoup(text or "", "lxml").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)[:limit]


def _updated(entry) -> str | None:
    t = entry.get("updated_parsed")
    return datetime(*t[:6], tzinfo=timezone.utc).date().isoformat() if t else None


def _date(entry) -> str | None:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc).date().isoformat()
    return None


# Không đưa tin về thuốc thú y lên trang (áp dụng cho mọi nguồn, kể cả nguồn thêm sau).
VET_TITLE = re.compile(r"veterinar|\bVICH\b|\bCVMP?\b|animal health|animal drugs?|food[- ]producing animal|"
                       r"livestock|poultry|thú y|vật nuôi|gia súc|gia cầm", re.I)
VET_EXCERPT = re.compile(r"veterinar|thú y", re.I)


def is_veterinary(it: dict) -> bool:
    """Tin thú y: tiêu đề có từ khóa thú y, hoặc đoạn trích nói về thú y mà không nhắc tới thuốc cho người
    (EMA hay viết "human and veterinary medicines" nên đoạn trích có "human" thì vẫn giữ)."""
    if VET_TITLE.search(it.get("title", "")):
        return True
    ex = it.get("excerpt", "")
    return bool(VET_EXCERPT.search(ex)) and not re.search(r"\bhuman|cho người", ex, re.I)


def _keep(title: str, src: dict) -> bool:
    kws = src.get("keywords")
    if not kws:
        return True
    t = title.lower()
    return any(k.lower() in t for k in kws)


def fetch_rss(src: dict) -> list[dict]:
    r = get(src["url"], retries=src.get("retries", 2))
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries:
        link = e.get("link")
        title = _clean(e.get("title", ""), 400)
        if not link or not title or not _keep(title, src):
            continue
        out.append({
            "url": link,
            "title": title,
            "published": _date(e),
            "updated": _updated(e),
            "excerpt": _clean(e.get("summary", "")),
        })
    return out


def fetch_fedreg(src: dict) -> list[dict]:
    since = (datetime.now(timezone.utc) - timedelta(days=10)).date().isoformat()
    params = {
        "conditions[agencies][]": "food-and-drug-administration",
        "conditions[publication_date][gte]": since,
        "per_page": 100,
        "order": "newest",
        "fields[]": ["title", "html_url", "publication_date", "abstract", "type"],
    }
    r = get(src["url"], params=params)
    out = []
    for d in r.json().get("results", []):
        title = d.get("title") or ""
        # chỉ giữ thông báo về guidance, rule, lấy ý kiến; bỏ các thông báo hành chính khác
        if d.get("type") == "Notice" and not re.search(
            r"guidance|guideline|draft|comment|regulation|requirement|ICH|good manufacturing|labeling",
            title, re.I,
        ):
            continue
        out.append({
            "url": d["html_url"],
            "title": f"[{d.get('type', '')}] {title}".strip(),
            "published": d.get("publication_date"),
            "excerpt": (d.get("abstract") or "")[:1500],
        })
    return out


def fetch_scrape(src: dict) -> list[dict]:
    r = get(src["url"], retries=src.get("retries", 2))
    r.encoding = r.encoding or r.apparent_encoding
    soup = BeautifulSoup(r.text, "lxml")
    for tag in soup(["nav", "header", "footer", "script", "style", "noscript"]):
        tag.decompose()
    main = soup.find("main") or soup.find(id=re.compile("content|main", re.I)) or soup.body or soup
    pat = re.compile(src["link_pattern"])
    host = urlparse(src["url"]).netloc
    anchors = [a for a in main.find_all("a", href=True) if pat.search(urljoin(src["url"], a["href"]))]
    if not anchors:  # nội dung không nằm trong <main>: tìm trong cả trang
        anchors = soup.find_all("a", href=True)
    seen, out = set(), []
    for a in anchors:
        href = urljoin(src["url"], a["href"])
        text = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        if not pat.search(href) or href in seen:
            continue
        if len(text) < 12 or GENERIC.match(text):
            # link kiểu "Visit Page", "Xem thêm": lấy tiêu đề của khối chứa link
            text, box = "", a
            for _ in range(4):  # đi ngược lên tối đa 4 tầng để tìm tiêu đề của thẻ
                box = box.find_parent(["article", "li", "tr", "div", "section"])
                h = box.find(["h1", "h2", "h3", "h4", "h5", "strong"]) if box else None
                if h:
                    text = re.sub(r"\s+", " ", h.get_text(" ", strip=True))
                    break
            if len(text) < 12:
                continue
        if href.rstrip("/") == src["url"].rstrip("/"):
            continue
        seen.add(href)
        # ngữ cảnh xung quanh link (dòng bảng, mục danh sách) giúp tóm tắt chính xác hơn
        ctx = a.find_parent(["tr", "li", "article", "div"])
        excerpt = _clean(str(ctx), 800) if ctx else ""
        if excerpt == text:
            excerpt = ""
        us = src.get("agency") == "FDA"
        published = dates.from_url(href) or dates.from_text(excerpt or text, us=us)
        if src.get("require_date") and not published:
            continue  # link điều hướng/menu, không phải một mục tin
        if src.get("title_strip"):
            text = re.sub(src["title_strip"], "", text).strip() or text
        out.append({"url": href, "title": text[:400], "published": published, "excerpt": excerpt,
                    "_internal": urlparse(href).netloc == host})
    return out


GENERIC = re.compile(r"^(visit page|read more|more|learn more|details|view all\W*|see all\W*|xem thêm|chi tiết|download)$", re.I)

GNEWS_EXCLUDE = re.compile(r"thuvienphapluat|vbpl\.vn", re.I)


def fetch_gnews(src: dict) -> list[dict]:
    """Google News RSS: dùng cho trang chặn truy cập từ nước ngoài (ví dụ dav.gov.vn)."""
    if src.get("lang") == "en":
        params = {"q": src["query"], "hl": "en-US", "gl": "US", "ceid": "US:en"}
    else:
        params = {"q": src["query"], "hl": "vi", "gl": "VN", "ceid": "VN:vi"}
    r = get("https://news.google.com/rss/search", params=params)
    feed = feedparser.parse(r.content)
    out = []
    for e in feed.entries:
        title = _clean(e.get("title", ""), 400)
        src_href = (e.get("source") or {}).get("href", "")
        if not e.get("link") or not title or GNEWS_EXCLUDE.search(src_href + title):
            continue
        title = re.sub(r"\s+-\s+[^-]+$", "", title)  # bỏ hậu tố " - tên báo"
        out.append({"url": e["link"], "title": title, "published": _date(e),
                    "excerpt": f"Nguồn: {src_href}" if src_href else ""})
    return out


FETCHERS = {"gnews": fetch_gnews, "rss": fetch_rss, "fedreg": fetch_fedreg, "scrape": fetch_scrape}


def collect(sources: list[dict], state: dict, known_ids: set[str]) -> tuple[list[dict], dict]:
    """Trả về (danh sách tin mới, báo cáo tình trạng từng nguồn)."""
    new_items, report = [], {}
    seen_by_source = state.setdefault("seen", {})
    for src in sources:
        sid = src["id"]
        try:
            raw = FETCHERS[src["type"]](src)
        except Exception as e:  # một nguồn lỗi không làm hỏng cả lượt chạy
            report[sid] = {"ok": False, "error": f"{type(e).__name__}: {str(e)[:200]}", "at": now_iso()}
            print(f"[{sid}] LỖI: {e}")
            continue
        seen = set(seen_by_source.get(sid, []))
        first_run = sid not in seen_by_source
        fresh = []
        for it in raw:
            iid = item_id(it["url"])
            if iid in seen or iid in known_ids:
                seen.add(iid)
                continue
            seen.add(iid)
            if is_veterinary(it):
                continue
            it.pop("_internal", None)
            fresh.append({"id": iid, "source_id": sid, "agency": src["agency"],
                          "source_name": src["name"], "first_seen": now_iso(), **it})
        if first_run:
            # lần chạy đầu: chỉ lấy vài mục đầu trang làm mốc, tránh tóm tắt hàng trăm tin cũ
            fresh = fresh[:MAX_PER_SOURCE_FIRST_RUN]
        seen_by_source[sid] = sorted(seen)[-5000:]
        new_items.extend(fresh)
        known_ids.update(x["id"] for x in fresh)  # cùng một tin có thể nằm ở hai nguồn (vd. FDA Drugs và Biologics)
        report[sid] = {"ok": True, "found": len(raw), "new": len(fresh), "at": now_iso()}
        print(f"[{sid}] {len(raw)} mục, {len(fresh)} mới")
    return new_items, report
