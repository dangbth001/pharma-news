"""Chạy một lượt: thu thập -> tóm tắt -> gộp trùng -> xuất dữ liệu cho trang web.

    python -m app.run                 # chạy đầy đủ
    python -m app.run --no-summary    # chỉ thu thập, không gọi Claude (để thử)
    python -m app.run --only dav,raps # chỉ chạy một số nguồn
"""
import argparse
import re
import os
import shutil
from datetime import datetime, timedelta, timezone

import yaml

from .collect import collect
from .enrich import enrich_dates
from .common import DATA, DOCS, ROOT, load_json, now_iso, save_json
from .dedupe import assign_clusters
from .classify import classify

KEEP_DAYS = 365


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-summary", action="store_true")
    ap.add_argument("--only", default="")
    args = ap.parse_args()

    sources = yaml.safe_load((ROOT / "sources.yaml").read_text(encoding="utf-8"))
    sources_all = list(sources)
    if args.only:
        wanted = set(args.only.split(","))
        sources = [s for s in sources if s["id"] in wanted]

    items = load_json(DATA / "items.json", [])
    state = load_json(DATA / "state.json", {})
    status = load_json(DATA / "status.json", {})

    new, report = collect(sources, state, {it["id"] for it in items})
    items.extend(new)

    # Ngày đăng / cập nhật trên trang gốc (cho tin cào HTML không có ngày)
    from . import enrich
    enrich.SCRAPED = {s["id"] for s in sources_all if s["type"] == "scrape"}
    enrich_dates(items)

    # Phân loại bằng từ khóa cho mọi tin mới (miễn phí). Nếu có cấu hình AI thì AI ghi đè bằng bản tóm tắt tiếng Việt.
    for it in new:
        classify(it)
    provider = os.environ.get("SUMMARY_PROVIDER", "gemini").lower()
    if not args.no_summary and provider != "none":
        from .summarize import summarize
        pending = [it for it in items if not it.get("ai")]
        pending.sort(key=lambda x: (x.get("published") or x["first_seen"][:10], x["first_seen"]), reverse=True)
        ai_report = summarize(pending, provider)
        ai_report["pending_after"] = sum(1 for it in items if not it.get("ai"))
        status["_ai"] = {**ai_report, "at": now_iso()}

    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()
    items = [it for it in items if it.get("relevant", True) and it["first_seen"] >= cutoff
             and len(it["title"]) >= 12 and not re.match(r"(?i)^(documents|view all)", it["title"])]
    assign_clusters(items)
    items.sort(key=lambda x: (x.get("published") or x["first_seen"][:10], x["first_seen"]), reverse=True)

    status.update(report)
    ids = {x["id"] for x in sources_all}
    status = {k: v for k, v in status.items() if k in ids or k == "_ai"}  # bỏ nguồn đã xóa
    meta = {"updated_at": now_iso(), "new_this_run": len(new), "total": len(items),
            "sources": {s["id"]: {"name": s["name"], "agency": s["agency"], "url": s["url"]}
                        for s in yaml.safe_load((ROOT / "sources.yaml").read_text(encoding="utf-8"))},
            "status": status}

    save_json(DATA / "items.json", items)
    save_json(DATA / "state.json", state)
    save_json(DATA / "status.json", status)
    save_json(DOCS / "data.json", {"meta": meta, "items": items})
    print(f"Xong: {len(new)} tin mới, tổng {len(items)} tin")


if __name__ == "__main__":
    main()
