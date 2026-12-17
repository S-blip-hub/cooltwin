# CoolTwin Kit: hardware, installation and data flow

One kit = 8 room nodes (each with a ceiling probe) + 1 rooftop node + 1 CO₂ probe. It is installed in a building for 3–4 weeks, then moved to the next building.

## Parts list (indicative Indian online prices, Dec 2026; confirm before buying)

| Item | Per room node | Rooftop node | CO₂ probe |
|---|---|---|---|
| ESP32-C3 board | ✔ (≈ ₹350) | ✔ | ✔ |
| SHT40 temperature/humidity module (±0.2 °C typ.) | ✔ (≈ ₹350) | ✔ | |
| DS18B20 waterproof probe + 4.7 kΩ resistor | ✔ (≈ ₹120) | | |
| DS3231 real-time clock module | ✔ (≈ ₹150) | ✔ | ✔ |
| microSD module + 8 GB card | ✔ (≈ ₹250) | ✔ | ✔ |
| 18650 cell + holder + TP4056 charger | ✔ (≈ ₹250) | ✔ (+ small solar panel to recharge) | ✔ |
| Enclosure, wires, foil tape | ✔ (≈ ₹100) | ✔ | ✔ |
| Mini solar cell (≈ 0.5 W) + 4.7 Ω shunt, radiation shield | | ✔ | |
| Sensirion SCD40/SCD41 NDIR CO₂ module | | | ✔ |
| **Approx. total** | **≈ ₹1,600** | **≈ ₹3,000** | **≈ ₹3,000** |

Whole kit ≈ ₹20,000 (8 × ₹1,600 + rooftop node + CO₂ probe + mounts and spares).

## Wiring (ESP32-C3 SuperMini pin defaults in the sketch)

| Signal | Pin | Notes |
|---|---|---|
| I²C SDA / SCL | GPIO 8 / 9 | SHT40, DS3231 and SCD4x share the bus (3V3) |
| DS18B20 data | GPIO 3 | 4.7 kΩ pull-up to 3V3 |
| microSD CS | GPIO 7 | SPI: SCK 4, MISO 5, MOSI 6 |
| Solar shunt voltage | GPIO 0 (ADC) | cell + and − across 4.7 Ω; read the shunt voltage |
| Battery sense | GPIO 1 (ADC) | 100 kΩ / 100 kΩ divider from the cell |

Set `NODE_ROLE`, `NODE_ID` and (optionally) Wi-Fi and `POST_URL` at the top of `cooltwin_node/cooltwin_node.ino`, then flash with the Arduino IDE (ESP32 board package).

## Where each sensor goes

- **Room node (S1):** on an inside wall at 1.1 m (seated head height), away from the window, laptop and direct sun. Never on the ceiling fan's line.
- **Ceiling probe (S2):** taped flat to the underside of the roof slab near the middle of the room with aluminium foil tape over the tip.
- **Rooftop node (S4):** in a louvred radiation shield 1.5 m above the roof, away from walls and water tanks. The solar cell lies flat, unshaded all day.
- **CO₂ probe (S3):** on a desk at 1 m during the decay test (below).

## Ventilation test (CO₂ decay, about 45 minutes per condition)

1. Set the CO₂ node's `LOG_INTERVAL_S` to 60–120 s.
2. With the resident in the room, let CO₂ rise above ~1,000 ppm.
3. The resident leaves; set the window/fan/door exactly as in the condition to test (for example "night, windows open" or "night, exhaust fan on").
4. Log for 30–60 minutes, then compute the air-change rate:

```python
import pandas as pd
from cooltwin.ventilation import air_change_rate_from_decay
log = pd.read_csv("RP-A-301.csv", parse_dates=["timestamp"]).set_index("timestamp")
print(air_change_rate_from_decay(log["co2"]["2027-03-10 22:05":"2027-03-10 22:50"]))
```

Repeat for the day and night conditions; pass the results to the twin with `--ach-day` and `--ach-night`.

## Solar-cell calibration (once per cell)

