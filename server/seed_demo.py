"""Tạo dữ liệu mẫu (nhân viên + lịch sử chấm công 10 ngày) để demo báo cáo.
Khuôn mặt KHÔNG tạo sẵn: hãy đăng ký khuôn mặt thật qua Desktop/Web."""
import random
import sys
from datetime import datetime, timedelta

from app.attendance import AttendanceService
from app.config import settings
from app.db import Database

EMPLOYEES = [
    ("NV001", "Nguyễn Văn An", "Kỹ thuật", "Kỹ sư nhúng"),
    ("NV002", "Trần Thị Bình", "Nhân sự", "Trưởng phòng"),
    ("NV003", "Lê Hoàng Cường", "Kỹ thuật", "Lập trình viên"),
    ("NV004", "Phạm Minh Dũng", "Kinh doanh", "Nhân viên"),
    ("NV005", "Võ Thị Hà", "Kế toán", "Kế toán viên"),
]


def main(days: int = 10):
    db = Database(settings.db_path)
    att = AttendanceService(db, settings.shift_start, settings.shift_end, settings.grace_minutes, 0)
    ids = []
    for code, name, dep, pos in EMPLOYEES:
        e = db.get_employee_by_code(code) or db.create_employee(
            {"code": code, "name": name, "department": dep, "position": pos,
             "email": code.lower() + "@congty.vn", "phone": "09" + code[-3:] + "12345"})
        ids.append(e["id"])
    if db.list_attendance(limit=1):
        print("Đã có dữ liệu chấm công, bỏ qua.")
        return
    rnd = random.Random(2026)
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    for d in range(days, 0, -1):
        day = today - timedelta(days=d)
        if day.weekday() >= 5:
            continue
        for emp in ids:
            if rnd.random() < 0.08:
                continue  # vắng
            t_in = day + timedelta(hours=7, minutes=rnd.randint(40, 95))
            t_out = day + timedelta(hours=16, minutes=rnd.randint(45, 100))
            att.record(emp, t_in, device_id="esp32cam-01", score=round(rnd.uniform(0.5, 0.8), 3))
            att.record(emp, t_out, device_id="esp32cam-01", score=round(rnd.uniform(0.5, 0.8), 3))
    print(f"Đã tạo {len(ids)} nhân viên và dữ liệu {days} ngày -> {settings.db_path}")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 10)
