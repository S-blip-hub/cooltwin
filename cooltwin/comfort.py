"""Thermal comfort and heat-stress indicators.

Overheating is judged against the India Model for Adaptive Comfort (IMAC) for
naturally ventilated buildings (Manu et al., 2016, Building and Environment 98,
55-70), the adaptive model adopted for India:

    neutral operative temperature = 0.54 x (30-day outdoor running mean) + 12.83
    90 % acceptability band = +/- 2.4 K;  80 % band = +/- 4.1 K
    valid for running-mean outdoor temperatures of 12.5-31 deg C

The upper limit of the 90 % band is used as the overheating threshold. With a
Kharagpur May running mean of about 31 deg C this is about 32 deg C.

Heat index ("feels like") follows the US National Weather Service algorithm
(Rothfusz regression with its standard adjustments).
"""

from __future__ import annotations

from typing import Dict

import numpy as np
import pandas as pd

from .weather import rh_from_dewpoint

IMAC_SLOPE = 0.54
IMAC_INTERCEPT = 12.83
IMAC_BAND_90 = 2.4
IMAC_BAND_80 = 4.1
IMAC_TRM_RANGE = (12.5, 31.0)
SLEEP_HOURS = (22, 7)  # night period used for the sleep-comfort metric


def imac_limits(t_running_mean: float) -> Dict[str, float]:
    """IMAC neutral temperature and acceptability limits (deg C)."""
    trm = float(np.clip(t_running_mean, *IMAC_TRM_RANGE))
    tn = IMAC_SLOPE * trm + IMAC_INTERCEPT
    return {
        "running_mean_C": float(t_running_mean),
        "neutral_C": tn,
        "upper_90_C": tn + IMAC_BAND_90,
        "upper_80_C": tn + IMAC_BAND_80,
    }


def outdoor_running_mean(t_out: pd.Series) -> float:
    """Mean of daily mean outdoor temperatures.

    Used as a proxy for the 30-day running mean when only a few weeks of data
    exist. With a full season of data, pass the true running mean instead.
    """
    return float(t_out.resample("1D").mean().mean())


def heat_index_c(t_c, rh) -> np.ndarray:
    """NWS heat index in deg C from air temperature (deg C) and RH (%)."""
    t = np.asarray(t_c, float) * 9 / 5 + 32
    r = np.asarray(rh, float)
    simple = 0.5 * (t + 61.0 + (t - 68.0) * 1.2 + r * 0.094)
    full = (
        -42.379 + 2.04901523 * t + 10.14333127 * r - 0.22475541 * t * r
        - 6.83783e-3 * t**2 - 5.481717e-2 * r**2 + 1.22874e-3 * t**2 * r
        + 8.5282e-4 * t * r**2 - 1.99e-6 * t**2 * r**2
    )
    adj_dry = np.where((r < 13) & (t >= 80) & (t <= 112),
                       -((13 - r) / 4) * np.sqrt(np.clip((17 - np.abs(t - 95)) / 17, 0, None)), 0.0)
    adj_wet = np.where((r > 85) & (t >= 80) & (t <= 87), ((r - 85) / 10) * ((87 - t) / 5), 0.0)
    full = full + adj_dry + adj_wet
    hi_f = np.where(0.5 * (simple + t) >= 80.0, full, simple)
    return (hi_f - 32) * 5 / 9


def comfort_metrics(
    t_op: pd.Series,
    limit_C: float,
    t_air: pd.Series | None = None,
    dewpoint: pd.Series | None = None,
) -> Dict[str, float]:
    """Heat-exposure indicators for an operative-temperature series.

    ``limit_C`` is the overheating threshold (normally the IMAC 90 % upper limit).
    If air temperature and outdoor dew point are given, the indoor heat index
    is also reported (indoor moisture assumed equal to outdoor, as in a
    ventilated room without air-conditioning).
    """
    step_h = (t_op.index[1] - t_op.index[0]).total_seconds() / 3600.0
    hours = t_op.index.hour
    s, e = SLEEP_HOURS
    night = (hours >= s) | (hours < e)
    excess = np.clip(t_op.to_numpy() - limit_C, 0.0, None)
    out = {
        "peak_op_C": float(t_op.max()),
        "mean_night_op_C": float(t_op[night].mean()),
        "hours_over_limit": float((excess > 0).sum() * step_h),
        "night_hours_over_limit": float(((excess > 0) & night).sum() * step_h),
        "degree_hours_over_limit": float(excess.sum() * step_h),
    }
    if t_air is not None and dewpoint is not None:
        rh_in = rh_from_dewpoint(t_air.to_numpy(), dewpoint.to_numpy())
        hi = heat_index_c(t_air.to_numpy(), rh_in)
        out["peak_heat_index_C"] = float(hi.max())
    return out
