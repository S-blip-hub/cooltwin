/*
  CoolTwin sensor node  (ESP32 / ESP32-C3, Arduino core)

  One sketch for every node in the kit. Pick the role below:
    NODE_ROOM : room air temperature + humidity (SHT40) and ceiling surface (DS18B20)
    NODE_ROOF : shaded outdoor air (SHT40) + sunlight from a mini solar cell on a shunt
  Optional on any node: CO2 (Sensirion SCD40/SCD41) for the ventilation decay test.

  Every LOG_INTERVAL_S the node wakes, reads its sensors, appends one CSV line
  to the microSD card and (if Wi-Fi details are set) posts the same line to an
  HTTP endpoint, then goes back to deep sleep. CSV columns:
    timestamp,node,t_air,rh,t_surface,solar_mv,solar_wm2,co2,batt_v
  These files are merged with tools/merge_logs.py and fed to `python -m cooltwin run`.

  Libraries (Arduino Library Manager): Adafruit SHT4x, OneWire, DallasTemperature,
  RTClib (DS3231), Sensirion I2C SCD4x (only if USE_CO2 = 1).
  Status: written for the pilot kit; verify on the bench before field use.
*/

#include <Wire.h>
#include <SPI.h>
#include <SD.h>
#include <Adafruit_SHT4x.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <RTClib.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <time.h>

// ------------------------------------------------------------------ config
#define NODE_ROOM 1
#define NODE_ROOF 2
#define NODE_ROLE NODE_ROOM          // NODE_ROOM or NODE_ROOF
#define USE_CO2 0                    // 1 on the node carrying the SCD4x probe
const char* NODE_ID = "RP-A-301";    // label written in every row (block-room)
const uint32_t LOG_INTERVAL_S = 600; // 10 minutes (use 60-120 s during a CO2 decay test)

const char* WIFI_SSID = "";          // leave empty to log to SD only
const char* WIFI_PASS = "";
const char* POST_URL  = "";          // e.g. a Google Apps Script web-app URL

// Pins (ESP32-C3 SuperMini defaults; change for your board)
const int PIN_SDA = 8, PIN_SCL = 9;  // I2C: SHT40, DS3231, SCD4x
const int PIN_ONEWIRE = 3;           // DS18B20 data (4.7 kOhm pull-up to 3V3)
const int PIN_SD_CS = 7;             // microSD chip select (SPI)
const int PIN_SOLAR = 0;             // ADC: voltage across the solar-cell shunt
const int PIN_BATT = 1;              // ADC: battery via 100k/100k divider

// Solar cell: short-circuit current is proportional to irradiance. The cell
// drives a small shunt (4.7 ohm) and we read the shunt voltage. Calibrate once
// against a reference pyranometer: SOLAR_WM2_PER_MV = reference W/m2 / reading mV.
const float SOLAR_WM2_PER_MV = 2.1;  // placeholder until calibrated

// ------------------------------------------------------------------ objects
Adafruit_SHT4x sht;
OneWire oneWire(PIN_ONEWIRE);
DallasTemperature ds(&oneWire);
RTC_DS3231 rtc;
#if USE_CO2
#include <SensirionI2cScd4x.h>
SensirionI2cScd4x scd;
#endif
RTC_DATA_ATTR uint32_t bootCount = 0;

String fmtTime(const DateTime& t) {
  char b[24];
  snprintf(b, sizeof b, "%04d-%02d-%02d %02d:%02d:%02d", t.year(), t.month(), t.day(), t.hour(), t.minute(), t.second());
  return String(b);
}

float readMilliVolts(int pin, int n = 16) {
  uint32_t s = 0;
  for (int i = 0; i < n; i++) s += analogReadMilliVolts(pin);
  return s / float(n);
}

bool wifiUp() {
  if (strlen(WIFI_SSID) == 0) return false;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
  return WiFi.status() == WL_CONNECTED;
}

void syncRtcFromNtp() {
  configTime(19800, 0, "pool.ntp.org", "time.google.com");  // IST = UTC+5:30
  struct tm ti;
  if (getLocalTime(&ti, 8000)) {
    rtc.adjust(DateTime(ti.tm_year + 1900, ti.tm_mon + 1, ti.tm_mday, ti.tm_hour, ti.tm_min, ti.tm_sec));
  }
}

void setup() {
  bootCount++;
  Wire.begin(PIN_SDA, PIN_SCL);
  analogReadResolution(12);

  bool rtcOk = rtc.begin();
  bool online = wifiUp();
  if (online && (bootCount == 1 || bootCount % 144 == 0)) syncRtcFromNtp();  // once a day

  float t_air = NAN, rh = NAN, t_surf = NAN, solar_mv = NAN, solar_wm2 = NAN, co2 = NAN;
  if (sht.begin()) {
    sht.setPrecision(SHT4X_HIGH_PRECISION);
    sht.setHeater(SHT4X_NO_HEATER);
    sensors_event_t h, t;
    sht.getEvent(&h, &t);
    t_air = t.temperature;
    rh = h.relative_humidity;
  }
#if NODE_ROLE == NODE_ROOM
  ds.begin();
  ds.setResolution(12);
  ds.requestTemperatures();
  float v = ds.getTempCByIndex(0);
  if (v > -50 && v < 125) t_surf = v;
#else
  solar_mv = readMilliVolts(PIN_SOLAR);
  solar_wm2 = solar_mv * SOLAR_WM2_PER_MV;
#endif
#if USE_CO2
  scd.begin(Wire, SCD40_I2C_ADDR_62);
  scd.wakeUp();
  scd.measureSingleShot();  // ~5 s
  uint16_t ppm; float tt, hh;
  if (scd.readMeasurement(ppm, tt, hh) == 0 && ppm > 0) co2 = ppm;
  scd.powerDown();
#endif
  float batt_v = readMilliVolts(PIN_BATT) * 2.0f / 1000.0f;

  String ts = rtcOk ? fmtTime(rtc.now()) : String("boot-") + bootCount;
  auto f = [](float x, int d) { return isnan(x) ? String("") : String(x, d); };
  String line = ts + "," + NODE_ID + "," + f(t_air, 2) + "," + f(rh, 1) + "," + f(t_surf, 2) + "," +
                f(solar_mv, 1) + "," + f(solar_wm2, 1) + "," + f(co2, 0) + "," + f(batt_v, 2);

  if (SD.begin(PIN_SD_CS)) {
    String path = String("/") + NODE_ID + ".csv";
    bool fresh = !SD.exists(path);
    File file = SD.open(path, FILE_APPEND);
    if (file) {
      if (fresh) file.println("timestamp,node,t_air,rh,t_surface,solar_mv,solar_wm2,co2,batt_v");
      file.println(line);
      file.close();
    }
  }
  if (online && strlen(POST_URL) > 0) {
    HTTPClient http;
    http.begin(POST_URL);
    http.addHeader("Content-Type", "text/csv");
    http.POST(line);
    http.end();
  }
  WiFi.disconnect(true);
  WiFi.mode(WIFI_OFF);

  esp_sleep_enable_timer_wakeup((uint64_t)LOG_INTERVAL_S * 1000000ULL);
  esp_deep_sleep_start();
}

void loop() {}
