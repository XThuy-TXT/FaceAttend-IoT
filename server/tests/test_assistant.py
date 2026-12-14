"""Unit test trợ lý AI offline: tiếng Việt -> ngày tháng, ý định, nội quy, phân quyền, soạn đơn nghỉ.

Hôm nay cố định = thứ Hai 14/12/2026 để kết quả đọc ngày không phụ thuộc ngày chạy test.
"""
from datetime import date, datetime

import pytest

from app.assistant import Assistant
from app.assistant.nlp import (IntentClassifier, add_working_days, find_duration, fold, parse_date_range,
                               parse_month, working_days)
from app.attendance import AttendanceService
from app.auth import AuthService
from app.db import Database
from app.hr import HRService

TODAY = date(2026, 12, 14)  # thứ Hai


# ------------------------------------------------------------------ bỏ dấu, ngày tháng
def test_fold_keeps_length_and_removes_accents():
    s = "Xin nghỉ Thứ Sáu vì ĐI KHÁM bệnh"
    assert fold(s) == "xin nghi thu sau vi di kham benh"
    assert len(fold(s)) == len(s)


@pytest.mark.parametrize("text,expect", [
    ("xin nghỉ ngày mai", ("2026-12-15", "2026-12-15")),
    ("nghỉ hôm nay", ("2026-12-14", "2026-12-14")),
    ("nghỉ ngày kia", ("2026-12-16", "2026-12-16")),
    ("nghỉ thứ 6", ("2026-12-18", "2026-12-18")),
    ("nghỉ thứ sáu tuần sau", ("2026-12-25", "2026-12-25")),
    ("nghỉ thứ 2", ("2026-12-21", "2026-12-21")),            # hôm nay là thứ 2 -> thứ 2 tới
    ("từ 22/12 đến 24/12", ("2026-12-22", "2026-12-24")),
    ("từ ngày 28 đến ngày 30", ("2026-12-28", "2026-12-30")),
    ("nghỉ ngày 5/1", ("2027-01-05", "2027-01-05")),          # tháng 12 nói 5/1 -> năm sau
    ("nghỉ 20 tháng 1 năm 2027", ("2027-01-20", "2027-01-20")),
    ("nghỉ 3 ngày từ thứ 2 tuần sau", ("2026-12-21", "2026-12-23")),
    ("nghỉ 2 ngày từ thứ 6", ("2026-12-18", "2026-12-21")),   # qua cuối tuần -> thứ 2
    ("nghỉ cả tuần sau", ("2026-12-21", "2026-12-25")),
    ("từ thứ 4 đến thứ 2", ("2026-12-16", "2026-12-21")),
    ("nghỉ 24/12/2026", ("2026-12-24", "2026-12-24")),
])
def test_parse_date_range(text, expect):
    d1, d2 = parse_date_range(fold(text), TODAY)
    assert (d1.isoformat(), d2.isoformat()) == expect


def test_parse_date_range_none_and_duration():
    assert parse_date_range(fold("viết đơn xin nghỉ"), TODAY) is None
    assert find_duration(fold("nghỉ ba ngày")) == 3
    assert find_duration(fold("nghỉ nửa ngày")) == 0.5


@pytest.mark.parametrize("text,expect", [
    ("công tháng này", "2026-12"), ("lương tháng trước", "2026-11"), ("tháng sau", "2027-01"),
    ("bảng lương tháng 11", "2026-11"), ("tháng 3/2026", "2026-03"), ("lương 10/2026", "2026-10"),
    ("công của tôi", None),
])
def test_parse_month(text, expect):
    assert parse_month(fold(text), TODAY) == expect


def test_working_days_helpers():
    assert working_days(date(2026, 12, 14), date(2026, 12, 20)) == 5
    assert working_days(date(2026, 12, 19), date(2026, 12, 20)) == 0
    assert add_working_days(date(2026, 12, 19), 1) == date(2026, 12, 21)  # thứ 7 -> bắt đầu thứ 2


