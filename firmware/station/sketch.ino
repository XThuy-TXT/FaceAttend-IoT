/*
 * FaceAttend-IoT – TRẠM NHÂN VIÊN (mô phỏng Wokwi)
 *
 * Phần cứng: ESP32 DevKit + đầu đọc thẻ RC522 (SPI) + màn OLED SSD1306 128x64 (I2C)
 *            + bàn phím 4x4 + relay khoá cửa + còi + công tắc cửa (reed switch) + LED báo động.
 *
 * Luồng:  quẹt thẻ -> server quyết định (GRANTED / DENIED / NEED_PIN / NEED_FACE)
 *         NEED_PIN  : nhập PIN trên bàn phím, bấm # để gửi, * để huỷ
 *         NEED_FACE : bridge trên máy tính chụp webcam -> server xác thực mặt -> trả kết quả cuối
 *         GRANTED   : relay mở khoá unlock_ms (mặc định 5 giây), cửa chính thì ghi chấm công luôn
 *         Mở cửa khi chưa xác thực (gạt công tắc cửa) -> server ghi FORCED + cảnh báo IoT
 *
 * Wokwi miễn phí không gọi được server trên máy bạn, nên trạm nói chuyện qua MQTT công cộng:
 *   [Trạm Wokwi] --MQTT--> broker.hivemq.com --> scripts/wokwi_bridge.py --HTTP--> server :8000
 * Họ tên KHÔNG đi qua broker công cộng: bridge thay tên bằng mã nhân viên trước khi trả về.
 *
 * Phím A: đổi trạm station-01 (Cửa chính) <-> station-02 (Phòng server) để thử cả hai khu vực.
 * Phím D: xem thông tin kết nối.
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <SPI.h>
#include <MFRC522.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <Keypad.h>

// ======= ĐỔI TOPIC_ID giống tham số --topic của bridge =======
const char *TOPIC_ID = "faceattend-do81edp";
const char *MQTT_HOST = "broker.hivemq.com";
const char *STATIONS[] = {"station-01", "station-02"};

// ---- sơ đồ chân (khớp diagram.json và docs/12) ----
#define PIN_RC522_SS 5
#define PIN_RC522_RST 4
#define PIN_SCK 18
#define PIN_MISO 19
#define PIN_MOSI 23
#define PIN_I2C_SDA 21
#define PIN_I2C_SCL 22
#define PIN_RELAY 16
#define PIN_BUZZER 17
#define PIN_DOOR 34      // công tắc cửa: HIGH = cửa mở
#define PIN_ALARM_LED 2
#define PIN_ROW1 13
#define PIN_ROW2 14
#define PIN_ROW3 27
#define PIN_ROW4 26
#define PIN_COL1 25
#define PIN_COL2 33
#define PIN_COL3 32
#define PIN_COL4 15

const uint32_t REPLY_TIMEOUT_MS = 12000;  // NEED_FACE cần thời gian chụp + nhận diện
const uint32_t PIN_TIMEOUT_MS = 20000;
const uint32_t SAME_CARD_MS = 3000;       // bỏ qua quẹt trùng thẻ trong 3 giây

MFRC522 rfid(PIN_RC522_SS, PIN_RC522_RST);
Adafruit_SSD1306 oled(128, 64, &Wire, -1);
char keys[4][4] = {{'1', '2', '3', 'A'}, {'4', '5', '6', 'B'}, {'7', '8', '9', 'C'}, {'*', '0', '#', 'D'}};
byte rowPins[4] = {PIN_ROW1, PIN_ROW2, PIN_ROW3, PIN_ROW4};
byte colPins[4] = {PIN_COL1, PIN_COL2, PIN_COL3, PIN_COL4};
Keypad keypad = Keypad(makeKeymap(keys), rowPins, colPins, 4, 4);

WiFiClient net;
PubSubClient mqtt(net);

enum StationState { ST_IDLE, ST_WAIT_REPLY, ST_ENTER_PIN, ST_SHOW };
StationState state = ST_IDLE;
int stationIdx = 0;
String pendingUid = "", pin = "", lastUid = "";
uint32_t stateSince = 0, lastCardAt = 0, unlockUntil = 0, showUntil = 0;
bool doorOpen = false, alarmOn = false;

String base() { return String("faceattend/") + TOPIC_ID + "/station/" + STATIONS[stationIdx]; }

// ------------------------------------------------------------------ OLED
void screen(const String &title, const String lines[], int n) {
  oled.clearDisplay();
  oled.setTextSize(1);
  oled.setTextColor(SSD1306_WHITE);
  oled.fillRect(0, 0, 128, 10, SSD1306_WHITE);
  oled.setTextColor(SSD1306_BLACK);
  oled.setCursor(2, 1);
  oled.print(title.substring(0, 21));
  oled.setTextColor(SSD1306_WHITE);
  for (int i = 0; i < n && i < 5; i++) {
    oled.setCursor(0, 14 + i * 10);
    oled.print(lines[i].substring(0, 21));
  }
  oled.display();
}

void idleScreen() {
  String l[] = {"", "  Moi quet the...", "", alarmOn ? "!! CANH BAO CUA !!" : (WiFi.isConnected() && mqtt.connected() ? "Online" : "Dang ket noi...")};
  screen(String(STATIONS[stationIdx]) + (stationIdx == 0 ? " Cua chinh" : " P.server"), l, 4);
}

void pinScreen() {
  String stars = "";
  for (unsigned i = 0; i < pin.length(); i++) stars += '*';
  String l[] = {"The " + pendingUid, "Nhap PIN roi bam #", "PIN: " + stars, "* = huy"};
  screen("XAC THUC PIN", l, 4);
}

// ------------------------------------------------------------------ âm thanh / khoá
void beep(int ms, int freq = 2700) { tone(PIN_BUZZER, freq, ms); delay(ms + 30); noTone(PIN_BUZZER); }

void unlock(uint32_t ms) {
  digitalWrite(PIN_RELAY, HIGH);
  unlockUntil = millis() + ms;
  beep(120);
}

// ------------------------------------------------------------------ MQTT
void publishScan(const String &uid, const String &p) {
  JsonDocument d;
  d["uid"] = uid;
  if (p.length()) d["pin"] = p;
  String out;
  serializeJson(d, out);
  mqtt.publish((base() + "/scan").c_str(), out.c_str());
  state = ST_WAIT_REPLY;
  stateSince = millis();
  String l[] = {"The " + uid, "", "Dang kiem tra...", p.length() ? "(da gui PIN)" : ""};
  screen("DANG XU LY", l, 4);
}

void publishDoor(bool open) {
  String out = String("{\"open\":") + (open ? 1 : 0) + "}";
  mqtt.publish((base() + "/door").c_str(), out.c_str());
}

void onMessage(char *topic, byte *payload, unsigned int len) {
  if (String(topic) != base() + "/reply") return;  // trả lời cho trạm khác
  JsonDocument d;
  if (deserializeJson(d, payload, len)) return;
  String decision = d["decision"] | "ERROR";
  String lines[4];
  int n = 0;
  for (JsonVariant v : d["lines"].as<JsonArray>()) if (n < 4) lines[n++] = v.as<String>();
  Serial.printf("[reply] %s\n", decision.c_str());

  if (decision == "ALARM") {
    alarmOn = true;
    digitalWrite(PIN_ALARM_LED, HIGH);
    screen("!!! CANH BAO !!!", lines, n);
    for (int i = 0; i < 4; i++) beep(150, 1800);
    showUntil = millis() + 4000;
    state = ST_SHOW;
    return;
  }
  if (state != ST_WAIT_REPLY) return;  // trả lời muộn sau khi đã huỷ
  if (decision == "NEED_PIN") {
    pin = "";
    state = ST_ENTER_PIN;
    stateSince = millis();
    beep(60);
    pinScreen();
    return;
  }
  screen(decision == "GRANTED" ? "MO CUA" : (decision == "DENIED" ? "TU CHOI" : decision), lines, n);
  if (decision == "GRANTED") {
    alarmOn = false;
    digitalWrite(PIN_ALARM_LED, LOW);
    unlock(d["unlock_ms"] | 5000);
  } else {
    digitalWrite(PIN_ALARM_LED, HIGH);
    beep(80, 900); delay(60); beep(80, 900); delay(60); beep(80, 900);
    digitalWrite(PIN_ALARM_LED, alarmOn ? HIGH : LOW);
  }
  state = ST_SHOW;
  showUntil = millis() + 4000;
}

void ensureMqtt() {
  if (mqtt.connected()) return;
  static uint32_t lastTry = 0;
  if (millis() - lastTry < 3000) return;
  lastTry = millis();
  String id = String("fa-station-") + String((uint32_t)ESP.getEfuseMac(), HEX);
  if (mqtt.connect(id.c_str())) {
    mqtt.subscribe((String("faceattend/") + TOPIC_ID + "/station/+/reply").c_str());
    Serial.println("MQTT OK, topic " + base());
    if (state == ST_IDLE) idleScreen();
  }
}

// ------------------------------------------------------------------ RFID
String readUid() {
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) return "";
  String s = "";
  for (byte i = 0; i < rfid.uid.size; i++) {
    if (i) s += ':';
    if (rfid.uid.uidByte[i] < 0x10) s += '0';
    s += String(rfid.uid.uidByte[i], HEX);
  }
  s.toUpperCase();
  rfid.PICC_HaltA();
  return s;
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_RELAY, OUTPUT);
  pinMode(PIN_ALARM_LED, OUTPUT);
  pinMode(PIN_DOOR, INPUT);
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  oled.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  SPI.begin(PIN_SCK, PIN_MISO, PIN_MOSI, PIN_RC522_SS);
  rfid.PCD_Init();
  String l[] = {"FaceAttend-IoT", "Tram nhan vien", "Dang ket noi WiFi..."};
  screen("KHOI DONG", l, 3);
  WiFi.begin("Wokwi-GUEST", "", 6);
  while (WiFi.status() != WL_CONNECTED) delay(100);
  Serial.println("WiFi OK " + WiFi.localIP().toString());
  mqtt.setServer(MQTT_HOST, 1883);
  mqtt.setBufferSize(768);
  mqtt.setCallback(onMessage);
  doorOpen = digitalRead(PIN_DOOR);
  idleScreen();
}

void loop() {
  ensureMqtt();
  mqtt.loop();
  uint32_t now = millis();

  if (unlockUntil && now > unlockUntil) { digitalWrite(PIN_RELAY, LOW); unlockUntil = 0; }

  bool d = digitalRead(PIN_DOOR);
  if (d != doorOpen) { doorOpen = d; publishDoor(d); Serial.printf("Cua %s\n", d ? "MO" : "DONG"); }

  char k = keypad.getKey();
  if (k == 'A' && (state == ST_IDLE || state == ST_SHOW)) {
    stationIdx = 1 - stationIdx;
    beep(40);
    state = ST_IDLE;
    idleScreen();
  } else if (k == 'D' && state == ST_IDLE) {
    String l[] = {"IP " + WiFi.localIP().toString(), String("MQTT ") + (mqtt.connected() ? "OK" : "--"), TOPIC_ID, "Doi tram: phim A"};
    screen("THONG TIN", l, 4);
    state = ST_SHOW; showUntil = now + 5000;
  } else if (state == ST_ENTER_PIN && k) {
    if (k >= '0' && k <= '9' && pin.length() < 8) { pin += k; beep(20); pinScreen(); }
    else if (k == 'C' && pin.length()) { pin.remove(pin.length() - 1); pinScreen(); }
    else if (k == '#' && pin.length() >= 4) publishScan(pendingUid, pin);
    else if (k == '*') { state = ST_IDLE; idleScreen(); }
  }

  if (state == ST_ENTER_PIN && now - stateSince > PIN_TIMEOUT_MS) { state = ST_IDLE; idleScreen(); }
  if (state == ST_WAIT_REPLY && now - stateSince > REPLY_TIMEOUT_MS) {
    String l[] = {"Khong co phan hoi", "Kiem tra bridge", "va server"};
    screen("MAT KET NOI", l, 3);
    beep(300, 600);
    state = ST_SHOW; showUntil = now + 3000;
  }
  if (state == ST_SHOW && now > showUntil) { state = ST_IDLE; idleScreen(); }

  if (state == ST_IDLE && mqtt.connected()) {
    String uid = readUid();
    if (uid.length() && !(uid == lastUid && now - lastCardAt < SAME_CARD_MS)) {
      lastUid = uid; lastCardAt = now;
      pendingUid = uid;
      Serial.println("The: " + uid);
      publishScan(uid, "");
    }
  }
  delay(10);
}
