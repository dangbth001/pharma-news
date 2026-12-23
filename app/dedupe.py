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
STORY_DAYS = 4      # báo chí còn đưa lại một vụ vài ngày sau
WAVE_DAYS = 1       # đợt thu hồi: Cục công bố nhiều quyết định cùng lúc, báo viết thành nhiều bài
MAX_SPAN_DAYS = 6   # một cụm không kéo dài quá chừng này, tránh nối chuỗi các tin khác nhau
RECALL_WORDS = ("thu hồi", "đình chỉ", "tiêu hủy", "tiêu huỷ")
PRODUCT_CLASSES = {
    "mỹ phẩm": ("mỹ phẩm", "dầu gội", "dầu xả", "sữa tắm", "kem chống nắng", "mặt nạ", "serum", "kem dưỡng", "son "),
    "thuốc": ("lô thuốc", "viên nang", "viên nén", "thuốc tiêm"),
    "vaccine": ("vaccine", "vắc xin", "vắc-xin"),
    "nước muối": ("nước muối",),
}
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
        low = texts[it["id"]].lower()
        waves = set()
        # chỉ tin thông báo thu hồi, không phải bài bình luận/hỏi đáp ("Vì sao chưa thu hồi...?", "cơ chế thu hồi")
        if any(w in low for w in RECALL_WORDS) and "?" not in low and "cơ chế" not in low:
            waves = {k for k, kws in PRODUCT_CLASSES.items() if any(w in low for w in kws)}
            if "mỹ phẩm" in waves:
                waves = {"mỹ phẩm"}  # "thuốc" trong tin mỹ phẩm thường chỉ là "Cục Quản lý Dược/thuốc" chung chung
        it["_story"] = (names, nums, words, waves)


def same_story(a: dict, b: dict) -> bool:
    na, ma, wa, va = a["_story"]
    nb, mb, wb, vb = b["_story"]
    jac = len(wa & wb) / max(1, len(wa | wb))
    # cùng một đợt thu hồi/đình chỉ cùng loại sản phẩm trong 1 ngày: gộp dù khác doanh nghiệp
    if va & vb and abs(_day(a) - _day(b)) <= timedelta(days=WAVE_DAYS):
        return True
    if na & nb:
        return True
    if na and nb:
        return False  # mỗi tin nói về một đối tượng khác nhau (vd hai công ty, hai vaccine)
    if ma & mb and jac >= 0.1:
        return True
    return jac >= 0.45 and min(len(wa), len(wb)) >= 7  # tiêu đề quá ngắn (danh mục, báo cáo) dễ giống nhau


def _centrality(members: list[dict]) -> dict:
    """Tổng độ giống tiêu đề với các bài khác trong cụm (chỉ tính cho tin có đặc trưng sự kiện)."""
    feats = [(m["id"], m["_story"][2]) for m in members if "_story" in m]
    if len(feats) < 3:
        return {}
    score = {i: sum(len(w & w2) / max(1, len(w | w2)) for j, w2 in feats if j != i) for i, w in feats}
    # tên riêng chỉ một phần cụm nhắc tới (vd một doanh nghiệp trong đợt thu hồi) thì tiêu đề không đại diện cho cả cụm
    count: dict[str, int] = {}
    for m in members:
        for n in m.get("_story", (set(),))[0]:
            count[n] = count.get(n, 0) + 1
    for m in members:
        if m["id"] in score:
            score[m["id"]] -= sum(1 for n in m["_story"][0] if count[n] * 2 < len(feats))
    return score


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
    span = {}  # gốc cụm -> (ngày sớm nhất, ngày muộn nhất)
    for it in items:
        r = find(it["id"])
        lo, hi = span.get(r, (_day(it), _day(it)))
        span[r] = (min(lo, _day(it)), max(hi, _day(it)))
    for i, a in enumerate(news):
        for b in news[i + 1:]:
            if _day(b) - _day(a) > timedelta(days=STORY_DAYS):
                break
            ra, rb = find(a["id"]), find(b["id"])
            if ra == rb or not same_story(a, b):
                continue
            lo = min(span[ra][0], span[rb][0])
            hi = max(span[ra][1], span[rb][1])
            if hi - lo > timedelta(days=MAX_SPAN_DAYS):
                continue
            parent[ra] = rb
            span[rb] = (lo, hi)

    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(find(it["id"]), []).append(it)
    for members in groups.values():
        # tin chính: chưa bị xóa, nguồn gốc ưu tiên, đã có tóm tắt, nguồn chính thức (dav.gov.vn) trước báo chí,
        # rồi tin "trung tâm" nhất của cụm (tiêu đề chung chữ với nhiều bài khác nhất), cuối cùng là tin mới nhất
        central = _centrality(members)
        members.sort(key=lambda x: (x["id"] in removed, PRIORITY.get(x["agency"], 5), not x.get("summary_vi"),
                                    x.get("source_id") == "dav-press", -central.get(x["id"], 0), -_day(x).toordinal()))
        cid = members[0]["id"]
        for i, m in enumerate(members):
            m["cluster_id"] = cid
            m["is_primary"] = i == 0
    for it in items:
        it.pop("_keys", None)
        it.pop("_story", None)