# ------------------------------------------------------------------ phân loại ý định
HELD_OUT = {  # câu KHÔNG có trong intents.json: đo khả năng hiểu cách nói mới
    "help": ["chào trợ lý", "bạn giúp tôi được những gì?"],
    "leave_draft": ["viết đơn xin nghỉ ốm ngày mai", "Mai mình xin nghỉ nhé vì con ốm",
                    "tôi muốn nghỉ từ 22/12 đến 24/12 để về quê", "soạn giúp đơn nghỉ không lương thứ 5 tuần sau",
                    "xin nghỉ phép 3 ngày từ thứ 2", "cho em nghỉ hôm nay"],
    "leave_balance": ["mình còn mấy ngày phép vậy", "phép năm còn lại của tôi", "năm nay tôi nghỉ hết bao nhiêu phép rồi"],
    "leave_status": ["đơn xin nghỉ của tôi đã được duyệt chưa", "xem các đơn nghỉ tôi gửi"],
    "my_attendance": ["tháng này tôi đi làm mấy ngày", "hôm nay tôi đã chấm công chưa", "tôi đi trễ bao nhiêu lần tháng trước"],
    "my_schedule": ["tuần sau tôi làm ca gì", "ngày mai tôi vào ca mấy giờ", "lịch làm việc của tôi"],
    "my_payslip": ["lương tháng 11 của tôi bao nhiêu", "cho xem phiếu lương tháng này", "tôi bị trừ lương bao nhiêu"],
    "team_attendance": ["tổng hợp công ca hôm nay", "hôm nay có ai đi muộn không", "báo cáo công tháng này của phòng", "ai chưa đến"],
    "team_pending": ["có đơn nào cần tôi duyệt không", "nhân viên nào đang xin nghỉ"],
    "team_payroll": ["bảng lương tháng 11 của phòng", "tổng lương phải trả tháng này"],
    "policy": ["đi trễ bị trừ bao nhiêu tiền", "nghỉ ốm có được hưởng lương không", "quên chấm công phải làm gì",
               "được nghỉ tết mấy ngày", "làm thêm giờ ngày lễ được tính bao nhiêu", "có được mặc dép lê không",
               "mất thẻ ra vào thì sao", "xin nghỉ 3 ngày phải báo trước bao lâu", "bao giờ có lương"],
}


@pytest.fixture(scope="module")
def env_factory():
    def make():
        db = Database(":memory:")
        db.create_employee({"code": "NV001", "name": "Nguyễn Văn An", "department": "Kỹ thuật", "position": "Kỹ sư",
                            "phone": "0901234567", "base_salary": 22_000_000, "allowance": 1_000_000})
        db.create_employee({"code": "NV002", "name": "Trần Thị Bình", "department": "Kỹ thuật", "base_salary": 15_000_000})
        db.create_employee({"code": "NV003", "name": "Lê Văn Cường", "department": "Kinh doanh", "base_salary": 12_000_000})
        hr = HRService(db, (480, 1020, 10))
        hr.ensure_default_shifts()
        att = AttendanceService(db, 480, 1020, 10, 60, shift_resolver=hr.shift_for, leave_resolver=hr.leave_on)
        auth = AuthService(db, b"k" * 32)
        auth.ensure_admin()
        for e in db.list_employees():
            auth.ensure_employee_account(e)
        auth.set_role(2, "MANAGER")  # Bình trưởng phòng Kỹ thuật
        bot = Assistant(db, hr, att, auth, today=lambda: TODAY)
        users = {u: auth.login(u, "123456" if u != "admin" else "admin123")["user"]
                 for u in ("NV001", "NV002", "NV003", "admin")}
        return db, hr, att, bot, users
    return make


@pytest.fixture
def env(env_factory):
    return env_factory()


def test_classifier_understands_new_phrasings(env):
    _, _, _, bot, _ = env
    total = ok = 0
    wrong = []
    for intent, sents in HELD_OUT.items():
        for s in sents:
            got = bot._adjust(*bot.classifier.predict(fold(s)), fold(s))
            total += 1
            ok += got == intent
            if got != intent:
                wrong.append((s, intent, got))
    assert ok / total >= 0.9, wrong


def test_classifier_no_known_words():
    c = IntentClassifier({"a": ["xin chao"], "b": ["tam biet"]})
    assert c.predict(fold("qwerty zzz")) == (None, 0.0)


def test_intents_json_is_balanced_enough(env):
    _, _, _, bot, _ = env
    sizes = {i: len(c) for i, c in bot.classifier.counts.items()}
    assert len(sizes) == 11 and min(sizes.values()) > 0


