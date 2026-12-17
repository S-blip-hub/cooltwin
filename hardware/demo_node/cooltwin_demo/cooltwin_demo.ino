/*
  CoolTwin live sensor demo
  -------------------------
  Reads the room air (temperature + humidity) and the ceiling probe (DS18B20)
  every 2 seconds and sends them to the laptop over the USB cable, as:

      room_c:31.42,rh_pct:63.1,ceiling_c:33.06

  Open CoolTwin_Live_Sensor.html in Chrome or Edge to see them large, or use
  Arduino IDE > Tools > Serial Plotter (115200 baud).

  Ready as it is for: Arduino UNO R4 WiFi + DHT22 + DS18B20 probe
  (DHT22 "out" on pin 4, probe yellow wire on pin 2, both powered from 5V).
  Nothing needs changing for that set-up.

  Only if you have a different sensor: STEP 1 below, choose its line.
  Only if you have no steel probe: STEP 2 below, set USE_DS18B20 to 0.
  Pins are set automatically for Arduino UNO R4 / R3 / Nano, ESP32 and ESP32-C3.
*/

// ---------- STEP 1: which room-air sensor do you have? ----------
#define AIR_SENSOR_DHT22      // DHT22 / AM2302 (bare sensor: 4 pins, pin 3 unused; module: 3 pins)
// #define AIR_SENSOR_SHT4X   // SHT40 / SHT41 / SHT45 (4 pins: VIN, GND, SCL, SDA)
// #define AIR_SENSOR_SHT3X   // SHT30 / SHT31 / SHT35
// #define AIR_SENSOR_BME280  // BME280 (temperature, humidity, pressure)
// #define AIR_SENSOR_DHT11   // DHT11 (blue, less accurate; last resort)

// ---------- STEP 2: do you have the DS18B20 ceiling probe? ----------
#define USE_DS18B20 1          // 1 = yes, 0 = no

// ---------- pins (change only if you wired differently) ----------
#if defined(CONFIG_IDF_TARGET_ESP32C3)          // ESP32-C3 boards (e.g. SuperMini)
  const int PIN_DHT = 4, PIN_DS18B20 = 3, PIN_SDA = 8, PIN_SCL = 9;
#elif defined(ARDUINO_ARCH_ESP32)               // ESP32 DevKit / DOIT ESP32 DEVKIT V1
  const int PIN_DHT = 4, PIN_DS18B20 = 15, PIN_SDA = 21, PIN_SCL = 22;
#else                                           // Arduino UNO R4 WiFi / R4 Minima / Uno R3 / Nano (I2C: A4 = SDA, A5 = SCL)
  const int PIN_DHT = 4, PIN_DS18B20 = 2;
#endif

const unsigned long INTERVAL_MS = 2000;         // one reading every 2 seconds

#include <Wire.h>
#if defined(AIR_SENSOR_DHT22) || defined(AIR_SENSOR_DHT11)
  #include <DHT.h>                              // library: "DHT sensor library" by Adafruit
  #if defined(AIR_SENSOR_DHT22)
    DHT dht(PIN_DHT, DHT22);
  #else
    DHT dht(PIN_DHT, DHT11);
  #endif
#elif defined(AIR_SENSOR_SHT4X)
  #include <Adafruit_SHT4x.h>                   // library: "Adafruit SHT4x Library"
  Adafruit_SHT4x sht4;
#elif defined(AIR_SENSOR_SHT3X)
  #include <Adafruit_SHT31.h>                   // library: "Adafruit SHT31 Library"
  Adafruit_SHT31 sht3;
#elif defined(AIR_SENSOR_BME280)
  #include <Adafruit_BME280.h>                  // library: "Adafruit BME280 Library"
  Adafruit_BME280 bme;
#endif

#if USE_DS18B20
  #include <OneWire.h>                          // library: "OneWire"
  #include <DallasTemperature.h>                // library: "DallasTemperature"
  OneWire oneWire(PIN_DS18B20);
  DallasTemperature probe(&oneWire);
#endif

bool airOk = true;
static bool valid(float v) { return v == v && v > -100.0f; }   // false for NaN and for 'not connected' (-127)

void setup() {
  Serial.begin(115200);
  while (!Serial && millis() < 3000) {}         // boards with built-in USB (UNO R4, ESP32-C3): wait for the laptop
  delay(500);
  Serial.println("# CoolTwin live sensor demo starting");

#if defined(ARDUINO_ARCH_ESP32)
  Wire.begin(PIN_SDA, PIN_SCL);
#else
  Wire.begin();
#endif

#if defined(AIR_SENSOR_DHT22) || defined(AIR_SENSOR_DHT11)
  dht.begin();
#elif defined(AIR_SENSOR_SHT4X)
  airOk = sht4.begin();
  if (airOk) sht4.setPrecision(SHT4X_HIGH_PRECISION);
#elif defined(AIR_SENSOR_SHT3X)
  airOk = sht3.begin(0x44) || sht3.begin(0x45);
#elif defined(AIR_SENSOR_BME280)
  airOk = bme.begin(0x76) || bme.begin(0x77);
#endif
  if (!airOk) Serial.println("# Air sensor not found: check VIN/3V3, GND, SDA and SCL wires (try swapping SDA and SCL)");

#if USE_DS18B20
  probe.begin();
  if (probe.getDeviceCount() == 0)
    Serial.println("# Ceiling probe not found: check the yellow wire and the 4.7k resistor to 3V3");
#endif
}

void loop() {
  static unsigned long last = 0;
  if (millis() - last < INTERVAL_MS) return;
  last = millis();

  float t = NAN, rh = NAN, tc = NAN;

#if defined(AIR_SENSOR_DHT22) || defined(AIR_SENSOR_DHT11)
  t = dht.readTemperature();
  rh = dht.readHumidity();
#elif defined(AIR_SENSOR_SHT4X)
  if (airOk) {
    sensors_event_t hum, temp;
    sht4.getEvent(&hum, &temp);
    t = temp.temperature;
    rh = hum.relative_humidity;
  }
#elif defined(AIR_SENSOR_SHT3X)
  if (airOk) { t = sht3.readTemperature(); rh = sht3.readHumidity(); }
#elif defined(AIR_SENSOR_BME280)
  if (airOk) { t = bme.readTemperature(); rh = bme.readHumidity(); }
#endif

#if USE_DS18B20
  probe.requestTemperatures();
  tc = probe.getTempCByIndex(0);
#endif

  // One line per reading. Missing values are left out, so the plot never shows a false zero.
  bool first = true;
  if (valid(t))  { Serial.print("room_c:");    Serial.print(t, 2);  first = false; }
  if (valid(rh)) { if (!first) Serial.print(","); Serial.print("rh_pct:"); Serial.print(rh, 1); first = false; }
  if (valid(tc)) { if (!first) Serial.print(","); Serial.print("ceiling_c:"); Serial.print(tc, 2); first = false; }
  if (first) Serial.print("# no readings yet: check the wiring");
  Serial.println();
}
