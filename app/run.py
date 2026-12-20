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

KEEP_DAYS = 100  # chỉ giữ tin trong 100 ngày; tin cũ hơn bị xóa (người dùng tự lưu trên máy những tin cần giữ)


def age_day(it: dict) -> str:
    """Ngày dùng để tính tuổi tin: ngày đăng hoặc cập nhật trên trang gốc (lấy ngày mới hơn), không có thì ngày lấy về."""
    days = [d[:10] for d in (it.get("published"), it.get("updated")) if d]
    return max(days) if days else it["first_seen"][:10]


def prune_old(items: list[dict], state: dict) -> list[dict]:
    """Bỏ tin quá KEEP_DAYS ngày và ghi id vào state["pruned"] để lượt sau không lấy lại như tin mới.
    Chỉ áp dụng cho tin lấy về từ khi bật quy tắc (state["prune_from"]); tin có từ trước giữ nguyên để admin tự lọc."""
    prune_from = state.setdefault("prune_from", now_iso())
    cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).date().isoformat()
    keep, gone = [], []
    for it in items:
        old = it["first_seen"] >= prune_from and age_day(it) < cutoff
        (gone if old else keep).append(it)
    if gone:
        pruned = state.get("pruned", [])
        known = set(pruned)
        pruned += [it["id"] for it in gone if it["id"] not in known]
        state["pruned"] = pruned[-50000:]  # giữ thứ tự xóa, cắt bớt id cũ nhất nếu quá dài
        print(f"Xóa {len(gone)} tin cũ hơn {KEEP_DAYS} ngày")
    return keep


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


WIDGET_ITEMS = 60


def clip(text: str, n: int) -> str:
    """Cắt tiêu đề dài tại ranh giới từ cho widget (chạm vào tin để xem tiêu đề đầy đủ trên web)."""
    if len(text) <= n:
        return text
    return re.sub(r"\s+\S*$", "", text[: n - 1]).rstrip(" ,.;:-–") + "…"


def sentences(text: str, n: int) -> str:
    """Các câu nguyên vẹn từ đầu đoạn, tối đa n ký tự (không cắt giữa câu); rỗng nếu câu đầu đã dài hơn n."""
    out = ""
    for part in re.split(r"(?<=[.!?])\s+", text.strip()):
        cand = (out + " " + part).strip()
        if len(cand) > n:
            break
        out = cand
    return out


def widget_feed(items: list[dict], removed: set) -> dict:
    """docs/widget.json: bản gọn (vài chục KB) cho widget iPhone, vì data.json quá lớn để widget tải."""
    out = []
    for it in items:
        if it["id"] in removed or not it.get("is_primary", True):
            continue
        summary = (it.get("summary_vi") or it.get("excerpt") or "").strip()
        if len(summary) > 240:
            summary = summary[:237].rsplit(" ", 1)[0] + "…"
        title = (it.get("title_vi") or it["title"]).strip()
        if summary[:30].lower() == title[:30].lower():
            # Tóm tắt mở đầu bằng đúng tiêu đề thì widget hiện lặp lại: lấy các ý chính thay thế.
            summary = " ".join(k.strip() for k in (it.get("key_points_vi") or [])[:3])
        out.append({"id": it["id"], "agency": it.get("agency", ""), "category": it.get("category", ""),
                    "date": it.get("published") or it["first_seen"][:10],
                    "title": clip(title, 52), "brief": sentences(summary, 80) or next((k for k in it.get("key_points_vi") or [] if len(k) <= 80), ""), "summary": sentences(summary, 200) or clip(summary, 200),
                    "importance": it.get("importance", 0)})
        if len(out) >= WIDGET_ITEMS:
            break
    return {"updated_at": now_iso(), "items": out}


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

    # Tin đã bị xóa vì quá hạn vẫn tính là "đã biết" để không bị thêm lại như tin mới.
    # Tin admin đã xóa khỏi trang (vuốt trái, ghi vào docs/removed.json): vẫn giữ trong data/items.json
    # để có thể khôi phục, nhưng không xuất ra trang và không bị lấy lại như tin mới.
    removed = set(load_json(DOCS / "removed.json", []))
    new, report = collect(sources, state, {it["id"] for it in items} | set(state.get("pruned", [])) | removed)
    items.extend(new)

    # Ngày đăng / cập nhật trên trang gốc (cho tin cào HTML không có ngày)
    from . import enrich
    enrich.SCRAPED = {s["id"] for s in sources_all if s["type"] == "scrape"}
    enrich_dates(items)
    # Xóa tin quá hạn trước khi gọi AI để không tốn lượt tóm tắt cho tin sắp bị xóa.
    items = prune_old(items, state)
    kept = {it["id"] for it in items}
    new = [it for it in new if it["id"] in kept]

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
                  and it.get("relevant", True) and it.get("is_primary", True)
                  and (it.get("published") or it["first_seen"][:10]) >= recent]
        deep_q.sort(key=lambda x: (x.get("published") or x["first_seen"][:10]), reverse=True)
        deep_q.sort(key=lambda x: x.get("importance") or 1, reverse=True)
        ai_report = summarize(pending, provider, deep_q)
        ai_report["pending_after"] = sum(1 for it in items if not it.get("ai"))
        status["_ai"] = {**ai_report, "at": now_iso()}

    items = [it for it in items if it.get("relevant", True)
             and len(it["title"]) >= 12 and not re.match(r"(?i)^(documents|view all)", it["title"])]
    assign_clusters(items, removed)
    items.sort(key=lambda x: (x.get("published") or x["first_seen"][:10], x["first_seen"]), reverse=True)

    status.update(report)
    ids = {x["id"] for x in sources_all}
    status = {k: v for k, v in status.items() if k in ids or k == "_ai"}  # bỏ nguồn đã xóa
    # data.json vẫn chứa cả tin admin đã xóa để admin thấy trong mục "Đã xóa" và khôi phục được;
    # trang lọc chúng đi cho người xem thường dựa vào docs/removed.json.
    total = sum(1 for it in items if it["id"] not in removed)
    meta = {"updated_at": now_iso(), "new_this_run": len(new), "total": total, "keep_days": KEEP_DAYS,
            "sources": {s["id"]: {"name": s["name"], "agency": s["agency"], "url": s["url"]}
                        for s in yaml.safe_load((ROOT / "sources.yaml").read_text(encoding="utf-8"))},
            "status": status}

    save_json(DATA / "items.json", items)
    save_json(DATA / "state.json", state)
    save_json(DATA / "status.json", status)
    save_json(DOCS / "data.json", {"meta": meta, "items": export_details(items)})
    save_json(DOCS / "widget.json", widget_feed(items, removed))
    print(f"Xong: {len(new)} tin mới, tổng {len(items)} tin")


if __name__ == "__main__":
    main()
