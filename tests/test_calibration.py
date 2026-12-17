import numpy as np
import pandas as pd

from cooltwin import (RoomParams, calibrate, compare_retrofits, fit_metrics, kharagpur_weather, simulate,
                      synthetic_hot_spell, validate)

TRUTH = RoomParams(R_ie=0.035, R_im=0.003, R_roof=0.04, C_i=3.0e5, C_m=0.8e7, alpha_roof=0.75, g_win=0.4,
                   ach_day=5.0, ach_night=4.0)


def make_log(noise=0.2, seed=0, days=8):
    weather = kharagpur_weather(days=days, seed=5)
    sim = simulate(weather[["t_out", "solar"]], TRUTH)
    rng = np.random.default_rng(seed)
    log = weather.copy()
    log["t_in"] = sim["t_in"] + rng.normal(0, noise, len(sim))
    log["t_surface"] = sim["t_mass"] + rng.normal(0, 0.3, len(sim))
    return log


def test_calibration_reaches_noise_floor():
    log = make_log(noise=0.2)
    result = calibrate(log, base=RoomParams(ach_day=5.0, ach_night=4.0), use_surface=True)
    assert result.metrics["rmse_K"] < 0.25
    assert abs(result.metrics["nmbe_pct"]) < 1.0


def test_held_out_validation():
    log = make_log(noise=0.2, days=10)
    train = log.index < log.index[0] + pd.Timedelta(days=7)
    result = calibrate(log, base=RoomParams(ach_day=5.0, ach_night=4.0), train_mask=train, use_surface=True)
    test = validate(result, log, ~train)
    assert test["rmse_K"] < 0.3


def test_fit_metrics_perfect_match():
    m = np.array([30.0, 31.0, 32.0])
    stats = fit_metrics(m, m)
    assert stats["rmse_K"] == 0.0
    assert stats["nmbe_pct"] == 0.0


def test_retrofit_table_shape_and_baseline():
    log = make_log()
    table = compare_retrofits(log[["t_out", "solar", "rh_out"]], TRUTH)
    assert table.index[0] == "baseline"
    assert table.loc["baseline", "degree_hours_saved"] == 0.0
    assert (table.drop(index="baseline")["degree_hours_saved"] > 0).all()
    assert "pkg_plus" in table.index and "peak_heat_index_C" in table.columns


def test_v01_generator_still_supported():
    w = synthetic_hot_spell(days=3)
    assert {"t_out", "solar"} <= set(w.columns)
