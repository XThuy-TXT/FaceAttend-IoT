"""Unit test đăng nhập, token, phân quyền."""
import pytest

from app.auth import AuthError, AuthService, hash_secret, verify_secret
from app.db import Database


@pytest.fixture
def auth():
    db = Database(":memory:")
    db.create_employee({"code": "NV1", "name": "An", "department": "IT"})
    db.create_employee({"code": "NV2", "name": "Bình", "department": "Kế toán"})
    a = AuthService(db, b"k" * 32)
    a.ensure_admin()
    for e in db.list_employees():
        a.ensure_employee_account(e)
    return a


def test_hash_and_verify():
    h = hash_secret("abc123")
    assert h.startswith("pbkdf2$") and verify_secret("abc123", h)
    assert not verify_secret("sai", h) and not verify_secret("x", "rac")


def test_login_ok_and_wrong(auth):
    r = auth.login("admin", "admin123")
    assert r["user"]["role"] == "ADMIN" and r["user"]["must_change"] == 1
    with pytest.raises(AuthError) as e:
        auth.login("admin", "sai")
    assert e.value.status == 401


def test_employee_default_account(auth):
    r = auth.login("NV1", "123456")
    assert r["user"]["role"] == "EMPLOYEE" and r["user"]["employee_code"] == "NV1"


def test_token_roundtrip_tamper_and_expiry(auth):
    t = auth.issue_token(1, now=1000)
    assert auth.verify_token(t, now=1001)["username"] == "admin"
    with pytest.raises(AuthError):
        auth.verify_token(t[:-1] + ("0" if t[-1] != "0" else "1"), now=1001)
    with pytest.raises(AuthError) as e:
        auth.verify_token(t, now=1000 + 13 * 3600)
    assert "hết hạn" in e.value.detail
    with pytest.raises(AuthError):
        auth.verify_token("rac", now=1)


def test_change_password(auth):
    uid = auth.login("NV1", "123456")["user"]["id"]
    with pytest.raises(AuthError):
        auth.change_password(uid, "sai", "matkhaumoi")
    with pytest.raises(AuthError):
        auth.change_password(uid, "123456", "123")
    auth.change_password(uid, "123456", "matkhaumoi")
    assert auth.login("NV1", "matkhaumoi")["user"]["must_change"] == 0


def test_scope_rules(auth):
    mgr = auth.set_role(1, "MANAGER")
    emp1 = {"id": 1, "department": "IT"}
    emp2 = {"id": 2, "department": "Kế toán"}
    assert auth.can_see_employee(mgr, emp1) and not auth.can_see_employee(mgr, emp2)
    staff = auth.login("NV2", "123456")["user"]
    assert auth.can_see_employee(staff, emp2) and not auth.can_see_employee(staff, emp1)
    with pytest.raises(AuthError):
        auth.require(staff, "ADMIN")
    with pytest.raises(AuthError):
        auth.set_role(1, "BOSS")