Place the cell next to a reference pyranometer (for example at a campus weather station) for one clear day. `SOLAR_WM2_PER_MV` = reference irradiance ÷ shunt reading, taken as the slope of a straight-line fit through the day's readings.

## From SD cards to a calibrated twin

```bash
python tools/merge_logs.py --room RP-A-301.csv --roof ROOF-A.csv --out sensor_log.csv
python -m cooltwin run sensor_log.csv --ach-day 4.5 --ach-night 3.7 --holdout-days 4 --out results
```

The command prints the calibration and held-out fit, the IMAC comfort limit and the ranked retrofit table, and writes `results/calibration.json` and `results/retrofit_ranking.csv`.

## CoolTwin Pro: terracotta cool ceiling (self-cooling)

A 6 m² terracotta radiant panel hangs over the bed on a 25 mm insulating backing, so it blocks the hot slab and becomes the coolest surface the student sees. Water from one shared rooftop evaporative cooler per wing (outdoor wet-bulb + about 3 K) runs through PE-RT pipes in the panel whenever it is colder than the panel. There is no compressor and no refrigerant. Because the supply water can never be colder than the outdoor wet-bulb, and the wet-bulb is never below the dew point, the panel surface stays above the room's dew point: it cannot drip, even in humid Kharagpur (the twin keeps a margin of more than 4 K).

| Part (per bed) | Indicative cost |
|---|---|
| Terracotta tiles, ~40 m PE-RT pipe at 150 mm, 25 mm insulation, frame, labour (6 m²) | ≈ ₹6,600 |
| Share of the rooftop evaporative cooler, circulation pump, insulated pipes, controls | ≈ ₹4,000 |
| **Terracotta cool ceiling** | **≈ ₹10,600** |

Running cost: about 20 W per room for the shared pump and cooler fan, about 3–8 L of water a day depending on the weather (evaporation plus bleed; 7.7 L/day in the April–May 2024 heatwave), and about ₹300 a year of cooler upkeep.

The same controller (`cooltwin_pro_controller.ino`) runs the smart auto-flush fan, the panel's zone valve (open when supply water is at least 0.5 K colder than the panel and the room is above 27 °C), and the optional heatwave mist roof.

### Heatwave add-on: solar mist roof

For the hottest top-floor rooms: a solar DC pump mists the cool-coated roof in short pulses while the sun is on it (≈ ₹3,800 per room, about 70 L of water a day in a heatwave). In the twin of the real April–May 2024 heatwave it lifts the PRO tier from −69 % to −85 % overheating.

Mains wiring for the fan relay must be done by an electrician.

## Live demo node (for exhibitions)

`demo_node/cooltwin_demo/cooltwin_demo.ino` reads one room-air sensor (SHT4x, SHT3x, BME280 or DHT22) and the DS18B20 ceiling probe every 2 seconds and sends them over USB as `room_c:…,rh_pct:…,ceiling_c:…`. Open `demo_node/CoolTwin_Live_Sensor.html` in Chrome or Edge and press **Connect sensor** to show them as large live numbers and a 10-minute graph. It needs no clock, SD card or battery. It is set up by default for the Arduino UNO R4 WiFi; it also runs on ESP32, ESP32-C3 and Arduino Uno R3/Nano.

| Part | Connection on the UNO R4 WiFi |
|---|---|
| DHT22 (bare, 4 pins) | pin 1 → 5V, pin 2 → digital pin 4, pin 3 unused, pin 4 → GND; 4.7 kΩ from pin 2 to 5V |
| DS18B20 waterproof probe | red → 5V, black → GND, yellow → digital pin 2; 4.7 kΩ from yellow to 5V |

On Windows, `demo_node/` sets everything up in three double-clicks: `1 INSTALL software - run once.bat` (Arduino CLI, board package and the four libraries), `2 UPLOAD program to board.bat` and `3 OPEN live display.bat`. `Show raw readings.bat` prints the readings as text. The step-by-step picture guide, the wiring video and the start-here sheet are in the same folder.
