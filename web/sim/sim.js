/* Giao diện bo mạch ảo: nối VirtualDevice (devicesim.js) với SVG, webcam và server. */
(function () {
  const $ = (s) => document.querySelector(s);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const FIELD_COLORS = ["#e9f0fb", "#efe9fb", "#fff4e0", "#e5f4ec", "#fdecea", "#eef0ec", "#e0f1f7"];
  let device = null, stream = null, powered = false, motionTimer = null, prevGray = null;
  let audioCtx = null;

  /* ---------- phần cứng ảo ---------- */
  function serial(text) {
    const el = $("#serial");
    const t = new Date().toLocaleTimeString("vi-VN", { hour12: false });
    el.textContent += `${t} -> ${text}\n`;
    el.scrollTop = el.scrollHeight;
  }
  function setLed(name, on) {
    const map = { green: ["#led-green", "#led-green-glow", "#3dff8a", "#1d5a36"],
      red: ["#led-red", "#led-red-glow", "#ff5151", "#5e1f1f"],
      flash: ["#led-flash", "#led-flash-glow", "#fffbe6", "#d7d2bf"] };
    const m = map[name]; if (!m) return;
    $(m[0]).setAttribute("fill", on ? m[2] : m[3]);
    $(m[1]).setAttribute("opacity", on ? 0.9 : 0);
    const wire = { green: "#w-ledg", red: "#w-ledr" }[name];
    if (wire) $(wire).classList.toggle("active", on);
  }
  function beep(ms) {
    try {
      audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = "square"; o.frequency.value = 2700; g.gain.value = 0.05;
      o.connect(g); g.connect(audioCtx.destination); o.start(); o.stop(audioCtx.currentTime + ms / 1000);
    } catch (e) { /* trình duyệt chặn âm thanh: bỏ qua */ }
    $("#buzz-waves").setAttribute("opacity", 1); $("#w-buz").classList.add("active");
    setTimeout(() => { $("#buzz-waves").setAttribute("opacity", 0); $("#w-buz").classList.remove("active"); }, ms + 80);
  }
  function setState(s) {
    const chip = $("#state-chip");
    chip.textContent = s; chip.classList.toggle("on", s !== "BOOT");
  }
  function showPacket(h) {
    const parts = AttCodec.describe(h);
    $("#packet").innerHTML = parts.map((p, i) => {
      const hex = AttCodec.toHex(h.slice(p.bytes[0], p.bytes[1])).replace(/(..)/g, "$1 ").trim();
      return `<div class="f" style="background:${FIELD_COLORS[i]}"><b>${p.name} [${p.bytes[0]}..${p.bytes[1] - 1}]</b>${hex}<small>${p.value}</small></div>`;
    }).join("");
  }
  function pulse(sel, wire) {
    $(sel).classList.add("active"); if (wire) $(wire).classList.add("active");
    setTimeout(() => { $(sel).classList.remove("active"); if (wire) $(wire).classList.remove("active"); }, 600);
  }

  /* ---------- camera ---------- */
  const work = document.createElement("canvas");
  const small = document.createElement("canvas"); small.width = 32; small.height = 24;
  function grayFrame() {
    const v = $("#video"); if (!v.videoWidth) return null;
    const c = small.getContext("2d", { willReadFrequently: true });
    c.drawImage(v, 0, 0, 32, 24);
    const d = c.getImageData(0, 0, 32, 24).data, g = new Uint8Array(32 * 24);
    for (let i = 0; i < g.length; i++) g[i] = (d[i * 4] * 0.299 + d[i * 4 + 1] * 0.587 + d[i * 4 + 2] * 0.114) | 0;
    return g;
  }
  async function capture() {
    const v = $("#video"); if (!v.videoWidth) return null;
    work.width = 640; work.height = 480;
    work.getContext("2d").drawImage(v, 0, 0, 640, 480);
    const blob = await new Promise((r) => work.toBlob(r, "image/jpeg", 0.8));
    const bytes = new Uint8Array(await blob.arrayBuffer());
    return { bytes, brightness: DeviceSim.meanBrightness(grayFrame()) };
  }

  /* ---------- mạng: gửi như firmware ---------- */
  async function send(bytes, headerHex) {
    const r = await fetch(`/api/devices/${encodeURIComponent($("#dev-id").value)}/frame`, {
      method: "POST", body: bytes,
      headers: { "Content-Type": "image/jpeg", "X-Api-Key": $("#dev-key").value, "X-FA-Packet": headerHex },
    });
    let body = {}; try { body = await r.json(); } catch (e) { /* rỗng */ }
    return { status: r.status, body };
  }

  function showResult(res) {
    const el = $("#result");
    if (!res) return;
    const led = res.led || "red";
    const name = res.name ? res.name + " – " : "";
    const st = { ON_TIME: "Vào: đúng giờ", LATE: "Vào: đi muộn", EARLY_LEAVE: "Ra: về sớm", NORMAL_OUT: "Ra ca",
      no_face: "Không thấy khuôn mặt", unknown: "Không nhận ra" }[res.status] || res.status || "";
    el.className = "result " + led; el.textContent = name + st;
    $("#st-sent").textContent = device.sent; $("#st-fail").textContent = device.failed;
  }

  async function trigger(source) {
    if (!powered || !device) return;
    if (!device.canTrigger()) { if (source !== "pir") serial("(bỏ qua: đang xử lý hoặc chưa đủ 2,5 s)"); return; }
    if (source === "pir") { $("#pir-led").setAttribute("fill", "#ff3b3b"); pulse("#w-pir", null); setTimeout(() => $("#pir-led").setAttribute("fill", "#3a2020"), 800); }
    else { $("#btn-cap").setAttribute("r", 13); pulse("#w-btn", null); setTimeout(() => $("#btn-cap").setAttribute("r", 16), 200); }
    showResult(await device.trigger(source));
  }

  /* ---------- nguồn ---------- */
  async function powerOn() {
    powered = true;
    $("#btn-power").textContent = "Ngắt nguồn"; $("#btn-power").classList.add("on");
    $("#led-pwr").setAttribute("fill", "#ff3030");
    $("#serial").textContent = "";
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false });
      $("#video").srcObject = stream; $("#cam-off").style.display = "none";
    } catch (e) {
      serial("Khởi tạo camera thất bại: " + e.message); setState("ERROR"); return;
    }
    device = new DeviceSim.VirtualDevice({
      capture, send, now: () => Date.now(), sleep,
      onLed: setLed, onBeep: beep, onLog: serial, onState: setState, onPacket: showPacket,
    }, { deviceId: 1 });
    await device.boot();
    motionTimer = setInterval(() => {
      const g = grayFrame(); if (!g) return;
      const ratio = DeviceSim.motionRatio(prevGray, g); prevGray = g;
      $("#motion-bar").style.width = Math.min(100, ratio * 300) + "%";
      $("#motion-val").textContent = Math.round(ratio * 100) + "%";
      if ($("#auto-pir").checked && ratio > 0.08) trigger("pir");
    }, 300);
  }
  function powerOff() {
    powered = false; clearInterval(motionTimer); prevGray = null;
    if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null;
    $("#cam-off").style.display = "flex"; $("#btn-power").textContent = "Cấp nguồn 5V"; $("#btn-power").classList.remove("on");
    $("#led-pwr").setAttribute("fill", "#3a2020"); ["green", "red", "flash"].forEach((n) => setLed(n, false));
    $("#state-chip").textContent = "TẮT NGUỒN"; $("#state-chip").classList.remove("on");
  }

  $("#btn-power").onclick = () => (powered ? powerOff() : powerOn());
  for (const [sel, src] of [["#pir", "pir"], ["#btn", "button"]]) {
    $(sel).addEventListener("click", () => trigger(src));
    $(sel).addEventListener("keydown", (e) => (e.key === "Enter" || e.key === " ") && trigger(src));
  }
  window.addEventListener("keydown", (e) => { if (e.key === "b" && !e.target.closest("input")) trigger("button"); });
})();
