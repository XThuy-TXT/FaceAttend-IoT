# FaceAttend App: app Android native (Flutter)

App chấm công cho **nhân viên**, cài bằng file APK. Gọi cùng REST API với Web, Desktop và ESP32-CAM.

| Màn hình | Chức năng |
|---|---|
| Đăng nhập | Nhập địa chỉ server (IP máy chạy `run_server.bat`) + mã nhân viên; app nhớ cho lần sau |
| Trang chủ | Giờ vào/ra hôm nay + nhãn đúng giờ/đi muộn, thống kê tháng, lịch sử 14 ngày, kéo xuống để làm mới |
| Chấm công | Camera trước, mỗi 1,5 giây gửi 1 ảnh lên `/api/recognize`; dừng khi nhận diện xong; cảnh báo nếu mặt là người khác (chống chấm hộ) |

Khác bản PWA (`mobile/`): dùng camera **không cần HTTPS** (app native được phép gọi HTTP trong mạng LAN nhờ `usesCleartextTraffic`), cài như app thường, có biểu tượng và quyền camera riêng.

## Cấu trúc
```
lib/logic.dart      hàm thuần (port từ web/js/utils.js) -> test/logic_test.dart
lib/api.dart        ApiClient (http) -> test/api_test.dart (MockClient, không cần server)
lib/main.dart       khởi động: đã đăng nhập thì vào Trang chủ
lib/screens/        setup_screen, home_screen, checkin_screen
tool/patch_android.py  thêm quyền INTERNET/CAMERA sau `flutter create`
```
Thư mục `android/` **không** lưu trong repo: GitHub Actions tạo bằng `flutter create`, nên luôn khớp phiên bản Flutter mới nhất.

## Build
- **Tự động:** mỗi lần push thay đổi trong `mobile_flutter/`, workflow `.github/workflows/android-apk.yml` chạy `flutter analyze`, `flutter test`, rồi `flutter build apk`. File APK nằm ở tab **Actions** (Artifacts) và tab **Releases**.
- **Trên máy có Flutter:** `flutter create --platforms android . && python tool/patch_android.py && flutter test && flutter build apk`.

## Cài lên điện thoại
1. Tải `app-release.apk` từ tab Releases của repo, mở bằng điện thoại.
2. Cho phép "Cài ứng dụng không rõ nguồn gốc" khi Android hỏi.
3. Mở app FaceAttend, nhập IP máy chạy server (cùng WiFi), nhập mã nhân viên, cho phép camera.