# ------------------------------------------------------------------ nội quy
@pytest.mark.parametrize("q,title", [
    ("đi muộn bị phạt bao nhiêu", "Đi muộn, về sớm và mức phạt"),
    ("nghỉ ốm cần giấy tờ gì", "Nghỉ ốm"),
    ("ngày nào trả lương", "Tiền lương và ngày trả lương"),
    ("quên chấm công thì làm sao", "Quên chấm công hoặc máy không nhận ra mặt"),
    ("tết được nghỉ mấy ngày", "Nghỉ lễ, Tết"),
    ("mất thẻ thì làm gì", "Ra vào khu vực hạn chế và thẻ RFID"),
    ("làm thêm giờ tính thế nào", "Làm thêm giờ"),
    ("xin nghỉ phải báo trước bao lâu", "Thủ tục xin nghỉ"),
    ("phép năm có được chuyển sang năm sau không", "Nghỉ phép năm"),
])
def test_policy_finds_right_section(env, q, title):
    _, _, _, bot, users = env
    out = bot.chat(users["NV001"], q)
    assert out["intent"] == "policy"
    assert out["cards"][0]["title"] == title, out["reply"][:120]


def test_policy_unknown_question_says_not_found(env):
    _, _, _, bot, users = env
    out = bot.chat(users["NV001"], "công ty có bể bơi không")
    assert out["intent"] == "policy" and not out["cards"] and "chưa tìm thấy" in out["reply"]


def test_policy_reloads_when_file_changes(tmp_path, env):
    db, hr, att, _, users = env
    p = tmp_path / "nq.md"
    p.write_text("## Gửi xe\nNhân viên gửi xe ở tầng hầm B1, miễn phí.\n", encoding="utf-8")
    bot = Assistant(db, hr, att, None, policy_path=str(p), today=lambda: TODAY)
    assert "tầng hầm B1" in bot.chat(users["NV001"], "gửi xe ở đâu")["reply"]
    import os
    p.write_text("## Gửi xe\nNhân viên gửi xe ở bãi ngoài trời, 5.000 đồng/lượt.\n", encoding="utf-8")
    os.utime(p, (1, 2_000_000_000))  # đổi mtime chắc chắn
    assert "bãi ngoài trời" in bot.chat(users["NV001"], "gửi xe ở đâu")["reply"]


# ------------------------------------------------------------------ soạn đơn nghỉ
def test_leave_draft_full_sentence(env):
    _, _, _, bot, users = env
    out = bot.chat(users["NV001"], "Viết giúp tôi đơn xin nghỉ ốm ngày mai vì bị sốt cao")
    assert out["intent"] == "leave_draft"
    card = out["cards"][0]
    assert card["type"] == "leave_draft" and card["leave_type"] == "SICK"
    assert (card["day_from"], card["day_to"], card["days"]) == ("2026-12-15", "2026-12-15", 1)
    assert card["reason"] == "Bị sốt cao" and card["can_submit"] and card["paid"]
    assert "Nguyễn Văn An" in card["letter"] and "NV001" in card["letter"] and "15/12/2026" in card["letter"]
    assert "0901234567" in card["letter"] and "Kỹ thuật" in card["letter"]


@pytest.mark.parametrize("text,ltype", [
    ("xin nghỉ ngày mai vì bị sốt", "SICK"),
    ("mai mình xin nghỉ vì con ốm", "ANNUAL"),          # người thân ốm: không phải nghỉ ốm bản thân
    ("xin nghỉ ngày mai để về quê", "ANNUAL"),           # mặc định phép năm (có lương)
    ("xin nghỉ việc riêng ngày mai", "PERSONAL"),
    ("xin nghỉ không lương ngày mai", "UNPAID"),
])
def test_leave_type_detection(env, text, ltype):
    _, _, _, bot, users = env
    assert bot.chat(users["NV001"], text)["cards"][0]["leave_type"] == ltype


def test_rule_question_without_pronoun_goes_to_policy(env):
    _, _, _, bot, users = env
    assert bot.chat(users["NV001"], "đi trễ bị trừ bao nhiêu tiền")["intent"] == "policy"
    assert bot.chat(users["NV001"], "tôi bị trừ lương bao nhiêu")["intent"] == "my_payslip"


def test_leave_draft_does_not_write_to_database(env):
    db, _, _, bot, users = env
    bot.chat(users["NV001"], "xin nghỉ phép thứ 6 tuần sau vì về quê")
    assert db.rows("SELECT * FROM leave_requests") == []


def test_leave_draft_asks_for_dates_then_continues(env):
    _, _, _, bot, users = env
    out = bot.chat(users["NV001"], "viết đơn xin nghỉ việc riêng vì đám cưới em gái")
    assert out["state"]["intent"] == "leave_draft" and not out["cards"]
    out2 = bot.chat(users["NV001"], "từ 24/12 đến 25/12", out["state"])
    card = out2["cards"][0]
    assert card["leave_type"] == "PERSONAL" and card["days"] == 2 and not card["paid"]
    assert card["reason"] == "Đám cưới em gái"
    out3 = bot.chat(users["NV001"], "huỷ", out["state"])
    assert out3["intent"] == "cancel"


