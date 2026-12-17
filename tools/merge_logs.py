"""Merge CoolTwin node logs into one sensor log for calibration.

    python tools/merge_logs.py --room ROOM_A.CSV --roof ROOF.CSV --out sensor_log.csv

Node CSV columns (written by hardware/cooltwin_node firmware):
    timestamp, node, t_air, rh, t_surface, solar_mv, solar_wm2, co2, batt_v

Output columns (what `python -m cooltwin run` expects):
    timestamp, t_out, solar, rh_out, t_in, t_surface
All series are averaged onto a common 10-minute grid.
"""

from __future__ import annotations

import argparse

import pandas as pd


def _load(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["timestamp"])
    return df.set_index("timestamp").sort_index()


def merge(room_csv: str, roof_csv: str, freq: str = "10min") -> pd.DataFrame:
    room = _load(room_csv).resample(freq).mean(numeric_only=True)
    roof = _load(roof_csv).resample(freq).mean(numeric_only=True)
    out = pd.DataFrame({
        "t_out": roof["t_air"],
        "solar": roof["solar_wm2"].clip(lower=0),
        "rh_out": roof["rh"],
        "t_in": room["t_air"],
    })
    if "t_surface" in room and room["t_surface"].notna().any():
        out["t_surface"] = room["t_surface"]
    return out.dropna(subset=["t_out", "solar", "t_in"]).rename_axis("timestamp")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--room", required=True)
    ap.add_argument("--roof", required=True)
    ap.add_argument("--out", default="sensor_log.csv")
    a = ap.parse_args()
    df = merge(a.room, a.roof)
    df.round(3).to_csv(a.out)
    print(f"wrote {len(df)} rows ({df.index[0]} to {df.index[-1]}) to {a.out}")


if __name__ == "__main__":
    main()
