/* Trạm nhân viên ảo: viết lại máy trạng thái của firmware/station/sketch.ino bằng JS (không DOM)
   -> trang web/sim/station.html dùng, và unit test được bằng Node.
   Khác Wokwi: trạm ảo gọi thẳng HTTP tới server (cùng máy), không qua MQTT/bridge. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.StationSim = factory();
})(typeof self !== "undefined" ? self : this, function () {
  const CARDS = [
    { key: "b", name: "Thẻ xanh dương", uid: "01:02:03:04", color: "#2f6fd1" },
    { key: "g", name: "Thẻ xanh lá", uid: "11:22:33:44", color: "#2fa36b" },
    { key: "y", name: "Thẻ vàng", uid: "55:66:77:88", color: "#e0a100" },
    { key: "r", name: "Thẻ đỏ", uid: "AA:BB:CC:DD", color: "#d64545" },
    { key: "n", name: "NFC tag", uid: "04:11:22:33:44:55:66", color: "#7a7a7a" },
    { key: "k", name: "Móc khoá", uid: "C0:FF:EE:99", color: "#444" },
  ];
  const STATIONS = [
    { id: "station-01", label: "Cua chinh" },
    { id: "station-02", label: "P.server" },
  ];
  const TITLES = { GRANTED: "MO CUA", DENIED: "TU CHOI", ERROR: "LOI" };

  /** Cắt / đệm 21 ký tự như OLED 128x64 cỡ chữ 1. */
  function fit(s) { return String(s == null ? "" : s).slice(0, 21); }

  class Station {
    /**
     * deps: { scan(deviceId, uid, pin?) -> Promise<{status, body}>,
     *         door(deviceId, open) -> Promise<{status, body}>,
     *         face(cameraId) -> Promise<{status, body}>   // chụp webcam + /face-check
     *         now() ms, onScreen({title, lines}), onRelay(bool), onAlarm(bool), onBeep(kind), onLog(text) }
     */
    constructor(deps, opts = {}) {
      this.d = deps;
      this.idx = 0;
      this.state = "IDLE";
      this.pin = "";
      this.uid = "";
      this.lastUid = ""; this.lastCardAt = -1e9;
      this.unlockUntil = 0; this.showUntil = 0; this.stateSince = 0;
      this.alarm = false; this.doorOpen = false;
      this.sameCardMs = opts.sameCardMs ?? 3000;
      this.pinTimeoutMs = opts.pinTimeoutMs ?? 20000;
      this.showMs = opts.showMs ?? 4000;
    }
    get station() { return STATIONS[this.idx]; }
    screen(title, lines) { this.lastScreen = { title: fit(title), lines: lines.slice(0, 5).map(fit) }; this.d.onScreen && this.d.onScreen(this.lastScreen); }
    log(t) { this.d.onLog && this.d.onLog(t); }
    beep(kind) { this.d.onBeep && this.d.onBeep(kind); }
    idle() {
      this.state = "IDLE";
      this.screen(`${this.station.id} ${this.station.label}`, ["", "  Moi quet the...", "", this.alarm ? "!! CANH BAO CUA !!" : "Online"]);
    }
    pinScreen() {
      this.screen("XAC THUC PIN", ["The " + this.uid, "Nhap PIN roi bam #", "PIN: " + "*".repeat(this.pin.length), "* = huy"]);
    }

    /** Thẻ đặt lên đầu đọc. */
    async card(uid) {
      const now = this.d.now();
      if (this.state !== "IDLE") { this.log("Bỏ qua thẻ: trạm đang bận (" + this.state + ")"); return null; }
      if (uid === this.lastUid && now - this.lastCardAt < this.sameCardMs) { this.log("Bỏ qua quẹt trùng " + uid); return null; }
      this.lastUid = uid; this.lastCardAt = now; this.uid = uid;
      this.log("Thẻ: " + uid);
      return this._send("");
    }

    async _send(pin) {
      this.state = "WAIT_REPLY"; this.stateSince = this.d.now();
      this.screen("DANG XU LY", ["The " + this.uid, "", "Dang kiem tra...", pin ? "(da gui PIN)" : ""]);
      let r = await this.d.scan(this.station.id, this.uid, pin || undefined);
      if (r.status === 200 && r.body.decision === "NEED_FACE") {
        this.screen("XAC THUC KHUON MAT", (r.body.lines || []).concat(["Camera: " + (r.body.camera_id || "")]));
        this.log("Server yêu cầu khuôn mặt qua " + r.body.camera_id);
        const f = await this.d.face(r.body.camera_id || "esp32cam-01");
        this.log("Khuôn mặt: " + (f.body.recognized ? "nhận ra " + f.body.code : "không nhận ra (" + (f.body.reason || f.status) + ")"));
        r = await this.d.scan(this.station.id, this.uid, pin || undefined);
        if (r.status === 200 && r.body.decision === "NEED_FACE") {
          // vẫn chưa có khuôn mặt hợp lệ -> từ chối rõ ràng thay vì treo ở NEED_FACE
          r = { status: 200, body: { decision: "DENIED", lines: [(r.body.lines || [""])[0], "KHONG NHAN RA MAT", "Thu lai"], reason: "Không xác thực được khuôn mặt" } };
        }
      }
      return this.reply(r.status === 200 ? r.body : { decision: "ERROR", lines: ["LOI SERVER", "HTTP " + r.status, (r.body && r.body.detail) || ""] });
    }

    /** Xử lý trả lời của server (cùng logic onMessage trong firmware). */
    reply(body) {
      const dec = body.decision || "ERROR";
      const lines = body.lines || [];
      this.log("Server: " + dec + (body.reason ? " – " + body.reason : ""));
      if (dec === "NEED_PIN") {
        this.pin = ""; this.state = "ENTER_PIN"; this.stateSince = this.d.now(); this.beep("short"); this.pinScreen();
        return dec;
      }
      this.screen(TITLES[dec] || dec, lines);
      if (dec === "GRANTED") {
        this.alarm = false; this.d.onAlarm && this.d.onAlarm(false);
        this.unlockUntil = this.d.now() + (body.unlock_ms || 5000);
        this.d.onRelay && this.d.onRelay(true); this.beep("ok");
      } else {
        this.beep("fail");
      }
      this.state = "SHOW"; this.showUntil = this.d.now() + this.showMs;
      return dec;
    }

    /** Phím trên bàn phím 4x4. */
    async key(k) {
      if (k === "A" && (this.state === "IDLE" || this.state === "SHOW")) {
        this.idx = 1 - this.idx; this.beep("short"); this.idle(); return;
      }
      if (this.state !== "ENTER_PIN") return;
      if (/^[0-9]$/.test(k) && this.pin.length < 8) { this.pin += k; this.pinScreen(); }
      else if (k === "C" && this.pin.length) { this.pin = this.pin.slice(0, -1); this.pinScreen(); }
      else if (k === "#" && this.pin.length >= 4) return this._send(this.pin);
      else if (k === "*") this.idle();
    }

    /** Công tắc cửa (reed switch). */
    async door(open) {
      if (open === this.doorOpen) return null;
      this.doorOpen = open;
      this.log("Cửa " + (open ? "MỞ" : "ĐÓNG"));
      const r = await this.d.door(this.station.id, open);
      if (r.status === 200 && r.body.alert) {
        this.alarm = true; this.d.onAlarm && this.d.onAlarm(true);
        this.log("CẢNH BÁO: cửa mở khi chưa xác thực -> server ghi FORCED, gửi cảnh báo IoT");
        this.screen("!!! CANH BAO !!!", r.body.lines || ["CANH BAO"]);
        this.beep("alarm"); this.state = "SHOW"; this.showUntil = this.d.now() + this.showMs;
        return "ALARM";
      }
      return null;
    }

    /** Gọi định kỳ (~100 ms): đóng khoá, hết giờ màn hình, hết giờ nhập PIN. */
    tick() {
      const now = this.d.now();
      if (this.unlockUntil && now > this.unlockUntil) { this.unlockUntil = 0; this.d.onRelay && this.d.onRelay(false); }
      if (this.state === "SHOW" && now > this.showUntil) this.idle();
      if (this.state === "ENTER_PIN" && now - this.stateSince > this.pinTimeoutMs) this.idle();
    }
  }
  return { Station, CARDS, STATIONS, fit };
});
