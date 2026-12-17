import numpy as np
import pandas as pd
import pytest

from cooltwin import RoomParams, simulate, synthetic_hot_spell
from cooltwin.model import discretise, state_space, ventilation_conductance


def constant_weather(t_out=30.0, solar=0.0, hours=72):
    idx = pd.date_range("2026-05-01", periods=hours * 6, freq="10min")
    return pd.DataFrame({"t_out": t_out, "solar": solar}, index=idx)


def test_no_gains_relaxes_to_outdoor():
    params = RoomParams(q_internal=0.0, g_win=0.0, alpha_roof=0.0, dt_sky=0.0)
    out = simulate(constant_weather(30.0, hours=240), params, t_init=36.0)
    assert out["t_in"].iloc[-1] == pytest.approx(30.0, abs=0.05)
    assert out["t_mass"].iloc[-1] == pytest.approx(30.0, abs=0.05)


def test_internal_gain_steady_state():
    # With only internal gain, steady-state rise equals Q / total conductance to outdoors.
    p = RoomParams(q_internal=200.0, g_win=0.0, alpha_roof=0.0, dt_sky=0.0, ach_day=2.0, ach_night=2.0)
    out = simulate(constant_weather(30.0, hours=480), p, t_init=30.0)
    g_mass_path = 1.0 / (p.R_im + p.R_roof)
    g_total = 1.0 / p.R_ie + ventilation_conductance(2.0, p.volume) + g_mass_path
    assert out["t_in"].iloc[-1] - 30.0 == pytest.approx(200.0 / g_total, rel=0.01)


def test_sky_cooling_lowers_night_temperature():
    w = constant_weather(30.0, hours=240)
    p0 = RoomParams(q_internal=0.0, g_win=0.0, alpha_roof=0.0, dt_sky=0.0)
    p1 = p0.with_updates(dt_sky=3.9)
    assert simulate(w, p1)["t_in"].iloc[-1] < simulate(w, p0)["t_in"].iloc[-1]


def test_zoh_matches_fine_euler():
    # Exact discretisation must agree with a very fine explicit integration.
    p = RoomParams()
    A, B = state_space(p, ventilation_conductance(3.0, p.volume))
    Ad, Bd = discretise(A, B, 600.0)
    x = np.array([35.0, 33.0])
    u = np.array([38.0, 60.0, 400.0])
    x_euler = x.copy()
    dt = 0.5
    for _ in range(int(600 / dt)):
        x_euler = x_euler + dt * (A @ x_euler + B @ u)
    assert np.allclose(Ad @ x + Bd @ u, x_euler, atol=1e-3)


def test_operative_is_mean_of_air_and_mass():
    out = simulate(synthetic_hot_spell(days=2), RoomParams())
    assert np.allclose(out["t_op"], 0.5 * (out["t_in"] + out["t_mass"]))


def test_cool_roof_lowers_peak():
    w = synthetic_hot_spell(days=4)
    hot = simulate(w, RoomParams(alpha_roof=0.8))["t_in"]
    cool = simulate(w, RoomParams(alpha_roof=0.3))["t_in"]
    assert cool.max() < hot.max()


def test_rejects_missing_columns():
    with pytest.raises(ValueError):
        simulate(pd.DataFrame({"t_out": [30.0, 31.0]}), RoomParams())


def test_ventilation_conductance_value():
    # 36 m3 at 1 ACH -> 1.2 * 1005 * 36 / 3600 = 12.06 W/K
    assert ventilation_conductance(1.0, 36.0) == pytest.approx(12.06, rel=1e-3)
