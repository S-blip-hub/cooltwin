"""Command-line interface.

    python -m cooltwin run sensor_log.csv --out outputs [--ach-day 5 --ach-night 4] [--holdout-days 3]

The sensor log needs columns timestamp, t_out, solar, t_in; optional rh_out
(outdoor humidity) and t_surface (ceiling probe). Air-change rates measured
with the kit's CO2 sensor (decay method) are passed with --ach-day/--ach-night.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .calibrate import calibrate, validate
from .comfort import imac_limits, outdoor_running_mean
from .model import RoomParams
from .retrofits import compare_retrofits
from .weather import load_sensor_csv


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="cooltwin", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="calibrate on a sensor log and rank retrofits")
    run.add_argument("csv", help="sensor log CSV")
    run.add_argument("--out", default="outputs", help="output folder")
    run.add_argument("--ach-day", type=float, default=None, help="measured day air changes per hour")
    run.add_argument("--ach-night", type=float, default=None, help="measured night air changes per hour")
    run.add_argument("--holdout-days", type=int, default=0, help="last N days kept back for validation")
    args = parser.parse_args(argv)

    data = load_sensor_csv(args.csv)
    base = RoomParams()
    if args.ach_day:
        base = base.with_updates(ach_day=args.ach_day)
    if args.ach_night:
        base = base.with_updates(ach_night=args.ach_night)
    use_surface = "t_surface" in data.columns

    train = None
    if args.holdout_days:
        cut = data.index[-1].normalize() - pd.Timedelta(days=args.holdout_days - 1)
        train = data.index < cut
    result = calibrate(data, base=base, train_mask=train, use_surface=use_surface)
    report = {"fitted": result.fitted, "fit_train": result.metrics, "used_ceiling_probe": use_surface}
    if train is not None:
        report["fit_holdout"] = validate(result, data, ~train)
    weather_cols = [c for c in ("t_out", "solar", "rh_out") if c in data.columns]
    table = compare_retrofits(data[weather_cols], result.params)
    report["imac"] = imac_limits(outdoor_running_mean(data["t_out"]))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "calibration.json").write_text(json.dumps(report, indent=2))
    table.to_csv(out / "retrofit_ranking.csv")

    print(f"Overheating limit (IMAC 90 %): {report['imac']['upper_90_C']:.1f} C")
    print("Calibration fit:", {k: round(v, 3) for k, v in result.metrics.items()})
    if "fit_holdout" in report:
        print("Held-out fit:  ", {k: round(v, 3) for k, v in report["fit_holdout"].items()})
    cols = ["cost_inr", "peak_op_C", "peak_reduction_K", "night_reduction_K", "overheat_dh_cut_pct",
            "degree_hours_saved_per_1000_inr"]
    print("\nRetrofit ranking (overheating degree-hours removed per Rs 1,000):")
    print(table[cols].round(2).to_string())


if __name__ == "__main__":
    main()
