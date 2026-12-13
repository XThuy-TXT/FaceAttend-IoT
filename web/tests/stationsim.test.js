// Unit test trạm nhân viên ảo (máy trạng thái giống firmware/station/sketch.ino)
const test = require("node:test");
const assert = require("node:assert");
const { Station, CARDS, fit } = require("../js/stationsim.js");

function rig(replies, opts) {
  let t = 1000;
  const calls = [], screens = [], relay = [], alarms = [];
  const q = replies.slice();
  const st = new Station({
    now: () => t,
    scan: async (dev, uid, pin) => { calls.push(["scan", dev, uid, pin]); return q.shift(); },
    door: async (dev, open) => { calls.push(["door", dev, open]); return q.shift(); },
    face: async (cam) => { calls.push(["face", cam]); return q.shift(); },
    onScreen: (s) => screens.push(s), onRelay: (on) => relay.push(on), onAlarm: (a) => alarms.push(a),
  }, opts);
  return { st, calls, screens, relay, alarms, adv: (ms) => { t += ms; } };
}
const ok = (body) => ({ status: 200, body });

test("thẻ preset khớp Wokwi và seed demo", () => {
  assert.deepStrictEqual(CARDS.map((c) => c.uid).slice(0, 4), ["01:02:03:04", "11:22:33:44", "55:66:77:88", "AA:BB:CC:DD"]);
  assert.strictEqual(fit("x".repeat(30)).length, 21);
});

test("GRANTED mở relay rồi tự đóng sau unlock_ms", async () => {
  const r = rig([ok({ decision: "GRANTED", lines: ["Xin chao An", "Cua chinh"], unlock_ms: 5000 })]);
  assert.strictEqual(await r.st.card("01:02:03:04"), "GRANTED");
  assert.deepStrictEqual(r.calls[0], ["scan", "station-01", "01:02:03:04", undefined]);
  assert.strictEqual(r.screens.at(-1).title, "MO CUA");
  assert.deepStrictEqual(r.relay, [true]);
  r.adv(4000); r.st.tick(); assert.deepStrictEqual(r.relay, [true]);
  r.adv(1500); r.st.tick(); assert.deepStrictEqual(r.relay, [true, false]);
  assert.strictEqual(r.st.state, "IDLE");
});

test("chống quẹt trùng trong 3 giây và khi đang bận", async () => {
  const r = rig([ok({ decision: "DENIED", lines: ["THE KHONG HOP LE"] })]);
  await r.st.card("AA:BB:CC:DD");
  assert.strictEqual(await r.st.card("AA:BB:CC:DD"), null); // đang SHOW
  r.adv(4100); r.st.tick(); // hết màn hình kết quả, nhưng mới 4,1 s kể từ lần quẹt -> vẫn bỏ qua? (ngưỡng 3 s)
  assert.strictEqual(r.st.state, "IDLE");
  r.st.lastCardAt = 1000 + 4100 - 1000; // giả lập vừa quẹt 1 giây trước
  assert.strictEqual(await r.st.card("AA:BB:CC:DD"), null);
  assert.strictEqual(r.calls.length, 1);
});

test("NEED_PIN -> nhập PIN -> # gửi lại kèm PIN", async () => {
  const r = rig([ok({ decision: "NEED_PIN", lines: ["An", "Nhap PIN roi #"] }),
    ok({ decision: "GRANTED", lines: ["Xin chao An"], unlock_ms: 5000 })]);
  r.st.key("A"); // đổi sang station-02
  assert.strictEqual(r.st.station.id, "station-02");
  assert.strictEqual(await r.st.card("01:02:03:04"), "NEED_PIN");
  assert.strictEqual(r.st.state, "ENTER_PIN");
  for (const k of "12") await r.st.key(k);
  await r.st.key("#"); // chưa đủ 4 số -> không gửi
  assert.strictEqual(r.calls.length, 1);
  for (const k of "349") await r.st.key(k);
  await r.st.key("C"); // xoá 1 số
  assert.strictEqual(r.screens.at(-1).lines[2], "PIN: ****");
  assert.strictEqual(await r.st.key("#"), "GRANTED");
  assert.deepStrictEqual(r.calls[1], ["scan", "station-02", "01:02:03:04", "1234"]);
});

test("NEED_FACE -> chụp camera -> quẹt lại", async () => {
  const r = rig([ok({ decision: "NEED_FACE", lines: ["An", "Nhin vao camera"], camera_id: "esp32cam-01" }),
    ok({ recognized: true, code: "NV001" }),
    ok({ decision: "GRANTED", lines: ["Xin chao An"], unlock_ms: 3000 })]);
  assert.strictEqual(await r.st.card("01:02:03:04"), "GRANTED");
  assert.deepStrictEqual(r.calls.map((c) => c[0]), ["scan", "face", "scan"]);
  assert.deepStrictEqual(r.calls[1], ["face", "esp32cam-01"]);
});

test("huỷ PIN bằng * và hết giờ nhập PIN", async () => {
  const r = rig([ok({ decision: "NEED_PIN", lines: [] }), ok({ decision: "NEED_PIN", lines: [] })], { pinTimeoutMs: 1000 });
  await r.st.card("01:02:03:04");
  await r.st.key("*");
  assert.strictEqual(r.st.state, "IDLE");
  r.adv(5000);
  await r.st.card("01:02:03:04");
  r.adv(1500); r.st.tick();
  assert.strictEqual(r.st.state, "IDLE");
});

test("cửa mở trái phép -> báo động; mở sau khi được phép -> không", async () => {
  const r = rig([ok({ alert: true, lines: ["CANH BAO", "Cua bi mo trai phep"] }), ok({ alert: false }), ok({ alert: false })]);
  assert.strictEqual(await r.st.door(true), "ALARM");
  assert.deepStrictEqual(r.alarms, [true]);
  assert.strictEqual(r.screens.at(-1).title, "!!! CANH BAO !!!");
  assert.strictEqual(await r.st.door(true), null); // không đổi trạng thái -> không gửi
  assert.strictEqual(await r.st.door(false), null);
  assert.strictEqual(r.calls.length, 2);
});

test("server lỗi -> màn hình LOI", async () => {
  const r = rig([{ status: 401, body: { detail: "Sai API key thiết bị" } }]);
  assert.strictEqual(await r.st.card("01:02:03:04"), "ERROR");
  assert.strictEqual(r.screens.at(-1).title, "LOI");
  assert.strictEqual(r.screens.at(-1).lines[1], "HTTP 401");
});

test("NEED_FACE mà vẫn không nhận ra mặt -> TỪ CHỐI rõ ràng", async () => {
  const r = rig([ok({ decision: "NEED_FACE", lines: ["An"], camera_id: "esp32cam-01" }),
    ok({ recognized: false, reason: "no_face" }),
    ok({ decision: "NEED_FACE", lines: ["An", "Nhin vao camera"], camera_id: "esp32cam-01" })]);
  assert.strictEqual(await r.st.card("01:02:03:04"), "DENIED");
  assert.strictEqual(r.screens.at(-1).lines[1], "KHONG NHAN RA MAT");
});
