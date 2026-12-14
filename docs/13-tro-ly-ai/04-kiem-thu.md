# Phần 13 – Trợ lý AI · 4. Tài liệu kiểm thử

Lệnh: `python -m pytest server/tests/test_assistant.py` · `python -m pytest desktop` · `node --test web/tests/assistant.test.js` · `flutter test` (GitHub Actions).
"Hôm nay" trong test cố định là **thứ Hai 14/12/2026**, để kết quả đọc ngày không phụ thuộc ngày chạy.

## Unit test tự động (15/12/2026: tất cả đạt)
| Mã | Nhóm | Ca kiểm thử | Số ca | Kết quả |
|---|---|---|---|---|
| BOT-01 | Bỏ dấu | Giữ nguyên độ dài câu, "Thứ Sáu ĐI KHÁM" → "thu sau di kham" | 1 | Đạt |
| BOT-02 | Đọc khoảng ngày | 15 cách nói: mai, hôm nay, ngày kia, thứ 6, thứ sáu tuần sau, thứ 2 (khi hôm nay là thứ 2), 22/12–24/12, ngày 28–30, 5/1 (sang năm sau), "20 tháng 1 năm 2027", "3 ngày từ thứ 2 tuần sau", "2 ngày từ thứ 6" (qua cuối tuần), "cả tuần sau", khoảng ngược, dd/mm/yyyy | 15 | Đạt |
| BOT-03 | Đọc tháng, số ngày | tháng này/trước/sau, tháng 11, 3/2026, 10/2026, không có tháng; "ba ngày", "nửa ngày"; đếm ngày làm việc | 10 | Đạt |
| BOT-04 | Phân loại ý định | **Câu không có trong câu mẫu** (39 câu, 11 ý định): độ đúng ≥ 90%; câu toàn từ lạ → không đoán; đủ 11 nhóm | 3 | Đạt |
| BOT-05 | Nội quy | 9 câu hỏi chuẩn ra đúng mục (phạt đi muộn, nghỉ ốm, ngày trả lương, quên chấm công, Tết, mất thẻ, làm thêm giờ, báo trước, chuyển phép); câu ngoài nội quy ("bể bơi") → "chưa tìm thấy"; sửa file nội quy có hiệu lực ngay | 11 | Đạt |
| BOT-06 | Soạn đơn | Câu đủ ý → nháp đúng loại/ngày/lý do; thư có họ tên, mã, phòng, chức vụ, số điện thoại; **không ghi gì vào CSDL**; thiếu ngày → hỏi lại rồi ghép; "huỷ" | 3 | Đạt |
| BOT-07 | Loại nghỉ | Sốt → ốm; **con ốm → phép năm**; về quê → phép năm; việc riêng; không lương | 5 | Đạt |
| BOT-08 | Sửa nháp nhiều lượt | Đổi sang không lương (giữ ngày, lý do) → sửa lý do (giữ loại) → đổi ngày; hỏi chen câu khác không bị coi là sửa; xin đơn mới không mang lý do cũ | 1 | Đạt |
| BOT-09 | Cảnh báo đơn | Toàn cuối tuần (không cho gửi), vượt phép năm (không cho gửi), trùng đơn (không cho gửi), gửi muộn so với nội quy (vẫn cho gửi) | 1 | Đạt |
| BOT-10 | Gửi đơn từ nháp | Tham số nháp đi qua đúng `HRService.create_leave` | 1 | Đạt |
| BOT-11 | Dữ liệu cá nhân | Phép (được/dùng/chờ/còn, xin thêm tối đa), trạng thái đơn, công tháng + giờ vào hôm nay + tiền phạt, lịch ca 1 ngày và 7 ngày, phiếu lương | 5 | Đạt |
| BOT-12 | Phân quyền | Nhân viên hỏi tổng hợp → chỉ nhận số liệu của mình, không lộ tên người khác; trưởng phòng chỉ thấy phòng mình; đơn chờ duyệt bỏ đơn của chính trưởng phòng và phòng khác; admin không gắn nhân viên không soạn đơn | 4 | Đạt |
| BOT-13 | Quản lý | Tổng hợp tháng (người muộn nhiều nhất), bảng lương toàn công ty (tạm tính) | 1 | Đạt |
| BOT-14 | Câu hỏi về quy định | "đi trễ bị trừ bao nhiêu tiền" → nội quy; "tôi bị trừ lương bao nhiêu" → phiếu lương | 1 | Đạt |
| BOT-15 | Trò chuyện | Chào, câu rỗng, cảm ơn, trợ giúp theo vai trò | 1 | Đạt |
| BOT-16 | API | Chưa đăng nhập → 401; đăng nhập → trả lời đúng | 1 | Đạt |
| BOT-17 | Web (JS) | Nháp → body POST đúng; nút Gửi có chỉ số thẻ, khoá khi không gửi được; thoát HTML (chống chèn mã); bảng; bỏ mục nội quy trùng; gợi ý | 4 | Đạt |
| BOT-18 | Desktop | Bảng căn cột + cắt chữ dài; chữ thuần cho ô Text; nháp → body; client gửi đúng JSON tới `/assistant/chat` và `/me/leaves` | 3 | Đạt |
| BOT-19 | App Android (Dart) | `assistantChat` gửi message + state, đọc JSON tiếng Việt; `botMessage`; gợi ý; tham số gửi đơn | 3 | Đạt (GitHub Actions, lần chạy 49343968549: 26/26 test Dart, APK 1.0.3) |
| | **Tổng** | | **62 Python trợ lý + 3 Desktop + 4 JS + 3 Dart = 72** | **100%** |

Hiệu năng (máy chủ thử nghiệm): khởi tạo 15 ms, trung bình 0,36 ms mỗi câu hỏi (100 câu).

## Kiểm thử thủ công
| Mã | Bước | Kết quả mong đợi | Kết quả |
|---|---|---|---|
| BOT-M01 | Web, đăng nhập NV001, bấm "Trợ lý AI", gõ "xin nghỉ ốm ngày mai vì bị sốt" | Thẻ nháp đơn đúng mẫu, có nút Gửi đơn | Đạt (15/12/2026, Chromium headless) |
| BOT-M02 | Web, đăng nhập trưởng phòng, "hôm nay ai đi muộn" rồi "đi muộn bị phạt thế nào?" | Bảng chấm công phòng mình; trích mục nội quy | Đạt (15/12/2026, Chromium headless) |
| BOT-M03 | 3–5 người dùng thật, mỗi người 10 câu tự nghĩ | ≥ 90% trả lời đúng ý; câu sai ghi vào intents.json | Chưa làm (TASK-BOT-01) |
| BOT-M04 | App Android 1.0.3, tab Trợ lý, soạn và gửi đơn | Đơn xuất hiện ở tab Nghỉ phép, trạng thái Chờ duyệt | Chờ cài APK mới |
| BOT-M05 | Desktop, tab Trợ lý AI, "có đơn nào chờ duyệt không", "tổng hợp công hôm qua" | Bảng căn cột, đúng dữ liệu | Đạt (15/12/2026, máy Windows của nhóm, Python 3.9.9) |
| BOT-M06 | Web trên Cốc Cốc (máy Windows), admin: "tổng hợp công tháng này", "nghỉ ốm cần giấy tờ gì?" | Bảng 5 nhân viên; trích mục "Nghỉ ốm" | Đạt (15/12/2026) |
