import numpy as np
import pandas as pd
import pytest

from cooltwin import heat_index_c, imac_limits, kharagpur_weather
from cooltwin.weather import clearsky_ghi, cos_zenith, dewpoint_from_rh, rh_from_dewpoint


def test_imac_equation_and_bands():
    lim = imac_limits(25.0)
    assert lim["neutral_C"] == pytest.approx(0.54 * 25 + 12.83)
    assert lim["upper_90_C"] - lim["neutral_C"] == pytest.approx(2.4)
    assert lim["upper_80_C"] - lim["neutral_C"] == pytest.approx(4.1)


def test_imac_clamps_to_validity_range():
    assert imac_limits(35.0)["neutral_C"] == pytest.approx(imac_limits(31.0)["neutral_C"])


def test_heat_index_reference_point():
    # NWS table: 90 F (32.2 C) at 70 % RH gives about 105-106 F (40.6-41.1 C).
    assert heat_index_c(32.222, 70.0) == pytest.approx(40.9, abs=0.5)


def test_heat_index_mild_conditions_use_simple_formula():
    assert heat_index_c(25.0, 50.0) == pytest.approx(25.0, abs=1.0)


def test_humidity_round_trip():
    td = dewpoint_from_rh(34.0, rh_from_dewpoint(34.0, 25.0))
    assert td == pytest.approx(25.0, abs=0.01)


def test_sun_is_near_overhead_at_kharagpur_noon_in_may():
    idx = pd.date_range("2026-05-20 11:00", "2026-05-20 12:30", freq="10min")
    cz = cos_zenith(idx)
    assert cz.max() > 0.99  # sun nearly overhead (latitude ~ declination)
    assert 0 < np.argmax(cz) < len(idx) - 1  # solar noon falls inside this window
    assert clearsky_ghi(np.array([1.0]))[0] == pytest.approx(1098 * np.exp(-0.057), rel=1e-6)


def test_no_sun_at_midnight():
    idx = pd.date_range("2026-05-20 00:00", periods=6, freq="10min")
    assert (cos_zenith(idx) == 0).all()


def test_kharagpur_weather_matches_normals():
    w = kharagpur_weather(days=30, seed=1)
    daily_max = w["t_out"].resample("1D").max().mean()
    daily_min = w["t_out"].resample("1D").min().mean()
    assert daily_max == pytest.approx(36.0, abs=1.0)
    assert daily_min == pytest.approx(26.0, abs=1.0)
    assert w["rh_out"].between(1, 100).all()


def test_real_kharagpur_weather_loads():
    from cooltwin.weather import kharagpur_april_2024
    w = kharagpur_april_2024()
    assert len(w) == 3019 and list(w.columns) == ["t_out", "solar", "rh_out"]
    assert w["t_out"].max() == pytest.approx(45.1, abs=0.05)  # ERA5 peak, 20 and 30 April 2024
    assert (w["solar"] >= 0).all() and w["solar"].max() < 1100
    night = (w.index.hour < 5) | (w.index.hour > 19)
    assert (w.loc[night, "solar"] == 0).all()
