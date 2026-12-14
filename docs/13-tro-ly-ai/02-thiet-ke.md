# Phần 13 – Trợ lý AI · 2. Tài liệu thiết kế

## Kiến trúc
```
 Web (#ai-panel)  Desktop (tab Trợ lý AI)  App Android (AssistantTab)
        \                 |                        /
         POST /api/assistant/chat  {message, state}   (Bearer token như mọi API)
                          |
                 server/app/assistant/
   ┌──────────────────────┴───────────────────────────────────────────┐
   │ core.py   Assistant.chat(user, message, state)                   │
   │   1. nlp.fold()            bỏ dấu, giữ nguyên độ dài câu         │
   │   2. IntentClassifier      Naive Bayes, học từ intents.json      │
   │   3. _adjust()             vài quy tắc chữa lỗi phân loại        │
   │   4. kiểm tra vai trò      nhân viên / trưởng phòng / quản trị   │
   │   5. handler theo ý định   gọi HRService, AttendanceService, DB │
   │ nlp.py    ngày, khoảng ngày, tháng, số ngày, phân loại ý định    │
   │ policy.py BM25 trên server/policy/noi-quy.md (tự nạp lại file)   │
   └──────────────────────────────────────────────────────────────────┘
                          |
        {intent, reply, cards[], suggestions[], state, confidence}
```
Client chỉ hiển thị. Khi người dùng bấm "Gửi đơn", client gọi `POST /api/me/leaves`, đúng API của tab Nghỉ phép. Nhờ vậy mọi kiểm tra (đủ phép, trùng đơn, quyền) vẫn ở một chỗ.

## Ý định (intent)
| Ý định | Ví dụ | Handler | Quyền |
|---|---|---|---|
| `help` | "xin chào", "bạn làm được gì" | `_help` | mọi người |
| `leave_draft` | "viết đơn nghỉ ốm ngày mai" | `_leave_draft` | người có hồ sơ nhân viên |
| `leave_balance` | "còn bao nhiêu ngày phép" | `_leave_balance` | như trên |
| `leave_status` | "đơn của tôi duyệt chưa" | `_leave_status` | như trên |
| `my_attendance` | "công tháng này của tôi" | `_my_attendance` | như trên |
| `my_schedule` | "mai tôi làm ca nào" | `_my_schedule` | như trên |
| `my_payslip` | "lương tháng trước" | `_my_payslip` | như trên |
| `team_attendance` | "tổng hợp công hôm nay" | `_team_attendance` | MANAGER (phòng mình), ADMIN |
| `team_pending` | "đơn nào chờ duyệt" | `_team_pending` | MANAGER, ADMIN |
| `team_payroll` | "bảng lương tháng 11" | `_team_payroll` | MANAGER, ADMIN |
| `policy` | "đi muộn bị phạt thế nào" | `_policy` | mọi người |

Nhân viên hỏi ý định `team_*` thì được chuyển sang ý định cá nhân tương ứng (`TEAM_FALLBACK`), kèm câu giải thích. Admin không gắn nhân viên hỏi ý định cá nhân thì được chuyển sang bản cả công ty (`PERSONAL_TO_TEAM`).

## Thuật toán
### Bỏ dấu (`fold`)
Từng ký tự NFC được thay bằng chữ cái gốc (đ→d, ế→e…). Độ dài chuỗi giữ nguyên, nhờ vậy vị trí tìm được trên câu bỏ dấu (ví dụ chỗ bắt đầu lý do sau chữ "vì") cắt đúng câu gốc có dấu để đưa vào đơn.

### Phân loại ý định: Naive Bayes đa thức
- Đặc trưng: từ đơn + cặp từ liền nhau (bigram) của câu đã bỏ dấu; mọi con số quy về `<so>`.
- Mỗi câu mẫu chỉ đếm mỗi đặc trưng một lần (Bernoulli-hoá), để câu dài không lấn át.
- Làm trơn Laplace α = 0,3; xác suất chuẩn hoá bằng softmax, trả `confidence`.
- Dưới 0,35 hoặc không có từ nào quen: coi là hỏi nội quy, tìm trong nội quy; không thấy thì xin lỗi và gợi ý.
- Quy tắc bổ sung (`_adjust`): câu xin nghỉ nhưng là câu hỏi quy định, không có ngày ("xin nghỉ phải báo trước bao lâu?") thì chuyển sang `policy`. Câu hỏi về lương hay công không có đại từ "tôi/mình/em" mà có "bị trừ", "thế nào"… cũng chuyển sang `policy`.

### Đọc ngày (`find_dates`, `parse_date_range`)
| Cách nói | Quy tắc |
|---|---|
| dd/mm, dd/mm/yyyy, "ngày 20 tháng 12", "20 tháng 1 năm 2027" | Không ghi năm mà ngày đã qua hơn 60 ngày thì hiểu là năm sau |
| "ngày 28" | Tháng này; nếu đã qua thì tháng sau |
| hôm nay, hôm qua, (ngày) mai, ngày kia/ngày mốt | So với hôm nay |
| thứ 2…7, chủ nhật (+ "tuần sau/tuần tới/tuần này") | Không nói tuần thì lấy lần tới **sau** hôm nay |
| hai mốc ngày | Từ mốc đầu đến mốc cuối (tự đổi thứ tự nếu ngược) |
| một mốc + "N ngày" | N ngày làm việc tính từ mốc, bỏ qua thứ 7, Chủ nhật |
| "cả tuần sau" | Thứ 2 đến thứ 6 tuần sau |

