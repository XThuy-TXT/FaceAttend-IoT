// Unit test phần App (PWA)
const test = require("node:test");
const assert = require("node:assert");
const U = require("../../web/js/utils.js");
const M = require("../js/mobile.js");

test("normalizeCode", () => {
  assert.strictEqual(M.normalizeCode("  nv001 "), "NV001");
  assert.strictEqual(M.normalizeCode(undefined), "");
});

test("todayView khi chưa chấm công", () => {
  assert.strictEqual(M.todayView([], "2026-12-14", U).detail, "Chưa chấm công");
});

test("todayView lấy giờ vào sớm nhất và giờ ra muộn nhất", () => {
  const recs = [
    { day: "2026-12-14", kind: "IN", ts: "2026-12-14T08:15:00", status: "LATE", minutes_off: 15 },
    { day: "2026-12-14", kind: "OUT", ts: "2026-12-14T12:00:00", status: "EARLY_LEAVE" },
    { day: "2026-12-14", kind: "OUT", ts: "2026-12-14T17:10:00", status: "NORMAL_OUT" },
    { day: "2026-12-13", kind: "IN", ts: "2026-12-13T07:00:00", status: "ON_TIME" },
  ];
  const v = M.todayView(recs, "2026-12-14", U);
  assert.strictEqual(v.big, "08:15");
  assert.strictEqual(v.detail, "Ra lúc 17:10");
  assert.strictEqual(v.tone, "warn");
  assert.match(v.badge, /Đi muộn 15/);
});

test("phiếu lương: đủ dòng, dòng cuối là thực lĩnh", () => {
  const rows = M.payslipRows({ standard_days: 23, days_present: 20, paid_leave: 1, unpaid_leave: 0, absent: 2,
    base_salary: 23000000, allowance: 500000, late_minutes: 15, late_penalty: 15000, net_salary: 21485000 }, U);
  assert.strictEqual(rows.length, 9);
  assert.deepStrictEqual(rows[rows.length - 1], ["Thực lĩnh", "21.485.000 ₫"]);
  assert.strictEqual(rows[7][1], "-15.000 ₫");
  assert.deepStrictEqual(M.payslipRows(null, U), []);
});

test("dòng lịch ca: nghỉ phép / cuối tuần / ca thường", () => {
  assert.deepStrictEqual(M.scheduleLine({ day: "2026-12-14", shift: "Ca sáng 06:00–14:00", leave: null, weekend: false }, U),
    { label: "T2 14/12", what: "Ca sáng 06:00–14:00", tone: "ok" });
  assert.strictEqual(M.scheduleLine({ day: "2026-12-15", shift: "x", leave: "SICK", weekend: false }, U).what, "Nghỉ: Ốm");
  assert.strictEqual(M.scheduleLine({ day: "2026-12-19", shift: "x", leave: null, weekend: true }, U).tone, "muted");
});