def test_leave_draft_can_be_edited_by_follow_up(env):
    _, _, _, bot, users = env
    out = bot.chat(users["NV001"], "xin nghỉ phép thứ 6 vì về quê")
    assert out["state"]["slots"]["day_from"] == "2026-12-18"
    out2 = bot.chat(users["NV001"], "Đổi sang nghỉ không lương", out["state"])
    c = out2["cards"][0]
    assert (c["leave_type"], c["day_from"], c["reason"]) == ("UNPAID", "2026-12-18", "Về quê")
    out3 = bot.chat(users["NV001"], "sửa lý do là đưa mẹ đi khám", out2["state"])
    assert out3["cards"][0]["reason"] == "Đưa mẹ đi khám" and out3["cards"][0]["leave_type"] == "UNPAID"
    out4 = bot.chat(users["NV001"], "đổi sang thứ 2 tuần sau", out3["state"])
    assert out4["cards"][0]["day_from"] == "2026-12-21"
    # câu hỏi khác giữa chừng không bị hiểu nhầm là sửa đơn
    assert bot.chat(users["NV001"], "còn bao nhiêu ngày phép?", out4["state"])["intent"] == "leave_balance"
    # xin một đơn mới hẳn: không mang lý do cũ sang
    fresh = bot.chat(users["NV001"], "xin nghỉ ngày 28/12", out4["state"])["cards"][0]
    assert fresh["reason"] == "Giải quyết việc cá nhân" and fresh["leave_type"] == "ANNUAL"


def test_leave_draft_warnings(env):
    db, hr, _, bot, users = env
    # cuối tuần
    card = bot.chat(users["NV001"], "xin nghỉ ngày 19/12 và 20/12")["cards"][0]
    assert card["days"] == 0 and not card["can_submit"]
    # không đủ phép năm (12 ngày)
    card = bot.chat(users["NV001"], "xin nghỉ phép năm từ 21/12 đến 15/1")["cards"][0]
    assert not card["can_submit"] and any("Không đủ phép" in w for w in card["warnings"])
    # trùng đơn đã có
    hr.create_leave(1, "ANNUAL", "2026-12-28", "2026-12-28")
    card = bot.chat(users["NV001"], "xin nghỉ ngày 28/12")["cards"][0]
    assert not card["can_submit"] and any("trùng" in w for w in card["warnings"])
    # báo muộn so với nội quy (nghỉ 3 ngày mà bắt đầu ngày mai)
    card = bot.chat(users["NV001"], "xin nghỉ 3 ngày từ ngày mai")["cards"][0]
    assert card["can_submit"] and any("trước ít nhất 3 ngày" in w for w in card["warnings"])


def test_leave_draft_then_submit_through_api_rules(env):
    _, hr, _, bot, users = env
    card = bot.chat(users["NV001"], "xin nghỉ phép từ 22/12 đến 23/12")["cards"][0]
    lv = hr.create_leave(1, card["leave_type"], card["day_from"], card["day_to"], card["reason"])  # việc client làm
    assert lv["days"] == 2 and lv["status"] == "PENDING"


def test_admin_without_employee_cannot_draft(env):
    _, _, _, bot, users = env
    out = bot.chat(users["admin"], "viết đơn xin nghỉ ngày mai")
    assert "không gắn với nhân viên" in out["reply"] and not out["cards"]


# ------------------------------------------------------------------ dữ liệu cá nhân
def test_leave_balance_and_status(env):
    _, hr, _, bot, users = env
    hr.create_leave(1, "ANNUAL", "2026-12-21", "2026-12-22", "về quê")
    out = bot.chat(users["NV001"], "tôi còn bao nhiêu ngày phép?")
    assert out["intent"] == "leave_balance"
    assert "12 ngày phép năm" in out["reply"] and "chờ duyệt 2" in out["reply"] and "tối đa 10" in out["reply"]
    out = bot.chat(users["NV001"], "đơn nghỉ của tôi được duyệt chưa")
    assert out["intent"] == "leave_status" and out["cards"][0]["rows"][0][-1] == "Chờ duyệt"


