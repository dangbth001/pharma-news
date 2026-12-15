"""Phân loại không cần AI: dựa vào từ khóa trong tiêu đề và đoạn trích (dùng khi không bật tóm tắt AI)."""
import re

from .dedupe import codes_from_text

RULES = [
    ("Cảnh báo an toàn/Thu hồi", r"recall|safety (alert|communication)|warning letter|falsified|substandard|counterfeit|"
                                  r"thu hồi|đình chỉ|cảnh báo|giả|kém chất lượng|medical product alert|boxed warning"),
    ("Dự thảo lấy ý kiến", r"draft|consultation|request for comment|comment period|proposed rule|dự thảo|lấy ý kiến"),
    ("GMP/Thanh tra", r"\bGMP\b|\bGDP\b|\bGCP\b|\bGVP\b|inspection|compliance|thanh tra|thực hành tốt"),
    ("Phê duyệt thuốc mới", r"approv|authori[sz]ation|EPAR|positive opinion|recommended for approval|prequalified|cấp (số )?đăng ký|cấp phép"),
    ("Guideline/Guidance mới", r"guidance|guideline|reflection paper|questions and answers|Q&A|\bICH\b|monograph|pharmacopoeia|hướng dẫn"),
    ("Văn bản pháp quy/Thủ tục", r"regulation|rule|directive|procedur|notice|thông tư|nghị định|quyết định|công văn|luật"),
]
HIGH = r"\bfinal\b|step 4|adopted|\bICH\b|recall|boxed warning|thu hồi|thông tư|nghị định"


def classify(it: dict) -> None:
    text = f"{it['title']} {it.get('excerpt', '')}"
    it["category"] = next((c for c, rx in RULES if re.search(rx, text, re.I)), "Tin khác")
    it["status"] = "Draft" if re.search(r"draft|dự thảo|consultation", it["title"], re.I) else "Không áp dụng"
    imp = 1
    if it["category"] in ("Guideline/Guidance mới", "Cảnh báo an toàn/Thu hồi", "Dự thảo lấy ý kiến"):
        imp = 2
    if re.search(HIGH, it["title"], re.I) and it["category"] != "Tin khác":
        imp = 3 if it["agency"] in ("ICH", "EMA", "FDA", "MHRA", "PMDA", "DAV") else 2
    it["importance"] = imp
    it["guideline_codes"] = sorted(codes_from_text(text))
    it["ai"] = False
