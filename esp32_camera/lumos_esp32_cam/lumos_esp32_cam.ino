/*
 * LUMOS ESP32-CAM (OV2640) Frame Streamer
 *
 * Captures JPEG frames from the OV2640 sensor and posts them to the
 * LUMOS FastAPI backend at:
 *   POST http://<BACKEND_HOST>:<BACKEND_PORT>/api/v1/camera/frame
 *
 * Uses the exact same hardware-independent multipart/form-data contract
 * as laptop_camera/camera_publisher.py (no backend changes required).
 *
 * Board: AI Thinker ESP32-CAM (ESP32 Arduino Core)
 */

#include "esp_camera.h"
#include <WiFi.h>
#include <HTTPClient.h>

// ============================================================================
// USER CONFIGURATION — UPDATE THESE BEFORE FLASHING
// ============================================================================
const char* WIFI_SSID     = "YOUR_WIFI_SSID";
const char* WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";

// Your laptop/server LAN IP shown by start_all_final.bat
const char* BACKEND_HOST  = "192.168.1.100";
const uint16_t BACKEND_PORT = 8000;
const char* DEVICE_ID     = "esp32-cam-01";

// Target ~10 FPS (100 ms interval)
const unsigned long FRAME_INTERVAL_MS = 100;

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

static uint32_t frameSequence = 0;
static unsigned long lastFrameMs = 0;
static WiFiClient wifiClient;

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

  if (psramFound()) {
    config.frame_size = FRAMESIZE_VGA;  // 640x480
    config.jpeg_quality = 14;
    config.fb_count = 2;
    config.fb_location = CAMERA_FB_IN_PSRAM;
  } else {
    config.frame_size = FRAMESIZE_QVGA; // 320x240
    config.jpeg_quality = 16;
    config.fb_count = 1;
    config.fb_location = CAMERA_FB_IN_DRAM;
  }

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("[CAM] Init failed: 0x%x\n", err);
    return false;
  }

  sensor_t* s = esp_camera_sensor_get();
  if (s != nullptr) {
    // Adjust orientation if camera is mounted upside-down:
    // s->set_vflip(s, 1);
    // s->set_hmirror(s, 1);
  }
  Serial.println("[CAM] OV2640 initialized");
  return true;
}

void ensureWiFiConnected() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("[WIFI] Connecting to %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start) < 15000) {
    delay(300);
    Serial.print(".");
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\n[WIFI] Connected! IP: %s\n", WiFi.localIP().toString().c_str());
  } else {
    Serial.println("\n[WIFI] Connection timeout, will retry...");
  }
}

bool sendFrameMultipart(const uint8_t* jpegBuf, size_t jpegLen, uint32_t seq) {
  if (WiFi.status() != WL_CONNECTED) return false;

  const char* boundary = "----LumosEsp32Boundary7MA4YWxkTrZu0gW";
  String head = "";
  head += "--" + String(boundary) + "\r\n";
  head += "Content-Disposition: form-data; name=\"device_id\"\r\n\r\n" + String(DEVICE_ID) + "\r\n";
  head += "--" + String(boundary) + "\r\n";
  head += "Content-Disposition: form-data; name=\"sequence\"\r\n\r\n" + String(seq) + "\r\n";
  head += "--" + String(boundary) + "\r\n";
  head += "Content-Disposition: form-data; name=\"timestamp\"\r\n\r\n" + String(millis() / 1000.0, 3) + "\r\n";
  head += "--" + String(boundary) + "\r\n";
  head += "Content-Disposition: form-data; name=\"frame\"; filename=\"frame.jpg\"\r\n";
  head += "Content-Type: image/jpeg\r\n\r\n";

  String tail = "\r\n--" + String(boundary) + "--\r\n";
  size_t totalLen = head.length() + jpegLen + tail.length();

  if (!wifiClient.connect(BACKEND_HOST, BACKEND_PORT, 3000)) {
    Serial.println("[HTTP] Backend connection failed");
    return false;
  }

  wifiClient.printf("POST /api/v1/camera/frame HTTP/1.1\r\n");
  wifiClient.printf("Host: %s:%u\r\n", BACKEND_HOST, BACKEND_PORT);
  wifiClient.printf("Content-Type: multipart/form-data; boundary=%s\r\n", boundary);
  wifiClient.printf("Content-Length: %u\r\n", (unsigned int)totalLen);
  wifiClient.printf("Connection: close\r\n\r\n");

  wifiClient.print(head);

  // Stream JPEG buffer in chunks to avoid large contiguous allocations
  const size_t chunkSize = 2048;
  size_t offset = 0;
  while (offset < jpegLen) {
    size_t toWrite = (jpegLen - offset) > chunkSize ? chunkSize : (jpegLen - offset);
    size_t written = wifiClient.write(jpegBuf + offset, toWrite);
    if (written == 0) {
      wifiClient.stop();
      return false;
    }
    offset += written;
  }

  wifiClient.print(tail);

  // Read HTTP status line
  unsigned long waitStart = millis();
  while (wifiClient.connected() && !wifiClient.available() && (millis() - waitStart) < 2000) {
    delay(2);
  }
  String statusLine = wifiClient.readStringUntil('\n');
  wifiClient.stop();

  bool ok = statusLine.indexOf("200") > 0;
  if (!ok) {
    Serial.printf("[HTTP] Unexpected response: %s\n", statusLine.c_str());
  }
  return ok;
}

void setup() {
  Serial.begin(115200);
  Serial.println("\n[LUMOS] ESP32-CAM OV2640 starting...");

  pinMode(FLASH_LED_PIN, OUTPUT);
  digitalWrite(FLASH_LED_PIN, LOW);

  if (!initCamera()) {
    Serial.println("[LUMOS] Restarting in 5s due to camera init failure...");
    delay(5000);
    ESP.restart();
  }

  ensureWiFiConnected();
}

void loop() {
  ensureWiFiConnected();
  if (WiFi.status() != WL_CONNECTED) {
    delay(1000);
    return;
  }

  unsigned long now = millis();
  if ((now - lastFrameMs) < FRAME_INTERVAL_MS) {
    delay(5);
    return;
  }
  lastFrameMs = now;

  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    Serial.println("[CAM] Frame capture failed");
    delay(50);
    return;
  }

  frameSequence++;
  bool ok = sendFrameMultipart(fb->buf, fb->len, frameSequence);
  esp_camera_fb_return(fb);

  if (ok && (frameSequence % 50 == 0)) {
    Serial.printf("[LUMOS] Streamed frame #%lu (%u bytes)\n",
                  (unsigned long)frameSequence, (unsigned int)fb->len);
  }
}
