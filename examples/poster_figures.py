"""Vector figures for the A0 poster, drawn at final print size (inches = poster inches)."""

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager as fm

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs" / "poster_figs"
OUT.mkdir(parents=True, exist_ok=True)

for f in fm.findSystemFonts():
    if "Inter" in f:
        fm.fontManager.addfont(f)

INK = "#14213d"
INK2 = "#5b6475"
GRID = "#e3e7ee"
BLUE = "#257de0"
ORANGE = "#f47230"
AQUA = "#00b894"
GREY = "#9aa1ad"
NAVY = "#0b2545"

plt.rcParams.update({
    "font.family": "Inter", "font.size": 20, "svg.fonttype": "none",
    "axes.edgecolor": GRID, "axes.labelcolor": INK2, "axes.titlecolor": INK,
    "xtick.color": INK2, "ytick.color": INK2, "axes.linewidth": 1.2,
    "xtick.major.size": 0, "ytick.major.size": 0, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 1.0, "legend.frameon": False,
})


def inr(x: float) -> str:
    """Indian digit grouping: 126800 -> 1,26,800."""
    s = f"{int(round(x))}"
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])


def save(fig, name):
    fig.savefig(OUT / f"{name}.svg", transparent=True)
    fig.savefig(OUT / f"{name}.png", dpi=110, facecolor="white")
    plt.close(fig)


