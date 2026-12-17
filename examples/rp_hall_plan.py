"""Roll-out plan and budget for Rajendra Prasad (RP) Hall, IIT Kharagpur.

Room counts are from the Hall Management Centre (307 single, 22 double,
160 triple rooms = 489 rooms). RP Hall has older blocks A-D of ground + 2 floors
(single and double rooms) and a newer block E of ground + 3 floors (triple rooms). Everything marked ASSUMPTION should be
checked on site; change it here and re-run. The result is also written to
outputs/rp_hall_plan.json, which the guide and poster read.

Strategy (this is where most of the saving comes from):
* Measure a SAMPLE, not every room: 8 representative rooms per block calibrate
  the twin for every similar room.
* Treat only rooms that overheat: roof measures and the terracotta cool ceiling
  go to TOP-FLOOR rooms (under the sun-baked slab); chiks go only on west- and
  south-facing windows; smart auto-flush goes to top-floor rooms and to
  west-facing rooms on the floor below.
* Cool the bed zone, not the whole ceiling: one 6 m2 panel per bed.
* One shared rooftop evaporative cooler per wing instead of a unit per room.
"""
import json
from pathlib import Path

ROOM_TYPES = {"single": (1, 12.0, 1), "double": (2, 18.0, 1), "triple": (3, 24.0, 2)}  # beds, m2 (ASSUMPTION), windows
BLOCKS = [  # Metakgp wiki: A-D are ground + 2 with single and double rooms; E (2009) is ground + 3 with triple rooms
    {"name": "Older blocks A-D", "floors": 3, "rooms": {"single": 307, "double": 22}},
    {"name": "Newer block E", "floors": 4, "rooms": {"triple": 160}},
]
WEST_SOUTH_SHARE = 0.5  # ASSUMPTION: share of windows (and rooms) facing west or south
CORRIDOR_FACTOR = 1.35  # roof area / top-floor room area (corridors, stairs)

COST = {"kit": 20000, "cool_roof_m2": 150, "chik_window": 1200, "smart_flush_room": 2800,
        "ceiling_panel_bed": 6600, "cooler_share_bed": 4000, "ac_room": 40000}
AC_KWH_ROOM_YR, TARIFF = 960, 8.0


def plan():
    n_rooms = top_rooms = top_beds = top_area = windows = flush_rooms = 0.0
    for b in BLOCKS:
        f = b["floors"]
        for kind, n in b["rooms"].items():
            beds, area, win = ROOM_TYPES[kind]
            n_rooms += n
            top_rooms += n / f
            top_beds += n / f * beds
            top_area += n / f * area
            windows += n * win
            flush_rooms += n / f + (WEST_SOUTH_SHARE * n / f if f > 1 else 0)  # top floor + west rooms one floor below

    lines = [
        ("Sensor kits (2, rotated block by block)", 2, COST["kit"]),
        ("Cool roof coating on the whole roof (m²)", top_area * CORRIDOR_FACTOR, COST["cool_roof_m2"]),
        ("Bamboo chiks on west/south windows", windows * WEST_SOUTH_SHARE, COST["chik_window"]),
        ("Smart auto-flush: top-floor + west-facing upper rooms", flush_rooms, COST["smart_flush_room"]),
        ("Terracotta cool ceiling, one per top-floor bed", top_beds, COST["ceiling_panel_bed"]),
        ("Shared rooftop evaporative coolers (share per bed)", top_beds, COST["cooler_share_bed"]),
    ]
    rows, total = [], 0
    for name, qty, unit in lines:
        qty = round(qty)  # whole rooms, beds, windows and m²
        cost = qty * unit
        total += cost
        rows.append((name, qty, unit, cost))
    ac_rooms = round(flush_rooms)
    return {
        "blocks": BLOCKS, "rooms": round(n_rooms), "top_rooms": round(top_rooms), "top_beds": round(top_beds),
        "flush_rooms": ac_rooms, "rows": rows, "total": total,
        "essential_plus_only": sum(r[3] for r in rows[:4]),
        "ac_rooms": ac_rooms, "ac_capital": ac_rooms * COST["ac_room"],
        "ac_energy_yr": ac_rooms * AC_KWH_ROOM_YR * TARIFF, "ac_load_kw": ac_rooms * 1.0,
    }


if __name__ == "__main__":
    r = plan()
    print(f"RP Hall: {r['rooms']} rooms; top floors ≈ {r['top_rooms']} rooms / {r['top_beds']} beds")
    for b in BLOCKS:
        print(f"  {b['name']}: ground + {b['floors'] - 1}, rooms {b['rooms']}")
    for name, qty, unit, cost in r["rows"]:
        print(f"  {name:<58} {qty:8,} × ₹{unit:>6,} = ₹{cost:>10,}")
    print(f"  {'TOTAL (all three tiers where needed)':<58} {'':>20} ₹{r['total']:>10,}")
    print(f"  Essential + Plus only (no ceilings): ₹{r['essential_plus_only']:,}")
    print(f"ACs in the same {r['ac_rooms']} rooms: ₹{r['ac_capital']:,} + ₹{r['ac_energy_yr']:,.0f} electricity a year;"
          f" +{r['ac_load_kw']:.0f} kW on the hall's supply")
    out = Path(__file__).resolve().parents[1] / "outputs" / "rp_hall_plan.json"
    out.write_text(json.dumps(r, indent=1, ensure_ascii=False))
