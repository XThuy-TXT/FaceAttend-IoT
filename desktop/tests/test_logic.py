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