def main():
    r = json.loads((ROOT / "outputs" / "study.json").read_text())
    s = pd.read_csv(ROOT / "outputs" / "study_series.csv", parse_dates=["timestamp"]).set_index("timestamp")
    day = (s.index - s.index[0]).total_seconds() / 86400.0 + 1.0  # day 1.0 = start
    dates = pd.date_range(s.index[0].normalize(), periods=22, freq="1D")
    nd = len(dates) - 1

    # ---------------------------------------------------------------- F1 twin vs sensor (real weather)
    fig, ax = plt.subplots(figsize=(21.6, 5.4))
    fig.subplots_adjust(left=0.055, right=0.995, top=0.835, bottom=0.165)
    train_end = 15.0  # day index where the held-out period starts (29 April)
    ax.axvspan(1, 2, color="#f2f4f7", lw=0)
    ax.axvspan(train_end, nd + 1, color="#fdebe2", lw=0)
    ax.plot(day, s["t_out"], color=GREY, lw=2.0, label="Outdoor air, real (Open-Meteo ERA5, Kharagpur)")
    ev = slice(None, None, 3)
    ax.plot(day[ev], s["t_in_sensor"].iloc[ev], "o", ms=3.6, color=ORANGE, alpha=0.75, mec="none",
            label="Room air, sensor (every 30 min shown)")
    ax.plot(day, s["t_in_twin"], color=BLUE, lw=3.0, label="Room air, calibrated digital twin")
    ax.set_xlim(1, nd + 1)
    ax.set_ylim(22, 53)
    ticks = np.arange(1, nd + 1, 2) + 0.5
    ax.set_xticks(ticks)
    ax.set_xticklabels([dates[int(t - 1)].strftime("%d %b") for t in ticks])
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Temperature (°C)")
    kt = r["kit_fit"]
    ax.text(1.5, 51.8, "warm-up", ha="center", va="top", color=INK2, fontsize=17)
    ax.text(8.5, 51.8, f"CALIBRATION  ·  16–28 April 2024  ·  error {kt['train']['rmse_K']:.2f} °C",
            ha="center", va="top", color=INK, fontsize=21, fontweight="bold")
    ax.text((train_end + nd + 1) / 2, 51.8, f"HELD-OUT (never seen)\n29 Apr – 5 May, incl. 30 Apr peak  ·  error {kt['test_days_11_14']['rmse_K']:.2f} °C",
            ha="center", va="top", color="#b5461a", fontsize=19, fontweight="bold", linespacing=1.3)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3, fontsize=19, handlelength=1.6, columnspacing=2.0,
              markerscale=2.2)
    save(fig, "f1_twin_validation")

    # ---------------------------------------------------------------- F2 ranking
    spread = {d["option"]: d for d in r["bootstrap"]["spread"]["degree_hours_saved_per_1000_inr"]}
    cut = {d["option"]: d for d in r["bootstrap"]["spread"]["overheat_dh_cut_pct"]}
    table = {d["option"]: d for d in r["twin_table"]}
    short = {"cool_roof": "Cool roof coating", "pkg_essential": "ESSENTIAL pack", "bamboo_chik": "Bamboo chik blind",
             "pkg_plus": "PLUS pack", "bamboo_roof_shade": "Bamboo roof shade", "smart_flush": "Smart auto-flush",
             "over_deck_insulation": "Roof insulation (XPS)", "pkg_pro": "PRO (cool ceiling)"}
    order = sorted([k for k in short if k in spread], key=lambda k: spread[k]["median"], reverse=True)
    fig, ax = plt.subplots(figsize=(10.6, 6.0))
    fig.subplots_adjust(left=0.30, right=0.985, top=0.975, bottom=0.14)
    y = np.arange(len(order))[::-1]
    med = np.array([spread[k]["median"] for k in order])
    lo = med - np.array([spread[k]["p05"] for k in order])
    hi = np.array([spread[k]["p95"] for k in order]) - med
    colors = ["#00a383" if k == "pkg_pro" else NAVY if k.startswith("pkg") else BLUE for k in order]
    ax.barh(y, med, height=0.62, color=colors, zorder=2)
    ax.errorbar(med, y, xerr=[lo, hi], fmt="none", ecolor=INK, elinewidth=2, capsize=6, capthick=2, zorder=3)
    for yi, k, m in zip(y, order, med):
        ax.text(m + hi[list(order).index(k)] + 6, yi, f"₹{inr(table[k]['cost_inr'])}  ·  −{cut[k]['median']:.0f} %",
                va="center", ha="left", fontsize=18.5, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([short[k] for k in order], fontsize=20)
    for lbl, k in zip(ax.get_yticklabels(), order):
        lbl.set_color(INK)
        if k.startswith("pkg"):
            lbl.set_fontweight("bold")
    xmax = float(max(spread[k]["p95"] for k in order)) * 1.55
    ax.set_xlim(0, xmax)
    step = 100 if xmax > 450 else 50
    ax.set_xticks(np.arange(0, xmax * 0.8, step))
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Overheating removed per ₹1,000 spent (degree-hours)", fontsize=19)
    save(fig, "f2_retrofit_ranking")

    # ---------------------------------------------------------------- F3 before / after
    win = (day >= 14) & (day < 20)
    lim = r["imac"]["upper_90_C"]
    fig, ax = plt.subplots(figsize=(10.6, 6.0))
    fig.subplots_adjust(left=0.115, right=0.985, top=0.70, bottom=0.13)
    d = day[win]
    ax.axvspan(16, 17, color="#fdf1ea", lw=0)
    ax.fill_between(d, s["t_op_twin_pro"][win], s["t_op_twin_base"][win], color=BLUE, alpha=0.10, lw=0)
    ax.plot(d, s["t_out"][win], color=GREY, lw=1.8, label="Outdoor air")
    ax.plot(d, s["t_op_twin_base"][win], color=ORANGE, lw=3.2, label="Room today")
    ax.plot(d, s["t_op_twin_plus"][win], color=BLUE, lw=3.0, label="With PLUS")
    ax.plot(d, s["t_op_twin_pro"][win], color="#00a383", lw=3.4, label="With PRO (cool ceiling)")
    ax.axhline(lim, color=INK, lw=2, ls=(0, (5, 4)), label=f"IMAC comfort limit ({lim:.1f} °C)")
    ax.text(16.5, 24.2, "30 Apr", ha="center", color="#b5461a", fontsize=18, fontweight="bold")
    ax.set_xlim(14, 20)
    ax.set_ylim(23, 47)
    ax.set_xticks(np.arange(14, 20) + 0.5)
    ax.set_xticklabels([dates[k - 1].strftime("%d %b") for k in range(14, 20)])
    ax.grid(axis="x", visible=False)
    ax.set_ylabel("Operative temperature (°C)")
    ax.legend(loc="lower left", bbox_to_anchor=(-0.01, 1.0), ncol=2, fontsize=19, handlelength=1.6, columnspacing=1.6)
    save(fig, "f3_before_after")

    # ---------------------------------------------------------------- F4 ten-year cost
    ac = r["economics"]["ac"]
    pk = r["economics"]["packages"]
    rows = [("Split AC, 1.5 ton", ac), ("CoolTwin PRO", pk["pkg_pro"]), ("CoolTwin PLUS", pk["pkg_plus"]),
            ("CoolTwin ESSENTIAL", pk["pkg_essential"])]
    fig, ax = plt.subplots(figsize=(10.6, 4.9))
    fig.subplots_adjust(left=0.30, right=0.955, top=0.80, bottom=0.18)
    y = np.arange(len(rows))[::-1]
    segs = [("capital_inr", "Equipment + install", BLUE), ("energy_inr", "Electricity", ORANGE),
            ("upkeep_inr", "Service / renewals", AQUA)]
    left = np.zeros(len(rows))
    for key, lab, col in segs:
        vals = np.array([row[1][key] for row in rows])
        ax.barh(y, vals, left=left, height=0.58, color=col, label=lab, edgecolor="white", linewidth=2, zorder=2)
        left += vals
    for yi, (name, row) in zip(y, rows):
        ax.text(row["total_inr"] + 1500, yi, f"₹{inr(row['total_inr'])}", va="center", fontsize=21,
                fontweight="bold", color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels([row[0] for row in rows], fontsize=20, color=INK)
    ax.set_xlim(0, 168000)
    ax.set_xticks([0, 50000, 100000, 150000])
    ax.set_xticklabels(["₹0", "₹50,000", "₹1,00,000", "₹1,50,000"])
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("Cost per room over 10 years", fontsize=19)
    ax.legend(loc="lower left", bbox_to_anchor=(-0.40, 1.0), ncol=3, fontsize=18, handlelength=1.1, columnspacing=1.0)
    save(fig, "f4_cost_vs_ac")
    print("figures written to", OUT)


if __name__ == "__main__":
    main()
