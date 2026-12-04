/*
 * AquaGuard-AI ESP32 receiver for the PC's UDP alert packets.
 *
 * Required Arduino library: ArduinoJson 7.x
 * Configure Wi-Fi and pin mapping before flashing. Bench-test with the wheels
 * lifted and a current-limited supply before connecting the buoy in water.
 */
#include <ArduinoJson.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <cstring>

// Replace these placeholders before flashing. Do not commit real credentials.
constexpr char WIFI_SSID[] = "YOUR_WIFI_SSID";
constexpr char WIFI_PASSWORD[] = "YOUR_WIFI_PASSWORD";
constexpr uint16_t UDP_PORT = 5005;

// ESP32 GPIO -> L298N. Remove ENA/ENB jumpers if these enable pins are wired.
constexpr int MOTOR_LEFT_EN = 25;
constexpr int MOTOR_LEFT_IN1 = 26;
constexpr int MOTOR_LEFT_IN2 = 27;
constexpr int MOTOR_RIGHT_EN = 33;
constexpr int MOTOR_RIGHT_IN1 = 18;
constexpr int MOTOR_RIGHT_IN2 = 19;
constexpr int BUZZER_PIN = 23;  // active buzzer
constexpr int ALERT_LED_PIN = 2;

// Keep aligned with AQUAGUARD_DROWNING_MIN_CONFIDENCE on the laptop.
constexpr float MIN_ALERT_CONFIDENCE = 0.30f;
constexpr float X_DEADBAND = 0.08f;
constexpr uint32_t PACKET_TIMEOUT_MS = 2500;
constexpr uint32_t WIFI_RETRY_MS = 5000;

WiFiUDP udp;
uint32_t lastPacketMs = 0;
uint32_t lastWifiRetryMs = 0;
bool haveValidPacket = false;
bool udpStarted = false;

void stopMotors() {
  digitalWrite(MOTOR_LEFT_EN, LOW);
  digitalWrite(MOTOR_RIGHT_EN, LOW);
  digitalWrite(MOTOR_LEFT_IN1, LOW);
  digitalWrite(MOTOR_LEFT_IN2, LOW);
  digitalWrite(MOTOR_RIGHT_IN1, LOW);
  digitalWrite(MOTOR_RIGHT_IN2, LOW);
}

void driveForward() {
  digitalWrite(MOTOR_LEFT_IN1, HIGH);
  digitalWrite(MOTOR_LEFT_IN2, LOW);
  digitalWrite(MOTOR_RIGHT_IN1, HIGH);
  digitalWrite(MOTOR_RIGHT_IN2, LOW);
  digitalWrite(MOTOR_LEFT_EN, HIGH);
  digitalWrite(MOTOR_RIGHT_EN, HIGH);
}

void turnLeft() {
  // Differential steering. Verify motor polarity on a raised, dry bench.
  digitalWrite(MOTOR_LEFT_IN1, LOW);
  digitalWrite(MOTOR_LEFT_IN2, HIGH);
  digitalWrite(MOTOR_RIGHT_IN1, HIGH);
  digitalWrite(MOTOR_RIGHT_IN2, LOW);
  digitalWrite(MOTOR_LEFT_EN, HIGH);
  digitalWrite(MOTOR_RIGHT_EN, HIGH);
}

void turnRight() {
  digitalWrite(MOTOR_LEFT_IN1, HIGH);
  digitalWrite(MOTOR_LEFT_IN2, LOW);
  digitalWrite(MOTOR_RIGHT_IN1, LOW);
  digitalWrite(MOTOR_RIGHT_IN2, HIGH);
  digitalWrite(MOTOR_LEFT_EN, HIGH);
  digitalWrite(MOTOR_RIGHT_EN, HIGH);
}

bool hasRequiredFields(JsonDocument& doc) {
  return doc["status"].is<const char*>() &&
         doc["track_id"].is<int>() &&
         doc["confidence"].is<float>() &&
         doc["x_norm"].is<float>() &&
         doc["y_norm"].is<float>() &&
         doc["timestamp"].is<double>();
}

