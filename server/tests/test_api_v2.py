"""Kiểm thử API phân hệ quản lý nhân viên: phân quyền, phép, lương, trạm ra vào."""
KEY = {"X-Api-Key": "esp32-demo-key"}


def login(client, username, password="123456"):
    """Đăng nhập và trả về header của người dùng đó (không đổi header mặc định của client)."""
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def mk(client, code, name, dept="IT", **kw):
    r = client.post("/api/employees", json={"code": code, "name": name, "department": dept, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_requires_login(client):
    no_auth = {"Authorization": ""}
    assert client.get("/api/employees", headers=no_auth).status_code == 401
    assert client.get("/api/employees", headers={"Authorization": "Bearer rac"}).status_code == 401
    assert client.get("/api/health", headers=no_auth).status_code == 200


def test_employee_role_is_limited(client):
    e = mk(client, "NV1", "An")
    h = login(client, "NV1")
    assert client.get("/api/employees", headers=h).status_code == 403
    assert client.post("/api/employees", json={"code": "X", "name": "Y"}, headers=h).status_code == 403
    me = client.get("/api/me", headers=h).json()
    assert me["employee"]["id"] == e["id"] and "pin_hash" not in me["employee"]
    assert me["leave_balance"]["remaining"] == 12


def test_manager_sees_only_own_department(client):
    mk(client, "NV1", "An", "IT")
    mk(client, "NV2", "Bình", "Kế toán")
    mk(client, "NV3", "Cường", "IT")
    client.post("/api/departments", json={"name": "IT", "manager_id": 1})
    h = login(client, "NV1")
    codes = {e["code"] for e in client.get("/api/employees", headers=h).json()}
    assert codes == {"NV1", "NV3"}
    assert client.get("/api/employees/2", headers=h).status_code == 404
    assert client.put("/api/employees/3", json={"name": "x"}, headers=h).status_code == 403


def test_leave_request_and_approval_flow(client):
    mk(client, "NV1", "An", "IT")
    mk(client, "NV2", "Bình", "IT")
    client.post("/api/departments", json={"name": "IT", "manager_id": 1})
    staff = login(client, "NV2")
    r = client.post("/api/me/leaves", json={"type": "ANNUAL", "day_from": "2026-12-21", "day_to": "2026-12-22",
                                            "reason": "Việc gia đình"}, headers=staff)
    assert r.status_code == 201 and r.json()["days"] == 2
    lid = r.json()["id"]
    mgr = login(client, "NV1")
    pending = client.get("/api/leaves?status=PENDING", headers=mgr).json()
    assert [x["id"] for x in pending] == [lid]
    assert client.post(f"/api/leaves/{lid}/decide", json={"approve": True}, headers=staff).status_code == 403
    r = client.post(f"/api/leaves/{lid}/decide", json={"approve": True, "note": "OK"}, headers=mgr)
    assert r.json()["status"] == "APPROVED"
    assert client.get("/api/me/leaves", headers=staff).json()["balance"]["remaining"] == 10


def test_payroll_and_csv(client):
    mk(client, "NV1", "An", base_salary=23_000_000)
    client.post("/api/attendance/manual?employee_id=1&ts=2026-12-01T08:00:00")
    rows = client.get("/api/payroll?month=2026-12").json()
    assert rows[0]["days_present"] == 1 and rows[0]["daily_rate"] == 1_000_000
    csv = client.get("/api/payroll/export.csv?month=2026-12").text
    assert csv.startswith("﻿") and "NV1" in csv
    h = login(client, "NV1")
    assert client.get("/api/me/payslip?month=2026-12", headers=h).json()["days_present"] == 1
    assert client.get("/api/payroll", headers=h).status_code == 403


def test_shifts_and_schedule(client):
    mk(client, "NV1", "An")
    shifts = client.get("/api/shifts").json()
    assert {s["name"] for s in shifts} >= {"Hành chính", "Ca sáng", "Ca chiều"}
    r = client.post("/api/shifts", json={"name": "Ca gãy", "start": "07:00", "end": "11:00", "grace": 0})
    assert r.status_code == 201
    assert client.post("/api/shifts", json={"name": "Đêm", "start": "22:00", "end": "06:00"}).status_code == 422
    sid = r.json()["id"]
    assert client.put("/api/schedule/override", json={"employee_id": 1, "day": "2026-12-14",
                                                      "shift_id": sid}).json()["shift"].startswith("Ca gãy")
    sch = client.get("/api/schedule?day_from=2026-12-14&days=2").json()
    assert sch[0]["days"][0]["shift"].startswith("Ca gãy")


def test_rfid_unique_and_pin(client):
    mk(client, "NV1", "An", rfid_uid="01020304")
    r = client.post("/api/employees", json={"code": "NV2", "name": "B", "rfid_uid": "01:02:03:04"})
    assert r.status_code == 409
    assert client.get("/api/employees/1").json()["rfid_uid"] == "01:02:03:04"
    assert client.put("/api/employees/1/pin", json={"pin": "12"}).status_code == 422
    assert client.put("/api/employees/1/pin", json={"pin": "2468"}).status_code == 200
    assert client.get("/api/employees/1").json()["has_pin"] is True


def test_station_scan_door_and_logs(client):
    mk(client, "NV1", "An", rfid_uid="01:02:03:04")
    assert client.post("/api/access/scan", json={"device_id": "station-01", "uid": "01:02:03:04"}).status_code == 401
    r = client.post("/api/access/scan", json={"device_id": "station-01", "uid": "01:02:03:04"}, headers=KEY).json()
    assert r["decision"] == "GRANTED" and r["attendance"]["kind"] == "IN"
    r = client.post("/api/access/door", json={"device_id": "station-02", "open": True}, headers=KEY).json()
    assert r["alert"] is True
    logs = client.get("/api/access/logs").json()
    assert [x["result"] for x in logs][:2] == ["FORCED", "GRANTED"]
    zones = client.get("/api/zones").json()
    assert [z["name"] for z in zones] == ["Cửa chính", "Phòng server"]


def test_face_check_feeds_access(client, jpeg_factory):
    mk(client, "NV1", "An", rfid_uid="01:02:03:04")
    client.post("/api/employees/1/faces", files={"image": ("f.jpg", jpeg_factory((0, 0, 255)), "image/jpeg")})
    client.put("/api/employees/1/pin", json={"pin": "1234"})
    client.put("/api/zones/2", json={"name": "Phòng server", "device_id": "station-02", "camera_id": "esp32cam-01",
                                     "require_face": 1, "require_pin": 1, "employee_ids": [1]})
    scan = {"device_id": "station-02", "uid": "01:02:03:04", "pin": "1234"}
    assert client.post("/api/access/scan", json=scan, headers=KEY).json()["decision"] == "NEED_FACE"
    r = client.post("/api/devices/esp32cam-01/face-check", content=jpeg_factory((0, 0, 255)), headers=KEY).json()
    assert r == {"recognized": True, "code": "NV1", "reason": ""}
    assert client.post("/api/access/scan", json=scan, headers=KEY).json()["decision"] == "GRANTED"
    assert client.get("/api/attendance").json() == []  # face-check không ghi chấm công


def test_employee_recognize_cannot_clock_in_others(client, jpeg_factory):
    mk(client, "NV1", "An")
    mk(client, "NV2", "Bình")
    client.post("/api/employees/2/faces", files={"image": ("f.jpg", jpeg_factory((0, 0, 255)), "image/jpeg")})
    h = login(client, "NV1")
    r = client.post("/api/recognize", files={"image": ("f.jpg", jpeg_factory((0, 0, 255)), "image/jpeg")},
                    headers=h).json()
    assert r["not_you"] is True and "attendance" not in r


def test_change_password_and_old_db_migration(client, cfg):
    h = login(client, "admin", "admin123")
    assert client.post("/api/auth/change-password", json={"old_password": "admin123", "new_password": "moi123456"},
                       headers=h).json()["ok"]
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 401
