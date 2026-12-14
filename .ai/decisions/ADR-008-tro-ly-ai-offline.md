# ADR-008: Trợ lý AI chạy offline bằng Naive Bayes + luật + BM25, không dùng mô hình ngôn ngữ lớn

- Trạng thái: Chấp nhận (15/12/2026, bản 2.1)
- Bối cảnh: Người dùng muốn nhờ AI viết đơn xin nghỉ, tra phép, tổng hợp công ca, hỏi nội quy. Chủ dự án cho biết **sau này không gọi được API Claude** và **máy chủ khá yếu**.

## Quyết định
Ghép ba kỹ thuật nhẹ, chỉ dùng thư viện chuẩn Python:
1. **Phân loại ý định bằng Naive Bayes** học từ câu mẫu (`server/app/assistant/intents.json`), cộng vài luật chữa lỗi.
2. **Trích thông tin bằng luật** (biểu thức chính quy trên câu đã bỏ dấu): ngày, khoảng ngày, tháng, loại nghỉ, lý do.
3. **Tìm nội quy bằng BM25** + ngưỡng độ phủ, trích nguyên văn mục nội quy kèm tên mục.

Câu trả lời do mẫu câu tạo ra từ số liệu thật của hệ thống. Trợ lý không tự ghi dữ liệu: đơn nghỉ chỉ là nháp, người dùng bấm gửi mới gọi API.

## Phương án đã cân nhắc
| Phương án | Ưu | Nhược | Kết luận |
|---|---|---|---|
| Claude API / mô hình đám mây | Hiểu câu tự do tốt nhất | Cần Internet, API key, trả phí; gửi dữ liệu lương ra ngoài; chủ dự án sẽ không còn quyền gọi | Loại |
| LLM cục bộ (Ollama, Qwen2.5 1,5B–7B) | Miễn phí, offline, câu văn tự nhiên | Tải 1–5 GB, cần RAM 4–8 GB; trên máy yếu mỗi câu mất vài chục giây; có thể bịa số liệu, bịa quy định | Để dành (TASK-BOT-03) |
| Chỉ luật (từ khoá) | Đơn giản | Khó mở rộng, mỗi cách nói mới phải sửa code | Loại |
| **Naive Bayes + luật + BM25** | Vài mili-giây mỗi câu, vài MB RAM; giải thích được; người không biết lập trình dạy thêm bằng cách thêm câu mẫu; không bịa | Không hiểu câu quá xa câu mẫu; câu trả lời theo mẫu, kém tự nhiên | **Chọn** |

## Hệ quả
- Độ chính xác được đo bằng test: ≥ 90% trên bộ câu kiểm tra **không có** trong câu mẫu, và đúng 100% trên 9 câu hỏi nội quy chuẩn.
- Hội thoại nhiều lượt không lưu ở server: client gửi lại `state`, nên server vẫn phi trạng thái như các API khác.
- Muốn câu văn tự nhiên hơn khi có máy mạnh: giữ nguyên bộ phân loại và số liệu, chỉ đưa `reply` + thẻ dữ liệu cho LLM cục bộ **viết lại lời**, không cho LLM tự tra số liệu (TASK-BOT-03). Như vậy số liệu vẫn đúng, LLM chỉ lo câu chữ.
