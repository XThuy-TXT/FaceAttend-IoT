# Phần 13 – Trợ lý AI · 3. Tài liệu triển khai

## Cài đặt
Không cài thêm gì. Trợ lý chỉ dùng thư viện chuẩn Python, chạy chung tiến trình với server:
```
run_server.bat            (Windows)   – hoặc –   cd server && python -m uvicorn asgi:app --host 0.0.0.0 --port 8000
```
Kiểm tra nhanh (sau khi đăng nhập lấy token):
```
curl -X POST http://127.0.0.1:8000/api/assistant/chat -H "Authorization: Bearer <token>" ^
     -H "Content-Type: application/json" -d "{\"message\": \"đi muộn bị phạt thế nào?\"}"
```
Tài nguyên (đo trên máy chủ thử nghiệm): khởi động thêm khoảng 15 ms để học 165 câu mẫu và đọc nội quy; mỗi câu hỏi xử lý dưới 1 ms; bộ nhớ thêm vài MB. Máy yếu chậm hơn vài lần vẫn trả lời tức thì.

## Cấu hình
| Biến môi trường | Mặc định | Ý nghĩa |
|---|---|---|
| `FA_POLICY` | `server/policy/noi-quy.md` | File nội quy để hỏi đáp |
| `FA_LATE_PENALTY`, `FA_GRACE` | 1000, 10 | Dùng chung với bảng lương; số trong nội quy phải khớp |

## Việc thường làm
### Sửa nội quy công ty
1. Mở `server/policy/noi-quy.md` bằng Notepad hoặc VS Code (lưu UTF-8).
2. Mỗi mục bắt đầu bằng dòng `## Tiêu đề`, nội dung viết ngay bên dưới. Tiêu đề nên chứa từ người dùng hay hỏi (ví dụ "Gửi xe", "Đồng phục").
3. Lưu file. Trợ lý đọc lại ngay ở câu hỏi kế tiếp, không cần khởi động lại.
4. Thử: hỏi trợ lý một câu về mục mới. Không ra thì thêm vào nội dung mục đúng chữ người dùng hay nói.

### Dạy trợ lý cách nói mới
1. Mở `server/app/assistant/intents.json`, thêm câu vào đúng nhóm (có dấu hay không dấu đều được).
2. Chạy `python -m pytest server/tests/test_assistant.py`. Bài test `test_classifier_understands_new_phrasings` phải đạt ít nhất 90% trên bộ câu kiểm tra riêng.
3. Khởi động lại server (câu mẫu chỉ được học lúc khởi động).

### Thêm một ý định mới
1. Thêm nhóm câu mẫu mới vào `intents.json`.
2. Viết hàm `_ten_moi(self, user, f)` trong `core.py`, trả về `self._out(reply, user, "ten_moi", cards, suggestions)`.
3. Thêm vào bảng `handler` trong `_dispatch`. Nếu là số liệu cả phòng thì thêm vào `TEAM_FALLBACK`.
4. Viết test trong `server/tests/test_assistant.py`; client không phải sửa nếu chỉ dùng thẻ `table`/`source`.

## Lỗi thường gặp
| Hiện tượng | Nguyên nhân | Cách sửa |
|---|---|---|
| Ô chat báo "Lỗi: Chưa đăng nhập" / "Phiên đăng nhập hết hạn" | Token hết 12 giờ | Đăng nhập lại |
| App/Desktop báo 404 khi chat | Server bản cũ (trước 2.1.0) | Cập nhật code, chạy lại `run_server.bat`; `/api/health` phải báo `"version": "2.1.0"` |
| Trợ lý trả lời "chưa tìm thấy trong nội quy" cho câu có trong nội quy | Câu hỏi dùng từ khác với nội quy | Thêm từ đó vào nội dung mục, hoặc thêm vào bảng `SYNONYMS` trong `policy.py` |
| Hiểu sai ý (ví dụ hỏi quy định lại ra phiếu lương) | Thiếu câu mẫu | Thêm câu vào nhóm đúng trong `intents.json`, chạy test |
| Đọc sai ngày | Cách nói chưa hỗ trợ | Thêm mẫu vào `find_dates` + một dòng vào `test_parse_date_range` |
| Bấm "Gửi đơn" báo "Không đủ phép năm" / "Trùng với một đơn nghỉ khác" | Kiểm tra của server khi gửi thật | Đổi loại nghỉ (gõ "đổi sang nghỉ không lương") hoặc đổi ngày |
| Sửa `noi-quy.md` xong chữ bị lỗi font | Lưu sai bảng mã | Lưu lại dạng UTF-8 |
| Desktop không vào được tab Trợ lý bằng tài khoản nhân viên | Desktop chỉ dành cho quản trị/trưởng phòng | Nhân viên dùng Web (`/web`) hoặc App Android |

## Bản Android
Tab "Trợ lý" có từ APK **1.0.3** trở đi, do GitHub Actions build khi đẩy code (`.github/workflows/android-apk.yml`). App bản cũ vẫn dùng bình thường, chỉ không có tab này.
