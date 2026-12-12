/* Mô hình hành vi của firmware FaceAttendCam.ino viết lại bằng JS (không DOM)
   -> bo mạch ảo dùng, và unit test được bằng Node.
   Bám sát firmware: chống dội 2,5 s, cờ chuyển động/thiếu sáng/gửi lại, thử lại tối đa 3 lần,
   LED xanh/đỏ/vàng + còi theo trường "led" của server. */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory(require("./attcodec.js"));
  else root.DeviceSim = factory(root.AttCodec);
})(typeof self !== "undefined" ? self : this, function (AttCodec) {
  const STATES = ["BOOT", "WIFI", "IDLE", "CAPTURE", "SEND", "RESULT", "ERROR"];

  class VirtualDevice {
    /**
     * deps: { capture(): Promise<{bytes:Uint8Array, brightness:number}>,
     *         send(bytes, headerHex): Promise<{status:number, body:object}>,
     *         now(): ms, sleep(ms): Promise, onLed(name,on), onBeep(ms), onLog(text), onState(s), onPacket(h) }
     */
    constructor(deps, opts = {}) {
      this.d = deps;
      this.deviceId = opts.deviceId ?? 1;
      this.minIntervalMs = opts.minIntervalMs ?? 2500;
      this.maxRetry = opts.maxRetry ?? 3;
      this.lowLightThreshold = opts.lowLightThreshold ?? 40;
      this.lastShot = -1e12;
      this.sent = 0;
      this.failed = 0;
      this.state = "BOOT";
      this.busy = false;
      this.lastResult = null;
    }
    _set(s) { this.state = s; this.d.onState && this.d.onState(s); }
    _log(t) { this.d.onLog && this.d.onLog(t); }
    _led(n, on) { this.d.onLed && this.d.onLed(n, on); }

    async boot() {
      this._set("BOOT");
      this._log("rst:0x1 (POWERON_RESET),boot:0x13 (SPI_FAST_FLASH_BOOT)");
      this._log("Khởi tạo camera OV2640 (VGA 640x480, JPEG q=12)... OK");
      this._set("WIFI");
      this._log("WiFi: đang kết nối...");
      await this.d.sleep(300);
      this._log("WiFi: OK IP=192.168.1.50  RSSI=-52dBm");
      this._log("NTP: đồng bộ giờ pool.ntp.org (UTC+7)... OK");
      this._log("FaceAttendCam sẵn sàng");
      this.d.onBeep && this.d.onBeep(50);
      this._set("IDLE");
    }

    canTrigger() {
      return !this.busy && this.state !== "BOOT" && this.state !== "WIFI" &&
        this.d.now() - this.lastShot > this.minIntervalMs;
    }

    /** source: "pir" | "button". Trả về kết quả cuối hoặc null nếu bị bỏ qua (chống dội). */
    async trigger(source = "pir") {
      if (!this.canTrigger()) return null;
      this.busy = true;
      this.lastShot = this.d.now();
      try {
        this._set("CAPTURE");
        this._log(`[${source === "pir" ? "PIR GPIO13" : "NÚT GPIO14"}] kích hoạt -> chụp ảnh`);
        let flags = AttCodec.FLAGS.MOTION;
        const shot = await this.d.capture();
        if (!shot || !shot.bytes || !shot.bytes.length) {
          this._log("Chụp ảnh lỗi");
          this._set("ERROR");
          return null;
        }
        if (shot.brightness != null && shot.brightness < this.lowLightThreshold) {
          flags |= AttCodec.FLAGS.LOW_LIGHT;
          this._led("flash", true);
          this._log("Thiếu sáng -> bật đèn flash GPIO4");
        }
        this._set("SEND");
        let resp = null;
        for (let attempt = 0; attempt < this.maxRetry; attempt++) {
          const f = attempt > 0 ? flags | AttCodec.FLAGS.RETRY : flags;
          const ts = Math.floor(this.d.now() / 1000);
          const h = AttCodec.packHeader(this.deviceId, ts, shot.bytes.length, f);
          this.d.onPacket && this.d.onPacket(h);
          try {
            resp = await this.d.send(shot.bytes, AttCodec.toHex(h));
          } catch (e) {
            resp = { status: 0, body: { detail: String(e && e.message || e) } };
          }
          if (resp.status === 200) break;
          this._log(`HTTP lỗi ${resp.status} (lần ${attempt + 1}) ${resp.body && resp.body.detail ? resp.body.detail : ""}`);
          if (resp.status >= 400 && resp.status < 500) break; // lỗi phía client: gửi lại cũng vô ích
          await this.d.sleep(500 * (attempt + 1));
        }
        this._led("flash", false);
        this._set("RESULT");
        if (resp && resp.status === 200) {
          this.sent++;
          this._log(`[200] ${JSON.stringify(resp.body)}`);
          await this.signal(resp.body.led || "red");
          this.lastResult = resp.body;
        } else {
          this.failed++;
          await this.signal("red");
          this.lastResult = { ok: false, led: "red", status: resp ? "HTTP_" + resp.status : "NO_RESPONSE" };
        }
        return this.lastResult;
      } finally {
        this.busy = false;
        if (this.state !== "ERROR") this._set("IDLE");
      }
    }

    /** Giống signalResult() trong firmware. */
    async signal(led) {
      const beep = (ms) => this.d.onBeep && this.d.onBeep(ms);
      if (led === "green") { this._led("green", true); beep(120); }
      else if (led === "yellow") { this._led("green", true); this._led("red", true); }
      else { this._led("red", true); beep(60); await this.d.sleep(80); beep(60); }
      await this.d.sleep(600);
      this._led("green", false);
      this._led("red", false);
    }

    status() {
      return { device_id: this.deviceId, ip: "192.168.1.50", rssi: -52, sent: this.sent,
        failed: this.failed, state: this.state, last: this.lastResult };
    }
  }

  /** Phát hiện chuyển động (thay cảm biến PIR) bằng sai khác 2 khung xám thu nhỏ.
      Trả tỉ lệ điểm ảnh thay đổi > ngưỡng. */
  function motionRatio(prev, cur, pixelThreshold = 25) {
    if (!prev || !cur || prev.length !== cur.length || !cur.length) return 0;
    let changed = 0;
    for (let i = 0; i < cur.length; i++) if (Math.abs(cur[i] - prev[i]) > pixelThreshold) changed++;
    return changed / cur.length;
  }
  function meanBrightness(gray) {
    if (!gray || !gray.length) return 0;
    let s = 0;
    for (let i = 0; i < gray.length; i++) s += gray[i];
    return s / gray.length;
  }
  return { VirtualDevice, motionRatio, meanBrightness, STATES };
});
