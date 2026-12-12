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
