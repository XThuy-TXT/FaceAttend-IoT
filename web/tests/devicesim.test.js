// Unit test mô hình hành vi firmware (bo mạch ảo)
const test = require("node:test");
const assert = require("node:assert");
const A = require("../js/attcodec.js");
const { VirtualDevice, motionRatio, meanBrightness } = require("../js/devicesim.js");

function makeDevice(responses, extra = {}) {
  const ev = { leds: [], beeps: [], logs: [], packets: [], sends: [] };
  let t = 1_000_000;
  const dev = new VirtualDevice({
    capture: async () => extra.shot || { bytes: new Uint8Array([0xff, 0xd8, 1, 2, 3]), brightness: 120 },
    send: async (bytes, hex) => { ev.sends.push(hex); const r = responses.shift(); if (r instanceof Error) throw r; return r; },
    now: () => t, sleep: async () => {},
    onLed: (n, on) => ev.leds.push(`${n}:${on}`), onBeep: (ms) => ev.beeps.push(ms),
    onLog: (s) => ev.logs.push(s), onPacket: (h) => ev.packets.push(h),
  });
  return { dev, ev, advance: (ms) => (t += ms) };
}

test("boot xong thì IDLE và bíp 1 lần", async () => {
  const { dev, ev } = makeDevice([]);
  await dev.boot();
  assert.strictEqual(dev.state, "IDLE");
  assert.deepStrictEqual(ev.beeps, [50]);
});

test("nhận diện thành công: header hợp lệ, LED xanh + bíp 120ms", async () => {
  const { dev, ev } = makeDevice([{ status: 200, body: { ok: true, led: "green", name: "An", status: "ON_TIME" } }]);
  await dev.boot();
  const r = await dev.trigger("pir");
  assert.strictEqual(r.led, "green");
  const u = A.unpackHeader(A.fromHex(ev.sends[0]));
  assert.strictEqual(u.code, 0);
  assert.strictEqual(u.payloadLen, 5);
  assert.strictEqual(u.flags & A.FLAGS.MOTION, A.FLAGS.MOTION);
  assert.ok(ev.leds.includes("green:true") && ev.beeps.includes(120));
  assert.strictEqual(dev.sent, 1);
});

test("chống dội: lần 2 trong 2,5 s bị bỏ qua, sau 2,5 s thì được", async () => {
  const ok = { status: 200, body: { led: "green" } };
  const { dev, ev, advance } = makeDevice([ok, ok]);
  await dev.boot();
  await dev.trigger("button");
  assert.strictEqual(await dev.trigger("button"), null);
  advance(2600);
  assert.ok(await dev.trigger("button"));
  assert.strictEqual(ev.sends.length, 2);
});

test("lỗi mạng: thử lại 3 lần, lần 2-3 có cờ RETRY, cuối cùng LED đỏ", async () => {
  const { dev, ev } = makeDevice([new Error("mất mạng"), { status: 503, body: {} }, { status: 500, body: {} }]);
  await dev.boot();
  const r = await dev.trigger("pir");
  assert.strictEqual(ev.sends.length, 3);
  assert.strictEqual(A.unpackHeader(A.fromHex(ev.sends[0])).flags & A.FLAGS.RETRY, 0);
  assert.strictEqual(A.unpackHeader(A.fromHex(ev.sends[2])).flags & A.FLAGS.RETRY, A.FLAGS.RETRY);
  assert.strictEqual(r.led, "red");
  assert.strictEqual(dev.failed, 1);
});

test("lỗi 4xx (sai key/gói hỏng) không gửi lại", async () => {
  const { dev, ev } = makeDevice([{ status: 401, body: { detail: "Sai API key thiết bị" } }]);
  await dev.boot();
  await dev.trigger("pir");
  assert.strictEqual(ev.sends.length, 1);
  assert.ok(ev.logs.some((l) => l.includes("401")));
});

test("thiếu sáng: bật flash + cờ LOW_LIGHT", async () => {
  const { dev, ev } = makeDevice([{ status: 200, body: { led: "yellow" } }], { shot: { bytes: new Uint8Array(10), brightness: 12 } });
  await dev.boot();
  await dev.trigger("pir");
  assert.ok(ev.leds.includes("flash:true") && ev.leds.includes("flash:false"));
  assert.strictEqual(A.unpackHeader(A.fromHex(ev.sends[0])).flags & A.FLAGS.LOW_LIGHT, A.FLAGS.LOW_LIGHT);
  assert.ok(ev.leds.includes("green:true") && ev.leds.includes("red:true")); // vàng = 2 LED
});

test("motionRatio và meanBrightness", () => {
  const a = new Uint8Array([10, 10, 10, 10]), b = new Uint8Array([10, 90, 10, 90]);
  assert.strictEqual(motionRatio(a, b), 0.5);
  assert.strictEqual(motionRatio(null, b), 0);
  assert.strictEqual(meanBrightness(b), 50);
  assert.strictEqual(meanBrightness(new Uint8Array(0)), 0);
});
