# CoolTwin

[![Tests](https://github.com/S-blip-hub/cooltwin/actions/workflows/tests.yml/badge.svg)](https://github.com/S-blip-hub/cooltwin/actions/workflows/tests.yml)

**Cooler rooms without air-conditioning: a sensor-calibrated digital twin that picks the architectural fixes that work, a terracotta cool ceiling that cools the bed zone with water instead of a compressor, and measured proof of the result.**

Presented at the Seva First Innovation Challenge, Eastern Region District Conclave, IIT Kharagpur, 17 December 2026.

**See it:** [CoolTwin Studio](https://s-blip-hub.github.io/cooltwin/) runs in any browser (or download [`apps/CoolTwin_Studio.html`](apps/CoolTwin_Studio.html); it works offline) · [One-page summary](docs/CoolTwin_One_Page_Summary.pdf) · [Poster](docs/CoolTwin_SFIC_Poster_A0.pdf) · [Complete guide](docs/CoolTwin_Complete_Guide.pdf)

**What is real and what is simulated:** the weather is real (hourly ERA5 reanalysis for Kharagpur, April–May 2024, checked against NASA POWER and IMD). The room sensor readings in the study are simulated from a hidden room with realistic sensor noise, until the field pilot replaces them with measured logs. The live demo node in `hardware/demo_node/` reads real sensors.

Older hostel blocks in eastern India (exposed RCC roof slabs, ceiling fans only) overheat in the pre-monsoon months. Fixes are usually chosen by guesswork, and the same fix (a cool roof, say) gives very different results in different buildings. CoolTwin measures a building for a few weeks, calibrates a physics-based model of its rooms, tests every low-cost fix virtually, ranks them by heat removed per rupee, and later verifies the real effect with the same sensors.

## How it works

| Step | What happens | Code |
|---|---|---|
| Sense | Room air T/RH (SHT40, ±0.2 °C), ceiling surface (DS18B20), CO₂ ventilation test, rooftop air + sunlight; 10-minute logging | `hardware/` |
| Clean | Merge node logs, align to 10 min, fill gaps ≤ 30 min | `tools/merge_logs.py`, `weather.load_sensor_csv` |
| Calibrate | Fit 7 physical parameters with bounded non-linear least squares (log space) on room air and, if present, ceiling temperature | `calibrate.calibrate` |
| Test | Score on held-out days: RMSE, CV(RMSE), NMBE (ASHRAE Guideline 14) | `calibrate.validate` |
| Rank | Apply each fix as a physical change; overheating = operative temperature above the IMAC adaptive limit; rank by degree-hours removed per ₹1,000; confidence ranges by day-block bootstrap | `retrofits.compare_retrofits`, `uncertainty.bootstrap` |
| Ventilation | Air-change rate from a CO₂ decay test (ASTM E741 decay method) | `ventilation.air_change_rate_from_decay` |
| Economics | Ten-year cost per room vs a split AC | `economics` |

### Model (two nodes, solved exactly)

```
C_i dTi/dt = (To - Ti)/R_ie + (Tm - Ti)/R_im + H_v(t)(To - Ti) + g_win·I·shade + Q_int
C_m dTm/dt = (Ti - Tm)/R_im + (T_sa - Tm)/R_roof
T_sa       = To + α_roof·f_shade·I / h_out − ΔT_sky        (ΔT_sky ≈ 3.9 K, ASHRAE)
T_op       ≈ (Ti + Tm) / 2                                 (operative temperature)
```

**Terracotta cool ceiling physics.** A third node (the panel, 35 kJ/m²K) exchanges heat with room air (2.5 W/m²K), with the room's surfaces by radiation (5.5 W/m²K), with the slab through its insulating backing (1.2 W/m²K) and with the loop water (6.7 W/m²K) when the valve is open; supply water = outdoor wet-bulb (Stull 2011) + 3 K. Comfort uses mean radiant temperature = 0.25 × panel + 0.75 × other surfaces.

**Mist roof physics.** While the sun is on the roof, the mist keeps the cool-coated slab wet. The wet surface's energy balance is linearised about the outdoor wet-bulb temperature (Stull 2011), with evaporation h_e = (h_c/c_p)·L·dW_s/dT added to the outside film; heat into the slab and water evaporated are computed every step. The controller switches the exhaust fan on whenever outdoor air is at least 1 K cooler than the room. Evaporation happens on the roof, outside the room, so indoor humidity does not rise.

The linear system is discretised exactly (zero-order hold, matrix exponential): unconditionally stable, about 2 ms for a 14-day simulation at 10-minute steps.

Comfort follows the India Model for Adaptive Comfort for naturally ventilated buildings (Manu et al., 2016, *Building and Environment* 98: 55–70): neutral temperature = 0.54 × outdoor running mean + 12.83 °C, 90 % acceptability ±2.4 K. In a Kharagpur May the upper limit is about 32 °C.

### Fixes in the catalogue

| Fix | Physical change | Indicative cost / room | Life |
|---|---|---:|---:|
| Cool roof coating | roof absorptance → 0.30 | ₹1,800 | 5 yr |
| Ventilated bamboo roof shade | 70 % less sun on the slab | ₹4,200 | 4 yr |
| External bamboo chik | window solar gain × 0.4 | ₹1,200 | 3 yr |
| Smart auto-flush (sensor-run fan + door louvre) | 8 air changes/h whenever outdoor air is ≥ 1 K cooler; 45 W | ₹2,800 | 10 yr |
| Over-deck insulation (50 mm XPS) | +1.5 m²K/W on the roof | ₹7,200 | 25 yr |
| Terracotta cool ceiling (Pro) | 6 m² clay panel over the bed, fed by a shared rooftop evaporative cooler | ₹10,600 | 12 yr |
| Solar mist roof (heatwave add-on) | keeps the coated slab wet while the sun is on it | ₹3,800 | 7 yr |

### Results: top-floor room, real April–May 2024 heatwave

Weather: Open-Meteo / ECMWF ERA5 hourly reanalysis for the IIT Kharagpur grid cell, 15 April – 5 May 2024 (`data/raw/`), cross-checked against NASA POWER daily data (daily maxima agree within about 1 °C on average; IMD recorded 47.2 °C at Kalaikunda on 30 April). Sensor readings come from a hidden "true" room with realistic sensor noise until the field pilot.

| | Overheating removed (90 % range) | Peak | Nights | Water | 10-year cost |
|---|---|---|---|---|---:|
| Room today | peak 43.0 °C, nights 37.3 °C, heat index 52 °C | | | | |
| ESSENTIAL (cool roof + chik), ₹3,000 | −30 % (29–32 %) | −2.6 °C | −1.7 °C | 0 | ₹8,400 |
| PLUS (+ smart auto-flush), ₹5,800 | −43 % (43–44 %) | −3.2 °C | −2.7 °C | 0 | ₹15,952 |
| PRO (+ terracotta cool ceiling), ₹16,400 | −69 % (68–70 %) | −5.4 °C | −4.5 °C | 7.7 L/day | ₹33,776 |
| PRO + heatwave mist roof, ₹20,200 | −85 % (83–87 %) | −7.3 °C | −5.5 °C | 78 L/day | ₹41,376 |
| Split AC (1.0 kW, 8 h × 120 nights) | | | | | ₹1,26,800 |

In a typical May the same tiers remove 67 %, 80 %, 90 % and 98 % of the overheating. PRO uses about 112 kWh a year against 960 kWh for an AC.

Twin accuracy: trained on 13 days, tested on 7 unseen days including the 30 April peak: RMSE 0.21 °C, CV(RMSE) 0.5 %, NMBE ≈ 0 % (ASHRAE Guideline 14 hourly limits: 30 % and ±10 %). With the full kit (air + ceiling probe + CO₂ test) predicted savings are 2.2× more accurate than with an air sensor alone in a typical May, and 1.7× more accurate even in the record 2024 heatwave. All 60 bootstrap re-calibrations pick the same top fix (cool roof), and the twin ranks the fixes in the same order as the hidden true room.

## Software

| What | Where | How to run |
|---|---|---|
| CoolTwin engine (Python) | `cooltwin/` | `pip install -r requirements.txt` then `python -m pytest` (33 tests) |
| Full study on the real 2024 weather | `examples/run_study.py` | `python examples/run_study.py` → `outputs/study.json`, `outputs/study_series.csv` |
| Poster figures | `examples/poster_figures.py` | `python examples/poster_figures.py` → `outputs/poster_figs/` |
| RP Hall roll-out budget | `examples/rp_hall_plan.py` | `python examples/rp_hall_plan.py` |
| Calibrate your own sensor log | `cooltwin/__main__.py` | `python -m cooltwin run my_log.csv --out results --holdout-days 3` |
| CoolTwin Studio (browser app) | `apps/CoolTwin_Studio.html` | open in any browser; works offline |
| Field-kit sensor node and Pro controller firmware | `hardware/cooltwin_node/`, `hardware/cooltwin_pro_controller/` | Arduino IDE, ESP32 board package |
| Live demo node (Arduino UNO R4 WiFi + DHT22 + DS18B20 probe) | `hardware/demo_node/` | On Windows, double-click the three numbered `.bat` files (install, upload, open the live display); or Arduino IDE and `CoolTwin_Live_Sensor.html` in Chrome or Edge |

## Repository

```
cooltwin/   model, weather, comfort, calibrate, retrofits, uncertainty, ventilation, economics, CLI
examples/   run_study.py, poster_figures.py, rp_hall_plan.py
data/raw/   Open-Meteo ERA5 hourly and NASA POWER daily weather, Kharagpur, 15 Apr – 5 May 2024
apps/       CoolTwin Studio (single-file HTML) and its source in apps/studio_src
tools/      merge_logs.py
hardware/   cooltwin_node firmware (sensor kit), cooltwin_pro_controller firmware, bill of materials and wiring
            demo_node/: live demo for exhibitions (UNO R4 WiFi sketch, live display, Windows set-up, picture guide)
docs/       one-page summary, poster, complete guide; docs/index.html is the online copy of CoolTwin Studio
outputs/    study results, poster figures, sample sensor log
tests/
```

## Ask CoolTwin (LLM + retrieval) and the ML surrogate

`assistant/` answers questions about the project in plain English. It finds the right passages with hybrid search (BM25 + embeddings), lets a language model call the CoolTwin simulator for any number it needs, refuses questions the documents do not cover, and checks each citation and figure in the answer. `ml/` holds a gradient-boosting surrogate that screens a room in about 0.14 ms. See [`assistant/README.md`](assistant/README.md) and [`ml/README.md`](ml/README.md) for methods, results and limits.

## Next: the measured pilot

A ₹5 lakh pilot: five kits and 48 retrofitted rooms in RP Hall, next to untreated control rooms, measured through the 2027 pre-monsoon, with an open report in July 2027. Targets: twin error under 0.5 °C, 40 % less overheating with ESSENTIAL and 65 % with PRO.

## Author

Shrey Singh, B.Arch, Department of Architecture and Regional Planning, IIT Kharagpur. Faculty mentor: Prof. Abraham George.

## License

MIT