void handlePacket() {
  const int packetSize = udp.parsePacket();
  if (packetSize <= 0) return;

  char packet[512];
  const int bytesRead = udp.read(packet, min(packetSize, static_cast<int>(sizeof(packet) - 1)));
  if (bytesRead <= 0) return;
  packet[bytesRead] = '\0';

  JsonDocument doc;
  const DeserializationError error = deserializeJson(doc, packet);
  if (error || !hasRequiredFields(doc)) {
    Serial.printf("Rejected malformed UDP packet: %s\n", error ? error.c_str() : "missing field/type");
    stopMotors();
    digitalWrite(BUZZER_PIN, LOW);
    digitalWrite(ALERT_LED_PIN, LOW);
    return;
  }

  const char* status = doc["status"] | "";
  const int trackId = doc["track_id"].as<int>();
  const float confidence = doc["confidence"].as<float>();
  const float xNorm = doc["x_norm"].as<float>();
  const float yNorm = doc["y_norm"].as<float>();
  const double timestamp = doc["timestamp"].as<double>();

  if ((strcmp(status, "DROWNING") != 0 && strcmp(status, "SUBMERGED") != 0) ||
      confidence < 0.0f || confidence > 1.0f ||
      xNorm < 0.0f || xNorm > 1.0f || yNorm < 0.0f || yNorm > 1.0f) {
    Serial.println("Rejected UDP packet: unsupported status or value outside range");
    stopMotors();
    return;
  }

  lastPacketMs = millis();
  haveValidPacket = true;
  Serial.printf("status=%s id=%d conf=%.3f x=%.3f y=%.3f ts=%.2f\n",
                status, trackId, confidence, xNorm, yNorm, timestamp);

  const bool alert = confidence >= MIN_ALERT_CONFIDENCE;
  digitalWrite(BUZZER_PIN, alert ? HIGH : LOW);
  digitalWrite(ALERT_LED_PIN, alert ? HIGH : LOW);
  if (!alert) {
    stopMotors();
  } else if (xNorm < 0.5f - X_DEADBAND) {
    turnLeft();
  } else if (xNorm > 0.5f + X_DEADBAND) {
    turnRight();
  } else {
    driveForward();
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(MOTOR_LEFT_EN, OUTPUT);
  pinMode(MOTOR_LEFT_IN1, OUTPUT);
  pinMode(MOTOR_LEFT_IN2, OUTPUT);
  pinMode(MOTOR_RIGHT_EN, OUTPUT);
  pinMode(MOTOR_RIGHT_IN1, OUTPUT);
  pinMode(MOTOR_RIGHT_IN2, OUTPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(ALERT_LED_PIN, OUTPUT);
  stopMotors();
  digitalWrite(BUZZER_PIN, LOW);
  digitalWrite(ALERT_LED_PIN, LOW);

  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.printf("Connecting to Wi-Fi: %s\n", WIFI_SSID);
  Serial.println("Wi-Fi connection started; waiting without blocking motor failsafe.");
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    if (udpStarted) {
      udp.stop();
      udpStarted = false;
    }
    stopMotors();
    digitalWrite(BUZZER_PIN, LOW);
    digitalWrite(ALERT_LED_PIN, LOW);
    if (millis() - lastWifiRetryMs >= WIFI_RETRY_MS) {
      lastWifiRetryMs = millis();
      WiFi.reconnect();
    }
    delay(10);
    return;
  }

  if (!udpStarted) {
    udp.begin(UDP_PORT);
    udpStarted = true;
    Serial.printf("Wi-Fi connected; ESP32 IP=%s\n", WiFi.localIP().toString().c_str());
    Serial.printf("Listening for AquaGuard UDP alerts on port %u\n", UDP_PORT);
  }

  handlePacket();
  if (haveValidPacket && millis() - lastPacketMs > PACKET_TIMEOUT_MS) {
    stopMotors();
    digitalWrite(BUZZER_PIN, LOW);
    digitalWrite(ALERT_LED_PIN, LOW);
    haveValidPacket = false;
    Serial.println("Alert packet timeout; motors and alarms stopped");
  }
}
