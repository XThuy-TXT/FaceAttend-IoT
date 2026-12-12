# 0.4. Thiết kế CSDL và API

## CSDL (SQLite, file `server/data/faceattend.db`)
```mermaid
erDiagram
  employees ||--o{ face_embeddings : "có"
  employees ||--o{ attendance : "có"
  employees { int id PK
    text code UK
    text name
    text department
    text position
    text email
    text phone
    int active
    text created_at }
  face_embeddings { int id PK
    int employee_id FK
    blob vector "128 float32 = 512 byte"
    text created_at }
  attendance { int id PK
    int employee_id FK
    text ts
    text day
    text kind "IN/OUT"
    text status "ON_TIME/LATE/EARLY_LEAVE/NORMAL_OUT"
    int minutes_off
    text device_id
    real score }
  devices { text id PK
    text name
    text last_seen
    int frames }
```
Xoá nhân viên sẽ xoá dây chuyền (`ON DELETE CASCADE`) toàn bộ mẫu mặt và dữ liệu chấm công.

## REST API (xem đầy đủ, thử trực tiếp tại `http://127.0.0.1:8000/docs`)
| Method | Đường dẫn | Mô tả |
|---|---|---|
| GET | `/api/health` | Trạng thái server, backend att_codec, số mẫu mặt, IoT |
| GET | `/api/config` | Giờ ca, grace, ngưỡng |
| GET/POST | `/api/employees` | Danh sách (tìm `q`) / thêm |
| GET/PUT/DELETE | `/api/employees/{id}` | Xem / sửa / xoá |
| GET | `/api/employees/by-code/{code}` | Tra theo mã (app nhân viên) |
| POST/DELETE | `/api/employees/{id}/faces` | Đăng ký ảnh mặt (multipart `image`) / xoá hết |
| POST | `/api/recognize?device_id=&record=` | Nhận diện + chấm công từ ảnh (web, app, desktop) |
| POST | `/api/devices/{id}/frame` | Cho ESP32: thân là JPEG thô, header `X-Api-Key`, `X-FA-Packet` |
| GET | `/api/devices` | Danh sách thiết bị |
| GET | `/api/attendance?day_from&day_to&employee_id&limit` | Bản ghi chấm công |
| POST | `/api/attendance/manual?employee_id&ts` | Chấm công thủ công (bổ sung, sửa sai) |
| GET | `/api/attendance/export.csv` | Xuất CSV |
| GET | `/api/reports/daily?day` · `/api/reports/monthly?month` | Báo cáo |
| GET | `/api/iot/status` · `/api/iot/events` | Trạng thái MQTT, sự kiện |

Phản hồi rút gọn cho ESP32: `{"ok":true,"led":"green|yellow|red","name":"…","status":"ON_TIME|LATE|no_face|unknown","packet":{…}}`.
