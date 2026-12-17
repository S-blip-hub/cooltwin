import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from cooltwin.ventilation import air_change_rate_from_decay

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from merge_logs import merge  # noqa: E402


def test_decay_recovers_known_ach():
    idx = pd.date_range("2026-05-01 22:00", periods=40, freq="90s")
    t_h = (idx - idx[0]).total_seconds() / 3600.0
    co2 = 420 + 900 * np.exp(-6.0 * t_h) + np.random.default_rng(0).normal(0, 5, len(idx))
    res = air_change_rate_from_decay(pd.Series(co2, index=idx))
    assert res["ach"] == pytest.approx(6.0, rel=0.08)
    assert res["r2"] > 0.98


def test_decay_needs_enough_signal():
    idx = pd.date_range("2026-05-01", periods=10, freq="2min")
    with pytest.raises(ValueError):
        air_change_rate_from_decay(pd.Series(450.0, index=idx))


def test_merge_logs(tmp_path):
    idx = pd.date_range("2026-05-01", periods=36, freq="5min")
    room = pd.DataFrame({"timestamp": idx, "node": "A1", "t_air": 33.0, "rh": 60.0, "t_surface": 34.0,
                         "solar_mv": np.nan, "solar_wm2": np.nan, "co2": np.nan, "batt_v": 3.9})
    roof = room.assign(node="R1", t_air=30.0, t_surface=np.nan, solar_mv=200.0, solar_wm2=500.0)
    room.to_csv(tmp_path / "room.csv", index=False)
    roof.to_csv(tmp_path / "roof.csv", index=False)
    out = merge(str(tmp_path / "room.csv"), str(tmp_path / "roof.csv"))
    assert list(out.columns) == ["t_out", "solar", "rh_out", "t_in", "t_surface"]
    assert len(out) == 18 and out["t_in"].iloc[0] == 33.0
