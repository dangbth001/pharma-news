import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
DOCS = ROOT / "docs"

UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0 Safari/537.36 PharmaRegNewsBot/1.0"
)
session = requests.Session()
session.headers.update({"User-Agent": UA, "Accept-Language": "en,vi;q=0.8"})


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def item_id(url: str) -> str:
    url = re.sub(r"[?#].*$", "", url.strip()).rstrip("/")
    return hashlib.sha1(url.encode()).hexdigest()[:12]


def get(url: str, retries: int = 2, timeout: int = 30, **kw) -> requests.Response:
    last = None
    for attempt in range(retries + 1):
        try:
            r = session.get(url, timeout=timeout, **kw)
            if r.status_code < 500 and r.status_code != 429:
                r.raise_for_status()
                return r
            last = requests.HTTPError(f"HTTP {r.status_code}")
        except requests.RequestException as e:  # timeouts, resets, 4xx
            last = e
            if isinstance(e, requests.HTTPError) and e.response is not None and e.response.status_code < 500:
                break
        time.sleep(3 * (attempt + 1))
    raise last


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
