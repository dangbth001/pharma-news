"""Bổ sung ngày đăng / ngày cập nhật từ trang gốc cho tin chưa có ngày."""
import re

from . import dates
from .common import get

MAX_FETCH = 80


def enrich_dates(items: list[dict]) -> None:
    fetched = 0
    for it in items:
        if it.get("updated") and it["updated"] == it.get("published"):
            it.pop("updated")
        if it.get("published") and it.get("date_checked"):
            continue
        us = it["agency"] == "FDA"
        if not it.get("published"):  # thử trước với URL và đoạn trích, không tốn lượt tải
            it["published"] = dates.from_url(it["url"]) or dates.from_text(it.get("excerpt", ""), us=us)
        if it.get("date_checked") or fetched >= MAX_FETCH:
            continue
        if it.get("published") and it["source_id"] not in SCRAPED:
            it["date_checked"] = True  # tin RSS đã có ngày từ feed
            continue
        if "news.google.com" in it["url"] or re.search(r"\.pdf($|\?)|/download", it["url"], re.I):
            it["date_checked"] = True
            continue
        fetched += 1
        try:
            r = get(it["url"], retries=0, timeout=20)
            if "html" in r.headers.get("content-type", ""):
                r.encoding = r.encoding or r.apparent_encoding
                pub, mod = dates.from_page(r.text, us=us)
                if pub and not it.get("published"):
                    it["published"] = pub
                if mod and mod != it.get("published"):
                    it["updated"] = mod
        except Exception:
            pass
        it["date_checked"] = True
    print(f"Đã kiểm tra ngày trên {fetched} trang gốc")


SCRAPED = set()  # được điền từ sources.yaml trong run.py
