import numpy as np
import pandas as pd
import pytest

from cooltwin import RoomParams, compare_retrofits, kharagpur_weather, simulate
from cooltwin.model import wet_bulb, wet_roof_environment


def test_wet_bulb_reference():
    # Stull (2011): 20 C at 50 % RH gives a wet-bulb of about 13.7 C.
    assert wet_bulb(20.0, 50.0) == pytest.approx(13.7, abs=0.2)


def test_wet_roof_is_far_cooler_than_dry_in_sun():
    t_env, h_tot, twb, h_e = wet_roof_environment(np.array([36.0]), np.array([900.0]), np.array([50.0]), 0.35)
    dry_cool_roof = 36.0 + 0.30 * 900 / 20.0 - 3.9
    assert t_env[0] < dry_cool_roof - 8
    assert t_env[0] > twb[0]  # cannot go below the wet-bulb in sunshine
    assert h_tot[0] > 20.0


def test_mist_roof_lowers_room_and_uses_water():
    w = kharagpur_weather(days=4, seed=2)
    base = RoomParams(alpha_roof=0.30)
    dry = simulate(w, base)
    wet = simulate(w, base.with_updates(roof_wet=True))
    assert wet["t_op"].max() < dry["t_op"].max() - 0.5
    assert wet["water_l"].sum() > 0
    assert not wet.loc[w["solar"] < 1, "mist_on"].any()  # never mists at night


def test_smart_fan_runs_only_when_outdoor_is_cooler():
    w = kharagpur_weather(days=3, seed=4)
    out = simulate(w, RoomParams(fan_smart=True))
    on = out["fan_on"].to_numpy()
    assert on.any()
    assert (w["t_out"].to_numpy()[on] < out["t_in"].to_numpy()[on]).all()


def test_pro_package_beats_plus():
    w = kharagpur_weather(days=6, seed=8)
    t = compare_retrofits(w, RoomParams())
    assert t.loc["pkg_pro", "overheat_dh_cut_pct"] > t.loc["pkg_plus", "overheat_dh_cut_pct"]
    assert t.loc["pkg_pro", "water_l_per_day"] > 0 and t.loc["pkg_plus", "water_l_per_day"] == 0


def test_mist_requires_humidity_input():
    w = kharagpur_weather(days=2)[["t_out", "solar"]]
    with pytest.raises(ValueError):
        simulate(w, RoomParams(roof_wet=True))


def test_cool_ceiling_cools_without_condensation():
    w = kharagpur_weather(days=5, seed=6, heatwave_days=(2, 3))
    base = RoomParams(alpha_roof=0.30, shade=0.4)
    off = simulate(w, base)
    on = simulate(w, base.with_updates(ceiling_panel=True))
    assert on["t_op"].iloc[144:].mean() < off["t_op"].iloc[144:].mean() - 1.0
    assert on["pump_on"].any()
    assert np.nanmin(on["margin"]) > 1.0  # panel always well above the room dew point
    assert 0 < on["water_l"].sum() / 5 < 15  # a few litres a day, not tens


def test_ceiling_needs_humidity():
    w = kharagpur_weather(days=2)[["t_out", "solar"]]
    with pytest.raises(ValueError):
        simulate(w, RoomParams(ceiling_panel=True))