Tháng: "tháng này/trước/sau", "tháng 11", "tháng 3/2026", "10/2026".

### Loại nghỉ và lý do
- `UNPAID` khi có "không lương". `SICK` khi có "ốm/bệnh/sốt/khám…", trừ khi người ốm là người thân ("con ốm", "đưa mẹ đi khám"): khi đó để phép năm, lý do ghi vào đơn. `PERSONAL` khi nói rõ "việc riêng/việc gia đình". Mặc định là phép năm.
- Lý do: phần câu gốc sau "vì / do / để / lý do (là) / bởi vì / tại vì"; viết hoa chữ đầu. Không có thì dùng lý do mặc định theo loại.

### Hội thoại nhiều lượt (`state`)
Server không lưu phiên. Mỗi câu trả lời có thể kèm `state = {"intent": "leave_draft", "slots": {type, reason, day_from, day_to}}`; client gửi lại ở câu sau.
- Thiếu ngày: trợ lý hỏi; câu sau có ngày thì ghép với loại và lý do đã nói.
- Đã có nháp: câu sau có ngày, loại nghỉ, "đổi/sửa/lý do…" là **sửa nháp** (giữ phần không đổi). Câu "sửa lý do là…" không đổi loại nghỉ.
- Câu có "xin nghỉ / viết đơn…" là đơn mới hoàn toàn. Câu hỏi khác ("còn bao nhiêu phép?") đi theo luồng bình thường. "huỷ / thôi" thì bỏ.

### Hỏi đáp nội quy: BM25 + độ phủ
- File Markdown, mỗi mục là một `## Tiêu đề`. Tiêu đề được tính 4 lần; tham số k1 = 2,0, b = 0,5.
- Tách từ: bỏ dấu, bỏ cụm hỏi ("thế nào", "bao lâu", "ở đâu"…) trước khi tách. Lý do: "thế nào" bỏ dấu thành "the nao", trùng với "thẻ". Sau đó bỏ từ dừng, thêm bigram (chỉ bỏ bigram khi cả hai từ đều là từ dừng) và mở rộng từ đồng nghĩa (trễ→muộn, bệnh→ốm, thẻ→rfid…).
- **Chấp nhận** mục tốt nhất khi **độ phủ** ≥ 0,6. Độ phủ là tổng IDF các từ trong câu hỏi xuất hiện trong mục, chia tổng IDF mọi từ của câu hỏi; từ lạ không có trong nội quy nhận trọng số cao nhất. Ngưỡng này không phụ thuộc độ dài file, nên câu "công ty có bể bơi không?" trả lời "chưa tìm thấy" thay vì trích bừa.
- Mục thứ hai được kèm thêm khi điểm ≥ 85% mục đầu và cũng đủ độ phủ.
- File đọc lại khi thời gian sửa thay đổi: phòng nhân sự sửa nội quy, không cần khởi động lại server.

## Hợp đồng API
`POST /api/assistant/chat`, header `Authorization: Bearer <token>`
```json
{ "message": "xin nghỉ ốm ngày mai vì bị sốt", "state": null }
```
Trả về:
```json
{ "intent": "leave_draft", "confidence": 1.0,
  "reply": "Mình đã soạn đơn xin nghỉ ốm 1 ngày làm việc (16/12/2026). …",
  "cards": [ { "type": "leave_draft", "leave_type": "SICK", "leave_type_label": "Ốm",
               "day_from": "2026-12-16", "day_to": "2026-12-16", "days": 1, "reason": "Bị sốt",
               "paid": true, "letter": "CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM\n…", "warnings": [], "can_submit": true } ],
  "suggestions": ["Đổi sang nghỉ không lương", "Còn bao nhiêu ngày phép?", "Quy định xin nghỉ"],
  "state": { "intent": "leave_draft", "slots": { "type": "SICK", "reason": "Bị sốt",
                                                 "day_from": "2026-12-16", "day_to": "2026-12-16" } } }
```
Các loại thẻ: `leave_draft` (trên), `table` `{title, columns[], rows[][]}`, `source` `{title, text}` (mục nội quy).

## Giao diện
| Client | Thành phần | Hàm thuần (có unit test) |
|---|---|---|
| Web | Nút nổi `#ai-fab`, khung `#ai-panel`; nút Gửi đơn, Sao chép, gợi ý | `web/js/assistant.js`: `replyHtml`, `suggestionsHtml`, `leaveRequestFromCard` |
| Desktop | Tab "Trợ lý AI": ô chữ phông đơn cách, nút Gửi đơn nháp, Sao chép đơn, nút gợi ý | `logic.py`: `assistant_text`, `table_text`, `last_draft`, `leave_request_from_card` |
| App Android | Tab "Trợ lý": bong bóng chat, DataTable cuộn ngang, thẻ nháp có Gửi đơn/Sao chép, ActionChip gợi ý | `logic.dart`: `botMessage`, `suggestionsOf`, `leaveArgsFromCard` |
