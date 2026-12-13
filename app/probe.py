"""Kiểm tra một trang: mã trả về, kích thước, các link trong trang. Dùng để chỉnh link_pattern.

    python -m app.probe URL [URL...]
"""
import sys
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .common import get


def probe(url: str) -> None:
    print(f"\n===== {url}")
    try:
        r = get(url, retries=0, timeout=25)
    except Exception as e:
        print("LỖI:", type(e).__name__, str(e)[:200])
        return
    print("HTTP", r.status_code, r.headers.get("content-type"), len(r.content), "bytes, final:", r.url)
    if "xml" in r.headers.get("content-type", "") or r.text.lstrip().startswith("<?xml"):
        print(r.text[:1500])
        return
    soup = BeautifulSoup(r.text, "lxml")
    for link in soup.find_all("link", rel="alternate"):
        print("  [alternate]", link.get("type"), link.get("href"))
    for tag in soup(["nav", "header", "footer", "script", "style", "noscript"]):
        tag.decompose()
    seen = set()
    for a in soup.find_all("a", href=True):
        href = urljoin(r.url, a["href"])
        text = " ".join(a.get_text(" ", strip=True).split())[:90]
        if href in seen or len(text) < 8:
            continue
        seen.add(href)
        print(f"  {href}  |  {text}")
        if len(seen) > 150:
            break


if __name__ == "__main__":
    for u in sys.argv[1:]:
        probe(u)
