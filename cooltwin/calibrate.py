"""Calibrate room parameters against measured data and validate on held-out days."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

from .model import RoomParams, simulate

# Parameters that are usually uncertain in an existing building, with
# physically plausible bounds. Calibration happens in log space so that
# parameters spanning orders of magnitude are treated evenly.
DEFAULT_BOUNDS: Dict[str, tuple] = {
    "R_ie": (0.005, 0.2),
    "R_im": (0.0005, 0.02),
    "R_roof": (0.005, 0.2),
    "C_i": (5.0e4, 2.0e6),
    "C_m": (1.0e6, 5.0e7),
    "alpha_roof": (0.2, 0.95),
    "g_win": (0.05, 3.0),
}
DEFAULT_FREE = ("R_ie", "R_im", "R_roof", "C_i", "C_m", "alpha_roof", "g_win")

# ASHRAE Guideline 14 acceptance limits for calibrated hourly models
# (CV(RMSE) <= 30 %, |NMBE| <= 10 %). They were written for energy use; here
# they are reported for temperature as a familiar reference, together with the
# much stricter RMSE in kelvin.
ASHRAE14_HOURLY = {"cv_rmse_pct": 30.0, "nmbe_pct": 10.0}


@dataclass
class CalibrationResult:
    params: RoomParams
    fitted: Dict[str, float]
    metrics: Dict[str, float]
    simulated: pd.DataFrame  # t_in, t_mass, t_op over the whole record
    train_mask: np.ndarray


def fit_metrics(measured: np.ndarray, simulated: np.ndarray, n_params: int = 0) -> Dict[str, float]:
    """Goodness-of-fit statistics (RMSE/MAE in K; CV(RMSE), NMBE in %)."""
    m = np.asarray(measured, dtype=float)
    s = np.asarray(simulated, dtype=float)
    resid = m - s
    n = len(m)
    dof = max(n - n_params, 1)
    mean = m.mean()
    rmse = float(np.sqrt(np.sum(resid**2) / dof))
    return {
        "rmse_K": rmse,
        "mae_K": float(np.mean(np.abs(resid))),
        "cv_rmse_pct": float(100.0 * rmse / mean),
        "nmbe_pct": float(100.0 * resid.sum() / (dof * mean)),
        "peak_error_K": float(m.max() - s.max()),
    }


def _initial_mass_temp(data: pd.DataFrame) -> Optional[float]:
    if "t_surface" in data.columns:
        return float(data["t_surface"].iloc[0])
    return None


def calibrate(
    data: pd.DataFrame,
    base: RoomParams | None = None,
    free: Sequence[str] = DEFAULT_FREE,
    warmup_hours: float = 24.0,
    train_mask: np.ndarray | None = None,
    use_surface: bool = False,
    surface_weight: float = 1.0,
    x0: Dict[str, float] | None = None,
) -> CalibrationResult:
    """Fit the free parameters so the simulated room matches the measurements.

    * The first ``warmup_hours`` are simulated but excluded from the error so
      the unknown initial state of the thermal mass does not bias the fit.
    * ``train_mask`` restricts the fit to some rows (held-out validation).
    * ``use_surface`` adds a ceiling-surface probe (column ``t_surface``) to
      the objective. It constrains the mass node and makes the physical
      parameters far better identified.
    """
    base = base or RoomParams()
    free = list(free)
    for name in free:
        if name not in DEFAULT_BOUNDS:
            raise KeyError(f"no bounds defined for parameter '{name}'")
    if use_surface and "t_surface" not in data.columns:
        raise ValueError("use_surface=True needs a 't_surface' column")

    measured = data["t_in"].to_numpy(dtype=float)
    surface = data["t_surface"].to_numpy(dtype=float) if use_surface else None
    weather = data[["t_out", "solar"]]
    mask = data.index >= data.index[0] + pd.Timedelta(hours=warmup_hours)
    if train_mask is not None:
        mask = mask & np.asarray(train_mask, dtype=bool)
    if mask.sum() < 10:
        raise ValueError("not enough data after the warm-up period")
    tm0 = _initial_mass_temp(data)

    lo = np.log([DEFAULT_BOUNDS[n][0] for n in free])
    hi = np.log([DEFAULT_BOUNDS[n][1] for n in free])
    start = {n: getattr(base, n) for n in free}
    if x0:
        start.update(x0)
    x_init = np.clip(np.log([start[n] for n in free]), lo + 1e-6, hi - 1e-6)

    def to_params(x: np.ndarray) -> RoomParams:
        return base.with_updates(**{n: float(np.exp(v)) for n, v in zip(free, x)})

    def residuals(x: np.ndarray) -> np.ndarray:
        sim = simulate(weather, to_params(x), t_init=measured[0], t_mass_init=tm0)
        r = (sim["t_in"].to_numpy() - measured)[mask]
        if use_surface:
            r2 = surface_weight * (sim["t_mass"].to_numpy() - surface)[mask]
            r = np.concatenate([r, r2])
        return r

    sol = least_squares(residuals, x_init, bounds=(lo, hi), x_scale="jac", max_nfev=300)
    params = to_params(sol.x)
    sim = simulate(weather, params, t_init=measured[0], t_mass_init=tm0)
    metrics = fit_metrics(measured[mask], sim["t_in"].to_numpy()[mask], n_params=len(free))
    fitted = {n: getattr(params, n) for n in free}
    return CalibrationResult(params=params, fitted=fitted, metrics=metrics, simulated=sim, train_mask=mask)


def validate(result: CalibrationResult, data: pd.DataFrame, test_mask: np.ndarray) -> Dict[str, float]:
    """Goodness of fit on rows the calibration never saw.

    The simulation runs continuously through the whole record (so the test
    period starts from the state the model reached on its own), and only the
    held-out rows are scored.
    """
    test_mask = np.asarray(test_mask, dtype=bool)
    measured = data["t_in"].to_numpy(dtype=float)[test_mask]
    sim = result.simulated["t_in"].to_numpy()[test_mask]
    return fit_metrics(measured, sim, n_params=0)
