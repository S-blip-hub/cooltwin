"""CoolTwin v0.3 validation study: REAL Kharagpur weather (record April-May 2024 heatwave), synthetic sensors.

Weather: hourly Open-Meteo / ECMWF ERA5 reanalysis for the IIT Kharagpur grid cell, 15 Apr - 5 May 2024,
cross-checked against NASA POWER (data/raw). A second scenario uses simulated typical-May weather
(Kharagpur climate normals) so results are shown for an ordinary summer as well as the record heatwave.

What it does
1. Builds 14 days of Kharagpur May weather (climate normals + real sun
   geometry) with a 3-day heatwave on days 11-13.
2. Simulates a hidden "true" top-floor hostel room and turns it into sensor
   logs: air temperature (SHT40-class noise, 0.2 K), ceiling surface probe
   (0.3 K) and a CO2-decay estimate of air-change rates (+/-15 % error).
3. Calibrates the twin on days 2-10 only, then scores it on days 11-14
   (including the heatwave), which it never saw.
4. Compares the air-only setup with the full CoolTwin kit over 10 noise
   realisations, in the real heatwave and in a typical May: how well does each
   predict the benefit of each retrofit?
5. Ranks architectural retrofits on the calibrated twin and measures how
   stable the ranking and predicted benefits are (day-block bootstrap with
   random restarts).
6. Compares the ten-year cost per room of the recommended package with a
   split air-conditioner.

The true room is known only because this is a simulation study; with real
sensors it is unknown, which is exactly why calibration is needed.
Outputs: outputs/study.json and outputs/study_series.csv
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import pandas as pd

from cooltwin import (
    ASHRAE14_HOURLY, CATALOGUE, PACKAGES, ACAssumptions, RoomParams, ac_ten_year_cost, bootstrap, calibrate,
    compare_retrofits, imac_limits, kharagpur_weather, outdoor_running_mean, package_ten_year_cost, simulate,
    validate,
)
from cooltwin.weather import kharagpur_april_2024

OUT = ROOT / "outputs"
TRUE_ROOM = RoomParams(R_ie=0.035, R_im=0.003, R_roof=0.04, C_i=3.0e5, C_m=0.8e7, alpha_roof=0.75, g_win=0.4,
                       ach_day=5.0, ach_night=4.0)
TRAIN_DAYS = 14  # 15-28 April (day 1 is warm-up); 29 April - 5 May (incl. 30 April peak) held out
PEAK_DAYS = ("2024-04-29", "2024-05-02")


def sensor_log(weather, seed):
    rng = np.random.default_rng(seed)
    s = simulate(weather[["t_out", "solar"]], TRUE_ROOM)
    log = weather.copy()
    log["t_in"] = (s["t_in"] + rng.normal(0, 0.2, len(s))).round(2)
    log["t_surface"] = (s["t_mass"] + rng.normal(0, 0.3, len(s))).round(2)
    ach_err = rng.uniform(0.85, 1.15, 2)
    kit_base = RoomParams(ach_day=TRUE_ROOM.ach_day * ach_err[0], ach_night=TRUE_ROOM.ach_night * ach_err[1])
    return log, kit_base


def accuracy_air_vs_kit(weather, train, n_draws=10):
    """Mean error (percentage points) of each setup's predicted overheating cut, over n noise draws."""
    truth = compare_retrofits(weather, TRUE_ROOM)
    errs = {"air_only": [], "kit": []}
    for seed in range(n_draws):
        lg, kb = sensor_log(weather, seed=100 + seed)
        ra = calibrate(lg, train_mask=train)
        rk = calibrate(lg, base=kb, train_mask=train, use_surface=True)
        for name, r in (("air_only", ra), ("kit", rk)):
            t = compare_retrofits(weather, r.params)
            e = (t["overheat_dh_cut_pct"] - truth["overheat_dh_cut_pct"]).drop(index="baseline").abs()
            errs[name].append(e)
    acc = {k: {"mean_abs_err_pts": float(pd.concat(v).mean()), "max_abs_err_pts": float(pd.concat(v).max()),
               "by_option": pd.concat(v, axis=1).mean(axis=1).round(2).to_dict()} for k, v in errs.items()}
    acc["kit_advantage_x"] = acc["air_only"]["mean_abs_err_pts"] / acc["kit"]["mean_abs_err_pts"]
    return acc


