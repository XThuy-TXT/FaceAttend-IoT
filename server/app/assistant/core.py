"""Trợ lý AI của FaceAttend-IoT: hiểu câu tiếng Việt, gọi đúng nghiệp vụ, trả lời kèm thẻ dữ liệu.

Luồng xử lý một câu:
  1. bỏ dấu + chuẩn hoá  ->  2. phân loại ý định (Naive Bayes, intents.json)  ->  3. tách ngày/tháng/loại nghỉ/lý do
  4. kiểm tra quyền (nhân viên chỉ xem dữ liệu của mình, trưởng phòng xem phòng mình, quản trị xem tất cả)
  5. gọi HRService/AttendanceService như các API khác  ->  6. trả {reply, cards, suggestions, state}

Trợ lý KHÔNG tự ghi dữ liệu: đơn xin nghỉ chỉ là bản nháp, người dùng bấm "Gửi đơn" thì client mới gọi
POST /api/me/leaves (cùng kiểm tra như khi gửi đơn bằng tay).
"""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Callable

from ..hr import LEAVE_TYPES, PAID_LEAVE, month_range
from .nlp import (IntentClassifier, find_dates, fmt_date, fold, nfc, parse_date_range, parse_month,
                  working_days)
from .policy import PolicyBase

HERE = Path(__file__).resolve().parent
STAFF = ("ADMIN", "MANAGER")
TEAM_FALLBACK = {"team_attendance": "my_attendance", "team_payroll": "my_payslip", "team_pending": "leave_status"}
PERSONAL_TO_TEAM = {v: k for k, v in TEAM_FALLBACK.items()}
DEFAULT_REASON = {"ANNUAL": "Giải quyết việc cá nhân", "SICK": "Bị ốm, cần nghỉ ngơi và điều trị",
                  "PERSONAL": "Giải quyết việc gia đình", "UNPAID": "Giải quyết việc cá nhân"}
STATUS_VI = {"PENDING": "Chờ duyệt", "APPROVED": "Đã duyệt", "REJECTED": "Từ chối", "CANCELLED": "Đã huỷ"}
ATT_STATUS_VI = {"ON_TIME": "đúng giờ", "LATE": "đi muộn", "EARLY_LEAVE": "về sớm", "NORMAL_OUT": "ra đúng giờ"}

SUGGEST_EMP = ["Còn bao nhiêu ngày phép?", "Viết đơn xin nghỉ ngày mai", "Công tháng này của tôi",
               "Đi muộn bị phạt thế nào?"]
SUGGEST_STAFF = ["Tổng hợp công hôm nay", "Có đơn nào chờ duyệt?", "Tổng hợp công tháng này",
                 "Bảng lương tháng này"]


def money(v: float) -> str:
    return f"{int(round(v)):,}".replace(",", ".") + " đ"


def month_vi(month: str) -> str:
    y, m = month.split("-")
    return f"{int(m)}/{y}"


