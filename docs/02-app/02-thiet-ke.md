# Phần 2 – App (di động) · 2. Tài liệu thiết kế

## Thành phần
| File | Vai trò |
|---|---|
| `mobile/index.html` | Giao diện một trang, CSS nhúng, thiết kế mobile-first (rộng tối đa 520 px) |
| `mobile/js/mobile.js` | `MobileLogic` (thuần: `todayView`, `normalizeCode`) + phần điều khiển DOM |
| `web/js/utils.js` | Thư viện dùng chung với Web: nhãn trạng thái, định dạng ngày, `groupByDay`, `workHours`, `recognitionMessage` |
| `mobile/manifest.json`, `icon.svg` | Khai báo PWA: tên, màu, `display: standalone`, phạm vi `/m/` |
| `mobile/sw.js` | Service worker: cache giao diện; **không** cache `/api/` để số liệu luôn mới |

## Màn hình
```mermaid
stateDiagram-v2
  [*] --> DangNhap : chưa có mã trong localStorage
  [*] --> TrangChu : đã lưu mã
  DangNhap --> TrangChu : GET /api/employees/by-code/{code} OK
  TrangChu --> ChupMat : bấm "Chấm công bằng khuôn mặt"
  ChupMat --> ChupMat : POST /api/recognize mỗi 1,5 s
  ChupMat --> TrangChu : nhận diện được (tự tắt camera, làm mới số liệu)
  ChupMat --> TrangChu : bấm Huỷ
  TrangChu --> DangNhap : "Đổi nhân viên"
```

## Gọi API
| Màn hình | API |
|---|---|
| Đăng nhập | `GET /api/employees/by-code/{code}` |
| Hôm nay + lịch sử | `GET /api/attendance?employee_id=&day_from=` (14 ngày) |
| Tháng | `GET /api/reports/monthly?month=YYYY-MM` |
| Chấm công | `POST /api/recognize?device_id=mobile-app` (multipart) |

## Quy tắc hiển thị (`todayView`)
- Giờ vào = lượt IN **sớm nhất** trong ngày; giờ ra = lượt OUT **muộn nhất**.
- Nhãn lấy theo trạng thái của lượt vào; nếu muộn thì kèm số phút (ví dụ "Đi muộn 23′").

## Thiết kế app native (Flutter)
```mermaid
flowchart LR
  G[StartGate<br/>đọc SharedPreferences] -->|chưa đăng nhập| S[SetupScreen<br/>server + mã NV]
  G -->|đã đăng nhập| H[HomeScreen<br/>hôm nay, tháng, lịch sử]
  S -->|GET by-code OK| H
  H -->|nút Chấm công| C[CheckInScreen<br/>camera trước, 1,5 s/ảnh]
  C -->|POST /api/recognize| API[(Server)]
  C -->|nhận diện xong| H
```
- `lib/logic.dart` là bản port 1-1 của `web/js/utils.js` và `mobile/js/mobile.js`, nên ba giao diện hiển thị trạng thái giống nhau.
- `ApiClient` nhận `http.Client` từ ngoài vào, nên test dùng `MockClient`, không cần server.
- `android/` được sinh trong CI bằng `flutter create`, rồi `tool/patch_android.py` thêm quyền `INTERNET`, `CAMERA` và `usesCleartextTraffic`.
