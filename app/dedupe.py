"""Gộp tin trùng: cùng URL, cùng tiêu đề, hoặc cùng mã guideline (ICH E6(R3), Q1...) trong 45 ngày."""
import re
from datetime import datetime, timedelta

# Mã ICH: Q1, Q3E, Q5C, S7A, E6(R3), E2D(R1), M4Q(R2), M14 ...
ICH_RE = re.compile(r"\bICH[\s-]*(?:guideline\s+)?([QSEM]\d{1,2}[A-Z]?(?:\s?\(R\d\)|\s?R\d)?)", re.I)
# Ưu tiên nguồn gốc khi chọn tin chính của một nhóm
PRIORITY = {"ICH": 0, "EMA": 1, "FDA": 2, "WHO": 3, "MHRA": 4, "PMDA": 5, "DAV": 6, "Tổng hợp": 9}


def norm_code(code: str) -> str:
    c = code.upper().replace(" ", "")
    c = re.sub(r"(?<!\()R(\d)$", r"(R\1)", c)
    return c


def codes_from_text(text: str) -> set[str]:
    return {norm_code(m) for m in ICH_RE.findall(text or "")}


def norm_title(t: str) -> str:
    t = re.sub(r"^\[[^\]]*\]\s*", "", t.lower())
    return re.sub(r"[^a-z0-9à-ỹ]+", " ", t).strip()


def _day(it):
    try:
        return datetime.fromisoformat((it.get("published") or it["first_seen"])[:10])
    except Exception:
        return datetime.min


def assign_clusters(items: list[dict]) -> None:
    """Gán cluster_id cho từng tin; tin đại diện có is_primary=True."""
    by_key: dict[str, list[dict]] = {}
    for it in items:
        codes = set(it.get("guideline_codes") or []) | codes_from_text(it["title"])
        it["guideline_codes"] = sorted(norm_code(c) for c in codes)
        it["_keys"] = {"t:" + norm_title(it["title"])} | {"c:" + c for c in it["guideline_codes"]}

    # union-find đơn giản theo khóa chung + gần nhau về thời gian
    parent = {it["id"]: it["id"] for it in items}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for it in sorted(items, key=_day):
        for k in it["_keys"]:
            for other in by_key.get(k, []):
                if abs(_day(it) - _day(other)) <= timedelta(days=45):
                    parent[find(it["id"])] = find(other["id"])
            by_key.setdefault(k, []).append(it)

    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(find(it["id"]), []).append(it)
    for members in groups.values():
        members.sort(key=lambda x: (PRIORITY.get(x["agency"], 5), _day(x)))
        cid = members[0]["id"]
        for i, m in enumerate(members):
            m["cluster_id"] = cid
            m["is_primary"] = i == 0
    for it in items:
        it.pop("_keys", None)
