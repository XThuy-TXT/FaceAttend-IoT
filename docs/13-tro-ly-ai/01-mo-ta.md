# Phần 13 – Trợ lý AI cho người dùng · 1. Tài liệu mô tả

## Mục đích
Người dùng nói bằng tiếng Việt thường ngày, hệ thống tự hiểu và làm giúp, không phải tìm đúng màn hình:
- Nhân viên: "viết đơn xin nghỉ ốm ngày mai", "còn bao nhiêu ngày phép?", "công tháng này của tôi", "mai tôi làm ca nào?", "lương tháng trước".
- Trưởng phòng, quản trị: "tổng hợp công hôm nay", "ai đi muộn tháng này?", "đơn nào chờ duyệt?", "bảng lương tháng 11".
- Mọi người: hỏi nội quy công ty ("đi muộn bị phạt thế nào?", "nghỉ ốm cần giấy tờ gì?").

## Ràng buộc quyết định thiết kế
| Ràng buộc | Hệ quả |
|---|---|
| Sau này **không gọi được API của Claude** (hay mô hình đám mây nào) | Trợ lý phải chạy **hoàn toàn offline** trên máy chủ |
| Máy chủ **cấu hình yếu** | Không dùng mô hình ngôn ngữ lớn chạy cục bộ (Ollama cần 3–5 GB và máy mạnh); dùng thuật toán nhẹ, chỉ thư viện chuẩn Python |
| Dữ liệu lương, công là dữ liệu cá nhân | Trợ lý đi qua cùng lớp phân quyền với API; không gửi gì ra ngoài |
| Trợ lý không được tự ý làm thay người dùng | Đơn nghỉ chỉ là **bản nháp**; người dùng bấm "Gửi đơn" mới thật sự gửi |

Xem lý do chi tiết trong `.ai/decisions/ADR-008-tro-ly-ai-offline.md`.

## Chức năng (yêu cầu bổ sung FR-25 … FR-32)
| Mã | Chức năng | Ai dùng |
|---|---|---|
| FR-25 | Ô chat trợ lý trên Web (nút "Trợ lý AI" góc phải), Desktop (tab "Trợ lý AI"), App Android (tab "Trợ lý") | Mọi vai trò |
| FR-26 | **Soạn đơn xin nghỉ**: hiểu ngày ("mai", "thứ 6 tuần sau", "từ 22/12 đến 24/12", "3 ngày từ thứ 2"), loại nghỉ (phép năm, ốm, việc riêng, không lương), lý do ("vì…", "để…"); viết đơn đúng mẫu hành chính; cảnh báo hết phép, trùng đơn, toàn cuối tuần, gửi muộn so với nội quy | Nhân viên, trưởng phòng |
| FR-27 | Hỏi lại khi thiếu ngày, sửa nháp bằng câu tiếp theo ("đổi sang nghỉ không lương", "sửa lý do là…", "đổi sang thứ 2 tuần sau"), "huỷ" để bỏ | Nhân viên |
| FR-28 | Tra phép năm (được hưởng, đã dùng, chờ duyệt, còn lại, lịch nghỉ sắp tới) và trạng thái đơn đã gửi | Nhân viên |
| FR-29 | Tra công tháng bất kỳ, giờ vào/ra hôm nay, tiền phạt đi muộn tạm tính; lịch ca 7 ngày hoặc một ngày; phiếu lương tháng | Nhân viên |
| FR-30 | **Tổng hợp công ca**: theo ngày (ai đến, ai muộn bao nhiêu phút, ai nghỉ phép, ai chưa chấm) hoặc theo tháng (ngày công, lần/phút muộn, về sớm, ngày phép); đơn chờ duyệt; bảng lương và tổng quỹ lương | Trưởng phòng (phòng mình), quản trị (toàn công ty) |
| FR-31 | **Hỏi đáp nội quy**: tìm mục phù hợp trong `server/policy/noi-quy.md`, trích nguyên văn và ghi tên mục; không tìm thấy thì nói không tìm thấy, không bịa | Mọi vai trò |
| FR-32 | Phân quyền như API: nhân viên hỏi số liệu cả phòng thì chỉ nhận số liệu của mình; tài khoản admin không gắn nhân viên thì không soạn đơn | Server |

## Ví dụ hội thoại
```
Nhân viên: Mai mình xin nghỉ nhé vì con ốm
Trợ lý   : Mình đã soạn đơn xin nghỉ phép năm 1 ngày làm việc (16/12/2026). Bạn đọc lại rồi bấm "Gửi đơn"…
           [Nháp đơn: Phép năm · 1 ngày · có lương]  [Gửi đơn] [Sao chép]
Nhân viên: Đổi sang nghỉ không lương
Trợ lý   : Mình đã soạn đơn xin nghỉ không lương 1 ngày làm việc (16/12/2026)…   (giữ ngày, giữ lý do)

Trưởng phòng: hôm nay ai đi muộn
Trợ lý      : Ngày 15/12/2026 (phòng Kỹ thuật): 1/2 người đã chấm công vào, 1 đi muộn, 0 nghỉ phép, 1 chưa chấm công.
              Đi muộn: Nguyễn Văn An (12 phút). Chưa chấm công: Trần Thị Bình.   [bảng chi tiết]

Bất kỳ ai: đi muộn bị phạt thế nào?
Trợ lý   : Theo nội quy công ty, mục "Đi muộn, về sớm và mức phạt": … Mỗi phút đi muộn bị trừ 1.000 đồng…
```

## Ngoài phạm vi (ghi thành nhiệm vụ)
- Duyệt đơn bằng lời ("duyệt đơn của NV003") – hiện chỉ liệt kê, duyệt ở màn hình Nghỉ phép (TASK-BOT-02).
- Nghỉ nửa ngày – hệ thống tính nghỉ theo ngày; trợ lý cảnh báo khi người dùng nói "sáng/chiều".
- Câu hỏi tự do ngoài nghiệp vụ và nội quy (thời tiết, kiến thức chung) – trợ lý xin lỗi và gợi ý câu hỏi đúng.
- Khi có máy chủ mạnh hơn: cắm thêm mô hình ngôn ngữ cục bộ để viết câu trả lời tự nhiên hơn (TASK-BOT-03, xem ADR-008).
