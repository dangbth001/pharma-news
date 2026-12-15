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


def export_details(items: list[dict]) -> list[dict]:
    """Ghi bài chi tiết của từng tin ra docs/details/<id>.json (tải khi mở tin), data.json chỉ giữ cờ has_deep."""
    out_dir = DOCS / "details"
    out_dir.mkdir(parents=True, exist_ok=True)
    keep, slim = set(), []
    for it in items:
        it = dict(it)
        deep = it.pop("deep", None)
        it.pop("deep_tried", None)
        if deep:
            path = out_dir / f"{it['id']}.json"
            if load_json(path, None) != deep:
                save_json(path, deep)
            keep.add(path.name)
            it["has_deep"] = True
        slim.append(it)
    for f in out_dir.glob("*.json"):
        if f.name not in keep:
            f.unlink()
    return slim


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
    _ids = set()
    items = [it for it in items if not (it["id"] in _ids or _ids.add(it["id"]))]  # bỏ tin trùng id từ các lượt cũ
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
        # Bài chi tiết: ưu tiên tin trong 60 ngày gần nhất, quan trọng trước, mới trước.
        recent = (datetime.now(timezone.utc) - timedelta(days=60)).date().isoformat()
        deep_q = [it for it in items if it.get("ai") and not it.get("deep") and it.get("deep_tried", 0) < 2
                  and it.get("relevant", True) and (it.get("published") or it["first_seen"][:10]) >= recent]
        deep_q.sort(key=lambda x: (x.get("published") or x["first_seen"][:10]), reverse=True)
        deep_q.sort(key=lambda x: x.get("importance") or 1, reverse=True)
        ai_report = summarize(pending, provider, deep_q)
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
    save_json(DOCS / "data.json", {"meta": meta, "items": export_details(items)})
    print(f"Xong: {len(new)} tin mới, tổng {len(items)} tin")


if __name__ == "__main__":
    main()
