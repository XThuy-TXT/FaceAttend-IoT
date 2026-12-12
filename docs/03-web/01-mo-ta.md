# Phần 3 – Web · 1. Tài liệu mô tả

## Mục đích
Trang quản trị cho **quản lý / phòng nhân sự**, mở bằng trình duyệt ở bất kỳ máy nào trong mạng: `http://<server>:8000/` (tự chuyển tới `/web/`).

## Chức năng
| Mã | Màn hình | Chức năng | Yêu cầu |
|---|---|---|---|
| W-01 | Tổng quan | 4 thẻ số liệu hôm nay (tổng NV, có mặt, đi muộn, vắng) + 12 lượt chấm công mới nhất | FR-10 |
| W-02 | Nhân viên | Tìm kiếm (gõ tới đâu lọc tới đó), thêm/sửa trong hộp thoại, kiểm tra dữ liệu ngay trên form, xoá có xác nhận | FR-08 |
| W-03 | Nhân viên → Khuôn mặt | Đăng ký mặt bằng webcam trình duyệt hoặc tải nhiều ảnh; xoá hết mẫu | FR-06, FR-08 |
| W-04 | Chấm công | Lọc khoảng ngày/nhân viên, gộp mỗi người một dòng mỗi ngày, tính số giờ làm, xuất CSV | FR-09 |
| W-05 | Báo cáo tháng | Ngày công, lần muộn, phút muộn, về sớm | FR-10 |
| W-06 | Chấm công thử | Webcam trình duyệt giả làm thiết bị: gửi ảnh mỗi 2 s, hiện kết quả + JSON thô (dùng khi demo và kiểm thử AI) | FR-05 |
| W-07 | Thiết bị & IoT | Trạng thái kết nối ThingsBoard, danh sách ESP32-CAM, 30 sự kiện telemetry gần nhất | FR-10, FR-11 |
| W-08 | Thanh bên | Phiên bản server, backend mã máy att_codec, số mẫu mặt, chế độ IoT | – |
