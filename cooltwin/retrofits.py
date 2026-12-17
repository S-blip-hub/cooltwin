"""Architectural retrofit catalogue and how to compare options on a calibrated room.

Each option is a change to a named physical property of the room, so every
result can be explained in plain terms ("the roof absorbs less sunlight",
"night air flushes the heat out of the slab").

Costs are indicative per standard top-floor room (12 m2 roof, 1.8 m2 window)
and must be replaced with local contractor quotes before decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Sequence

import numpy as np
import pandas as pd

from .comfort import comfort_metrics, imac_limits, outdoor_running_mean
from .model import RoomParams, simulate
from .weather import dewpoint_from_rh

HOT_SEASON_NIGHTS = 120  # March-June
NIGHT_FAN_HOURS = 8
TARIFF_INR_PER_KWH = 8.0  # assumed; replace with the institution's tariff


@dataclass(frozen=True)
class Retrofit:
    name: str
    label: str
    apply: Callable[[RoomParams], RoomParams]
    cost_inr: float  # capital cost per room (indicative)
    lifetime_years: float
    how_it_works: str
    fan_power_w: float = 0.0  # added electrical load at night, if any
    fan_hours_per_night: float = NIGHT_FAN_HOURS
    components: tuple = field(default_factory=tuple)
    extra_kwh_per_year: float = 0.0  # e.g. pump share of the cool-ceiling water loop
    upkeep_inr_per_year: float = 0.0

    def kwh_per_year(self) -> float:
        return self.fan_power_w / 1000.0 * self.fan_hours_per_night * HOT_SEASON_NIGHTS + self.extra_kwh_per_year

    def annual_cost_inr(self) -> float:
        return self.cost_inr / self.lifetime_years + self.kwh_per_year() * TARIFF_INR_PER_KWH + self.upkeep_inr_per_year


def _cool_roof(p):
    return p.with_updates(alpha_roof=min(p.alpha_roof, 0.30))


def _bamboo_roof_shade(p):
    return p.with_updates(roof_solar_factor=p.roof_solar_factor * 0.30)


def _bamboo_chik(p):
    return p.with_updates(shade=p.shade * 0.40)


def _smart_flush(p):
    # Exhaust fan + louvred door transom, switched by the controller whenever outdoor air is cooler.
    return p.with_updates(fan_smart=True, ach_fan=8.0, fan_power_w=p.fan_power_w + 45.0)


def _over_deck_insulation(p):
    return p.with_updates(R_roof=p.R_roof + 1.5 / p.roof_area)


def _mist_roof(p):
    return p.with_updates(roof_wet=True)


def _cool_ceiling(p):
    return p.with_updates(ceiling_panel=True, panel_area=6.0)


CATALOGUE: List[Retrofit] = [
    Retrofit("cool_roof", "Cool roof coating", _cool_roof, 150 * 12, 5,
             "High-reflectance white coating; roof solar absorptance falls from ~0.75 to ~0.30 (aged)."),
    Retrofit("bamboo_roof_shade", "Ventilated bamboo roof shade", _bamboo_roof_shade, 350 * 12, 4,
             "Bamboo mats on a light frame 0.5 m above the slab; blocks ~70 % of sun, air gap vents the heat."),
    Retrofit("bamboo_chik", "External bamboo chik on window", _bamboo_chik, 1200, 3,
             "Outside blind stops ~60 % of direct sun before it reaches the glass."),
    Retrofit("smart_flush", "Smart auto-flush (sensor-run fan + door louvre)", _smart_flush, 2800, 10,
             "300 mm exhaust fan switched by the controller whenever outdoor air is at least 1 K cooler "
             "than the room, with a louvred door transom; ~8 air changes per hour.",
             fan_power_w=45.0, fan_hours_per_night=11.0),
    Retrofit("over_deck_insulation", "Over-deck roof insulation (50 mm XPS)", _over_deck_insulation, 600 * 12, 25,
             "Insulation board under a protective screed adds ~1.5 m2K/W to the roof."),
    Retrofit("cool_ceiling", "Terracotta cool ceiling over the bed", _cool_ceiling, 10600, 12,
             "6 m2 terracotta radiant panel on an insulating backing under the slab, with water from a shared "
             "rooftop evaporative cooler (outdoor wet-bulb + 3 K). No compressor, no refrigerant; the water is "
             "never colder than the wet-bulb, so the panel stays above the dew point and cannot drip.",
             extra_kwh_per_year=20.0 * 22 * HOT_SEASON_NIGHTS / 1000.0, upkeep_inr_per_year=300.0),
    Retrofit("mist_roof", "Solar mist roof (heatwave add-on)", _mist_roof, 3800, 7,
             "Solar DC pump mists the cool roof in pulses while the sun is on it; evaporation outside the room "
             "pulls heat from the slab. Uses ~40 L of water per room on sunny days."),
]
_BY_NAME = {r.name: r for r in CATALOGUE}


def package(name: str, label: str, members: Sequence[str]) -> Retrofit:
    rs = [_BY_NAME[m] for m in members]

    def apply(p, rs=rs):
        for r in rs:
            p = r.apply(p)
        return p

    cost = sum(r.cost_inr for r in rs)
    life = cost / sum(r.cost_inr / r.lifetime_years for r in rs)  # cost-weighted
    fan_w = sum(r.fan_power_w for r in rs)
    fan_h = max([r.fan_hours_per_night for r in rs if r.fan_power_w] or [NIGHT_FAN_HOURS])
    return Retrofit(name, label, apply, cost, life, " + ".join(r.label for r in rs),
                    fan_power_w=fan_w, fan_hours_per_night=fan_h, components=tuple(members),
                    extra_kwh_per_year=sum(r.extra_kwh_per_year for r in rs),
                    upkeep_inr_per_year=sum(r.upkeep_inr_per_year for r in rs))


PACKAGES: List[Retrofit] = [
    package("pkg_essential", "Essential: cool roof + bamboo chik", ["cool_roof", "bamboo_chik"]),
    package("pkg_plus", "Plus: Essential + smart auto-flush", ["cool_roof", "bamboo_chik", "smart_flush"]),
    package("pkg_pro", "Pro: Plus + terracotta cool ceiling", ["cool_roof", "bamboo_chik", "smart_flush", "cool_ceiling"]),
    package("pkg_pro_hw", "Pro + heatwave mist roof", ["cool_roof", "bamboo_chik", "smart_flush", "cool_ceiling", "mist_roof"]),
]

PASSIVE = [r for r in CATALOGUE if r.name not in ("cool_ceiling", "mist_roof")]  # components ranked inside packages
DEFAULT_RETROFITS = CATALOGUE  # backwards-compatible name


def compare_retrofits(
    weather: pd.DataFrame,
    params: RoomParams,
    retrofits: List[Retrofit] | None = None,
    include_packages: bool = True,
    warmup_hours: float = 24.0,
    limit_C: float | None = None,
    include_combined: bool | None = None,  # v0.1 keyword, ignored
) -> pd.DataFrame:
    """Simulate each option on the calibrated room and rank by value for money.

    Overheating = operative temperature above the IMAC 90 % upper limit
    (computed from the weather unless ``limit_C`` is given). Ranking is by
    overheating degree-hours removed per Rs 1,000 of capital cost.
    """
    options = list(retrofits or PASSIVE)  # the Pro unit is ranked as part of the Pro package
    if include_packages and retrofits is None:
        options += PACKAGES
    if limit_C is None:
        limit_C = imac_limits(outdoor_running_mean(weather["t_out"]))["upper_90_C"]

    keep = weather.index >= weather.index[0] + pd.Timedelta(hours=warmup_hours)
    td = None
    if "rh_out" in weather.columns:
        td = pd.Series(dewpoint_from_rh(weather["t_out"], weather["rh_out"]), index=weather.index)[keep]

    cols = [c for c in ("t_out", "solar", "rh_out") if c in weather.columns]
    days = (keep.sum() * (weather.index[1] - weather.index[0]).total_seconds()) / 86400.0

    def run(p: RoomParams) -> Dict[str, float]:
        if (p.roof_wet or p.ceiling_panel) and "rh_out" not in cols:
            p = p.with_updates(roof_wet=False, ceiling_panel=False)
        sim = simulate(weather[cols], p)[keep]
        m = comfort_metrics(sim["t_op"], limit_C, t_air=sim["t_in"], dewpoint=td)
        step_h = (sim.index[1] - sim.index[0]).total_seconds() / 3600.0
        m["water_l_per_day"] = float(sim["water_l"].sum() / days)
        m["fan_h_per_day"] = float(sim["fan_on"].sum() * step_h / days)
        return m

    base = run(params)
    rows = [{"option": "baseline", "label": "Existing room", "cost_inr": 0.0, "annual_cost_inr": 0.0,
             "lifetime_years": np.nan, "fan_power_w": 0.0, **base}]
    for r in options:
        rows.append({"option": r.name, "label": r.label, "cost_inr": r.cost_inr,
                     "annual_cost_inr": r.annual_cost_inr(), "lifetime_years": r.lifetime_years,
                     "fan_power_w": r.fan_power_w, **run(r.apply(params))})

    df = pd.DataFrame(rows).set_index("option")
    df["limit_C"] = limit_C
    df["peak_reduction_K"] = base["peak_op_C"] - df["peak_op_C"]
    df["night_reduction_K"] = base["mean_night_op_C"] - df["mean_night_op_C"]
    df["degree_hours_saved"] = base["degree_hours_over_limit"] - df["degree_hours_over_limit"]
    df["overheat_hours_cut_pct"] = 100.0 * (1 - df["hours_over_limit"] / max(base["hours_over_limit"], 1e-9))
    df["overheat_dh_cut_pct"] = 100.0 * df["degree_hours_saved"] / max(base["degree_hours_over_limit"], 1e-9)
    paid = df["cost_inr"] > 0
    df["degree_hours_saved_per_1000_inr"] = np.where(
        paid, 1000.0 * df["degree_hours_saved"] / df["cost_inr"].where(paid), np.nan)
    ranked = df.drop(index="baseline").sort_values("degree_hours_saved_per_1000_inr", ascending=False)
    return pd.concat([df.loc[["baseline"]], ranked])
