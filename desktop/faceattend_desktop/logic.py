"""Logic thuần của app Desktop (không phụ thuộc Tkinter/camera) -> unit test được."""
from __future__ import annotations

import time

STATUS_VI = {"ON_TIME": "Đúng giờ", "LATE": "Đi muộn", "EARLY_LEAVE": "Về sớm", "NORMAL_OUT": "Ra ca"}
KIND_VI = {"IN": "VÀO", "OUT": "RA"}
COLORS = {"ok": "#0f6e56", "warn": "#b86e00", "err": "#b3261e", "info": "#2d5b9a"}


class Throttle:
    """Chỉ cho gửi ảnh nhận diện mỗi `interval` giây và khi không có request đang chạy."""

    def __init__(self, interval: float = 1.5, clock=time.monotonic):
        self.interval, self.clock = interval, clock
        self._last = -1e9
        self.busy = False

    def ready(self) -> bool:
        return not self.busy and (self.clock() - self._last) >= self.interval

    def start(self):
        self.busy = True
        self._last = self.clock()

    def done(self):
        self.busy = False


def format_result(res: dict | None) -> tuple[str, str]:
    """Trả (thông điệp, tông màu) để hiển thị trên kiosk."""
    if not res:
        return "Lỗi kết nối server", "err"
    if res.get("reason") == "no_face":
        return "Không thấy khuôn mặt", "warn"
    if not res.get("recognized"):
        return f"Không nhận ra – điểm {res.get('score', 0):.2f}", "err"
    name = res["employee"]["name"]
    a = res.get("attendance") or {}
    if not a:
        return f"{name} (điểm {res['score']:.2f})", "ok"
    t = (a.get("ts") or "T")[11:16]
    if a.get("duplicate"):
        return f"{name} – đã chấm lúc {t}", "info"
    st = a.get("status", "")
    tone = "warn" if st in ("LATE", "EARLY_LEAVE") else "ok"
    extra = f" {a['minutes_off']} phút" if a.get("minutes_off") else ""
    return f"{name} – {KIND_VI.get(a.get('kind'), '')} {t} · {STATUS_VI.get(st, st)}{extra}", tone


def employee_row(e: dict) -> tuple:
    return (e["code"], e["name"], e.get("department", ""), e.get("position", ""),
            e.get("faces", 0), "Đang làm" if e.get("active", 1) else "Nghỉ")


def validate_employee(data: dict) -> dict:
    errs = {}
    if not data.get("code", "").strip():
        errs["code"] = "Bắt buộc"
    if not data.get("name", "").strip():
        errs["name"] = "Bắt buộc"
    email = data.get("email", "")
    if email and ("@" not in email or "." not in email.split("@")[-1]):
        errs["email"] = "Email sai"
    return errs


def scale_to_fit(w: int, h: int, max_w: int, max_h: int) -> tuple[int, int]:
    if w <= 0 or h <= 0:
        return max_w, max_h
    r = min(max_w / w, max_h / h)
    return max(1, int(w * r)), max(1, int(h * r))
