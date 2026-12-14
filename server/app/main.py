"""FaceAttend-IoT server: REST API dùng chung cho Web, App, Desktop, ESP32-CAM và trạm nhân viên.

v2: thêm phân hệ quản lý nhân viên (đăng nhập + phân quyền, phòng ban, ca làm việc, nghỉ phép,
bảng lương, kiểm soát ra vào bằng RFID/PIN/khuôn mặt).
"""
from __future__ import annotations

import csv
import io
from datetime import date, datetime
from typing import List, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import attcodec
from .access import AccessService
from .assistant import Assistant
from .attendance import AttendanceService
from .auth import AuthError, AuthService, hash_secret, load_secret_key
from .config import ROOT_DIR, Settings, settings as default_settings
from .db import Database
from .face_engine import FaceMatcher, decode_image, image_quality
from .hr import LEAVE_TYPES, HRError, HRService
from .iot import IoTPublisher

VERSION = "2.1.0"


# ------------------------------------------------------------------ models
class EmployeeIn(BaseModel):
    code: str
    name: str
    department: str = ""
    position: str = ""
    email: str = ""
    phone: str = ""
    active: int = 1
    hire_date: str = ""
    contract_type: str = "OFFICIAL"
    base_salary: int = 0
    allowance: int = 0
    rfid_uid: str = ""
    annual_leave_days: float = 12
    shift_id: Optional[int] = None


class EmployeeUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    department: Optional[str] = None
    position: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    active: Optional[int] = None
    hire_date: Optional[str] = None
    contract_type: Optional[str] = None
    base_salary: Optional[int] = None
    allowance: Optional[int] = None
    rfid_uid: Optional[str] = None
    annual_leave_days: Optional[float] = None
    shift_id: Optional[int] = None


class ChatIn(BaseModel):
    message: str
    state: Optional[dict] = None


class LoginIn(BaseModel):
    username: str
    password: str


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str


class RoleIn(BaseModel):
    role: str


class PinIn(BaseModel):
    pin: str


class DepartmentIn(BaseModel):
    name: str
    manager_id: Optional[int] = None


class ShiftIn(BaseModel):
    name: str
    start: str
    end: str
    grace: int = 10


class OverrideIn(BaseModel):
    employee_id: int
    day: str
    shift_id: Optional[int] = None


class LeaveIn(BaseModel):
    type: str
    day_from: str
    day_to: str
    reason: str = ""


class DecideIn(BaseModel):
    approve: bool
    note: str = ""


class ZoneIn(BaseModel):
    name: str
    device_id: str = ""
    camera_id: str = ""
    require_face: int = 0
    require_pin: int = 0
    only_in_shift: int = 0
    is_entrance: int = 0
    all_staff: int = 0
    employee_ids: List[int] = []


class ScanIn(BaseModel):
    device_id: str
    uid: str
    pin: Optional[str] = None


class DoorIn(BaseModel):
    device_id: str
    open: bool


CONTRACT_TYPES = ("PROBATION", "OFFICIAL", "PART_TIME", "RESIGNED")


