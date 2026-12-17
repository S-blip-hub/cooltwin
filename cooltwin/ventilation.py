"""Air-change rate from a CO2 decay test (tracer-gas concentration-decay method).

Procedure (one room, 30-60 minutes):
1. With the occupant in the room and windows in the normal position, let CO2
   build up to at least ~400 ppm above outdoor (e.g. 900-1500 ppm).
2. The occupant leaves; set windows/fan exactly as in the condition to test
   (e.g. "night, fan on"); keep the door in its normal position.
3. Log CO2 every 1-2 minutes for 30-60 minutes.

With no source in the room, the excess concentration decays exponentially:
    C(t) - C_out = (C0 - C_out) * exp(-ACH * t)
so ACH is minus the slope of ln(C - C_out) against time in hours. This is the
concentration-decay method of ASTM E741, using the occupant's own CO2 as the
tracer gas.
"""

from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd


def air_change_rate_from_decay(co2: pd.Series, co2_outdoor: float = 420.0, min_excess: float = 100.0) -> Dict[str, float]:
    """Fit the decay and return air changes per hour with a fit-quality figure.

    ``co2`` is a time-indexed series in ppm covering the decay only. Points
    whose excess over outdoor falls below ``min_excess`` ppm are ignored,
    because sensor noise dominates there.
    """
    s = co2.dropna()
    excess = s - co2_outdoor
    s = s[excess > min_excess]
    if len(s) < 5:
        raise ValueError("need at least 5 readings with CO2 well above outdoor")
    t_h = (s.index - s.index[0]).total_seconds().to_numpy() / 3600.0
    y = np.log(s.to_numpy() - co2_outdoor)
    slope, intercept = np.polyfit(t_h, y, 1)
    pred = intercept + slope * t_h
    ss_res = float(np.sum((y - pred) ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2)) or 1e-12
    return {"ach": float(-slope), "r2": 1.0 - ss_res / ss_tot, "n_points": int(len(s)),
            "duration_h": float(t_h[-1])}
