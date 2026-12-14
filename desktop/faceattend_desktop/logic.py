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


# ===================== v2: quản lý nhân viên =====================
LEAVE_VI = {"ANNUAL": "Phép năm", "SICK": "Ốm", "PERSONAL": "Việc riêng", "UNPAID": "Không lương"}
LEAVE_STATUS_VI = {"PENDING": "Chờ duyệt", "APPROVED": "Đã duyệt", "REJECTED": "Từ chối", "CANCELLED": "Đã huỷ"}
ACCESS_VI = {"GRANTED": "Mở cửa", "DENIED": "Từ chối", "NEED_PIN": "Chờ PIN", "NEED_FACE": "Chờ mặt", "FORCED": "CẠY CỬA"}
DESKTOP_ROLES = ("ADMIN", "MANAGER")


def money(n) -> str:
    """12500000 -> '12.500.000'"""
    v = int(round(float(n or 0)))
    return ("-" if v < 0 else "") + f"{abs(v):,}".replace(",", ".")


def leave_row(l: dict) -> tuple:
    return (l["code"], l["name"], LEAVE_VI.get(l["type"], l["type"]), l["day_from"], l["day_to"],
            l["days"], l.get("reason", ""), LEAVE_STATUS_VI.get(l["status"], l["status"]))


def payroll_row(p: dict) -> tuple:
    return (p["code"], p["name"], p["days_present"], p["paid_leave"], p["absent"], p["late_minutes"],
            money(p["base_salary"]), money(p["allowance"]), money(-p["late_penalty"]), money(p["net_salary"]))


def access_row(a: dict) -> tuple:
    return (a["ts"].replace("T", " "), a.get("zone") or a.get("device_id", ""), a.get("name") or "?",
            a.get("uid", ""), a.get("method", ""), ACCESS_VI.get(a["result"], a["result"]), a.get("reason", ""))


def login_error(user: dict | None) -> str:
    """App Desktop dành cho quản trị/trưởng phòng; nhân viên dùng App điện thoại."""
    if not user:
        return "Chưa đăng nhập"
    if user.get("role") not in DESKTOP_ROLES:
        return "Tài khoản nhân viên – hãy dùng App điện thoại. Desktop dành cho quản trị/trưởng phòng."
    return ""


# ------------------------------------------------------------------ trợ lý AI
def table_text(columns: list, rows: list, max_width: int = 28) -> str:
    """Bảng của trợ lý -> chữ căn cột (hiển thị trong ô Text phông đơn cách)."""
    cells = [[str(c) for c in columns]] + [[str(v) for v in r] for r in rows]
    cells = [[v if len(v) <= max_width else v[:max_width - 1] + "…" for v in r] for r in cells]
    widths = [max(len(r[i]) for r in cells) for i in range(len(columns))]
    line = lambda r: "  ".join(v.ljust(widths[i]) for i, v in enumerate(r)).rstrip()  # noqa: E731
    return "\n".join([line(cells[0]), "  ".join("-" * w for w in widths)] + [line(r) for r in cells[1:]])


def assistant_text(res: dict) -> str:
    """Câu trả lời của /api/assistant/chat -> chữ thuần (lời đáp + bảng + nháp đơn + nguồn nội quy phụ)."""
    parts = [res.get("reply", "")]
    for i, c in enumerate(res.get("cards") or []):
        if c["type"] == "table":
            parts.append(c["title"] + "\n" + table_text(c["columns"], c["rows"]))
        elif c["type"] == "leave_draft":
            warn = "".join("\n  ! " + w for w in c.get("warnings") or [])
            parts.append(("Lưu ý:" + warn + "\n\n" if warn else "") + c["letter"])
        elif c["type"] == "source" and not (i == 0 and res.get("intent") == "policy"):
            parts.append(f"[Nội quy · {c['title']}]\n{c['text']}")
    return "\n\n".join(p for p in parts if p)


def last_draft(res: dict) -> dict | None:
    for c in res.get("cards") or []:
        if c["type"] == "leave_draft":
            return c
    return None


def leave_request_from_card(card: dict) -> dict:
    return {"type": card["leave_type"], "day_from": card["day_from"], "day_to": card["day_to"],
            "reason": card.get("reason", "")}
