# Bối cảnh dự án

## Thuật ngữ
| Thuật ngữ | Nghĩa |
|---|---|
| Embedding / vector đặc trưng | 128 số thực do SFace sinh ra cho một khuôn mặt; hai mặt cùng người có cosine cao |
| Mẫu mặt (face sample) | Một embedding đã lưu cho một nhân viên; nên 3–5 mẫu/người |
| Ngưỡng (threshold) | Cosine tối thiểu để chấp nhận, mặc định 0,40 |
| Lượt IN/OUT | Lần quét đầu trong ngày = IN, các lần sau = OUT (giờ ra lấy lần cuối) |
| Cooldown | 60 s chống ghi trùng khi người đứng lâu trước camera |
| Grace | Số phút ân hạn sau giờ vào ca (mặc định 10) |
| att_codec | Module C: header gói tin 16 byte + CRC-16 + luật phân loại; dùng chung firmware/server |
| Gói tin / X-FA-Packet | Header 16 byte (dạng hex) gửi kèm ảnh |

## Kiến trúc
Xem `docs/00-tong-quan/02-kien-truc.md`. Tóm tắt: ESP32-CAM → HTTP → FastAPI (AI + nghiệp vụ + SQLite) → MQTT → ThingsBoard; Web/App/Desktop đều gọi cùng REST API.

## Trạng thái hiện tại (v1.0)
- Toàn bộ test Python và JS đều đạt (xem `docs/10-bao-cao-kiem-thu.md`).
- Server, Web, App, Desktop chạy được trên Windows với Python 3.10+.
- Firmware viết xong nhưng **chưa biên dịch và nạp trên mạch thật**.
- ThingsBoard: đã test với broker MQTT thật (amqtt) nhưng chưa test với ThingsBoard thật.

## Phân công gợi ý cho nhóm
| Vai trò | Phần |
|---|---|
| Nhúng | firmware/, phần cứng, nạp mạch |
| AI | server/app/face_engine.py, đánh giá độ chính xác |
| Backend + IoT | server/, iot/ |
| Frontend | web/, mobile/, desktop/ |
| Kỹ nghệ ngược + tài liệu | reverse-engineering/, docs/ |
