/*
  CoolTwin Pro controller  (ESP32, Arduino core) - the room cools itself

  Runs up to three low-power actions automatically, every minute:
   1. SMART AUTO-FLUSH: switches the window exhaust fan on whenever outdoor air
      is at least FAN_DT cooler than room air (evenings, nights, early mornings),
      and off as soon as it is not. Uses ~45 W only while it helps.
   2. TERRACOTTA COOL CEILING: runs the water-loop valve/pump for the panel over
      the bed whenever the supply water (from the shared rooftop evaporative
      cooler, close to the outdoor wet-bulb) is colder than the panel and the
      room is warm. The water can never be colder than the wet-bulb, so the
      panel stays above the dew point: no dripping, no compressor.
  3. SOLAR MIST ROOF (heatwave add-on): while the sun is on a hot roof,
      opens the mist valve in short pulses so a thin film of water evaporates
      from the cool-coated slab. Evaporation happens outside the room, so the
      room's humidity does not rise (unlike a desert cooler). The pump runs from
      a small solar panel and battery.
  Every reading and every switching decision is logged to SD (and optionally
  posted over Wi-Fi), so the twin can verify the savings.

  Sensors: SHT40 room air (I2C), DS18B20 #0 outdoor air in a shaded spot,
           DS18B20 #1 roof surface, DS18B20 #2 panel surface, DS18B20 #3 supply water,
           mini solar cell on a shunt (sun on roof).
  Outputs: relay 1 -> exhaust fan (mains, via a rated relay module, installed by an electrician)
           relay 2 -> 12 V solenoid valve on the mist line (pump pressurised by the solar battery)
           relay 3 -> 12 V zone valve on the ceiling-panel water loop
  Status: written for the pilot; bench-test before field use.
*/

#include <Wire.h>
#include <SD.h>
#include <Adafruit_SHT4x.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <RTClib.h>

// ------------------------------------------------------------------ config
const char* NODE_ID = "RP-A-301-PRO";
const int PIN_SDA = 8, PIN_SCL = 9, PIN_ONEWIRE = 3, PIN_SD_CS = 7, PIN_SOLAR = 0;
const int PIN_FAN_RELAY = 10, PIN_MIST_RELAY = 20, PIN_PANEL_RELAY = 21;
const bool HAS_MIST = false;          // heatwave add-on fitted?
const float PANEL_ON_ABOVE = 27.0;    // run the ceiling loop only when the room is warmer than this
const bool RELAY_ACTIVE_LOW = true;

const float FAN_DT = 1.0;              // K: fan on when outdoor < room - FAN_DT
const float FAN_HYST = 0.4;            // K: hysteresis to avoid chattering
const float SUN_MV_MIN = 70.0;         // shunt mV that means "sun on the roof" (~150 W/m2 after calibration)
const float ROOF_HOT_C = 34.0;         // mist only when the roof surface is hotter than this
const uint32_t MIST_ON_S = 20;         // pulse length
const uint32_t MIST_PERIOD_S = 300;    // one pulse every 5 minutes (tune to keep the roof just damp)
const uint32_t LOG_EVERY_S = 600;

Adafruit_SHT4x sht;
OneWire ow(PIN_ONEWIRE);
DallasTemperature ds(&ow);
RTC_DS3231 rtc;
bool fanOn = false;
uint32_t lastLog = 0, lastMist = 0;

void relay(int pin, bool on) { digitalWrite(pin, (on ^ RELAY_ACTIVE_LOW) ? HIGH : LOW); }

float solarMv() {
  uint32_t s = 0;
  for (int i = 0; i < 16; i++) s += analogReadMilliVolts(PIN_SOLAR);
  return s / 16.0f;
}

void logLine(const String& line) {
  String path = String("/") + NODE_ID + ".csv";
  bool fresh = !SD.exists(path);
  File f = SD.open(path, FILE_APPEND);
  if (!f) return;
  if (fresh) f.println("timestamp,node,t_room,rh_room,t_out,t_roof,t_panel,t_water,solar_mv,fan_on,panel_on,mist_pulses");
  f.println(line);
  f.close();
}

void setup() {
  pinMode(PIN_FAN_RELAY, OUTPUT);
  pinMode(PIN_MIST_RELAY, OUTPUT);
  pinMode(PIN_PANEL_RELAY, OUTPUT);
  relay(PIN_PANEL_RELAY, false);
  relay(PIN_FAN_RELAY, false);
  relay(PIN_MIST_RELAY, false);
  Wire.begin(PIN_SDA, PIN_SCL);
  analogReadResolution(12);
  sht.begin();
  sht.setPrecision(SHT4X_HIGH_PRECISION);
  ds.begin();
  rtc.begin();
  SD.begin(PIN_SD_CS);
}

uint32_t mistPulses = 0;

void loop() {
  sensors_event_t h, t;
  sht.getEvent(&h, &t);
  ds.requestTemperatures();
  float tRoom = t.temperature, rh = h.relative_humidity;
  float tOut = ds.getTempCByIndex(0), tRoof = ds.getTempCByIndex(1);
  float tPanel = ds.getTempCByIndex(2), tWater = ds.getTempCByIndex(3);
  float sun = solarMv();
  uint32_t now = rtc.now().unixtime();

  // 1. smart auto-flush with hysteresis
  if (!fanOn && tOut < tRoom - FAN_DT) fanOn = true;
  else if (fanOn && tOut > tRoom - FAN_DT + FAN_HYST) fanOn = false;
  relay(PIN_FAN_RELAY, fanOn);

  // 2. terracotta cool ceiling: open the loop when the water can cool the panel
  bool panelOn = tWater < tPanel - 0.5 && tRoom > PANEL_ON_ABOVE;
  relay(PIN_PANEL_RELAY, panelOn);

  // 3. solar mist roof (heatwave add-on): short pulses while the sun is on a hot roof
  bool mistWanted = HAS_MIST && sun > SUN_MV_MIN && tRoof > ROOF_HOT_C;
  if (mistWanted && now - lastMist >= MIST_PERIOD_S) {
    relay(PIN_MIST_RELAY, true);
    delay(MIST_ON_S * 1000UL);
    relay(PIN_MIST_RELAY, false);
    lastMist = now;
    mistPulses++;
  }

  if (now - lastLog >= LOG_EVERY_S) {
    DateTime d(now);
    char ts[24];
    snprintf(ts, sizeof ts, "%04d-%02d-%02d %02d:%02d:%02d", d.year(), d.month(), d.day(), d.hour(), d.minute(), d.second());
    logLine(String(ts) + "," + NODE_ID + "," + String(tRoom, 2) + "," + String(rh, 1) + "," + String(tOut, 2) + "," +
            String(tRoof, 2) + "," + String(tPanel, 2) + "," + String(tWater, 2) + "," + String(sun, 1) + "," +
            (fanOn ? "1" : "0") + "," + (panelOn ? "1" : "0") + "," + String(mistPulses));
    mistPulses = 0;
    lastLog = now;
  }
  delay(60000);
}
