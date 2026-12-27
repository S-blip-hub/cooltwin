"""Functions the language model may call. They run the CoolTwin engine, so numbers come from physics, not from the model."""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path

from cooltwin.economics import ac_ten_year_cost, package_ten_year_cost
from cooltwin.model import RoomParams
from cooltwin.retrofits import CATALOGUE, PACKAGES, compare_retrofits
from cooltwin.weather import kharagpur_april_2024

ROOT = Path(__file__).resolve().parents[1]
ACH_DAY, ACH_NIGHT = 5.235861, 4.120434  # air-change rates the CO2 test gave in the study run (examples/run_study.py, seed 3)
LIMITS = {"roof_absorptance": (0.2, 0.95), "window_sun_factor": (0.0, 1.0), "ach_day": (0.3, 12.0),
          "ach_night": (0.3, 12.0), "heat_gain_w": (0.0, 800.0)}
FIELDS = {"roof_absorptance": "alpha_roof", "window_sun_factor": "shade", "ach_day": "ach_day",
          "ach_night": "ach_night", "heat_gain_w": "q_internal"}
OPTIONS = {r.name: r for r in [*CATALOGUE, *PACKAGES]}


@lru_cache(maxsize=1)
def _weather():
    return kharagpur_april_2024()  # real April-May 2024 heatwave, 10-minute steps


def _room(**given) -> RoomParams:
    """The calibrated study room (the one in the guide), with any property the user gave changed."""
    fitted = json.loads((ROOT / "outputs/study.json").read_text())["kit_fit"]["fitted"]
    p = RoomParams(**fitted, ach_day=ACH_DAY, ach_night=ACH_NIGHT)
    changes = {}
    for k, v in given.items():
        if v is None:
            continue
        if k not in LIMITS:
            raise ValueError(f"unknown room property '{k}'; allowed: {', '.join(LIMITS)}")
        lo, hi = LIMITS[k]
        if not lo <= float(v) <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
        changes[FIELDS[k]] = float(v)
    return p.with_updates(**changes)


def rank_fixes(budget_inr: float | None = None, sort_by: str = "value", **room) -> dict:
    """Simulate every fix on one top-floor room in the 2024 heatwave and rank them."""
    t = compare_retrofits(_weather(), _room(**room))
    base, t = t.loc["baseline"], t.drop(index="baseline")
    if budget_inr is not None:
        t = t[t.cost_inr <= float(budget_inr)]
    t = t.sort_values("overheat_dh_cut_pct" if sort_by == "cooling" else "degree_hours_saved_per_1000_inr", ascending=False)
    return {"room_today": {"peak_C": round(float(base.peak_op_C), 1), "night_mean_C": round(float(base.mean_night_op_C), 1),
                           "comfort_limit_C": round(float(base.limit_C), 1)},
            "fixes": [{"name": i, "label": r.label, "cost_inr": int(r.cost_inr),
                       "overheating_removed_pct": round(float(r.overheat_dh_cut_pct), 1),
                       "peak_lower_by_C": round(float(r.peak_reduction_K), 1),
                       "nights_lower_by_C": round(float(r.night_reduction_K), 1)} for i, r in t.iterrows()]}


def ten_year_cost(option: str) -> dict:
    """Ten-year cost of one fix or package per room against a split air-conditioner."""
    if option not in OPTIONS:
        raise ValueError(f"unknown option '{option}'; allowed: {', '.join(OPTIONS)}")
    c, ac = package_ten_year_cost(OPTIONS[option], {r.name: r for r in CATALOGUE}), ac_ten_year_cost()
    return {"option": OPTIONS[option].label, "first_cost_inr": round(c["capital_inr"]),
            "ten_year_total_inr": round(c["total_inr"]), "kwh_per_year": round(c["kwh_per_year"], 1),
            "split_ac_ten_year_total_inr": round(ac["total_inr"]), "split_ac_kwh_per_year": round(ac["kwh_per_year"])}


FUNCTIONS = {"rank_fixes": rank_fixes, "ten_year_cost": ten_year_cost}
_num = lambda k, d: {"type": "number", "minimum": LIMITS[k][0], "maximum": LIMITS[k][1], "description": d}
SCHEMAS = [
    {"type": "function", "function": {"name": "rank_fixes", "description":
        "Simulate all cooling fixes on a top-floor hostel room through the real April-May 2024 heatwave and rank them. "
        "Use for 'which fix', 'what if' and budget questions. Leave out any property the user did not give.",
        "parameters": {"type": "object", "properties": {
            "budget_inr": {"type": "number", "description": "Most the user can spend per room, in rupees"},
            "sort_by": {"type": "string", "enum": ["value", "cooling"], "description": "value = cooling per rupee"},
            "roof_absorptance": _num("roof_absorptance", "Share of sunlight the roof absorbs; grey concrete is about 0.75"),
            "window_sun_factor": _num("window_sun_factor", "1 = window in full sun, 0 = fully shaded"),
            "ach_day": _num("ach_day", "Air changes per hour by day"),
            "ach_night": _num("ach_night", "Air changes per hour at night"),
            "heat_gain_w": _num("heat_gain_w", "Heat from people, laptops and lights in watts")}}}},
    {"type": "function", "function": {"name": "ten_year_cost", "description": ten_year_cost.__doc__,
        "parameters": {"type": "object", "required": ["option"], "properties": {
            "option": {"type": "string", "enum": list(OPTIONS)}}}}},
]


def call(name: str, arguments: str | dict) -> dict:
    """Run a tool; mistakes come back as a message so the model can correct itself."""
    try:
        args = json.loads(arguments or "{}") if isinstance(arguments, str) else dict(arguments)
        return FUNCTIONS[name](**args)
    except KeyError:
        return {"error": f"no such tool '{name}'"}
    except (ValueError, TypeError) as e:
        return {"error": str(e)}
