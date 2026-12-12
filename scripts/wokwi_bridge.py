"""Cầu nối Wokwi <-> server FaceAttend (chạy trên máy có server).

Wokwi miễn phí không gọi được localhost, nên thiết bị ảo gửi qua MQTT broker công cộng.
Bridge đăng ký các topic của nhóm, chuyển tiếp sang API /api/devices/{id}/frame rồi trả kết quả.

  python scripts/wokwi_bridge.py --topic faceattend-do81edp            # dùng webcam máy tính làm camera
  python scripts/wokwi_bridge.py --topic faceattend-do81edp --no-webcam

Topic (base = faceattend/<topic>):
  base/trigger  JSON {"packet":"<hex 16 byte>","source":"webcam"}  (payload_len = 0)
  base/frame    nhị phân: 16 byte header + JPEG
  base/result   JSON {"led","status","code"}  (KHÔNG gửi họ tên/ảnh lên broker công cộng)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from app import attcodec  # noqa: E402

FLAG_BRIDGE = 0x08  # bit 3: ảnh do bridge chụp thay thiết bị


def http_post_frame(server: str, device: str, key: str, jpeg: bytes, header_hex: str) -> tuple[int, dict]:
    req = urllib.request.Request(f"{server}/api/devices/{device}/frame", data=jpeg, method="POST", headers={
        "Content-Type": "image/jpeg", "X-Api-Key": key, "X-FA-Packet": header_hex})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except urllib.error.URLError as e:
        return 0, {"detail": f"Không kết nối được server: {e.reason}"}


class Bridge:
    def __init__(self, post, camera=None, log=print):
        """post(jpeg, header_hex) -> (status, body); camera() -> bytes JPEG | None."""
        self.post, self.camera, self.log = post, camera, log
        self.handled = 0

    @staticmethod
    def public_result(status: int, body: dict) -> dict:
        """Chỉ giữ thông tin tối thiểu khi gửi lên broker công cộng."""
        if status != 200:
            return {"led": "red", "status": f"HTTP_{status}", "code": ""}
        return {"led": body.get("led", "red"), "status": body.get("status", ""), "code": body.get("code", "")}

    def handle_frame(self, payload: bytes) -> dict:
        code, meta = attcodec.unpack_header(payload[:attcodec.HEADER_SIZE])
        if code != 0:
            self.log(f"[frame] header lỗi: {attcodec.ERROR_NAMES.get(code, code)}")
            return {"led": "red", "status": attcodec.ERROR_NAMES.get(code, str(code)), "code": ""}
        jpeg = payload[attcodec.HEADER_SIZE:]
        self.log(f"[frame] thiết bị {meta['device_id']} gửi {len(jpeg)} byte ảnh")
        st, body = self.post(jpeg, payload[:attcodec.HEADER_SIZE].hex())
        self.handled += 1
        return self.public_result(st, body)

    def handle_trigger(self, payload: bytes) -> dict:
        try:
            msg = json.loads(payload.decode("utf-8"))
            code, meta = attcodec.unpack_header(bytes.fromhex(msg["packet"]))
        except (ValueError, KeyError, UnicodeDecodeError):
            code, meta = -1, None
        if code != 0:
            self.log(f"[trigger] gói tin lỗi: {attcodec.ERROR_NAMES.get(code, code)}")
            return {"led": "red", "status": attcodec.ERROR_NAMES.get(code, str(code)), "code": ""}
        jpeg = self.camera() if self.camera else None
        if not jpeg:
            self.log("[trigger] không có ảnh từ webcam")
            return {"led": "red", "status": "NO_CAMERA", "code": ""}
        # Đóng gói lại header với độ dài ảnh thật, giữ device_id/ts/flags gốc + cờ BRIDGE
        header = attcodec.pack_header(meta["device_id"], meta["ts"], len(jpeg), meta["flags"] | FLAG_BRIDGE)
        self.log(f"[trigger] thiết bị {meta['device_id']} kích hoạt -> chụp webcam {len(jpeg)} byte")
        st, body = self.post(jpeg, header.hex())
        self.handled += 1
        return self.public_result(st, body)


def make_webcam(index: int):
    import cv2
    cap = cv2.VideoCapture(index, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
    if not cap.isOpened():
        print("Không mở được webcam; chỉ chạy được chế độ ảnh mẫu.")
        return None

    def grab() -> bytes | None:
        for _ in range(3):  # bỏ vài khung cũ trong bộ đệm
            cap.grab()
        ok, frame = cap.read()
        if not ok:
            return None
        frame = cv2.resize(frame, (640, 480))
        return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()
    return grab


def main():
    ap = argparse.ArgumentParser(description="Cầu nối Wokwi <-> FaceAttend server")
    ap.add_argument("--topic", default="faceattend-do81edp")
    ap.add_argument("--broker", default="broker.hivemq.com")
    ap.add_argument("--port", type=int, default=1883)
    ap.add_argument("--server", default="http://127.0.0.1:8000")
    ap.add_argument("--device", default="esp32cam-wokwi")
    ap.add_argument("--key", default="esp32-demo-key")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--no-webcam", action="store_true")
    a = ap.parse_args()

    import paho.mqtt.client as mqtt
    camera = None if a.no_webcam else make_webcam(a.camera)
    bridge = Bridge(lambda jpg, hx: http_post_frame(a.server, a.device, a.key, jpg, hx), camera)
    base = f"faceattend/{a.topic}"

    def on_connect(c, *_):
        c.subscribe([(base + "/trigger", 1), (base + "/frame", 1), (base + "/status", 1)])
        print(f"Đã kết nối {a.broker}, đang nghe {base}/*  -> {a.server}")

    def on_message(c, _u, m):
        if m.topic.endswith("/status"):
            print("[status]", m.payload.decode(errors="replace"))
            return
        res = bridge.handle_frame(m.payload) if m.topic.endswith("/frame") else bridge.handle_trigger(m.payload)
        print("  ->", res)
        c.publish(base + "/result", json.dumps(res), qos=1)

    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"fa-bridge-{int(time.time())}")
    c.on_connect, c.on_message = on_connect, on_message
    c.connect(a.broker, a.port, keepalive=30)
    print("att_codec:", attcodec.BACKEND, "| Ctrl+C để dừng")
    try:
        c.loop_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
