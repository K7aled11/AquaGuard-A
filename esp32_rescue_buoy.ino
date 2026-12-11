/* AquaGuard differential-thrust receiver for AI Thinker ESP32-CAM.
 * The ESP32 runs only the motor/LED controller; inference stays on the laptop.
 * L298N direction inputs must be hard-wired FORWARD (IN1/IN3=3V3, IN2/IN4=GND).
 * Remove ENA/ENB jumpers: GPIO13/14 switch the two enables. No reverse is possible
 * from firmware. Do not connect pump current to ESP32 GPIO pins.
 */
#include <ArduinoJson.h>
#include <WiFi.h>
#include <WiFiUdp.h>
#include <cstring>

#if __has_include("secrets.h")
#include "secrets.h"
#endif
#ifndef AQUAGUARD_WIFI_SSID
#define AQUAGUARD_WIFI_SSID "YOUR_WIFI_SSID"
#endif
#ifndef AQUAGUARD_WIFI_PASSWORD
#define AQUAGUARD_WIFI_PASSWORD "YOUR_WIFI_PASSWORD"
#endif

constexpr uint16_t UDP_PORT = 5005;

// AI Thinker board: 13/14 are microSD signals, not camera or boot-strap pins.
// This build does not use microSD or the camera sensor. GPIO4 drives flash LED.
constexpr uint8_t PUMP_LEFT_ENABLE_PIN = 13;  // L298N ENA, remove jumper
constexpr uint8_t PUMP_RIGHT_ENABLE_PIN = 14; // L298N ENB, remove jumper
constexpr uint8_t FLASH_LED_PIN = 4;

constexpr float MIN_ALERT_CONFIDENCE = 0.30f;
constexpr float X_DEADBAND = 0.08f;
constexpr uint32_t PACKET_TIMEOUT_MS = 1500;
constexpr uint32_t WIFI_RETRY_MS = 5000;
constexpr uint32_t FLASH_TOGGLE_MS = 180;
constexpr uint32_t TEST_MAX_RUN_MS = 900;

WiFiUDP udp;
uint32_t lastPacketMs = 0;
uint32_t lastWifiRetryMs = 0;
uint32_t testCommandStartedMs = 0;
uint32_t lastFlashToggleMs = 0;
bool udpStarted = false;
bool drowningFlashActive = false;
bool flashLedOn = false;
bool testCommandActive = false;

void stopPumps() {
  digitalWrite(PUMP_LEFT_ENABLE_PIN, LOW);
  digitalWrite(PUMP_RIGHT_ENABLE_PIN, LOW);
}

void moveForward() { // both pumps on
  digitalWrite(PUMP_LEFT_ENABLE_PIN, HIGH);
  digitalWrite(PUMP_RIGHT_ENABLE_PIN, HIGH);
}

void turnLeft() { // right pump only; no reverse command exists
  digitalWrite(PUMP_LEFT_ENABLE_PIN, LOW);
  digitalWrite(PUMP_RIGHT_ENABLE_PIN, HIGH);
}

void turnRight() { // left pump only; no reverse command exists
  digitalWrite(PUMP_LEFT_ENABLE_PIN, HIGH);
  digitalWrite(PUMP_RIGHT_ENABLE_PIN, LOW);
}

void setFlashLed(bool on) {
  flashLedOn = on;
  digitalWrite(FLASH_LED_PIN, on ? HIGH : LOW);
}

void updateFlashLed() {
  if (!drowningFlashActive) {
    if (flashLedOn) setFlashLed(false);
    return;
  }
  if (millis() - lastFlashToggleMs >= FLASH_TOGGLE_MS) {
    lastFlashToggleMs = millis();
    setFlashLed(!flashLedOn);
  }
}

bool hasBaseFields(JsonDocument& doc) {
  return doc["status"].is<const char*>() &&
         doc["track_id"].is<int>() &&
         doc["confidence"].is<float>() &&
         doc["x_norm"].is<float>() &&
         doc["y_norm"].is<float>() &&
         doc["timestamp"].is<double>();
}

void rejectPacket(const char* reason) {
  Serial.printf("Rejected UDP packet from %s:%u: %s\n",
                udp.remoteIP().toString().c_str(), udp.remotePort(), reason);
  stopPumps();
  drowningFlashActive = false;
  testCommandActive = false;
}

void logPacket(const char* status, JsonDocument& doc) {
  Serial.printf("RX %s:%u status=%s id=%d confidence=%.3f x=%.3f y=%.3f timestamp=%.2f\n",
                udp.remoteIP().toString().c_str(), udp.remotePort(), status,
                doc["track_id"].as<int>(), doc["confidence"].as<float>(),
                doc["x_norm"].as<float>(), doc["y_norm"].as<float>(),
                doc["timestamp"].as<double>());
}

void sendAck(const char* status, const char* command) {
  const IPAddress senderIp = udp.remoteIP();
  const uint16_t senderPort = udp.remotePort();
  JsonDocument response;
  response["ack"] = true;
  response["status"] = status;
  response["command"] = command;
  response["device_ip"] = WiFi.localIP().toString();
  char reply[160];
  const size_t length = serializeJson(response, reply, sizeof(reply));
  if (length == 0 || !udp.beginPacket(senderIp, senderPort)) return;
  udp.write(reinterpret_cast<const uint8_t*>(reply), length);
  udp.endPacket();
}

