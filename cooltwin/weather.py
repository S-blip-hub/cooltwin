"""Weather inputs: sensor-log loading, solar geometry and Kharagpur hot-season weather.

The synthetic generator is anchored to published climate normals for
Kharagpur (May: mean daily maximum about 36 deg C, mean daily minimum about
26 deg C) and uses the real position of the sun at Kharagpur's latitude and
longitude. It is NOT measured data: it lets the full pipeline run end to end
before field sensors are installed. Measured logs replace it in the pilot.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

KGP_LAT = 22.32  # deg N, IIT Kharagpur campus
KGP_LON = 87.31  # deg E
IST_MERIDIAN = 82.5  # deg E, standard meridian of Indian Standard Time

# Climate normals for Kharagpur, May (mean daily max / min, deg C).
KGP_MAY_TMAX = 36.0
KGP_MAY_TMIN = 26.0


# --------------------------------------------------------------------------- sun

def cos_zenith(index: pd.DatetimeIndex, lat: float = KGP_LAT, lon: float = KGP_LON,
               std_meridian: float = IST_MERIDIAN) -> np.ndarray:
    """Cosine of the solar zenith angle for local clock times (IST by default).

    Declination after Cooper (1969); equation of time after the standard
    approximation used in solar-engineering texts (Duffie & Beckman).
    """
    doy = index.dayofyear.to_numpy()
    clock_h = index.hour.to_numpy() + index.minute.to_numpy() / 60.0
    decl = np.radians(23.45) * np.sin(2 * np.pi * (284 + doy) / 365.0)
    b = 2 * np.pi * (doy - 81) / 364.0
    eot_min = 9.87 * np.sin(2 * b) - 7.53 * np.cos(b) - 1.5 * np.sin(b)
    solar_h = clock_h + (4.0 * (lon - std_meridian) + eot_min) / 60.0
    omega = np.radians(15.0 * (solar_h - 12.0))
    phi = np.radians(lat)
    cz = np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.cos(omega)
    return np.clip(cz, 0.0, None)


def clearsky_ghi(cz: np.ndarray) -> np.ndarray:
    """Clear-sky global horizontal irradiance (W/m2), Haurwitz (1945) model."""
    cz = np.asarray(cz, dtype=float)
    out = np.zeros_like(cz)
    up = cz > 0.01
    out[up] = 1098.0 * cz[up] * np.exp(-0.057 / cz[up])
    return out


# ---------------------------------------------------------------- humidity

def rh_from_dewpoint(t_c, td_c):
    """Relative humidity (%) from air and dew-point temperature (Magnus formula)."""
    a, b = 17.625, 243.04
    t_c, td_c = np.asarray(t_c, float), np.asarray(td_c, float)
    rh = 100.0 * np.exp(a * td_c / (b + td_c) - a * t_c / (b + t_c))
    return np.clip(rh, 1.0, 100.0)


def dewpoint_from_rh(t_c, rh):
    a, b = 17.625, 243.04
    g = np.log(np.clip(np.asarray(rh, float), 1.0, 100.0) / 100.0) + a * np.asarray(t_c, float) / (b + np.asarray(t_c, float))
    return b * g / (a - g)


# ---------------------------------------------------------------- generators

def _cosine_path(times_h: np.ndarray, knots_t: np.ndarray, knots_v: np.ndarray) -> np.ndarray:
    """Smooth path through alternating minima/maxima using half-cosine segments."""
    seg = np.clip(np.searchsorted(knots_t, times_h, side="right") - 1, 0, len(knots_t) - 2)
    t0, t1 = knots_t[seg], knots_t[seg + 1]
    v0, v1 = knots_v[seg], knots_v[seg + 1]
    f = np.clip((times_h - t0) / (t1 - t0), 0.0, 1.0)
    return v0 + (v1 - v0) * (1 - np.cos(np.pi * f)) / 2.0


def kharagpur_weather(
    start: str = "2026-05-04",
    days: int = 14,
    freq: str = "10min",
    tmax_mean: float = KGP_MAY_TMAX,
    tmin_mean: float = KGP_MAY_TMIN,
    heatwave_days: tuple = (),
    heatwave_boost: float = 6.0,
    dewpoint_mean: float = 24.0,
    seed: int = 11,
) -> pd.DataFrame:
    """Hot-season weather for Kharagpur at the logging interval.

    * Daily maximum (about 14:30) and minimum (about 05:30) are drawn around
      the May climate normals; days listed in ``heatwave_days`` (0-based) get
      ``heatwave_boost`` K added to the maximum and half of it to the minimum.
    * Solar irradiance = Haurwitz clear-sky irradiance for the real sun
      position at Kharagpur x a daily haze/cloud factor (0.72-0.95).
    * Dew point varies slowly around ``dewpoint_mean`` (pre-monsoon humidity).

    Returns columns ``t_out`` (deg C), ``solar`` (W/m2) and ``rh_out`` (%).
    """
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start=start, periods=int(days * 24 * 60 / _minutes(freq)), freq=freq)
    t_h = (idx - idx[0].normalize()).total_seconds().to_numpy() / 3600.0

    tmax = rng.normal(tmax_mean, 1.2, size=days + 1)
    tmin = rng.normal(tmin_mean, 0.8, size=days + 2)
    for d in heatwave_days:
        if 0 <= d <= days:
            tmax[d] += heatwave_boost
            tmin[d + 1] += 0.5 * heatwave_boost
    knots_t, knots_v = [], []
    for d in range(days + 1):
        knots_t += [24.0 * d + 5.5, 24.0 * d + 14.5]
        knots_v += [tmin[d], tmax[d]]
    knots_t.append(24.0 * (days + 1) + 5.5)
    knots_v.append(tmin[days + 1])
    knots_t = np.array([-24.0 + 14.5] + knots_t)
    knots_v = np.array([tmax[0]] + knots_v)
    t_out = _cosine_path(t_h, knots_t, knots_v)

    haze = rng.uniform(0.72, 0.95, size=days + 1)
    day_i = np.floor(t_h / 24.0).astype(int)
    solar = clearsky_ghi(cos_zenith(idx)) * haze[day_i]

    td_daily = rng.normal(dewpoint_mean, 1.0, size=days + 2)
    td = np.interp(t_h / 24.0, np.arange(days + 2), td_daily)
    td = np.minimum(td, t_out - 0.5)
    rh = rh_from_dewpoint(t_out, td)

    return pd.DataFrame({"t_out": t_out, "solar": solar, "rh_out": rh}, index=idx)


def synthetic_hot_spell(
    start: str = "2026-05-10",
    days: int = 7,
    freq: str = "10min",
    t_min: float = 28.0,
    t_max: float = 39.0,
    peak_solar: float = 900.0,
    seed: int = 7,
) -> pd.DataFrame:
    """Idealised hot spell (v0.1 generator, kept for tests and comparison)."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start=start, periods=int(days * 24 * 60 / _minutes(freq)), freq=freq)
    hours = idx.hour.to_numpy() + idx.minute.to_numpy() / 60.0
    mean = 0.5 * (t_min + t_max)
    amp = 0.5 * (t_max - t_min)
    t_out = mean - amp * np.cos(2 * np.pi * (hours - 3.0) / 24.0)
    day_offset = rng.normal(0.0, 0.8, size=days + 1)
    day_pos = np.arange(len(idx)) / (len(idx) / days)
    t_out = t_out + np.interp(day_pos, np.arange(days + 1), day_offset)
    daylight = (hours >= 6) & (hours <= 18)
    solar = np.where(daylight, np.sin(np.pi * (hours - 6) / 12.0), 0.0)
    cloud = rng.uniform(0.75, 1.0, size=days)
    solar = peak_solar * solar * np.repeat(cloud, len(idx) // days)
    return pd.DataFrame({"t_out": t_out, "solar": np.clip(solar, 0, None)}, index=idx)


# ---------------------------------------------------------------- loading

def load_sensor_csv(path: str) -> pd.DataFrame:
    """Load a sensor log.

    Required columns: ``timestamp, t_out, solar, t_in``.
    Optional columns: ``rh_out`` (%), ``t_surface`` (ceiling surface probe, deg C).

    Rows are sorted, duplicate timestamps dropped and short gaps (up to 30
    minutes) interpolated. The returned frame is indexed by timestamp.
    """
    df = pd.read_csv(path, parse_dates=["timestamp"])
    required = {"timestamp", "t_out", "solar", "t_in"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    df = df.drop_duplicates("timestamp").sort_values("timestamp").set_index("timestamp")
    freq = pd.infer_freq(df.index[:20]) or "10min"
    df = df.asfreq(freq)
    limit = max(1, int(30 / _minutes(freq)))
    return df.interpolate(limit=limit).dropna()


def _minutes(freq: str) -> float:
    return pd.Timedelta(pd.tseries.frequencies.to_offset(freq)).total_seconds() / 60.0


# ---------------------------------------------------------------- real data

def load_openmeteo_txt(path: str, freq: str = "10min") -> pd.DataFrame:
    """Load the hourly Open-Meteo (ERA5) extract shipped in data/raw and resample it.

    File format: comment lines starting with '#', then three lines
    ``T10=...`` (temperature x 10, deg C), ``RH=...`` (%), ``SW=...`` (W/m2),
    hourly from the start time given in the header, Asia/Kolkata.

    Open-Meteo shortwave radiation is the mean of the PRECEDING hour, so it is
    placed at the middle of that hour before interpolation; night values are
    forced to zero using the real sun position.
    """
    start = None
    vals = {}
    with open(path) as fh:
        for line in fh:
            if line.startswith("# Period:"):
                start = line.split()[2]
            elif "=" in line and not line.startswith("#"):
                key, raw = line.strip().split("=", 1)
                vals[key] = np.array([float(x) for x in raw.split(",")])
    if start is None or not {"T10", "RH", "SW"} <= vals.keys():
        raise ValueError("unexpected Open-Meteo extract format")
    n = len(vals["T10"])
    idx_h = pd.date_range(start=pd.Timestamp(start), periods=n, freq="1h")
    t = pd.Series(vals["T10"] / 10.0, index=idx_h)
    rh = pd.Series(vals["RH"], index=idx_h)
    sw = pd.Series(vals["SW"], index=idx_h - pd.Timedelta(minutes=30))
    idx = pd.date_range(idx_h[0], idx_h[-1], freq=freq)
    out = pd.DataFrame({
        "t_out": t.reindex(t.index.union(idx)).interpolate("time").reindex(idx),
        "rh_out": rh.reindex(rh.index.union(idx)).interpolate("time").reindex(idx).clip(1, 100),
        "solar": sw.reindex(sw.index.union(idx)).interpolate("time").reindex(idx),
    })
    out["solar"] = out["solar"].fillna(0.0).clip(lower=0.0)
    out.loc[cos_zenith(idx) <= 0.0, "solar"] = 0.0
    return out[["t_out", "solar", "rh_out"]]


REAL_WEATHER_FILE = "openmeteo_kharagpur_2024-04-15_2024-05-05.txt"


def kharagpur_april_2024(data_dir: str | None = None) -> pd.DataFrame:
    """Real hourly weather at IIT Kharagpur, 15 Apr - 5 May 2024 (record heatwave), at 10-min steps."""
    from pathlib import Path
    base = Path(data_dir) if data_dir else Path(__file__).resolve().parent.parent / "data" / "raw"
    return load_openmeteo_txt(str(base / REAL_WEATHER_FILE))