def main():
    OUT.mkdir(exist_ok=True)
    weather = kharagpur_april_2024()
    train = weather.index < weather.index[0] + pd.Timedelta(days=TRAIN_DAYS)
    test = ~train
    lim = imac_limits(outdoor_running_mean(weather["t_out"]))
    truth = compare_retrofits(weather, TRUE_ROOM)

    # ---- main run: full kit ------------------------------------------------
    log, kit_base = sensor_log(weather, seed=3)
    kit = calibrate(log, base=kit_base, train_mask=train, use_surface=True)
    kit_test = validate(kit, log, test)
    hw = (log.index >= PEAK_DAYS[0]) & (log.index < pd.Timestamp(PEAK_DAYS[1]) + pd.Timedelta(days=1))
    kit_hw = validate(kit, log, hw)
    twin = compare_retrofits(weather, kit.params)

    # ---- air-only vs kit: accuracy of predicted benefit ---------------------
    acc = accuracy_air_vs_kit(weather, train)  # real 2024 heatwave, judged over all 21 days

    # ---- robustness ----------------------------------------------------------
    boot = bootstrap(log, kit, n_boot=60, seed=1, use_surface=True, train_mask=train, base=kit_base)

    # ---- second scenario: simulated typical May (climate normals) -------------
    typical_w = kharagpur_weather(days=14, seed=11)
    typical = compare_retrofits(typical_w, kit.params)
    acc_typical = accuracy_air_vs_kit(typical_w, typical_w.index < typical_w.index[0] + pd.Timedelta(days=10))

    # ---- economics -------------------------------------------------------------
    members = {r.name: r for r in CATALOGUE}
    ac = ac_ten_year_cost(ACAssumptions())
    pk = {p.name: package_ten_year_cost(p, members) for p in PACKAGES}

    # ---- save ---------------------------------------------------------------------
    sim_base = simulate(weather[["t_out", "solar"]], kit.params, t_init=log["t_in"].iloc[0],
                        t_mass_init=log["t_surface"].iloc[0])
    plus = next(p for p in PACKAGES if p.name == "pkg_plus")
    sim_plus = simulate(weather[["t_out", "solar"]], plus.apply(kit.params), t_init=log["t_in"].iloc[0],
                        t_mass_init=log["t_surface"].iloc[0])
    pro = next(p for p in PACKAGES if p.name == "pkg_pro")
    sim_pro = simulate(weather[["t_out", "solar", "rh_out"]], pro.apply(kit.params), t_init=log["t_in"].iloc[0],
                       t_mass_init=log["t_surface"].iloc[0])
    series = pd.DataFrame({
        "t_out": weather["t_out"], "solar": weather["solar"], "rh_out": weather["rh_out"],
        "t_in_sensor": log["t_in"], "t_surface_sensor": log["t_surface"],
        "t_in_twin": kit.simulated["t_in"], "t_op_twin_base": sim_base["t_op"], "t_op_twin_plus": sim_plus["t_op"], "t_op_twin_pro": sim_pro["t_op"],
        "pro_fan_on": sim_pro["fan_on"], "pro_mist_on": sim_pro["mist_on"], "pro_water_l": sim_pro["water_l"],
        "train": train,
    })
    series.rename_axis("timestamp").round(3).to_csv(OUT / "study_series.csv")

    cols = ["label", "cost_inr", "annual_cost_inr", "lifetime_years", "fan_power_w", "peak_op_C", "mean_night_op_C",
            "hours_over_limit", "night_hours_over_limit", "degree_hours_over_limit", "peak_reduction_K",
            "night_reduction_K", "overheat_dh_cut_pct", "overheat_hours_cut_pct", "degree_hours_saved_per_1000_inr",
            "peak_heat_index_C", "water_l_per_day", "fan_h_per_day"]
    result = {
        "weather": {
            "source": "Open-Meteo ERA5, IIT Kharagpur grid cell, 15 Apr - 5 May 2024", "days": 21,
            "peak_days": list(PEAK_DAYS),
            "t_out_max": float(weather["t_out"].max()), "t_out_min": float(weather["t_out"].min()),
            "mean_daily_max": float(weather["t_out"].resample("1D").max().mean()),
            "solar_peak": float(weather["solar"].max()),
        },
        "imac": lim,
        "true_params": {k: getattr(TRUE_ROOM, k) for k in kit.fitted},
        "kit_fit": {"fitted": kit.fitted, "train": kit.metrics, "test_days_11_14": kit_test, "heatwave_days": kit_hw,
                    "ashrae14_hourly_limits": ASHRAE14_HOURLY},
        "accuracy_air_vs_kit": acc,
        "accuracy_air_vs_kit_typical_may": acc_typical,
        "twin_table": twin[cols].round(3).reset_index().to_dict(orient="records"),
        "truth_table": truth[cols].round(3).reset_index().to_dict(orient="records"),
        "same_ranking_as_truth": list(twin.index) == list(truth.index),
        "typical_may_table": typical[cols].round(3).reset_index().to_dict(orient="records"),
        "bootstrap": {
            "n_boot": boot["n_boot"], "share_same_top": boot["share_same_top"],
            "share_same_order": boot["share_same_order"], "top1_share": boot["top1_share"],
            "reference_ranking": boot["reference_ranking"],
            "spread": {k: v.round(3).reset_index().to_dict(orient="records") for k, v in boot["spread"].items()},
        },
        "economics": {"ac": ac, "packages": pk, "ac_assumptions": ACAssumptions().__dict__},
        "catalogue": [{"name": r.name, "label": r.label, "cost_inr": r.cost_inr, "lifetime_years": r.lifetime_years,
                       "how_it_works": r.how_it_works, "fan_power_w": r.fan_power_w} for r in CATALOGUE + PACKAGES],
    }
    (OUT / "study.json").write_text(json.dumps(result, indent=2, default=float))

    # ---- console summary ---------------------------------------------------------
    print(f"IMAC limit: {lim['upper_90_C']:.2f} C (running mean {lim['running_mean_C']:.2f} C)")
    print("Kit fit train:", {k: round(v, 3) for k, v in kit.metrics.items()})
    print("Kit test days 11-14:", {k: round(v, 3) for k, v in kit_test.items()})
    print("Kit heatwave days:", {k: round(v, 3) for k, v in kit_hw.items()})
    for label, a in (("2024 heatwave", acc), ("typical May", acc_typical)):
        print(f"Kit vs air-only, {label}: air {a['air_only']['mean_abs_err_pts']:.2f} pts, kit {a['kit']['mean_abs_err_pts']:.2f} pts,"
              f" kit {a['kit_advantage_x']:.1f}x more accurate")
    print("Same ranking as truth:", result["same_ranking_as_truth"])
    print("Bootstrap same top:", boot["share_same_top"], "same order:", boot["share_same_order"], boot["top1_share"])
    pd.set_option("display.width", 220)
    print(twin[["cost_inr", "peak_op_C", "mean_night_op_C", "peak_reduction_K", "night_reduction_K",
                "overheat_dh_cut_pct", "degree_hours_saved_per_1000_inr"]].round(2))
    print(boot["spread"]["overheat_dh_cut_pct"].round(1))
    print(boot["spread"]["degree_hours_saved_per_1000_inr"].round(1))
    print("AC 10-yr:", ac)
    print("Packages 10-yr:", pk)


if __name__ == "__main__":
    main()
