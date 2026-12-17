"""Grey-box thermal model of a naturally ventilated room (two nodes, 3R2C).

The room is represented by two thermal nodes:

* ``Ti`` - indoor air and light contents (furniture, bedding)
* ``Tm`` - heavy building mass (roof slab and walls)

Energy balance (temperatures in deg C, heat flows in W):

    C_i dTi/dt = (To - Ti)/R_ie + (Tm - Ti)/R_im + H_v(t) (To - Ti)
                 + g_win * I_sol * shade + Q_int
    C_m dTm/dt = (Ti - Tm)/R_im + (T_sa - Tm)/R_roof

where ``T_sa = To + alpha_eff * I_sol / h_out - dT_sky`` is the sol-air
temperature of the roof surface, ``alpha_eff = alpha_roof * roof_solar_factor``
(a roof shade lowers the share of sunlight reaching the slab) and ``dT_sky``
(about 3.9 K for a horizontal surface, ASHRAE Handbook - Fundamentals) is the
long-wave loss of the roof to the cooler sky. ``H_v`` is the ventilation
conductance, which differs between day and night.

Every parameter has a physical meaning (a resistance, a capacitance, an
absorptance or an air-change rate). This is what makes the model explainable:
each retrofit is a change to a named physical property, not a black box.

Integration uses the exact zero-order-hold discretisation of the linear
system (matrix exponential), so it is unconditionally stable and needs no
sub-stepping. Inputs are held constant over each logging interval.

Comfort is judged on the operative temperature, approximated as the mean of
air temperature and building-mass (surface) temperature. In a top-floor room
the hot ceiling radiates heat, so what occupants feel is often warmer than the
air temperature alone.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Tuple

import numpy as np
import pandas as pd
from scipy.linalg import expm

AIR_DENSITY = 1.2  # kg/m3
AIR_CP = 1005.0  # J/(kg K)
H_OUT = 20.0  # W/(m2 K), combined outside surface coefficient
DT_SKY = 3.9  # K, long-wave correction for horizontal surfaces (eps*dR/h_o)
NIGHT_START, NIGHT_END = 22, 6  # hours when night ventilation settings apply


@dataclass(frozen=True)
class RoomParams:
    """Physical parameters of one room.

    Defaults describe a typical single room (about 3 m x 4 m x 3 m) on the top
    floor of an older RCC hostel block with an uninsulated, exposed roof slab.
    """

    R_ie: float = 0.033  # K/W, walls + windows, indoor air to outdoor air
    R_im: float = 0.0025  # K/W, indoor air to building mass
    R_roof: float = 0.035  # K/W, building mass to roof sol-air node
    C_i: float = 2.0e5  # J/K, air + light contents
    C_m: float = 1.0e7  # J/K, slab + walls
    roof_area: float = 12.0  # m2
    window_area: float = 1.8  # m2
    alpha_roof: float = 0.75  # solar absorptance of roof surface (-)
    roof_solar_factor: float = 1.0  # share of sunlight reaching the slab (1 = unshaded)
    g_win: float = 0.5  # m2, effective solar aperture of windows
    shade: float = 1.0  # fraction of window solar gain admitted (1 = unshaded)
    ach_day: float = 3.0  # air changes per hour during the day
    ach_night: float = 2.0  # air changes per hour at night (22:00-06:00)
    volume: float = 36.0  # m3
    q_internal: float = 150.0  # W, occupant, laptop, lights
    fan_power_w: float = 0.0  # W, extra electrical load added by a retrofit (for costing)
    dt_sky: float = DT_SKY  # K, sky long-wave correction on the roof (0 disables)
    # --- CoolTwin Pro: active, sensor-controlled cooling -------------------
    roof_wet: bool = False  # evaporative mist roof active (needs rh_out in weather)
    alpha_wet: float = 0.35  # solar absorptance of the wetted (cool-coated) roof
    mist_solar_min: float = 150.0  # W/m2, mist only while the sun is on the roof
    fan_smart: bool = False  # exhaust fan run by the controller whenever outdoor air is cooler
    ach_fan: float = 8.0  # air changes per hour with the fan on
    fan_dT: float = 1.0  # K, fan runs when outdoor < indoor - fan_dT
    # --- CoolTwin Pro: terracotta cool ceiling (radiant panel fed by evaporatively cooled water)
    ceiling_panel: bool = False
    panel_area: float = 6.0  # m2, sleep-zone panel over the bed (half the ceiling)
    panel_h_conv: float = 2.5  # W/(m2 K), cool ceiling to room air
    panel_h_rad: float = 5.5  # W/(m2 K), panel to the other room surfaces
    panel_C_m2: float = 35000.0  # J/(m2 K), 20 mm terracotta + water in pipes
    panel_U_back: float = 1.2  # W/(m2 K), 25 mm insulation between slab and panel
    panel_G_water_m2: float = 6.7  # W/(m2 K), water-to-panel conductance (PE pipe at 150 mm)
    tower_approach: float = 3.0  # K, cooling-tower water above outdoor wet-bulb
    panel_view: float = 0.25  # share of the occupant's radiant view taken by the panel
    pump_share_w: float = 20.0  # W per room while the water loop runs (pump + tower fan share)
    panel_on_above: float = 27.0  # deg C operative: run the loop only when cooling is wanted

    def with_updates(self, **changes: float) -> "RoomParams":
        return replace(self, **changes)

    def as_dict(self) -> Dict[str, float]:
        return dict(self.__dict__)


def ventilation_conductance(ach: float, volume: float) -> float:
    """Convert air changes per hour to a heat conductance in W/K."""
    return AIR_DENSITY * AIR_CP * volume * ach / 3600.0


def is_night(hours: np.ndarray) -> np.ndarray:
    return (hours >= NIGHT_START) | (hours < NIGHT_END)


def state_space(params: RoomParams, h_v: float) -> Tuple[np.ndarray, np.ndarray]:
    """Continuous-time matrices for x = [Ti, Tm] and u = [To, T_sa, Q_air]."""
    p = params
    g_ie, g_im, g_roof = 1.0 / p.R_ie, 1.0 / p.R_im, 1.0 / p.R_roof
    A = np.array(
        [
            [-(g_ie + g_im + h_v) / p.C_i, g_im / p.C_i],
            [g_im / p.C_m, -(g_im + g_roof) / p.C_m],
        ]
    )
    B = np.array(
        [
            [(g_ie + h_v) / p.C_i, 0.0, 1.0 / p.C_i],
            [0.0, g_roof / p.C_m, 0.0],
        ]
    )
    return A, B


def discretise(A: np.ndarray, B: np.ndarray, dt: float) -> Tuple[np.ndarray, np.ndarray]:
    """Exact zero-order-hold discretisation via the augmented matrix exponential."""
    n, m = B.shape
    M = np.zeros((n + m, n + m))
    M[:n, :n] = A
    M[:n, n:] = B
    E = expm(M * dt)
    return E[:n, :n], E[:n, n:]


H_CONV = 14.0  # W/(m2 K), convective part of H_OUT (used for evaporation)
LATENT = 2.43e6  # J/kg, latent heat of evaporation of water near 30 deg C
CP_AIR = 1006.0  # J/(kg K)


def wet_bulb(t_c, rh):
    """Wet-bulb temperature (deg C) from air temperature and RH, Stull (2011)."""
    t, r = np.asarray(t_c, float), np.asarray(rh, float)
    return (t * np.arctan(0.151977 * np.sqrt(r + 8.313659)) + np.arctan(t + r) - np.arctan(r - 1.676331)
            + 0.00391838 * r**1.5 * np.arctan(0.023101 * r) - 4.686035)


def _ws(t):
    p = 610.94 * np.exp(17.625 * t / (t + 243.04))
    return 0.622 * p / (101325.0 - p)


def wet_roof_environment(t_out, solar, rh, alpha_wet, dt_sky=DT_SKY):
    """Equivalent environment temperature and film conductance of a wetted roof.

    Surface energy balance of a wet horizontal surface with the evaporation
    term linearised about the wet-bulb temperature (Lewis number ~ 1):
        q_evap = h_c (T_o - T_wb) + h_e (T_s - T_wb),  h_e = (h_c / c_p) L dWs/dT
    Returns (T_env, h_tot, T_wb, h_e) with heat into the slab = h_tot (T_env - T_s).
    """
    twb = wet_bulb(t_out, rh)
    beta = (_ws(twb + 0.05) - _ws(twb - 0.05)) / 0.1
    h_e = H_CONV / CP_AIR * LATENT * beta
    h_tot = H_OUT + h_e
    t_env = (alpha_wet * solar - H_OUT * dt_sky + H_OUT * t_out - H_CONV * (t_out - twb) + h_e * twb) / h_tot
    return t_env, h_tot, twb, h_e


def simulate(
    weather: pd.DataFrame,
    params: RoomParams,
    t_init: float | None = None,
    t_mass_init: float | None = None,
) -> pd.DataFrame:
    """Simulate indoor conditions for a weather time series.

    Parameters
    ----------
    weather:
        DataFrame indexed by regularly spaced timestamps with columns
        ``t_out`` (deg C) and ``solar`` (global horizontal irradiance, W/m2).
    params:
        Room parameters.
    t_init, t_mass_init:
        Starting temperatures of the air and mass nodes. ``t_init`` defaults
        to the first outdoor temperature plus 2 K; ``t_mass_init`` defaults to
        ``t_init``.

    Returns
    -------
    DataFrame with columns ``t_in`` (indoor air), ``t_mass`` (building mass,
    a proxy for ceiling surface temperature) and ``t_op`` (operative).
    """
    if not {"t_out", "solar"}.issubset(weather.columns):
        raise ValueError("weather must contain 't_out' and 'solar' columns")
    if len(weather) < 2:
        raise ValueError("weather must contain at least two time steps")
    if params.ceiling_panel:
        return _simulate_panel(weather, params, t_init, t_mass_init)

    idx = weather.index
    dt = float((idx[1] - idx[0]).total_seconds())
    p = params

    t_out = weather["t_out"].to_numpy(dtype=float)
    solar = weather["solar"].to_numpy(dtype=float)
    night = is_night(idx.hour.to_numpy())

    t_sa = t_out + p.alpha_roof * p.roof_solar_factor * solar / H_OUT - p.dt_sky
    q_air = p.g_win * solar * p.shade + p.q_internal

    # Pro: evaporative mist roof (only while the sun is on the roof and it helps)
    wet = np.zeros(len(t_out), dtype=bool)
    h_tot = np.full(len(t_out), H_OUT)
    if p.roof_wet:
        if "rh_out" not in weather.columns:
            raise ValueError("roof_wet=True needs an 'rh_out' column in the weather")
        rh = weather["rh_out"].to_numpy(dtype=float)
        t_env, h_w, twb, h_e = wet_roof_environment(t_out, solar, rh, p.alpha_wet, p.dt_sky)
        wet = (solar > p.mist_solar_min) & (t_env < t_sa)
        t_sa = np.where(wet, t_env, t_sa)
        h_tot = np.where(wet, h_w, H_OUT)

    cache = {}

    def mats(ach: float, htot: float):
        key = (round(ach, 6), round(htot, 1))
        if key not in cache:
            # A wet surface has a larger outside film conductance: shorten R_roof accordingly.
            r_roof = p.R_roof - (1.0 / H_OUT - 1.0 / htot) / p.roof_area
            q = p.with_updates(R_roof=max(r_roof, 1e-4))
            Ad, Bd = discretise(*state_space(q, ventilation_conductance(ach, p.volume)), dt)
            cache[key] = tuple(float(v) for v in (*Ad.ravel(), *Bd.ravel()))
        return cache[key]

    ti = t_out[0] + 2.0 if t_init is None else float(t_init)
    tm = ti if t_mass_init is None else float(t_mass_init)
    n = len(t_out)
    t_in = np.empty(n)
    t_mass = np.empty(n)
    fan_on = np.zeros(n, dtype=bool)
    water = np.zeros(n)  # litres evaporated per step
    for k in range(n):
        t_in[k], t_mass[k] = ti, tm
        ach = p.ach_night if night[k] else p.ach_day
        if p.fan_smart and t_out[k] < ti - p.fan_dT:
            ach = max(ach, p.ach_fan)
            fan_on[k] = True
        ht = float(h_tot[k]) if wet[k] else H_OUT
        a11, a12, a21, a22, b11, b12, b13, b21, b22, b23 = mats(ach, ht)
        uo, us, uq = t_out[k], t_sa[k], q_air[k]
        if wet[k]:
            # surface temperature between environment and slab, then evaporation rate
            r_roof = p.R_roof - (1.0 / H_OUT - 1.0 / ht) / p.roof_area
            t_s = us - (us - tm) * (1.0 / (ht * p.roof_area)) / r_roof
            q_e = max(0.0, H_CONV * (uo - twb[k]) + h_e[k] * (t_s - twb[k]))
            water[k] = q_e * p.roof_area * dt / LATENT
        ti, tm = (
            a11 * ti + a12 * tm + b11 * uo + b12 * us + b13 * uq,
            a21 * ti + a22 * tm + b21 * uo + b22 * us + b23 * uq,
        )

    return pd.DataFrame(
        {"t_in": t_in, "t_mass": t_mass, "t_op": 0.5 * (t_in + t_mass),
         "fan_on": fan_on, "mist_on": wet, "water_l": water}, index=idx
    )


def _simulate_panel(weather, p, t_init=None, t_mass_init=None):
    """Three-node model: room air, building mass, terracotta cool-ceiling panel.

    The panel hangs under the slab on an insulating backing. Water from a
    rooftop evaporative cooler (outdoor wet-bulb + approach) runs through it
    whenever it is colder than the panel and cooling is wanted. Because the
    water can never be colder than the wet-bulb, and the wet-bulb is never
    below the dew point, the panel surface stays above the room's dew point:
    no condensation, no dehumidifier, no compressor.
    """
    if "rh_out" not in weather.columns:
        raise ValueError("ceiling_panel=True needs an 'rh_out' column in the weather")
    idx = weather.index
    dt = float((idx[1] - idx[0]).total_seconds())
    t_out = weather["t_out"].to_numpy(dtype=float)
    solar = weather["solar"].to_numpy(dtype=float)
    rh = weather["rh_out"].to_numpy(dtype=float)
    night = is_night(idx.hour.to_numpy())
    twb = wet_bulb(t_out, rh)
    t_water = twb + p.tower_approach
    gamma = np.log(np.clip(rh, 1, 100) / 100.0) + 17.625 * t_out / (243.04 + t_out)
    t_dew_in = 243.04 * gamma / (17.625 - gamma) + 0.5  # occupant moisture adds ~0.5 K

    t_sa = t_out + p.alpha_roof * p.roof_solar_factor * solar / H_OUT - p.dt_sky
    wet = np.zeros(len(t_out), dtype=bool)
    h_tot = np.full(len(t_out), H_OUT)
    if p.roof_wet:
        t_env, h_w, twb2, h_e = wet_roof_environment(t_out, solar, rh, p.alpha_wet, p.dt_sky)
        wet = (solar > p.mist_solar_min) & (t_env < t_sa)
        t_sa = np.where(wet, t_env, t_sa)
        h_tot = np.where(wet, h_w, H_OUT)
    q_air = p.g_win * solar * p.shade + p.q_internal

    A_p = p.panel_area
    cov = min(A_p / 66.0, 0.9)  # share of the room's inner surface the panel covers
    G_pc, G_pr, G_b = p.panel_h_conv * A_p, p.panel_h_rad * A_p, p.panel_U_back * A_p
    G_w = p.panel_G_water_m2 * A_p
    C_p = p.panel_C_m2 * A_p
    cache = {}

    def mats(ach, htot, on):
        key = (round(ach, 6), round(htot, 1), on)
        if key not in cache:
            r_roof = max(p.R_roof - (1.0 / H_OUT - 1.0 / htot) / p.roof_area, 1e-4)
            g_ie, g_im, g_r = 1.0 / p.R_ie, (1.0 / p.R_im) * (1 - cov), 1.0 / r_roof
            h_v = ventilation_conductance(ach, p.volume)
            gw = G_w if on else 0.0
            A = np.array([
                [-(g_ie + g_im + h_v + G_pc) / p.C_i, g_im / p.C_i, G_pc / p.C_i],
                [g_im / p.C_m, -(g_im + g_r + G_pr + G_b) / p.C_m, (G_pr + G_b) / p.C_m],
                [G_pc / C_p, (G_pr + G_b) / C_p, -(G_pc + G_pr + G_b + gw) / C_p],
            ])
            B = np.array([
                [(g_ie + h_v) / p.C_i, 0.0, 1.0 / p.C_i, 0.0],
                [0.0, g_r / p.C_m, 0.0, 0.0],
                [0.0, 0.0, 0.0, gw / C_p],
            ])
            Ad, Bd = discretise(A, B, dt)
            cache[key] = (Ad, Bd)
        return cache[key]

    ti = t_out[0] + 2.0 if t_init is None else float(t_init)
    tm = ti if t_mass_init is None else float(t_mass_init)
    tp = tm
    n = len(t_out)
    out = {k: np.zeros(n) for k in ("t_in", "t_mass", "t_panel", "t_op", "water_l", "pump_on", "fan_on", "margin")}
    for k in range(n):
        mrt = p.panel_view * tp + (1 - p.panel_view) * tm
        top = 0.5 * (ti + mrt)
        out["t_in"][k], out["t_mass"][k], out["t_panel"][k], out["t_op"][k] = ti, tm, tp, top
        ach = p.ach_night if night[k] else p.ach_day
        if p.fan_smart and t_out[k] < ti - p.fan_dT:
            ach = max(ach, p.ach_fan)
            out["fan_on"][k] = 1
        on = bool(t_water[k] < tp - 0.5 and top > p.panel_on_above)
        ht = float(h_tot[k]) if wet[k] else H_OUT
        Ad, Bd = mats(ach, ht, on)
        if on:
            out["pump_on"][k] = 1
            q_w = G_w * (tp - t_water[k])  # heat carried to the rooftop cooler
            out["water_l"][k] = 1.2 * q_w * dt / LATENT  # evaporation + 20 % drift/bleed
            out["margin"][k] = tp - t_dew_in[k]
        else:
            out["margin"][k] = np.nan
        if wet[k]:
            r_roof = p.R_roof - (1.0 / H_OUT - 1.0 / ht) / p.roof_area
            t_s = t_sa[k] - (t_sa[k] - tm) * (1.0 / (ht * p.roof_area)) / r_roof
            q_e = max(0.0, H_CONV * (t_out[k] - twb2[k]) + h_e[k] * (t_s - twb2[k]))
            out["water_l"][k] += q_e * p.roof_area * dt / LATENT
        x = Ad @ np.array([ti, tm, tp]) + Bd @ np.array([t_out[k], t_sa[k], q_air[k], t_water[k]])
        ti, tm, tp = float(x[0]), float(x[1]), float(x[2])
    df = pd.DataFrame(out, index=idx)
    df["fan_on"] = df["fan_on"].astype(bool)
    df["pump_on"] = df["pump_on"].astype(bool)
    df["mist_on"] = wet
    return df
