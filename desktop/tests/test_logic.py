"""Unit test logic Desktop (không cần GUI/camera)."""
from faceattend_desktop.logic import Throttle, employee_row, format_result, scale_to_fit, validate_employee


class Clock:
    t = 0.0
    def __call__(self): return self.t


def test_throttle_interval_and_busy():
    c = Clock(); th = Throttle(1.5, clock=c)
    assert th.ready()
    th.start(); assert not th.ready()          # đang bận
    th.done(); c.t = 1.0; assert not th.ready()  # chưa đủ 1.5s
    c.t = 1.6; assert th.ready()


def test_format_result_cases():
    assert format_result(None)[1] == "err"
    assert format_result({"reason": "no_face"}) == ("Không thấy khuôn mặt", "warn")
    assert "0.21" in format_result({"recognized": False, "score": 0.21})[0]
    res = {"recognized": True, "score": 0.7, "employee": {"name": "An"},
           "attendance": {"kind": "IN", "ts": "2026-12-14T08:25:00", "status": "LATE", "minutes_off": 25}}
    msg, tone = format_result(res)
    assert msg == "An – VÀO 08:25 · Đi muộn 25 phút" and tone == "warn"
    res["attendance"]["duplicate"] = True
    assert format_result(res)[1] == "info"


def test_employee_row():
    assert employee_row({"code": "A", "name": "B", "faces": 2, "active": 0}) == ("A", "B", "", "", 2, "Nghỉ")


def test_validate_employee():
    assert validate_employee({"code": "A", "name": "B"}) == {}
    assert set(validate_employee({"code": "", "name": "", "email": "x@y"})) == {"code", "name", "email"}


def test_scale_to_fit():
    assert scale_to_fit(640, 480, 320, 320) == (320, 240)
    assert scale_to_fit(0, 0, 100, 50) == (100, 50)


def test_money_and_rows():
    from faceattend_desktop.logic import access_row, leave_row, money, payroll_row
    assert money(12500000) == "12.500.000" and money(-20000) == "-20.000" and money(None) == "0"
    lv = {"code": "NV1", "name": "An", "type": "SICK", "day_from": "2026-12-14", "day_to": "2026-12-14",
          "days": 1, "reason": "Sốt", "status": "PENDING"}
    assert leave_row(lv)[2] == "Ốm" and leave_row(lv)[-1] == "Chờ duyệt"
    p = {"code": "NV1", "name": "An", "days_present": 20, "paid_leave": 1, "absent": 0, "late_minutes": 5,
         "base_salary": 23000000, "allowance": 0, "late_penalty": 5000, "net_salary": 21995000}
    assert payroll_row(p)[-2:] == ("-5.000", "21.995.000")
    a = {"ts": "2026-12-14T08:00:01", "zone": "Cửa chính", "name": None, "uid": "AA:BB", "method": "RFID",
         "result": "FORCED", "reason": ""}
    assert access_row(a)[0] == "2026-12-14 08:00:01" and access_row(a)[2] == "?" and access_row(a)[5] == "CẠY CỬA"


def test_login_error_by_role():
    from faceattend_desktop.logic import login_error
    assert login_error(None)
    assert login_error({"role": "EMPLOYEE"}).startswith("Tài khoản nhân viên")
    assert login_error({"role": "MANAGER"}) == "" and login_error({"role": "ADMIN"}) == ""


# ------------------------------------------------------------------ trợ lý AI
DRAFT = {"type": "leave_draft", "leave_type": "SICK", "leave_type_label": "Ốm", "day_from": "2026-12-16",
         "day_to": "2026-12-16", "days": 1, "reason": "Bị sốt", "letter": "ĐƠN XIN NGHỈ PHÉP\nNguyễn Văn An",
         "warnings": ["Gửi muộn"], "can_submit": True}


def test_table_text_aligns_and_truncates():
    from faceattend_desktop.logic import table_text
    t = table_text(["Mã", "Họ tên"], [["NV001", "Nguyễn Văn An"], ["NV2", "x" * 40]], max_width=20)
    lines = t.split("\n")
    assert lines[0].startswith("Mã     Họ tên") and lines[1].startswith("-----")
    assert lines[3].endswith("…") and len(lines[3].split("  ")[-1]) == 20


def test_assistant_text_and_draft_helpers():
    from faceattend_desktop.logic import assistant_text, last_draft, leave_request_from_card
    res = {"intent": "leave_draft", "reply": "Đã soạn đơn", "cards": [DRAFT]}
    txt = assistant_text(res)
    assert txt.startswith("Đã soạn đơn") and "! Gửi muộn" in txt and "Nguyễn Văn An" in txt
    assert last_draft(res) is DRAFT and last_draft({"cards": []}) is None
    assert leave_request_from_card(DRAFT) == {"type": "SICK", "day_from": "2026-12-16", "day_to": "2026-12-16",
                                              "reason": "Bị sốt"}
    pol = {"intent": "policy", "reply": "Theo nội quy…", "cards": [{"type": "source", "title": "A", "text": "a"},
                                                                  {"type": "source", "title": "B", "text": "b"}]}
    out = assistant_text(pol)
    assert "[Nội quy · A]" not in out and "[Nội quy · B]" in out
    tab = {"reply": "x", "cards": [{"type": "table", "title": "Công", "columns": ["Mã"], "rows": [["NV001"]]}]}
    assert "Công\nMã" in assistant_text(tab)
