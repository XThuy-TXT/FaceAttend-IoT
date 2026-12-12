"""FaceAttend-IoT server: REST API dùng chung cho Web, App (PWA), Desktop và ESP32-CAM."""
from __future__ import annotations

import csv
import io
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import attcodec
from .attendance import AttendanceService
from .config import ROOT_DIR, Settings, settings as default_settings
from .db import Database
from .face_engine import FaceMatcher, decode_image, image_quality
from .iot import IoTPublisher

VERSION = "1.0.0"


class EmployeeIn(BaseModel):
    code: str
    name: str
    department: str = ""
    position: str = ""
    email: str = ""
    phone: str = ""
    active: int = 1


class EmployeeUpdate(BaseModel):
    code: Optional[str] = None
    name: Optional[str] = None
    department: Optional[str] = None
    position: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    active: Optional[int] = None


def create_app(cfg: Settings | None = None, engine=None, iot: IoTPublisher | None = None) -> FastAPI:
    cfg = cfg or default_settings
    db = Database(cfg.db_path)
    matcher = FaceMatcher(cfg.match_threshold)
    matcher.load(db.all_embeddings())
    att = AttendanceService(db, cfg.shift_start, cfg.shift_end, cfg.grace_minutes, cfg.cooldown_seconds)
    iot = iot or IoTPublisher(cfg.mqtt_host, cfg.mqtt_port, cfg.mqtt_token, cfg.mqtt_topic)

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
                  description="Hệ thống chấm công nhận diện khuôn mặt tích hợp IoT")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    app.state.db, app.state.matcher, app.state.att, app.state.iot = db, matcher, att, iot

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
                "cooldown_seconds": cfg.cooldown_seconds}

    # ---------------- nhân viên ----------------
    @app.get("/api/employees")
    def list_employees(q: str = ""):
        return db.list_employees(q)

    @app.post("/api/employees", status_code=201)
    def create_employee(body: EmployeeIn):
        if not body.code.strip() or not body.name.strip():
            raise HTTPException(422, "Mã và tên nhân viên không được trống")
        if db.get_employee_by_code(body.code):
            raise HTTPException(409, "Mã nhân viên đã tồn tại")
        emp = db.create_employee(body.model_dump())
        iot.publish("employee_created", {"employee_id": emp["id"], "code": emp["code"]})
        return emp

    @app.get("/api/employees/by-code/{code}")
    def get_by_code(code: str):
        e = db.get_employee_by_code(code)
        if not e:
            raise HTTPException(404, "Không tìm thấy nhân viên")
        return e

    @app.get("/api/employees/{emp_id}")
    def get_employee(emp_id: int):
        e = db.get_employee(emp_id)
        if not e:
            raise HTTPException(404, "Không tìm thấy nhân viên")
        return e

    @app.put("/api/employees/{emp_id}")
    def update_employee(emp_id: int, body: EmployeeUpdate):
        if not db.get_employee(emp_id):
            raise HTTPException(404, "Không tìm thấy nhân viên")
        e = db.update_employee(emp_id, body.model_dump())
        matcher.load(db.all_embeddings())
        return e

    @app.delete("/api/employees/{emp_id}")
    def delete_employee(emp_id: int):
        if not db.delete_employee(emp_id):
            raise HTTPException(404, "Không tìm thấy nhân viên")
        matcher.load(db.all_embeddings())
        return {"deleted": emp_id}

    # ---------------- khuôn mặt ----------------
    @app.post("/api/employees/{emp_id}/faces", status_code=201)
    async def enroll_face(emp_id: int, image: UploadFile = File(...)):
        if not db.get_employee(emp_id):
            raise HTTPException(404, "Không tìm thấy nhân viên")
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
        return {"employee_id": emp_id, "faces": db.get_employee(emp_id)["faces"],
                "box": det.box, "quality": qual}

    @app.delete("/api/employees/{emp_id}/faces")
    def clear_faces(emp_id: int):
        n = db.clear_embeddings(emp_id)
        matcher.load(db.all_embeddings())
        return {"removed": n}

    def _recognize_and_record(img, device_id: str, record: bool = True) -> dict:
        eng = get_engine()
        det, vec = eng.largest_face_embedding(img)
        if det is None:
            return {"recognized": False, "reason": "no_face"}
        res = matcher.match(vec)
        out = {"recognized": res.accepted, "score": res.score, "box": det.box,
               "quality": image_quality(img, det)}
        if not res.accepted:
            out["reason"] = "unknown"
            iot.publish("unknown_face", {"device_id": device_id, "score": res.score})
            return out
        emp = db.get_employee(res.employee_id)
        out["employee"] = {k: emp[k] for k in ("id", "code", "name", "department")}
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
    async def recognize(image: UploadFile = File(...), device_id: str = "web", record: bool = True):
        img = decode_image(await image.read())
        if img is None:
            raise HTTPException(400, "Ảnh không hợp lệ")
        return _recognize_and_record(img, device_id, record)

    # ---------------- thiết bị ESP32-CAM ----------------
    @app.post("/api/devices/{device_id}/frame")
    async def device_frame(device_id: str, request: Request,
                           x_api_key: str = Header(default=""), x_fa_packet: str = Header(default="")):
        """ESP32-CAM gửi thân = ảnh JPEG thô, header X-FA-Packet = 16 byte (hex) do att_pack_header tạo."""
        if x_api_key != cfg.device_api_key:
            raise HTTPException(401, "Sai API key thiết bị")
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
        # Phản hồi gọn cho vi điều khiển: led = green/red/yellow
        led = "green" if out.get("recognized") else ("yellow" if out.get("reason") == "no_face" else "red")
        return {"ok": out.get("recognized", False), "led": led,
                "name": out.get("employee", {}).get("name", ""),
                "code": out.get("employee", {}).get("code", ""),
                "status": out.get("attendance", {}).get("status", out.get("reason", "")),
                "packet": meta}

    @app.get("/api/devices")
    def list_devices():
        return db.list_devices()

    # ---------------- chấm công & báo cáo ----------------
    @app.get("/api/attendance")
    def list_attendance(day_from: Optional[str] = None, day_to: Optional[str] = None,
                        employee_id: Optional[int] = None, limit: int = 500):
        return db.list_attendance(day_from, day_to, employee_id, limit)

    @app.post("/api/attendance/manual", status_code=201)
    def manual_attendance(employee_id: int, ts: Optional[str] = None):
        if not db.get_employee(employee_id):
            raise HTTPException(404, "Không tìm thấy nhân viên")
        when = datetime.fromisoformat(ts) if ts else None
        return att.record(employee_id, now=when, device_id="manual")

    @app.get("/api/attendance/export.csv")
    def export_csv(day_from: Optional[str] = None, day_to: Optional[str] = None):
        rows = db.list_attendance(day_from, day_to, limit=1000000)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Thoi gian", "Ma NV", "Ho ten", "Phong ban", "Loai", "Trang thai", "So phut", "Thiet bi", "Diem"])
        for r in rows:
            w.writerow([r["ts"], r["code"], r["name"], r["department"], r["kind"], r["status"],
                        r["minutes_off"], r["device_id"], r["score"]])
        data = "﻿" + buf.getvalue()  # BOM để Excel đọc đúng tiếng Việt
        return StreamingResponse(iter([data]), media_type="text/csv",
                                 headers={"Content-Disposition": "attachment; filename=chamcong.csv"})

    @app.get("/api/reports/daily")
    def daily(day: Optional[str] = None):
        return att.daily_summary(day or date.today().isoformat())

    @app.get("/api/reports/monthly")
    def monthly(month: Optional[str] = None):
        return att.monthly_report(month or date.today().strftime("%Y-%m"))

    # ---------------- IoT ----------------
    @app.get("/api/iot/status")
    def iot_status():
        return iot.status()

    @app.get("/api/iot/events")
    def iot_events(limit: int = 50):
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

    @app.exception_handler(ValueError)
    async def value_error(_, exc):
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    return app

