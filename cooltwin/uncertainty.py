"""How much can a facility manager trust the recommendation?

Individual parameters of a grey-box model are often not uniquely identifiable
from a few weeks of temperature data. What matters for a decision is whether
the *ranking* of retrofits, and the predicted benefit, survive that
uncertainty. This module answers that with a day-block residual bootstrap:

1. Take the calibrated twin and its residuals (measured - simulated).
2. Build many plausible alternative sensor logs by re-sampling whole days of
   residuals (keeps the day-to-day error structure).
3. Re-calibrate on each log from a random starting point (multi-start).
4. Re-rank the retrofits each time and record how often each option comes
   first and the spread of its predicted benefit.
"""

from __future__ import annotations

from typing import Dict, List

import numpy as np
import pandas as pd

from .calibrate import DEFAULT_BOUNDS, DEFAULT_FREE, CalibrationResult, calibrate
from .retrofits import compare_retrofits


def _random_start(rng: np.random.Generator, free=DEFAULT_FREE) -> Dict[str, float]:
    x0 = {}
    for n in free:
        lo, hi = np.log(DEFAULT_BOUNDS[n])
        mid, half = 0.5 * (lo + hi), 0.3 * (hi - lo)
        x0[n] = float(np.exp(rng.uniform(mid - half, mid + half)))
    return x0


def bootstrap(
    data: pd.DataFrame,
    result: CalibrationResult,
    n_boot: int = 30,
    seed: int = 0,
    use_surface: bool = False,
    train_mask: np.ndarray | None = None,
    base=None,
) -> Dict[str, object]:
    rng = np.random.default_rng(seed)
    weather = data[[c for c in ("t_out", "solar", "rh_out") if c in data.columns]]
    sim = result.simulated
    resid = data["t_in"].to_numpy() - sim["t_in"].to_numpy()
    if use_surface:
        resid_s = data["t_surface"].to_numpy() - sim["t_mass"].to_numpy()
    day = (data.index - data.index[0]).days.to_numpy()
    days = np.unique(day)
    per_day = [np.where(day == d)[0] for d in days]

    rankings: List[List[str]] = []
    tables: List[pd.DataFrame] = []
    params: List[Dict[str, float]] = []
    for _ in range(n_boot):
        pick = rng.choice(len(days), size=len(days), replace=True)
        idx = np.concatenate([per_day[p] for p in pick])[: len(data)]
        if len(idx) < len(data):
            idx = np.concatenate([idx, idx[: len(data) - len(idx)]])
        boot = data.copy()
        boot["t_in"] = sim["t_in"].to_numpy() + resid[idx]
        if use_surface:
            boot["t_surface"] = sim["t_mass"].to_numpy() + resid_s[idx]
        r = calibrate(boot, base=base, x0=_random_start(rng), use_surface=use_surface, train_mask=train_mask)
        t = compare_retrofits(weather, r.params)
        rankings.append(list(t.drop(index="baseline").index))
        tables.append(t)
        params.append(r.fitted)

    names = rankings[0]
    top1 = pd.Series([rk[0] for rk in rankings]).value_counts(normalize=True)
    reference = list(compare_retrofits(weather, result.params).drop(index="baseline").index)
    same_order = float(np.mean([rk == reference for rk in rankings]))
    same_top = float(np.mean([rk[0] == reference[0] for rk in rankings]))
    stack = pd.concat(tables, keys=range(len(tables)), names=["boot", "option"])
    spread = {}
    for col in ("peak_reduction_K", "overheat_hours_cut_pct", "overheat_dh_cut_pct", "night_reduction_K",
                "degree_hours_saved_per_1000_inr"):
        g = stack[col].groupby(level="option")
        spread[col] = pd.DataFrame({"p05": g.quantile(0.05), "median": g.median(), "p95": g.quantile(0.95)})
    return {
        "n_boot": n_boot,
        "reference_ranking": reference,
        "share_same_top": same_top,
        "share_same_order": same_order,
        "top1_share": top1.to_dict(),
        "spread": spread,
        "params": pd.DataFrame(params),
        "names": names,
    }