class Assistant:
    def __init__(self, db, hr, att, auth, policy_path: str | None = None,
                 today: Callable[[], date] = date.today, intents_path: str | None = None):
        self.db, self.hr, self.att, self.auth, self.today = db, hr, att, auth, today
        data = json.loads(Path(intents_path or HERE / "intents.json").read_text(encoding="utf-8"))
        self.classifier = IntentClassifier({k: v for k, v in data.items() if not k.startswith("_")})
        self.policy = PolicyBase(policy_path or str(HERE.parents[1] / "policy" / "noi-quy.md"))

    # ================================================================ điểm vào
    def chat(self, user: dict, message: str, state: dict | None = None) -> dict:
        text = nfc(message).strip()[:500]
        f = fold(text)
        if not text:
            return self._help(user)
        if re.fullmatch(r"\W*(cam on|thank(s| you)?|ok|oke|okay|duoc roi|tuyet)\W*", f):
            return self._out("Không có gì! Bạn cần gì cứ hỏi mình nhé.", user=user, intent="thanks")

        # Đang soạn đơn dở: câu này có thể là câu trả lời ("thứ 6") hoặc sửa nháp ("đổi sang nghỉ không lương"),
        # trừ khi người dùng huỷ, xin một đơn mới, hoặc hỏi sang việc khác
        if state and state.get("intent") == "leave_draft":
            if re.search(r"\b(huy|thoi|khong can|bo qua|dung lai)\b", f):
                return self._out("Đã huỷ việc soạn đơn.", user=user, intent="cancel")
            fresh = re.search(r"\b(xin nghi|viet don|soan don|lam don|tao don)\b", f)
            edit = (find_dates(f, self.today()) or re.search(r"\btuan (sau|toi)\b", f) or self._leave_type(f)
                    or re.search(r"\b(doi|sua|thay|ly do|li do|vi|de)\b", f))
            if edit and not fresh:
                return self._leave_draft(user, text, f, state.get("slots") or {})

        intent, conf = self.classifier.predict(f)
        intent = self._adjust(intent, conf, f)
        return self._dispatch(user, intent, text, f, conf)

    def _adjust(self, intent: str | None, conf: float, f: str) -> str | None:
        """Vài quy tắc chữa lỗi phân loại hay gặp (bổ sung cho Naive Bayes)."""
        asks_rule = re.search(r"\b(quy dinh|noi quy|chinh sach|co duoc khong|duoc khong|bao lau|the nao|ra sao|"
                              r"lam sao|lam gi|nhu the nao|tinh sao|o dau)\b", f)
        personal = re.search(r"\b(toi|minh|em|cua toi|cua minh)\b", f)
        if intent == "leave_draft" and asks_rule and not find_dates(f, self.today()):
            return "policy"   # "xin nghỉ phải báo trước bao lâu?" là hỏi quy định, không phải xin nghỉ
        if intent in ("my_payslip", "my_attendance") and not personal and (asks_rule or re.search(r"\b(bi tru|bi phat)\b", f)):
            return "policy"   # "lương được tính như thế nào?", "đi trễ bị trừ bao nhiêu tiền?"
        if intent is None or conf < 0.35:
            return "policy"   # không chắc: thử tìm trong nội quy, không thấy thì xin lỗi
        return intent

    def _dispatch(self, user: dict, intent: str | None, text: str, f: str, conf: float) -> dict:
        is_staff = user["role"] in STAFF
        emp_id = user.get("employee_id")
        note = ""
        if intent in TEAM_FALLBACK and not is_staff:
            note = "Phần tổng hợp cả phòng chỉ dành cho trưởng phòng và quản trị. Đây là số liệu của riêng bạn:\n\n"
            intent = TEAM_FALLBACK[intent]
        if intent in PERSONAL_TO_TEAM and not emp_id and is_staff:
            intent = PERSONAL_TO_TEAM[intent]  # admin không gắn nhân viên: hỏi "công tháng này" -> cả công ty
        handler = {
            "help": lambda: self._help(user), "policy": lambda: self._policy(user, text),
            "leave_draft": lambda: self._leave_draft(user, text, f, {}),
            "leave_balance": lambda: self._leave_balance(user), "leave_status": lambda: self._leave_status(user),
            "my_attendance": lambda: self._my_attendance(user, f), "my_schedule": lambda: self._my_schedule(user, f),
            "my_payslip": lambda: self._my_payslip(user, f), "team_attendance": lambda: self._team_attendance(user, f),
            "team_pending": lambda: self._team_pending(user), "team_payroll": lambda: self._team_payroll(user, f),
        }.get(intent or "policy", lambda: self._policy(user, text))
        out = handler()
        if note:
            out["reply"] = note + out["reply"]
        out["confidence"] = round(conf, 2)
        return out

    # ================================================================ tiện ích
    def _out(self, reply: str, user: dict, intent: str, cards: list | None = None,
             suggestions: list | None = None, state: dict | None = None) -> dict:
        if suggestions is None:
            if user["role"] not in STAFF:
                suggestions = SUGGEST_EMP
            else:
                suggestions = SUGGEST_STAFF if not user.get("employee_id") else SUGGEST_STAFF[:2] + SUGGEST_EMP[:2]
        return {"intent": intent, "reply": reply, "cards": cards or [], "suggestions": suggestions[:4], "state": state}

    def _need_employee(self, user: dict, intent: str) -> dict | None:
        if user.get("employee_id"):
            return None
        return self._out("Tài khoản này không gắn với nhân viên nào nên không có dữ liệu cá nhân. "
                         "Hãy đăng nhập bằng mã nhân viên (ví dụ NV001).", user, intent)

    def _scope_employees(self, user: dict) -> list[dict]:
        return [e for e in self.db.list_employees() if e["active"] and self.auth.can_see_employee(user, e)]

    def _scope_label(self, user: dict) -> str:
        return f"phòng {user['department']}" if user["role"] == "MANAGER" and user.get("department") else "toàn công ty"

    def _month(self, f: str) -> str:
        t = self.today()
        return parse_month(f, t) or f"{t.year:04d}-{t.month:02d}"

    # ================================================================ trợ giúp
    def _help(self, user: dict) -> dict:
        name = (user.get("employee_name") or user.get("username") or "").split()[-1:] or [""]
        lines = [f"Chào {name[0]}! Mình là trợ lý FaceAttend, chạy ngay trên máy chủ của công ty (không cần Internet).",
                 "Bạn có thể nhờ mình:",
                 "• Viết đơn xin nghỉ: \"viết đơn nghỉ ốm ngày mai\", \"xin nghỉ từ 22/12 đến 24/12 vì về quê\"",
                 "• Xem phép, đơn nghỉ: \"còn bao nhiêu ngày phép?\", \"đơn của tôi duyệt chưa?\"",
                 "• Xem công, ca, lương: \"công tháng này\", \"mai tôi làm ca nào?\", \"lương tháng trước\"",
                 "• Hỏi nội quy: \"đi muộn bị phạt thế nào?\", \"nghỉ ốm cần giấy tờ gì?\""]
        sugg = list(SUGGEST_EMP)
        if user["role"] in STAFF:
            lines.append("• Quản lý: \"tổng hợp công hôm nay\", \"ai đi muộn tháng này?\", \"đơn nào chờ duyệt?\", \"bảng lương tháng 11\"")
            sugg = SUGGEST_STAFF[:2] + SUGGEST_EMP[:2]
        return self._out("\n".join(lines), user, "help", suggestions=sugg)

    # ================================================================ nội quy
    def _policy(self, user: dict, text: str) -> dict:
        ans = self.policy.answer(text)
        if not ans:
            return self._out("Mình chưa tìm thấy nội dung này trong nội quy công ty. Bạn thử hỏi cách khác, "
                             "hoặc liên hệ phòng nhân sự (xem mục \"Liên hệ phòng nhân sự\" trong nội quy).", user, "policy",
                             suggestions=["Đi muộn bị phạt thế nào?", "Quy định nghỉ ốm", "Ngày nào trả lương?",
                                          "Bạn làm được gì?"])
        cards = [{"type": "source", "title": ans["title"], "text": ans["text"]}]
        if ans["also"]:
            cards.append({"type": "source", "title": ans["also"]["title"], "text": ans["also"]["text"]})
        reply = f"Theo nội quy công ty, mục \"{ans['title']}\":\n{ans['text']}"
        return self._out(reply, user, "policy", cards)

    # ================================================================ đơn xin nghỉ
    @staticmethod
    def _leave_type(f: str) -> str | None:
        if re.search(r"\bkhong luong\b", f):
            return "UNPAID"
        family_sick = (re.search(r"\b(con|vo|chong|bo|me|ba|ong|bo me) (toi |minh |em )?(bi )?(om|benh|sot|nam vien)\b", f)
                       or re.search(r"\b(dua|cho|cham|trong|cham soc) (con|vo|chong|bo|me|ba|ong|bo me)\b", f))
        if not family_sick and re.search(r"\b(om|benh|sot|kham|cam cum|dau bung|nhap vien|nam vien|dieu tri)\b", f):
            return "SICK"   # người thân ốm -> không phải nghỉ ốm của bản thân, để mặc định phép năm
        if re.search(r"\b(viec rieng|viec gia dinh|viec nha|viec ca nhan)\b", f):
            return "PERSONAL"
        if re.search(r"\bphep( nam)?\b", f) and re.search(r"\b(doi|chuyen|sang)\b", f) or re.search(r"\bphep nam\b", f):
            return "ANNUAL"
        return None

    @staticmethod
    def _reason(text: str, f: str) -> str | None:
        m = re.search(r"\b(ly do la|li do la|ly do|li do|boi vi|tai vi|vi|do|de)\b\s*:?\s*", f)
        if not m:
            return None
        r = text[m.end():].strip(" .,!?:;")
        r = re.sub(r"\s+", " ", r)
        if len(r) < 3:
            return None
        return r[0].upper() + r[1:]

    def _leave_draft(self, user: dict, text: str, f: str, slots: dict) -> dict:
        need = self._need_employee(user, "leave_draft")
        if need:
            return need
        today = self.today()
        only_reason = re.search(r"\b(ly do|li do)\b", f) and slots  # "sửa lý do là đưa mẹ đi khám": không đổi loại nghỉ
        ltype = (None if only_reason else self._leave_type(f)) or slots.get("type")
        reason = self._reason(text, f) or slots.get("reason")
        rng = parse_date_range(f, today)
        if not rng and slots.get("day_from"):  # sửa nháp: giữ ngày cũ
            rng = date.fromisoformat(slots["day_from"]), date.fromisoformat(slots["day_to"])
        if not rng:
            state = {"intent": "leave_draft", "slots": {"type": ltype, "reason": reason}}
            return self._out("Bạn muốn nghỉ ngày nào? Ví dụ: \"ngày mai\", \"thứ 6\", \"từ 22/12 đến 24/12\" "
                             "hoặc \"2 ngày từ thứ 2 tuần sau\". Gõ \"huỷ\" nếu không xin nghỉ nữa.", user, "leave_draft",
                             suggestions=["Ngày mai", "Thứ 6 tuần này", "Cả tuần sau", "Huỷ"], state=state)
        d1, d2 = rng
        ltype = ltype or "ANNUAL"
        reason = reason or DEFAULT_REASON[ltype]
        days = working_days(d1, d2)
        emp = self.db.get_employee(user["employee_id"])
        warnings, can_submit = [], True
        if days == 0:
            warnings.append("Khoảng ngày này toàn thứ 7, Chủ nhật: không cần xin nghỉ.")
            can_submit = False
        if d1 < today:
            warnings.append("Ngày bắt đầu đã qua: đơn sẽ là đơn bổ sung, trưởng phòng có thể không duyệt.")
        if re.search(r"\b(sang|chieu|nua ngay)\b", f):
            warnings.append("Hệ thống tính nghỉ theo cả ngày; nghỉ nửa ngày hãy ghi rõ trong lý do và báo trưởng phòng.")
        if self.db.row("SELECT id FROM leave_requests WHERE employee_id=? AND status IN ('PENDING','APPROVED') "
                       "AND day_from<=? AND day_to>=?", (emp["id"], d2.isoformat(), d1.isoformat())):
            warnings.append("Bạn đã có đơn nghỉ trùng khoảng ngày này: gửi sẽ bị từ chối.")
            can_submit = False
        if ltype == "ANNUAL" and days:
            b = self.hr.balance(emp["id"], d1.year)
            left = b["remaining"] - b["pending"]
            if left < days:
                warnings.append(f"Không đủ phép năm: còn {left:g} ngày (đã trừ đơn chờ duyệt), xin {days} ngày. "
                                "Hãy đổi sang nghỉ không lương hoặc giảm số ngày.")
                can_submit = False
        if days and d1 >= today:
            notice = working_days(today + timedelta(days=1), d1 - timedelta(days=1)) if d1 > today else 0
            need_notice = 3 if days >= 3 else 1
            if ltype != "SICK" and notice < need_notice:
                warnings.append(f"Nội quy yêu cầu gửi đơn trước ít nhất {need_notice} ngày làm việc "
                                f"(nghỉ {'từ 3 ngày' if days >= 3 else '1–2 ngày'}); đơn này gửi muộn, nên báo trưởng phòng thêm.")
        letter = self._letter(emp, ltype, d1, d2, days, reason, today)
        card = {"type": "leave_draft", "leave_type": ltype, "leave_type_label": LEAVE_TYPES[ltype],
                "day_from": d1.isoformat(), "day_to": d2.isoformat(), "days": days, "reason": reason,
                "paid": ltype in PAID_LEAVE, "letter": letter, "warnings": warnings, "can_submit": can_submit}
        span = fmt_date(d1) if d1 == d2 else f"{fmt_date(d1)} đến {fmt_date(d2)}"
        reply = (f"Mình đã soạn đơn xin nghỉ {LEAVE_TYPES[ltype].lower()} {days} ngày làm việc ({span}). "
                 + ("Bạn đọc lại rồi bấm \"Gửi đơn\" để gửi trưởng phòng duyệt." if can_submit
                    else "Đơn này chưa gửi được, xem phần lưu ý bên dưới."))
        state = {"intent": "leave_draft", "slots": {"type": ltype, "reason": reason,
                                                    "day_from": d1.isoformat(), "day_to": d2.isoformat()}}
        other = "Đổi sang nghỉ không lương" if ltype != "UNPAID" else "Đổi sang nghỉ phép năm"
        return self._out(reply, user, "leave_draft", [card], state=state,
                         suggestions=[other, "Còn bao nhiêu ngày phép?", "Quy định xin nghỉ"])

    @staticmethod
    def _letter(emp: dict, ltype: str, d1: date, d2: date, days: int, reason: str, today: date) -> str:
        dept = emp.get("department") or "…"
        span = (f"ngày {fmt_date(d1)}" if d1 == d2 else f"từ ngày {fmt_date(d1)} đến hết ngày {fmt_date(d2)}")
        pay = "có hưởng lương" if ltype in PAID_LEAVE else "không hưởng lương"
        phone = emp.get("phone") or "…………"
        return "\n".join([
            "CỘNG HOÀ XÃ HỘI CHỦ NGHĨA VIỆT NAM", "Độc lập – Tự do – Hạnh phúc", "",
            "ĐƠN XIN NGHỈ PHÉP", "",
            f"Kính gửi: Trưởng phòng {dept} và Phòng Nhân sự", "",
            f"Tôi tên là: {emp['name']}        Mã nhân viên: {emp['code']}",
            f"Phòng ban: {dept}        Chức vụ: {emp.get('position') or '…'}", "",
            f"Nay tôi làm đơn này xin được nghỉ {LEAVE_TYPES[ltype].lower()} ({pay}) {days} ngày làm việc, {span}.",
            f"Lý do: {reason}.", "",
            "Tôi đã sắp xếp, bàn giao công việc trong thời gian nghỉ và vẫn giữ liên lạc qua số điện thoại "
            f"{phone} khi cần.",
            "Kính mong Trưởng phòng xem xét, chấp thuận.", "",
            f"Ngày {today.day:02d} tháng {today.month:02d} năm {today.year}",
            "Người làm đơn", emp["name"]])

    # ================================================================ phép & đơn
    def _leave_balance(self, user: dict) -> dict:
        need = self._need_employee(user, "leave_balance")
        if need:
            return need
        b = self.hr.balance(user["employee_id"], self.today().year)
        can = b["remaining"] - b["pending"]
        upcoming = [lv for lv in self.hr.list_leaves(employee_id=user["employee_id"])
                    if lv["status"] in ("PENDING", "APPROVED") and lv["day_to"] >= self.today().isoformat()]
        lines = [f"Năm {b['year']} bạn có {b['quota']:g} ngày phép năm: đã dùng {b['used']:g}, "
                 f"đang chờ duyệt {b['pending']:g}, còn lại {b['remaining']:g} ngày.",
                 f"Bạn có thể xin thêm tối đa {can:g} ngày phép năm."]
        if upcoming:
            lines.append("Lịch nghỉ sắp tới: " + "; ".join(
                f"{fmt_date(lv['day_from'])}–{fmt_date(lv['day_to'])} ({STATUS_VI[lv['status']].lower()})" for lv in upcoming[:3]))
        lines.append("Nghỉ ốm, việc riêng và không lương không trừ vào phép năm.")
        return self._out("\n".join(lines), user, "leave_balance",
                         suggestions=["Viết đơn xin nghỉ ngày mai", "Đơn của tôi duyệt chưa?", "Quy định nghỉ phép năm"])

    def _leave_status(self, user: dict) -> dict:
        need = self._need_employee(user, "leave_status")
        if need:
            return need
        items = self.hr.list_leaves(employee_id=user["employee_id"])[:6]
        if not items:
            return self._out("Bạn chưa gửi đơn nghỉ nào.", user, "leave_status",
                             suggestions=["Viết đơn xin nghỉ ngày mai", "Còn bao nhiêu ngày phép?"])
        rows = [[LEAVE_TYPES.get(lv["type"], lv["type"]), fmt_date(lv["day_from"]), fmt_date(lv["day_to"]),
                 f"{lv['days']:g}", STATUS_VI.get(lv["status"], lv["status"]) + (f" ({lv['note']})" if lv.get("note") else "")]
                for lv in items]
        pending = sum(1 for lv in items if lv["status"] == "PENDING")
        reply = f"Bạn có {len(items)} đơn gần nhất, {pending} đơn đang chờ duyệt."
        return self._out(reply, user, "leave_status",
                         [{"type": "table", "title": "Đơn nghỉ của tôi", "columns": ["Loại", "Từ", "Đến", "Ngày", "Trạng thái"],
                           "rows": rows}])

    # ================================================================ công, ca, lương cá nhân
    def _monthly_rows(self, month: str, emp_ids: set[int] | None) -> list[dict]:
        d1, d2 = month_range(month)
        out = []
        for r in self.att.monthly_report(month):
            if emp_ids is not None and r["employee_id"] not in emp_ids:
                continue
            r["leave_days"] = len(self.hr.leave_days_in(r["employee_id"], d1, d2))
            out.append(r)
        return out

    def _my_attendance(self, user: dict, f: str) -> dict:
        need = self._need_employee(user, "my_attendance")
        if need:
            return need
        month = self._month(f)
        rows = self._monthly_rows(month, {user["employee_id"]})
        r = rows[0] if rows else {"days_present": 0, "late_count": 0, "late_minutes": 0, "early_leave_count": 0, "leave_days": 0}
        lines = [f"Tháng {month_vi(month)}: {r['days_present']} ngày có mặt, đi muộn {r['late_count']} lần "
                 f"({r['late_minutes']} phút), về sớm {r['early_leave_count']} lần, nghỉ có đơn {r['leave_days']} ngày."]
        today = self.today()
        if month == today.strftime("%Y-%m"):
            recs = sorted(self.db.list_attendance(today.isoformat(), today.isoformat(), user["employee_id"], 50),
                          key=lambda x: x["ts"])
            ins = [x for x in recs if x["kind"] == "IN"]
            outs = [x for x in recs if x["kind"] == "OUT"]
            if ins:
                s = f"Hôm nay bạn vào lúc {ins[0]['ts'][11:16]} ({ATT_STATUS_VI.get(ins[0]['status'], ins[0]['status'])})"
                s += f", ra lúc {outs[-1]['ts'][11:16]}." if outs else ", chưa chấm công ra."
                lines.append(s)
            elif today.weekday() < 5:
                lines.append("Hôm nay bạn chưa chấm công.")
        if r["late_minutes"]:
            lines.append(f"Tiền phạt đi muộn tạm tính: {money(r['late_minutes'] * self.hr.late_penalty)}.")
        return self._out("\n".join(lines), user, "my_attendance",
                         suggestions=["Lương tháng này của tôi", "Lịch ca tuần này", "Đi muộn bị phạt thế nào?"])

    def _my_schedule(self, user: dict, f: str) -> dict:
        need = self._need_employee(user, "my_schedule")
        if need:
            return need
        today = self.today()
        ds = [d for _, d in find_dates(f, today)]
        start, days = (ds[0], 1) if ds else (today, 7)
        if not ds and re.search(r"\btuan (sau|toi)\b", f):
            start, days = today - timedelta(days=today.weekday()) + timedelta(days=7), 7
        sch = self.hr.schedule(start.isoformat(), days, [user["employee_id"]])[0]["days"]

        def label(d: dict) -> str:
            if d["leave"]:
                return "Nghỉ (" + LEAVE_TYPES.get(d["leave"], d["leave"]).lower() + ")"
            return "Nghỉ cuối tuần" if d["weekend"] else d["shift"] + (" (đã đổi ca)" if d["override"] else "")
        if days == 1:
            d = sch[0]
            return self._out(f"Ngày {fmt_date(d['day'])}: {label(d)}.", user, "my_schedule",
                             suggestions=["Lịch ca tuần này", "Viết đơn xin nghỉ ngày mai"])
        rows = [[["T2", "T3", "T4", "T5", "T6", "T7", "CN"][date.fromisoformat(d["day"]).weekday()],
                 fmt_date(d["day"])[:5], label(d)] for d in sch]
        return self._out(f"Lịch ca 7 ngày từ {fmt_date(start)}:", user, "my_schedule",
                         [{"type": "table", "title": "Lịch ca của tôi", "columns": ["Thứ", "Ngày", "Ca"], "rows": rows}])

    def _my_payslip(self, user: dict, f: str) -> dict:
        need = self._need_employee(user, "my_payslip")
        if need:
            return need
        month = self._month(f)
        rows = self.hr.payroll(month, today=self.today(), employee_id=user["employee_id"])
        if not rows:
            return self._out("Không có dữ liệu lương.", user, "my_payslip")
        r = rows[0]
        partial = month == self.today().strftime("%Y-%m")
        lines = [f"Lương tháng {month_vi(month)}{' (tạm tính đến hôm nay)' if partial else ''}: {money(r['net_salary'])}."]
        table = [["Lương cơ bản", money(r["base_salary"])],
                 ["Ngày công chuẩn", str(r["standard_days"])],
                 ["Ngày có mặt", str(r["days_present"])],
                 ["Phép có lương", str(r["paid_leave"])],
                 ["Nghỉ không lương / vắng", f"{r['unpaid_leave']} / {r['absent']}"],
                 ["Phụ cấp", money(r["allowance"])],
                 [f"Phạt đi muộn ({r['late_minutes']} phút)", "−" + money(r["late_penalty"])],
                 ["Thực lĩnh", money(r["net_salary"])]]
        return self._out("\n".join(lines), user, "my_payslip",
                         [{"type": "table", "title": f"Phiếu lương {month_vi(month)}", "columns": ["Khoản", "Số tiền"], "rows": table}],
                         suggestions=["Công tháng này của tôi", "Lương tháng trước", "Ngày nào trả lương?"])

    # ================================================================ quản lý
    def _team_attendance(self, user: dict, f: str) -> dict:
        emps = self._scope_employees(user)
        ids = {e["id"] for e in emps}
        scope = self._scope_label(user)
        wants_month = re.search(r"\bthang\b", f) and not find_dates(f, self.today())
        if wants_month:
            month = self._month(f)
            rows = sorted(self._monthly_rows(month, ids), key=lambda r: (-r["late_minutes"], r["code"]))
            table = [[r["code"], r["name"], r["days_present"], r["late_count"], r["late_minutes"],
                      r["early_leave_count"], r["leave_days"]] for r in rows]
            worst = rows[0] if rows and rows[0]["late_minutes"] else None
            reply = (f"Tổng hợp công tháng {month_vi(month)} ({scope}, {len(rows)} người): tổng {sum(r['days_present'] for r in rows)} "
                     f"ngày công, {sum(r['late_count'] for r in rows)} lượt đi muộn.")
            if worst:
                reply += f" Đi muộn nhiều nhất: {worst['name']} ({worst['late_minutes']} phút)."
            return self._out(reply, user, "team_attendance",
                             [{"type": "table", "title": f"Công tháng {month_vi(month)}",
                               "columns": ["Mã", "Họ tên", "Ngày công", "Lần muộn", "Phút muộn", "Về sớm", "Nghỉ phép"],
                               "rows": table}], suggestions=["Tổng hợp công hôm nay", "Bảng lương tháng này", "Có đơn nào chờ duyệt?"])
        ds = [d for _, d in find_dates(f, self.today())]
        day = (ds[0] if ds else self.today()).isoformat()
        recs = self.db.list_attendance(day, day, None, 100000)
        ins = {}
        for r in sorted(recs, key=lambda x: x["ts"]):
            if r["kind"] == "IN" and r["employee_id"] in ids:
                ins.setdefault(r["employee_id"], r)
        rows, late, absent, leave = [], [], [], []
        for e in sorted(emps, key=lambda e: e["code"]):
            r = ins.get(e["id"])
            lv = self.hr.leave_on(e["id"], day)
            if r:
                st = ATT_STATUS_VI.get(r["status"], r["status"]) + (f" {r['minutes_off']} phút" if r["status"] == "LATE" else "")
                rows.append([e["code"], e["name"], r["ts"][11:16], st])
                if r["status"] == "LATE":
                    late.append(f"{e['name']} ({r['minutes_off']} phút)")
            elif lv:
                rows.append([e["code"], e["name"], "–", "Nghỉ phép"])
                leave.append(e["name"])
            else:
                rows.append([e["code"], e["name"], "–", "Chưa chấm công"])
                absent.append(e["name"])
        lines = [f"Ngày {fmt_date(day)} ({scope}): {len(ins)}/{len(emps)} người đã chấm công vào, "
                 f"{len(late)} đi muộn, {len(leave)} nghỉ phép, {len(absent)} chưa chấm công."]
        if late:
            lines.append("Đi muộn: " + ", ".join(late) + ".")
        if absent:
            lines.append("Chưa chấm công: " + ", ".join(absent) + ".")
        return self._out("\n".join(lines), user, "team_attendance",
                         [{"type": "table", "title": f"Chấm công {fmt_date(day)}", "columns": ["Mã", "Họ tên", "Giờ vào", "Trạng thái"],
                           "rows": rows}], suggestions=["Tổng hợp công tháng này", "Có đơn nào chờ duyệt?", "Bảng lương tháng này"])

    def _team_pending(self, user: dict) -> dict:
        dept = user.get("department") if user["role"] == "MANAGER" else None
        items = [lv for lv in self.hr.list_leaves(status="PENDING", department=dept)
                 if lv["employee_id"] != user.get("employee_id")]
        if not items:
            return self._out(f"Không có đơn nghỉ nào đang chờ duyệt ({self._scope_label(user)}).", user, "team_pending")
        rows = [[lv["code"], lv["name"], LEAVE_TYPES.get(lv["type"], lv["type"]), fmt_date(lv["day_from"]),
                 fmt_date(lv["day_to"]), f"{lv['days']:g}", lv.get("reason") or ""] for lv in items]
        return self._out(f"Có {len(items)} đơn đang chờ bạn duyệt. Duyệt hoặc từ chối ở mục \"Nghỉ phép\" trên web "
                         "hoặc tab \"Duyệt nghỉ phép\" trên phần mềm desktop.", user, "team_pending",
                         [{"type": "table", "title": "Đơn chờ duyệt",
                           "columns": ["Mã", "Họ tên", "Loại", "Từ", "Đến", "Ngày", "Lý do"], "rows": rows}],
                         suggestions=["Tổng hợp công hôm nay", "Bảng lương tháng này"])

    def _team_payroll(self, user: dict, f: str) -> dict:
        month = self._month(f)
        dept = user.get("department") if user["role"] == "MANAGER" else None
        rows = self.hr.payroll(month, today=self.today(), department=dept)
        rows = [r for r in rows if self.auth.can_see_employee(user, {"id": r["employee_id"], "department": r["department"]})]
        total = sum(r["net_salary"] for r in rows)
        fines = sorted((r for r in rows if r["late_penalty"]), key=lambda r: -r["late_penalty"])
        table = [[r["code"], r["name"], r["days_present"], r["paid_leave"], r["late_minutes"], money(r["late_penalty"]),
                  money(r["net_salary"])] for r in rows]
        reply = f"Bảng lương tháng {month_vi(month)} ({self._scope_label(user)}, {len(rows)} người): tổng thực lĩnh {money(total)}."
        if fines:
            reply += f" Bị phạt đi muộn nhiều nhất: {fines[0]['name']} ({money(fines[0]['late_penalty'])})."
        if month == self.today().strftime("%Y-%m"):
            reply += " Tháng đang chạy nên số liệu là tạm tính."
        return self._out(reply, user, "team_payroll",
                         [{"type": "table", "title": f"Bảng lương {month_vi(month)}",
                           "columns": ["Mã", "Họ tên", "Ngày công", "Phép có lương", "Phút muộn", "Phạt", "Thực lĩnh"],
                           "rows": table}], suggestions=["Tổng hợp công tháng này", "Lương tháng trước", "Có đơn nào chờ duyệt?"])