void handleTestCommand(JsonDocument& doc) {
  if (!doc["command"].is<const char*>()) {
    rejectPacket("TEST packet missing command");
    return;
  }
  const char* command = doc["command"].as<const char*>();
  if (strcmp(command, "FORWARD") == 0) moveForward();
  else if (strcmp(command, "LEFT") == 0) turnLeft();
  else if (strcmp(command, "RIGHT") == 0) turnRight();
  else if (strcmp(command, "STOP") == 0) stopPumps();
  else {
    rejectPacket("unsupported TEST command");
    return;
  }
  testCommandActive = strcmp(command, "STOP") != 0;
  testCommandStartedMs = millis();
  drowningFlashActive = false;
  lastPacketMs = millis();
  Serial.printf("TEST command=%s; pumps=%s; auto-stop in %lu ms\n",
                command, strcmp(command, "STOP") == 0 ? "STOPPED" : "ACTIVE",
                static_cast<unsigned long>(TEST_MAX_RUN_MS));
  sendAck("TEST", command);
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
  if (error || !hasBaseFields(doc)) {
    rejectPacket(error ? error.c_str() : "missing field/type");
    return;
  }

  const char* status = doc["status"].as<const char*>();
  const float confidence = doc["confidence"].as<float>();
  const float xNorm = doc["x_norm"].as<float>();
  const float yNorm = doc["y_norm"].as<float>();
  if (confidence < 0.0f || confidence > 1.0f ||
      xNorm < 0.0f || xNorm > 1.0f || yNorm < 0.0f || yNorm > 1.0f) {
    rejectPacket("value outside allowed range");
    return;
  }

  logPacket(status, doc);
  if (strcmp(status, "TEST") == 0) {
    handleTestCommand(doc);
    return;
  }

  const bool drowning = strcmp(status, "CONFIRMED_DROWNING") == 0 || strcmp(status, "DROWNING") == 0;
  const bool submerged = strcmp(status, "CONFIRMED_SUBMERGED") == 0 || strcmp(status, "SUBMERGED") == 0;
  if (!drowning && !submerged) {
    rejectPacket("unsupported status");
    return;
  }

  lastPacketMs = millis();
  testCommandActive = false;
  drowningFlashActive = drowning && confidence >= MIN_ALERT_CONFIDENCE;
  if (confidence < MIN_ALERT_CONFIDENCE) {
    stopPumps();
    sendAck(status, "STOP");
    return;
  }

  const char* command = "FORWARD";
  if (xNorm < 0.5f - X_DEADBAND) {
    turnLeft();
    command = "LEFT";
  } else if (xNorm > 0.5f + X_DEADBAND) {
    turnRight();
    command = "RIGHT";
  } else {
    moveForward();
  }
  Serial.printf("Action: left-pump=%s right-pump=%s; reverse=DISABLED\n",
                digitalRead(PUMP_LEFT_ENABLE_PIN) ? "ON" : "OFF",
                digitalRead(PUMP_RIGHT_ENABLE_PIN) ? "ON" : "OFF");
  sendAck(status, command);
}

void setup() {
  Serial.begin(115200);
  pinMode(PUMP_LEFT_ENABLE_PIN, OUTPUT);
  pinMode(PUMP_RIGHT_ENABLE_PIN, OUTPUT);
  pinMode(FLASH_LED_PIN, OUTPUT);
  stopPumps();
  setFlashLed(false);

  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(AQUAGUARD_WIFI_SSID, AQUAGUARD_WIFI_PASSWORD);
  Serial.printf("AquaGuard pump controller starting; SSID=%s UDP=%u\n",
                AQUAGUARD_WIFI_SSID, UDP_PORT);
  Serial.println("No reverse drive. UDP broadcasts from the laptop need no fixed ESP32 IP.");
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) {
    if (udpStarted) {
      udp.stop();
      udpStarted = false;
    }
    stopPumps();
    drowningFlashActive = false;
    testCommandActive = false;
    if (millis() - lastWifiRetryMs >= WIFI_RETRY_MS) {
      lastWifiRetryMs = millis();
      WiFi.reconnect();
    }
    updateFlashLed();
    delay(5);
    return;
  }

  if (!udpStarted) {
    if (udp.begin(UDP_PORT)) {
      udpStarted = true;
      Serial.printf("Wi-Fi connected: ESP32 IP=%s mask=%s gateway=%s\n",
                    WiFi.localIP().toString().c_str(),
                    WiFi.subnetMask().toString().c_str(),
                    WiFi.gatewayIP().toString().c_str());
      Serial.printf("Listening for broadcast/unicast UDP on port %u\n", UDP_PORT);
    } else {
      Serial.println("UDP bind failed; retrying.");
      delay(250);
    }
  }

  if (udpStarted) handlePacket();
  if (testCommandActive && millis() - testCommandStartedMs >= TEST_MAX_RUN_MS) {
    stopPumps();
    testCommandActive = false;
    Serial.println("Test command time limit reached; both pumps stopped.");
  }
  if (lastPacketMs != 0 && millis() - lastPacketMs > PACKET_TIMEOUT_MS) {
    stopPumps();
    drowningFlashActive = false;
    testCommandActive = false;
    lastPacketMs = 0;
    Serial.println("UDP packet timeout; pumps stopped and alert flash cleared.");
  }
  updateFlashLed();
}
