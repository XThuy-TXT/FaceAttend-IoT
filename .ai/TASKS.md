# Backlog nhiệm vụ

Trạng thái: TODO · DOING · DONE. Ưu tiên: P1 (cần cho buổi bảo vệ) · P2 · P3.

| Mã | Ưu tiên | Việc | Tiêu chí hoàn thành | File liên quan | Trạng thái |
|---|---|---|---|---|---|
| TASK-FW-01 | P1 | Biên dịch + nạp FaceAttendCam lên ESP32-CAM | Serial in IP; vẫy tay trước PIR thì server ghi công | firmware/esp32cam | TODO |
| TASK-AI-01 | P1 | Đo độ chính xác với 5 người thật (AI-M01..M05) | Điền bảng trong docs/10 | docs/04-ai/04-kiem-thu.md | TODO |
| TASK-IOT-01 | P1 | Dựng ThingsBoard bằng Docker, tạo dashboard | Ảnh chụp dashboard có dữ liệu thật | iot/thingsboard | TODO |
| TASK-APP-01 | P2 | Bật HTTPS (mkcert/cloudflared) để app dùng camera trên điện thoại | AP-M03 đạt trên điện thoại | docs/02-app/03-trien-khai.md | TODO |
| TASK-APP-02 | P2 | Đăng nhập bằng mật khẩu/OTP thay cho chỉ nhập mã | Có test API đăng nhập | server/app/main.py | TODO |
| TASK-WEB-01 | P2 | Phân quyền admin/nhân sự, JWT | Endpoint quản trị trả 401 khi thiếu token | server/, web/ | TODO |
| TASK-WEB-02 | P3 | Biểu đồ tỉ lệ đi muộn theo tuần | Có test hàm tổng hợp | web/js | TODO |
| TASK-AI-04 | P2 | Chống giả mạo bằng ảnh in/điện thoại (liveness, ví dụ MiniFASNet) | AI-M04: từ chối ≥ 90% | server/app/face_engine.py | TODO |
| TASK-RE-03 | P3 | Build .so với `-Wl,-Bsymbolic` để chặn interposition qua PLT | `objdump` không còn `att_crc16@plt` | reverse-engineering/build.sh | TODO |
| TASK-RE-04 | P3 | Thay CRC bằng HMAC-SHA256 theo khoá từng thiết bị | Gói bị sửa hoặc giả mạo bị từ chối | att_codec, firmware | TODO |
| TASK-SIM-01 | P1 | Chạy sketch Wokwi lần đầu (kiểm tra biên dịch) + bridge | SIM-M04..M07 đạt | firmware/wokwi | TODO |
| TASK-SIM-00 | — | Bo mạch ảo web + Wokwi + bridge + test | 18 test đạt | web/sim, firmware/wokwi, scripts/wokwi_bridge.py | DONE |
| TASK-CORE-01 | — | Server, AI, CSDL, chấm công | 40+ test đạt | server/ | DONE |
| TASK-UI-01 | — | Web, App, Desktop | Test JS + desktop đạt | web/, mobile/, desktop/ | DONE |
| TASK-RE-01 | — | att_codec + dịch ngược + tái tạo + test vi sai | 0 sai khác | reverse-engineering/ | DONE |
| TASK-RE-02 | — | v1.1 `att_unpack_header_ex` sau phân tích | Gói < 16 byte trả -5 | reverse-engineering/ | DONE |
| TASK-IOT-00 | — | IoTPublisher + test MQTT thật | Test e2e đạt | server/app/iot.py | DONE |