def create_app(cfg: Settings | None = None, engine=None, iot: IoTPublisher | None = None) -> FastAPI:
    cfg = cfg or default_settings
    db = Database(cfg.db_path)
    matcher = FaceMatcher(cfg.match_threshold)
    matcher.load(db.all_embeddings())
    hr = HRService(db, (cfg.shift_start, cfg.shift_end, cfg.grace_minutes))
    att = AttendanceService(db, cfg.shift_start, cfg.shift_end, cfg.grace_minutes, cfg.cooldown_seconds,
                            shift_resolver=hr.shift_for, leave_resolver=hr.leave_on)
    iot = iot or IoTPublisher(cfg.mqtt_host, cfg.mqtt_port, cfg.mqtt_token, cfg.mqtt_topic)
    auth = AuthService(db, load_secret_key(cfg.db_path))
    access = AccessService(db, hr, att, iot)
    assistant = Assistant(db, hr, att, auth, cfg.policy_path)

    # Khởi tạo dữ liệu nền (an toàn khi chạy lại nhiều lần)
    auth.ensure_admin()
    hr.ensure_default_shifts()
    hr.sync_departments()
    access.ensure_default_zones()
    for e in db.list_employees():
        auth.ensure_employee_account(e)

    state = {"engine": engine, "engine_error": None}

    def get_engine():
        if state["engine"] is None and state["engine_error"] is None:
            try:
                from .face_engine import FaceEngine
                state["engine"] = FaceEngine(cfg.model_dir)
            except Exception as e:  # noqa: BLE001
                state["engine_error"] = str(e)
        if state["engine"] is None:
            raise HTTPException(503, f"AI engine chưa sẵn sàng: {state['engine_error']}")
        return state["engine"]

    app = FastAPI(title="FaceAttend-IoT API", version=VERSION,
                  description="Chấm công khuôn mặt + quản lý nhân viên + IoT")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    app.state.db, app.state.matcher, app.state.att, app.state.iot = db, matcher, att, iot
    app.state.auth, app.state.hr, app.state.access = auth, hr, access
    app.state.assistant = assistant

    # ---------------- phụ trợ phân quyền ----------------
    def current_user(authorization: str = Header(default="")) -> dict:
        token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else authorization.strip()
        if not token:
            raise HTTPException(401, "Chưa đăng nhập")
        return auth.verify_token(token)

    def staff(user: dict = Depends(current_user)) -> dict:
        """ADMIN hoặc MANAGER."""
        auth.require(user, "ADMIN", "MANAGER")
        return user

    def admin(user: dict = Depends(current_user)) -> dict:
        auth.require(user, "ADMIN")
        return user

    def dept_scope(user: dict) -> Optional[str]:
        """Trưởng phòng chỉ thấy phòng mình; admin thấy tất cả (None)."""
        return user.get("department") if user["role"] == "MANAGER" else None

    def load_employee(emp_id: int, user: dict) -> dict:
        e = db.get_employee(emp_id)
        if not e or not auth.can_see_employee(user, e):
            raise HTTPException(404, "Không tìm thấy nhân viên")
        return e

    def check_device(key: str) -> None:
        if key != cfg.device_api_key:
            raise HTTPException(401, "Sai API key thiết bị")

    # ---------------- hệ thống ----------------
    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": VERSION, "attcodec": attcodec.BACKEND,
                "faces_loaded": matcher.size, "iot": iot.mode,
                "ai": "ready" if state["engine"] else (state["engine_error"] or "lazy")}

    @app.get("/api/config")
    def get_config():
        f = lambda m: f"{m // 60:02d}:{m % 60:02d}"  # noqa: E731
        return {"shift_start": f(cfg.shift_start), "shift_end": f(cfg.shift_end),
                "grace_minutes": cfg.grace_minutes, "threshold": cfg.match_threshold,
                "cooldown_seconds": cfg.cooldown_seconds, "leave_types": LEAVE_TYPES,
                "contract_types": CONTRACT_TYPES, "late_penalty_per_minute": hr.late_penalty}

    # ---------------- đăng nhập ----------------
    @app.post("/api/auth/login")
    def login(body: LoginIn):
        return auth.login(body.username, body.password)

    @app.post("/api/auth/change-password")
    def change_password(body: ChangePasswordIn, user: dict = Depends(current_user)):
        auth.change_password(user["id"], body.old_password, body.new_password)
        return {"ok": True}

    @app.get("/api/me")
    def me(user: dict = Depends(current_user)):
        out = {"user": user, "employee": None}
        if user["employee_id"]:
            emp = db.get_employee(user["employee_id"])
            today = date.today().isoformat()
            out.update(employee=emp, leave_balance=hr.balance(emp["id"]),
                       shift_today=hr.shift_for(emp["id"], today)["label"], on_leave_today=bool(hr.leave_on(emp["id"], today)))
        return out

    @app.get("/api/users")
    def list_users(user: dict = Depends(admin)):
        return db.rows("SELECT u.id, u.username, u.role, u.employee_id, u.active, u.must_change, e.name, e.code, "
                       "e.department FROM users u LEFT JOIN employees e ON e.id=u.employee_id ORDER BY u.id")

    # ---------------- nhân viên ----------------
    def validate_emp(data: dict) -> None:
        if "contract_type" in data and data["contract_type"] and data["contract_type"] not in CONTRACT_TYPES:
            raise HTTPException(422, f"Loại hợp đồng phải là một trong {CONTRACT_TYPES}")
        for k in ("base_salary", "allowance"):
            if data.get(k) is not None and data[k] < 0:
                raise HTTPException(422, "Lương và phụ cấp không được âm")
        uid = data.get("rfid_uid")
        if uid:
            from .db import normalize_uid
            other = db.row("SELECT id, code FROM employees WHERE rfid_uid=?", (normalize_uid(uid),))
            if other and other["id"] != data.get("_id"):
                raise HTTPException(409, f"Thẻ RFID đã gán cho {other['code']}")

    @app.get("/api/employees")
    def list_employees(q: str = "", user: dict = Depends(staff)):
        rows = db.list_employees(q)
        return [e for e in rows if auth.can_see_employee(user, e)]

    @app.post("/api/employees", status_code=201)
    def create_employee(body: EmployeeIn, user: dict = Depends(admin)):
        if not body.code.strip() or not body.name.strip():
            raise HTTPException(422, "Mã và tên nhân viên không được trống")
        if db.get_employee_by_code(body.code):
            raise HTTPException(409, "Mã nhân viên đã tồn tại")
        data = body.model_dump()
        validate_emp(data)
        emp = db.create_employee(data)
        if emp["department"]:
            hr.sync_departments()
        auth.ensure_employee_account(emp)
        iot.publish("employee_created", {"employee_id": emp["id"], "code": emp["code"]})
        return emp

    @app.get("/api/employees/by-code/{code}")
    def get_by_code(code: str, user: dict = Depends(staff)):
        e = db.get_employee_by_code(code)
        if not e or not auth.can_see_employee(user, e):
            raise HTTPException(404, "Không tìm thấy nhân viên")
        return e

    @app.get("/api/employees/{emp_id}")
    def get_employee(emp_id: int, user: dict = Depends(staff)):
        e = load_employee(emp_id, user)
        e["leave_balance"] = hr.balance(emp_id)
        e["account"] = db.row("SELECT username, role, must_change FROM users WHERE employee_id=?", (emp_id,))
        return e

    @app.put("/api/employees/{emp_id}")
    def update_employee(emp_id: int, body: EmployeeUpdate, user: dict = Depends(admin)):
        load_employee(emp_id, user)
        data = body.model_dump()
        data["_id"] = emp_id
        validate_emp(data)
        e = db.update_employee(emp_id, data)
        hr.sync_departments()
        matcher.load(db.all_embeddings())
        return e

    @app.delete("/api/employees/{emp_id}")
    def delete_employee(emp_id: int, user: dict = Depends(admin)):
        if not db.delete_employee(emp_id):
            raise HTTPException(404, "Không tìm thấy nhân viên")
        matcher.load(db.all_embeddings())
        return {"deleted": emp_id}

    @app.put("/api/employees/{emp_id}/pin")
    def set_pin(emp_id: int, body: PinIn, user: dict = Depends(current_user)):
        if user["role"] != "ADMIN" and user["employee_id"] != emp_id:
            raise HTTPException(403, "Bạn chỉ đặt được PIN của mình")
        if not (body.pin.isdigit() and 4 <= len(body.pin) <= 8):
            raise HTTPException(422, "PIN gồm 4–8 chữ số")
        db.q("UPDATE employees SET pin_hash=? WHERE id=?", (hash_secret(body.pin, rounds=20_000), emp_id))
        return {"ok": True}

    @app.put("/api/employees/{emp_id}/role")
    def set_role(emp_id: int, body: RoleIn, user: dict = Depends(admin)):
        return auth.set_role(emp_id, body.role)

    @app.post("/api/employees/{emp_id}/reset-password")
    def reset_password(emp_id: int, user: dict = Depends(admin)):
        auth.reset_password(emp_id)
        return {"ok": True, "password": "123456"}

    # ---------------- khuôn mặt ----------------
    @app.post("/api/employees/{emp_id}/faces", status_code=201)
    async def enroll_face(emp_id: int, image: UploadFile = File(...), user: dict = Depends(staff)):
        load_employee(emp_id, user)
        img = decode_image(await image.read())
        if img is None:
            raise HTTPException(400, "Ảnh không hợp lệ")
        eng = get_engine()
        det, vec = eng.largest_face_embedding(img)
        if det is None:
            raise HTTPException(422, "Không phát hiện khuôn mặt trong ảnh")
        qual = image_quality(img, det)
        db.add_embedding(emp_id, vec)
        matcher.load(db.all_embeddings())
        return {"employee_id": emp_id, "faces": db.get_employee(emp_id)["faces"], "box": det.box, "quality": qual}

    @app.delete("/api/employees/{emp_id}/faces")
    def clear_faces(emp_id: int, user: dict = Depends(staff)):
        load_employee(emp_id, user)
        n = db.clear_embeddings(emp_id)
        matcher.load(db.all_embeddings())
        return {"removed": n}

    def _recognize_and_record(img, device_id: str, record: bool = True, only_employee: Optional[int] = None) -> dict:
        eng = get_engine()
        det, vec = eng.largest_face_embedding(img)
        if det is None:
            return {"recognized": False, "reason": "no_face"}
        res = matcher.match(vec)
        out = {"recognized": res.accepted, "score": res.score, "box": det.box, "quality": image_quality(img, det)}
        if not res.accepted:
            out["reason"] = "unknown"
            iot.publish("unknown_face", {"device_id": device_id, "score": res.score})
            return out
        emp = db.get_employee(res.employee_id)
        out["employee"] = {k: emp[k] for k in ("id", "code", "name", "department")}
        access.note_face(emp["id"], device_id)
        if only_employee is not None and emp["id"] != only_employee:
            out["not_you"] = True  # chống chấm hộ phía server: không ghi công cho người khác
            return out
        if record:
            rec = att.record(emp["id"], device_id=device_id, score=res.score)
            out["attendance"] = rec
            if not rec["duplicate"]:
                iot.publish("attendance", {"device_id": device_id, "employee_code": emp["code"],
                                           "employee_name": emp["name"], "kind": rec["kind"],
                                           "status": rec["status"], "minutes_off": rec["minutes_off"],
                                           "score": res.score})
        return out

    @app.post("/api/recognize")
    async def recognize(image: UploadFile = File(...), device_id: str = "web", record: bool = True,
                        user: dict = Depends(current_user)):
        img = decode_image(await image.read())
        if img is None:
            raise HTTPException(400, "Ảnh không hợp lệ")
        only = user["employee_id"] if user["role"] == "EMPLOYEE" else None
        return _recognize_and_record(img, device_id, record, only)

    # ---------------- thiết bị (API key) ----------------
    @app.post("/api/devices/{device_id}/frame")
    async def device_frame(device_id: str, request: Request,
                           x_api_key: str = Header(default=""), x_fa_packet: str = Header(default="")):
        """ESP32-CAM gửi thân = ảnh JPEG thô, header X-FA-Packet = 16 byte (hex) do att_pack_header tạo."""
        check_device(x_api_key)
        body = await request.body()
        meta = None
        if x_fa_packet:
            try:
                code, meta = attcodec.unpack_header(bytes.fromhex(x_fa_packet))
            except ValueError:
                code = -1
            if code != 0:
                raise HTTPException(400, f"Gói tin lỗi: {attcodec.ERROR_NAMES.get(code, code)}")
            if meta["payload_len"] != len(body):
                raise HTTPException(400, "Độ dài ảnh không khớp header")
        db.touch_device(device_id)
        img = decode_image(body)
        if img is None:
            raise HTTPException(400, "Ảnh JPEG không hợp lệ")
        out = _recognize_and_record(img, device_id)
        led = "green" if out.get("recognized") else ("yellow" if out.get("reason") == "no_face" else "red")
        return {"ok": out.get("recognized", False), "led": led,
                "name": out.get("employee", {}).get("name", ""),
                "code": out.get("employee", {}).get("code", ""),
                "status": out.get("attendance", {}).get("status", out.get("reason", "")),
                "packet": meta}

    @app.post("/api/devices/{device_id}/face-check")
    async def device_face_check(device_id: str, request: Request, x_api_key: str = Header(default="")):
        """Ảnh dùng để XÁC THỰC ra vào (không ghi chấm công): trạm/bridge gửi khi server trả NEED_FACE."""
        check_device(x_api_key)
        img = decode_image(await request.body())
        if img is None:
            raise HTTPException(400, "Ảnh JPEG không hợp lệ")
        db.touch_device(device_id)
        out = _recognize_and_record(img, device_id, record=False)
        return {"recognized": out.get("recognized", False), "code": out.get("employee", {}).get("code", ""),
                "reason": out.get("reason", "")}

    @app.post("/api/access/scan")
    def access_scan(body: ScanIn, x_api_key: str = Header(default="")):
        check_device(x_api_key)
        db.touch_device(body.device_id)
        return access.scan(body.device_id, body.uid, body.pin)

    @app.post("/api/access/door")
    def access_door(body: DoorIn, x_api_key: str = Header(default="")):
        check_device(x_api_key)
        return access.door(body.device_id, body.open)

    @app.get("/api/devices")
    def list_devices(user: dict = Depends(staff)):
        return db.list_devices()

    # ---------------- chấm công & báo cáo ----------------
    @app.get("/api/attendance")
    def list_attendance(day_from: Optional[str] = None, day_to: Optional[str] = None,
                        employee_id: Optional[int] = None, limit: int = 500, user: dict = Depends(staff)):
        rows = db.list_attendance(day_from, day_to, employee_id, limit)
        scope = dept_scope(user)
        return [r for r in rows if scope is None or r["department"] == scope]

    @app.post("/api/attendance/manual", status_code=201)
    def manual_attendance(employee_id: int, ts: Optional[str] = None, user: dict = Depends(admin)):
        if not db.get_employee(employee_id):
            raise HTTPException(404, "Không tìm thấy nhân viên")
        when = datetime.fromisoformat(ts) if ts else None
        return att.record(employee_id, now=when, device_id="manual")

    @app.get("/api/attendance/export.csv")
    def export_csv(day_from: Optional[str] = None, day_to: Optional[str] = None, user: dict = Depends(staff)):
        scope = dept_scope(user)
        rows = [r for r in db.list_attendance(day_from, day_to, limit=1000000)
                if scope is None or r["department"] == scope]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Thoi gian", "Ma NV", "Ho ten", "Phong ban", "Loai", "Trang thai", "So phut", "Thiet bi", "Diem"])
        for r in rows:
            w.writerow([r["ts"], r["code"], r["name"], r["department"], r["kind"], r["status"],
                        r["minutes_off"], r["device_id"], r["score"]])
        return StreamingResponse(iter(["﻿" + buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=chamcong.csv"})

    @app.get("/api/reports/daily")
    def daily(day: Optional[str] = None, user: dict = Depends(staff)):
        return att.daily_summary(day or date.today().isoformat())

    def monthly_with_leave(month: str, scope: Optional[str], employee_id: Optional[int] = None) -> list[dict]:
        from .hr import month_range
        d1, d2 = month_range(month)
        out = []
        for r in att.monthly_report(month):
            if employee_id and r["employee_id"] != employee_id:
                continue
            if scope is not None and r["department"] != scope:
                continue
            r["leave_days"] = len(hr.leave_days_in(r["employee_id"], d1, d2))
            out.append(r)
        return out

    @app.get("/api/reports/monthly")
    def monthly(month: Optional[str] = None, user: dict = Depends(staff)):
        return monthly_with_leave(month or date.today().strftime("%Y-%m"), dept_scope(user))

    # ---------------- trợ lý AI ----------------
    @app.post("/api/assistant/chat")
    def assistant_chat(body: ChatIn, user: dict = Depends(current_user)):
        """Trợ lý AI offline: hiểu câu tiếng Việt, trả {reply, cards, suggestions, state}. Không tự ghi dữ liệu."""
        return assistant.chat(user, body.message, body.state)

    # ---------------- của tôi (nhân viên) ----------------
    def my_id(user: dict) -> int:
        if not user["employee_id"]:
            raise HTTPException(400, "Tài khoản này không gắn với nhân viên nào")
        return user["employee_id"]

    @app.get("/api/me/attendance")
    def my_attendance(day_from: Optional[str] = None, limit: int = 500, user: dict = Depends(current_user)):
        return db.list_attendance(day_from, None, my_id(user), limit)

    @app.get("/api/me/monthly")
    def my_monthly(month: Optional[str] = None, user: dict = Depends(current_user)):
        rows = monthly_with_leave(month or date.today().strftime("%Y-%m"), None, my_id(user))
        return rows[0] if rows else None

    @app.get("/api/me/schedule")
    def my_schedule(day_from: Optional[str] = None, days: int = 7, user: dict = Depends(current_user)):
        return hr.schedule(day_from or date.today().isoformat(), min(days, 31), [my_id(user)])[0]["days"]

    @app.get("/api/me/leaves")
    def my_leaves(user: dict = Depends(current_user)):
        return {"balance": hr.balance(my_id(user)), "items": hr.list_leaves(employee_id=my_id(user))}

    @app.post("/api/me/leaves", status_code=201)
    def create_my_leave(body: LeaveIn, user: dict = Depends(current_user)):
        lv = hr.create_leave(my_id(user), body.type, body.day_from, body.day_to, body.reason)
        iot.publish("leave_request", {"employee_code": lv["code"], "type": lv["type"], "days": lv["days"]})
        return lv

    @app.post("/api/me/leaves/{leave_id}/cancel")
    def cancel_my_leave(leave_id: int, user: dict = Depends(current_user)):
        return hr.cancel_leave(leave_id, my_id(user))

    @app.get("/api/me/payslip")
    def my_payslip(month: Optional[str] = None, user: dict = Depends(current_user)):
        rows = hr.payroll(month or date.today().strftime("%Y-%m"), employee_id=my_id(user))
        return rows[0] if rows else None

    # ---------------- phòng ban ----------------
    @app.get("/api/departments")
    def list_departments(user: dict = Depends(staff)):
        return hr.list_departments()

    @app.post("/api/departments", status_code=201)
    def save_department(body: DepartmentIn, user: dict = Depends(admin)):
        d = hr.upsert_department(body.name, body.manager_id)
        if body.manager_id:  # trưởng phòng tự có quyền MANAGER
            auth.set_role(body.manager_id, "MANAGER")
        return d

    # ---------------- ca làm việc ----------------
    @app.get("/api/shifts")
    def list_shifts(user: dict = Depends(current_user)):
        return hr.list_shifts()

    @app.post("/api/shifts", status_code=201)
    def create_shift(body: ShiftIn, user: dict = Depends(admin)):
        return hr.create_shift(body.name, body.start, body.end, body.grace)

    @app.put("/api/shifts/{shift_id}")
    def update_shift(shift_id: int, body: ShiftIn, user: dict = Depends(admin)):
        return hr.update_shift(shift_id, body.name, body.start, body.end, body.grace)

    @app.delete("/api/shifts/{shift_id}")
    def delete_shift(shift_id: int, user: dict = Depends(admin)):
        hr.delete_shift(shift_id)
        return {"deleted": shift_id}

    @app.put("/api/schedule/override")
    def set_override(body: OverrideIn, user: dict = Depends(staff)):
        load_employee(body.employee_id, user)
        hr.set_override(body.employee_id, body.day, body.shift_id)
        return {"ok": True, "shift": hr.shift_for(body.employee_id, body.day)["label"]}

    @app.get("/api/schedule")
    def schedule(day_from: Optional[str] = None, days: int = 7, user: dict = Depends(staff)):
        emps = [e for e in db.list_employees() if e["active"] and auth.can_see_employee(user, e)]
        rows = hr.schedule(day_from or date.today().isoformat(), min(days, 31), [e["id"] for e in emps])
        by_id = {e["id"]: e for e in emps}
        for r in rows:
            e = by_id[r["employee_id"]]
            r.update(code=e["code"], name=e["name"], department=e["department"])
        return rows

    # ---------------- nghỉ phép ----------------
    @app.get("/api/leaves")
    def list_leaves(status: Optional[str] = None, user: dict = Depends(staff)):
        return hr.list_leaves(status=status, department=dept_scope(user))

    @app.post("/api/leaves/{leave_id}/decide")
    def decide_leave(leave_id: int, body: DecideIn, user: dict = Depends(staff)):
        lv = hr.get_leave(leave_id)
        if not lv or (dept_scope(user) is not None and lv["department"] != dept_scope(user)):
            raise HTTPException(404, "Không tìm thấy đơn")
        if lv["employee_id"] == user["employee_id"]:
            raise HTTPException(403, "Không tự duyệt đơn của mình")
        out = hr.decide_leave(leave_id, body.approve, user["id"], body.note)
        iot.publish("leave_decided", {"employee_code": out["code"], "status": out["status"]})
        return out

    # ---------------- bảng lương ----------------
    @app.get("/api/payroll")
    def payroll(month: Optional[str] = None, user: dict = Depends(staff)):
        return hr.payroll(month or date.today().strftime("%Y-%m"), department=dept_scope(user))

    @app.get("/api/payroll/export.csv")
    def payroll_csv(month: Optional[str] = None, user: dict = Depends(staff)):
        m = month or date.today().strftime("%Y-%m")
        rows = hr.payroll(m, department=dept_scope(user))
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Ma NV", "Ho ten", "Phong ban", "Ngay chuan", "Ngay cong", "Phep co luong", "Nghi khong luong",
                    "Vang", "Phut muon", "Luong co ban", "Phu cap", "Luong ngay", "Phat muon", "Thuc linh"])
        for r in rows:
            w.writerow([r["code"], r["name"], r["department"], r["standard_days"], r["days_present"],
                        r["paid_leave"], r["unpaid_leave"], r["absent"], r["late_minutes"], r["base_salary"],
                        r["allowance"], r["daily_rate"], r["late_penalty"], r["net_salary"]])
        return StreamingResponse(iter(["﻿" + buf.getvalue()]), media_type="text/csv",
                                 headers={"Content-Disposition": f"attachment; filename=bangluong-{m}.csv"})

    # ---------------- khu vực & ra vào ----------------
    @app.get("/api/zones")
    def list_zones(user: dict = Depends(staff)):
        return access.list_zones()

    @app.post("/api/zones", status_code=201)
    def create_zone(body: ZoneIn, user: dict = Depends(admin)):
        return access.save_zone(body.model_dump())

    @app.put("/api/zones/{zone_id}")
    def update_zone(zone_id: int, body: ZoneIn, user: dict = Depends(admin)):
        if not access.get_zone(zone_id):
            raise HTTPException(404, "Không tìm thấy khu vực")
        return access.save_zone(body.model_dump(), zone_id)

    @app.delete("/api/zones/{zone_id}")
    def delete_zone(zone_id: int, user: dict = Depends(admin)):
        access.delete_zone(zone_id)
        return {"deleted": zone_id}

    @app.get("/api/access/logs")
    def access_logs(limit: int = 200, zone_id: Optional[int] = None, employee_id: Optional[int] = None,
                    user: dict = Depends(staff)):
        return access.logs(limit, zone_id, employee_id, dept_scope(user))

    # ---------------- IoT ----------------
    @app.get("/api/iot/status")
    def iot_status(user: dict = Depends(staff)):
        return iot.status()

    @app.get("/api/iot/events")
    def iot_events(limit: int = 50, user: dict = Depends(staff)):
        return list(iot.events)[-limit:][::-1]

    # ---------------- giao diện tĩnh ----------------
    web_dir, mobile_dir = ROOT_DIR / "web", ROOT_DIR / "mobile"
    if mobile_dir.exists():
        app.mount("/m", StaticFiles(directory=mobile_dir, html=True), name="mobile")
    if web_dir.exists():
        app.mount("/web", StaticFiles(directory=web_dir, html=True), name="web")

    @app.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/web/")

    @app.exception_handler(AuthError)
    async def auth_error(_, exc: AuthError):
        return JSONResponse(status_code=exc.status, content={"detail": exc.detail})

    @app.exception_handler(HRError)
    async def hr_error(_, exc: HRError):
        return JSONResponse(status_code=exc.status, content={"detail": exc.detail})

    @app.exception_handler(ValueError)
    async def value_error(_, exc):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    return app
