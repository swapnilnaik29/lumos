/*
 * LUMOS ESP32-CAM (OV2640) Simple High-Speed TCP Streamer
 *
 * Streams raw JPEG frames directly to dedicated backend port 8002
 * (keeps port 8000 free for Flutter, Raspberry Pi, Voice & MCP):
 *   TCP <BACKEND_IP>:8002
 *
 * Frame format:
 *   [4-byte big-endian length] + [raw JPEG bytes]
 *
 * Zero HTTP overhead, zero response waiting, zero camera-side queue,
 * maximum achievable FPS.
 *
 * Board: AI Thinker ESP32-CAM (ESP32 Arduino Core)
 */

#include "esp_camera.h"
#include <WiFi.h>

// ============================================================================
// USER CONFIGURATION — UPDATE WIFI CREDENTIALS BEFORE FLASHING
// ============================================================================
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

const IPAddress BACKEND_IP(10, 183, 224, 94);
const uint16_t CAMERA_PORT = 8002;

// ============================================================================
// AI-THINKER ESP32-CAM (OV2640) PINOUT
// ============================================================================
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27

#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

#define FLASH_LED_PIN      4

static WiFiClient streamClient;
static unsigned long lastStatsMs = 0;
static uint32_t sentFrames = 0;
static uint32_t failCount = 0;
static uint64_t sentBytes = 0;

bool initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.grab_mode = CAMERA_GRAB_LATEST;

  config.frame_size = FRAMESIZE_QVGA; // 320x240
  config.jpeg_quality = 16;
  if (psramFound()) {
    config.fb_count = 2;
    config.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    config.fb_count = 1;
    config.fb_location = CAMERA_FB_IN_DRAM;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[CAM] Init failed: 0x%x\n", err);
    return false;
  }

  Serial.printf("[CAM] OV2640 ready (320x240 QVGA, PSRAM=%s)\n",
                psramFound() ? "yes" : "no");
  return true;
}

void ensureWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("[WIFI] Connecting to %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start) < 15000) {
    delay(250);
    Serial.print(".");
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\n[WIFI] Connected! IP: %s | RSSI: %d dBm\n",
                  WiFi.localIP().toString().c_str(), WiFi.RSSI());
  } else {
    Serial.println("\n[WIFI] Timeout, retrying...");
  }
}

bool ensureStreamConnected() {
  if (streamClient.connected()) return true;
  streamClient.stop();
  if (!streamClient.connect(BACKEND_IP, CAMERA_PORT, 1500)) {
    Serial.printf("[STREAM] Connect failed to %s:%u (check backend & firewall)\n",
                  BACKEND_IP.toString().c_str(), CAMERA_PORT);
    return false;
  }
  streamClient.setNoDelay(true);
  Serial.printf("[STREAM] Connected to %s:%u\n",
                BACKEND_IP.toString().c_str(), CAMERA_PORT);
  return true;
}

void setup() {
  Serial.begin(115200);
  Serial.println("\n[LUMOS] ESP32-CAM Port 8002 Streamer starting...");

  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  if (!initCamera()) {
    delay(3000);
    ESP.restart();
  }

  ensureWiFi();
  lastStatsMs = millis();
}

void loop() {
  ensureWiFi();
  if (WiFi.status() != WL_CONNECTED) {
    delay(250);
    return;
  }

  if (!ensureStreamConnected()) {
    failCount++;
    delay(500);
    return;
  }

  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    return;
  }

  uint32_t len = (uint32_t)fb->len;
  uint8_t hdr[4] = {
    (uint8_t)((len >> 24) & 0xFF),
    (uint8_t)((len >> 16) & 0xFF),
    (uint8_t)((len >> 8) & 0xFF),
    (uint8_t)(len & 0xFF)
  };

  bool ok = (streamClient.write(hdr, 4) == 4) &&
            (streamClient.write(fb->buf, len) == len);

  esp_camera_fb_return(fb);

  if (ok) {
    sentFrames++;
    sentBytes += len;
  } else {
    failCount++;
    streamClient.stop();
  }

  unsigned long now = millis();
  if ((now - lastStatsMs) >= 3000) {
    float sec = (now - lastStatsMs) / 1000.0f;
    float fps = sentFrames / sec;
    float avgB = sentFrames ? (float)sentBytes / sentFrames : 0.0f;
    Serial.printf("[ESP32-CAM] FPS: %.1f | AvgJPEG: %.0fB | Fail: %lu | RSSI: %d dBm\n",
                  fps, avgB, (unsigned long)failCount, WiFi.RSSI());
    lastStatsMs = now;
    sentFrames = 0;
    failCount = 0;
    sentBytes = 0;
  }
}