def test_my_attendance_today_and_month(env):
    _, _, att, bot, users = env
    att.record(1, datetime(2026, 12, 14, 8, 25))
    out = bot.chat(users["NV001"], "hôm nay tôi chấm công chưa")
    assert out["intent"] == "my_attendance"
    assert "vào lúc 08:25 (đi muộn)" in out["reply"] and "1 ngày có mặt" in out["reply"]
    assert "25.000 đ" in out["reply"]  # 25 phút (tính từ 08:00) x 1.000 đ


def test_my_schedule_one_day_and_week(env):
    _, _, _, bot, users = env
    out = bot.chat(users["NV001"], "mai tôi làm ca nào")
    assert out["intent"] == "my_schedule" and "15/12/2026" in out["reply"]
    out = bot.chat(users["NV001"], "lịch ca tuần này của tôi")
    assert len(out["cards"][0]["rows"]) == 7 and out["cards"][0]["rows"][5][2] == "Nghỉ cuối tuần"


def test_my_payslip(env):
    _, _, att, bot, users = env
    att.record(1, datetime(2026, 11, 2, 8, 0))
    out = bot.chat(users["NV001"], "lương tháng trước của tôi")
    assert out["intent"] == "my_payslip" and "11/2026" in out["reply"]
    assert out["cards"][0]["rows"][0] == ["Lương cơ bản", "22.000.000 đ"]


# ------------------------------------------------------------------ quản lý + phân quyền
def test_employee_asking_team_report_gets_own_data(env):
    _, _, att, bot, users = env
    att.record(2, datetime(2026, 12, 14, 8, 30))
    out = bot.chat(users["NV001"], "tổng hợp công hôm nay")
    assert out["intent"] == "my_attendance" and "chỉ dành cho trưởng phòng" in out["reply"]
    assert "Bình" not in out["reply"]


def test_manager_team_today_is_scoped_to_department(env):
    _, _, att, bot, users = env
    att.record(1, datetime(2026, 12, 14, 8, 30))
    out = bot.chat(users["NV002"], "hôm nay ai đi muộn")
    assert out["intent"] == "team_attendance" and "phòng Kỹ thuật" in out["reply"]
    names = [r[1] for r in out["cards"][0]["rows"]]
    assert "Nguyễn Văn An" in names and "Lê Văn Cường" not in names  # khác phòng
    assert "Nguyễn Văn An (30 phút)" in out["reply"]


def test_admin_team_month_and_payroll(env):
    _, _, att, bot, users = env
    att.record(3, datetime(2026, 12, 14, 8, 40))
    out = bot.chat(users["admin"], "tổng hợp công tháng này")
    assert out["intent"] == "team_attendance" and len(out["cards"][0]["rows"]) == 3
    assert "Lê Văn Cường (40 phút)" in out["reply"]
    out = bot.chat(users["admin"], "bảng lương tháng này")
    assert out["intent"] == "team_payroll" and "toàn công ty" in out["reply"] and "tạm tính" in out["reply"]


def test_manager_pending_leaves_excludes_own_and_other_departments(env):
    _, hr, _, bot, users = env
    hr.create_leave(1, "ANNUAL", "2026-12-21", "2026-12-21")  # cùng phòng
    hr.create_leave(2, "ANNUAL", "2026-12-22", "2026-12-22")  # của chính trưởng phòng
    hr.create_leave(3, "ANNUAL", "2026-12-23", "2026-12-23")  # phòng khác
    out = bot.chat(users["NV002"], "có đơn nào chờ duyệt không")
    assert out["intent"] == "team_pending"
    assert [r[0] for r in out["cards"][0]["rows"]] == ["NV001"]


def test_help_thanks_and_empty(env):
    _, _, _, bot, users = env
    assert bot.chat(users["NV001"], "xin chào")["intent"] == "help"
    assert bot.chat(users["NV001"], "")["intent"] == "help"
    assert bot.chat(users["NV001"], "cảm ơn")["intent"] == "thanks"
    assert "Quản lý" in bot.chat(users["NV002"], "bạn làm được gì")["reply"]


# ------------------------------------------------------------------ qua API
def test_api_chat_requires_login_and_works(client):
    from fastapi.testclient import TestClient
    anon = TestClient(client.app_ref)
    assert anon.post("/api/assistant/chat", json={"message": "xin chào"}).status_code == 401
    r = client.post("/api/assistant/chat", json={"message": "đi muộn bị phạt thế nào?"})
    assert r.status_code == 200 and r.json()["intent"] == "policy"
    r = client.post("/api/assistant/chat", json={"message": "viết đơn xin nghỉ", "state": None})
    assert r.status_code == 200 and "không gắn với nhân viên" in r.json()["reply"]  # admin
