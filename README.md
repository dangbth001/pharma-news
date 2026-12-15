# Bản tin quy định dược (FDA · EMA · ICH · WHO · MHRA · PMDA · DAV)

Mỗi sáng 7:00 (giờ VN) GitHub Actions chạy `python -m app.run`:

1. **Thu thập** từ 27 nguồn trong `sources.yaml` (RSS, Federal Register API, cào HTML).
2. **Phân loại** bằng từ khóa (luôn chạy), rồi **tóm tắt tiếng Việt** bằng Gemini (bản miễn phí của Google), tối đa 60 tin mỗi lượt. Nếu Gemini lỗi hoặc hết hạn mức, tin vẫn hiện với đoạn trích gốc và sẽ được tóm tắt ở lượt sau.
3. **Gộp trùng** theo URL, tiêu đề và mã guideline ICH (ví dụ E6(R3) đăng ở ICH, EMA, FDA chỉ hiện 1 lần, kèm link "Cũng đăng tại").
4. **Xuất** `docs/data.json` (thẻ tóm tắt) và `docs/details/<id>.json` (bài chi tiết: bối cảnh, nội dung, đối tượng, mốc thời gian, lưu ý cho doanh nghiệp VN, trích văn bản gốc; mỗi lượt viết tối đa `DEEP_PER_RUN`=30 bài); trang `docs/index.html` hiển thị, lọc theo cơ quan, loại tin, mức độ, từ khóa.

## Cài đặt
- Repo để **public** thì Actions và Pages miễn phí, không giới hạn phút.
- Secret `GEMINI_API_KEY` (tạo miễn phí tại https://aistudio.google.com/apikey) trong Settings → Secrets and variables → Actions.
- Đổi AI: Variable `SUMMARY_PROVIDER` = `gemini` (mặc định) | `claude` (trả phí, cần Secret `ANTHROPIC_API_KEY`) | `none` (tắt AI). Variable `GEMINI_MODEL` để chọn model khác.
- Settings → Pages: nguồn là nhánh `main`, thư mục `/docs`.
- Chạy thử: tab Actions → "Cập nhật tin quy định dược" → Run workflow.

## Chạy trên máy
```bash
pip install -r requirements.txt
python -m app.run --no-summary          # chỉ thu thập
GEMINI_API_KEY=... python -m app.run    # đầy đủ
python -m app.run --only dav            # một nguồn
python -m http.server -d docs           # xem trang tại http://localhost:8000
```

## Thêm/bớt nguồn
Sửa `sources.yaml`. Với nguồn `scrape`, `link_pattern` là regex chọn link tin trong trang; lần chạy đầu chỉ lấy 15 mục làm mốc, các lần sau chỉ lấy mục mới xuất hiện.
Bảng "Tình trạng nguồn" cuối trang cho biết nguồn nào đang lỗi (ví dụ trang đổi cấu trúc hoặc chặn truy cập).

## Lưu trữ
- Máy chủ chỉ giữ tin trong 100 ngày (`KEEP_DAYS` trong `app/run.py`), tính theo ngày đăng/cập nhật trên trang gốc, không có thì theo ngày lấy về. Quy tắc chỉ áp dụng cho tin lấy về từ khi bật (`prune_from` trong `data/state.json`); tin có từ trước giữ nguyên. Id tin đã xóa ghi vào `pruned` để không bị lấy lại.
- Trên trang: vuốt phải để lưu. Tin đã lưu (cả tóm tắt và bài chi tiết) nằm trong IndexedDB của trình duyệt trên từng máy, vẫn đọc được sau khi máy chủ xóa tin.
- Vuốt trái: người xem thường chỉ ẩn trên máy mình. Admin (dán GitHub token ở mục "Quản trị" cuối trang) xóa tin khỏi trang cho mọi người: id được ghi vào `docs/removed.json`, trang lọc ngay, lượt chạy sau không xuất tin đó nữa (vẫn giữ trong `data/items.json` để khôi phục được trong mục "Đã xóa").
