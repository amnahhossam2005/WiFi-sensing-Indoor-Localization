// ESP32 -> MQTT broker -> digital twin: connection test.
// Needs the "PubSubClient" library by Nick O'Leary (Arduino Library Manager).
// It sends a made-up walk and fall. Later, call sendEvent() with real results.
#include <WiFi.h>
#include <PubSubClient.h>

// ---- Fill in these three lines ----
const char* WIFI_NAME     = "YOUR_WIFI_NAME";      // must be a 2.4 GHz network
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
const char* MQTT_HOST     = "192.168.1.4";         // address printed by: npm run broker

const uint16_t MQTT_PORT  = 1883;
const char* MQTT_TOPIC    = "twin/room1/events";   // same as public/mqtt.json

WiFiClient wifi;
PubSubClient mqtt(wifi);

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.print("Connecting to Wi-Fi");
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_NAME, WIFI_PASSWORD);
  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }
  Serial.print("\nWi-Fi connected, ESP32 address: ");
  Serial.println(WiFi.localIP());
}

void connectMqtt() {
  while (!mqtt.connected()) {
    connectWifi();
    Serial.print("Connecting to MQTT broker... ");
    if (mqtt.connect("esp32-twin")) {
      Serial.println("connected");
    } else {
      Serial.print("failed, code ");
      Serial.println(mqtt.state());  // -2 means the PC could not be reached
      delay(3000);
    }
  }
}

// event: "enter", "walking", "sitting", "falling" or "leave"
// x: 0 to 5 metres, y: 0 to 4 metres
void sendEvent(const char* id, const char* event, float x, float y) {
  char message[128];
  snprintf(message, sizeof(message),
           "{\"id\":\"%s\",\"event\":\"%s\",\"x\":%.2f,\"y\":%.2f}", id, event, x, y);
  bool sent = mqtt.publish(MQTT_TOPIC, message);
  Serial.print(sent ? "sent " : "NOT sent ");
  Serial.println(message);
}

struct TestStep { const char* event; float x; float y; };
const TestStep STEPS[] = {
  {"enter",   0.5, 2.0},
  {"walking", 2.0, 1.5},
  {"sitting", 3.5, 1.2},
  {"walking", 2.5, 2.5},
  {"falling", 2.5, 2.5},
  {"leave",   0.5, 2.0},
};
const size_t STEP_COUNT = sizeof(STEPS) / sizeof(STEPS[0]);

size_t stepIndex = 0;
unsigned long lastSend = 0;

void setup() {
  Serial.begin(115200);
  delay(1000);
  connectWifi();
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
}

void loop() {
  if (!mqtt.connected()) connectMqtt();
  mqtt.loop();

  if (millis() - lastSend >= 2000) {
    lastSend = millis();
    const TestStep& s = STEPS[stepIndex];
    sendEvent("esp1", s.event, s.x, s.y);
    stepIndex = (stepIndex + 1) % STEP_COUNT;
  }
}
