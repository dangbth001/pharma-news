"""Gộp tin trùng: cùng URL, cùng tiêu đề, hoặc cùng mã guideline (ICH E6(R3), Q1...) trong 45 ngày.
Tin báo chí tiếng Việt (DAV) còn được gộp theo sự kiện: nhiều báo viết về cùng một vụ trong vài ngày."""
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


# ---- Gộp theo sự kiện cho tin báo chí tiếng Việt ----
STORY_AGENCIES = {"DAV"}
STORY_DAYS = 3
# Tên riêng quá chung, không đủ để coi là cùng một vụ
GENERIC_NAMES = {
    "bộ y tế", "cục quản lý dược", "cục quản lý dược bộ y tế", "thanh tra chính phủ", "chính phủ", "quốc hội",
    "bộ", "cục", "công ty", "cty", "tổng công ty", "thông tư", "nghị định", "quyết định", "dự thảo", "luật",
    "việt nam", "mỹ", "hà nội", "tp hcm", "tp", "hcm", "trung quốc", "ấn độ", "hàn quốc", "nhật bản", "châu âu",
    "eu", "who", "fda", "ema", "vn", "người", "thủ tướng", "sở y tế", "bệnh viện", "covid", "gmp", "vaccine",
    "báo cáo", "danh sách", "kế hoạch", "công văn", "tnhh", "cp", "cổ phần", "dược phẩm",
}
STOP = set("""và của cho các những một là có được bị do về với trong tại theo từ đã sẽ đang này đó khi nào gì
ra vào lên nói thế sau trước hơn nhiều loạt hàng bộ y tế cục quản lý dược thông tin yêu cầu""".split())
_TOK = re.compile(r"[0-9]+(?:[.,][0-9]+)*|[^\W\d_]+", re.U)


def _tokens(text: str) -> list[str]:
    return _TOK.findall(text or "")


def _caps_runs(text: str) -> list[tuple[int, str]]:
    """Các cụm chữ viết hoa liên tiếp (tên riêng), kèm vị trí bắt đầu trong câu."""
    runs, cur, start = [], [], 0
    for seg in re.split(r"[:;,.!?\-–—|\"'“”‘’()\[\]]", text or ""):
        toks = _tokens(seg)
        cur = []
        for i, t in enumerate(toks + [""]):
            if t and t[0].isupper() and not t.isdigit():
                if not cur:
                    start = i
                cur.append(t.lower())
            else:
                if cur:
                    runs.append((start, " ".join(cur)))
                cur = []
    return runs


def _story_features(items: list[dict]) -> None:
    texts = {it["id"]: f'{it["title"]} . {it.get("title_vi") or ""}' for it in items}
    # Tên đứng đầu câu luôn viết hoa; chỉ coi là tên riêng nếu ở tin khác nó cũng viết hoa giữa câu.
    mid, lower = set(), set()
    for t in texts.values():
        lower |= {w for w in _tokens(t) if w.islower()}
        for pos, name in _caps_runs(t):
            if pos > 0:
                mid.add(name)
    for it in items:
        names = set()
        for pos, name in _caps_runs(texts[it["id"]]):
            words = name.split()
            if pos == 0 and name not in mid:
                # bỏ chữ đầu câu, giữ phần còn lại nếu có (vd "Thu Gia Hỷ" hiếm)
                name = " ".join(words[1:])
            if not name:
                continue
            # bỏ các cụm chung ở đầu/cuối: "Công ty Gia Hỷ" -> "gia hỷ"
            for g in sorted(GENERIC_NAMES, key=len, reverse=True):
                if name.startswith(g + " "):
                    name = name[len(g) + 1:]
            # tên mà mọi chữ đều cũng xuất hiện viết thường ở đâu đó (vd "Dược", "Cổ phần") là từ thường
            if name and name not in GENERIC_NAMES and len(name) >= 3 and not all(w in lower for w in name.split()):
                names.add(name)
        toks = [t.lower() for t in _tokens(texts[it["id"]])]
        nums = {t for t in toks if t[0].isdigit() and len(t.replace(".", "").replace(",", "")) >= 2
                and not re.fullmatch(r"20\d\d", t)}
        words = {t for t in toks if not t[0].isdigit() and t not in STOP}
        it["_story"] = (names, nums, words)


def same_story(a: dict, b: dict) -> bool:
    na, ma, wa = a["_story"]
    nb, mb, wb = b["_story"]
    jac = len(wa & wb) / max(1, len(wa | wb))
    if na & nb:
        return True
    if na and nb:
        return False  # mỗi tin nói về một đối tượng khác nhau (vd hai công ty, hai vaccine)
    if ma & mb and jac >= 0.1:
        return True
    return jac >= 0.45 and min(len(wa), len(wb)) >= 7  # tiêu đề quá ngắn (danh mục, báo cáo) dễ giống nhau


def _day(it):
    try:
        return datetime.fromisoformat((it.get("published") or it["first_seen"])[:10])
    except Exception:
        return datetime.min


def assign_clusters(items: list[dict], removed: set | None = None) -> None:
    """Gán cluster_id cho từng tin; tin đại diện có is_primary=True.
    Tin admin đã xóa (removed) không được làm tin chính, để cả cụm không bị ẩn theo."""
    removed = removed or set()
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

    # Gộp theo sự kiện: tin báo chí tiếng Việt gần nhau ≤ STORY_DAYS ngày nói về cùng một vụ
    news = sorted((it for it in items if it.get("agency") in STORY_AGENCIES), key=_day)
    _story_features(news)
    for i, a in enumerate(news):
        for b in news[i + 1:]:
            if _day(b) - _day(a) > timedelta(days=STORY_DAYS):
                break
            if same_story(a, b):
                parent[find(a["id"])] = find(b["id"])

    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(find(it["id"]), []).append(it)
    for members in groups.values():
        # tin chính: nguồn gốc ưu tiên, nguồn chính thức (dav.gov.vn) trước báo chí, rồi tin sớm nhất
        members.sort(key=lambda x: (x["id"] in removed, PRIORITY.get(x["agency"], 5), x.get("source_id") == "dav-press", _day(x)))
        cid = members[0]["id"]
        for i, m in enumerate(members):
            m["cluster_id"] = cid
            m["is_primary"] = i == 0
    for it in items:
        it.pop("_keys", None)
        it.pop("_story", None)
