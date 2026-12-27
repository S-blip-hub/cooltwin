"""Machine-learning surrogate for CoolTwin.

Learns, from thousands of physics simulations, how much overheating each cooling
package removes from a room, so a whole hostel can be screened in milliseconds.

Data    : simulated rooms (Latin hypercube over 11 physical room properties),
          driven by REAL Kharagpur weather, April-May 2024 (ERA5).
Targets : % of overheating degree-hours removed by 7 options.
Split   : 80/20 hold-out; model choice by 5-fold CV on the training part only.
Limits  : it imitates the physics engine; it is not trained on measured rooms.

    python ml/surrogate.py --rooms 5000
"""
import argparse, json, os, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from scipy.stats import qmc
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.inspection import permutation_importance
from sklearn.linear_model import RidgeCV
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import KFold, cross_val_score, train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from cooltwin.model import RoomParams
from cooltwin.retrofits import compare_retrofits
from cooltwin.weather import kharagpur_april_2024

SPACE = {  # name: (low, high)
    "R_ie": (0.020, 0.050), "R_im": (0.0018, 0.0040), "R_roof": (0.025, 0.060),
    "C_i": (1.2e5, 4.0e5), "C_m": (0.5e7, 1.5e7), "alpha_roof": (0.55, 0.90),
    "g_win": (0.2, 0.9), "shade": (0.5, 1.0), "ach_day": (1.0, 6.0),
    "ach_night": (0.5, 5.0), "q_internal": (60.0, 300.0)}
OPTIONS = ["cool_roof", "bamboo_roof_shade", "bamboo_chik", "smart_flush", "pkg_essential", "pkg_plus", "pkg_pro"]
W = None

def _init():
    global W
    W = kharagpur_april_2024().iloc[::3]          # 30-minute steps
    W = W.iloc[-48 * 9:]                          # last nine days, 1 warm-up day, 30 April peak included

def _one(x):
    t = compare_retrofits(W, RoomParams(**dict(zip(SPACE, x))))
    return [t.loc["baseline", "degree_hours_over_limit"]] + [t.loc[o, "overheat_dh_cut_pct"] for o in OPTIONS]

def build(n, seed=7):
    u = qmc.LatinHypercube(len(SPACE), seed=seed).random(n)
    X = qmc.scale(u, *zip(*SPACE.values()))
    with ProcessPoolExecutor(initializer=_init) as ex:
        Y = np.array(list(ex.map(_one, X, chunksize=25)))
    return pd.DataFrame(np.hstack([X, Y]), columns=[*SPACE, "base_dh", *OPTIONS])

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--rooms", type=int, default=5000)
    ap.add_argument("--out", default="outputs/ml"); a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    t = time.time(); df = build(a.rooms); gen = time.time() - t
    df = df[df.base_dh > 1.0]; df.to_csv(f"{a.out}/simulated_rooms.csv.gz", index=False, float_format="%.6g")
    X, Y = df[list(SPACE)], df[OPTIONS]
    Xtr, Xte, Ytr, Yte = train_test_split(X, Y, test_size=0.2, random_state=0)
    models = {"mean": lambda: DummyRegressor(),
              "ridge": lambda: make_pipeline(StandardScaler(), RidgeCV(np.logspace(-3, 3, 13))),
              "random_forest": lambda: RandomForestRegressor(200, min_samples_leaf=2, n_jobs=2, random_state=0),
              "gradient_boosting": lambda: HistGradientBoostingRegressor(max_iter=600, learning_rate=0.06, l2_regularization=1.0, random_state=0)}
    cv = KFold(5, shuffle=True, random_state=0)
    cvs = {m: {o: float(-cross_val_score(f(), Xtr, Ytr[o], cv=cv, scoring="neg_mean_absolute_error").mean()) for o in OPTIONS} for m, f in models.items()}
    best = min(cvs, key=lambda m: np.mean(list(cvs[m].values())))
    fit = {o: models[best]().fit(Xtr, Ytr[o]) for o in OPTIONS}
    t = time.time(); P = pd.DataFrame({o: fit[o].predict(Xte) for o in OPTIONS}, index=Xte.index); pred_s = time.time() - t
    test = {o: {"mae_pct_points": mean_absolute_error(Yte[o], P[o]), "r2": r2_score(Yte[o], P[o])} for o in OPTIONS}
    singles = OPTIONS[:4]
    acc = float((P[singles].idxmax(axis=1) == Yte[singles].idxmax(axis=1)).mean())
    major = float((Yte[singles].idxmax(axis=1) == Ytr[singles].idxmax(axis=1).mode()[0]).mean())
    imp = permutation_importance(fit["pkg_pro"], Xte, Yte["pkg_pro"], n_repeats=10, random_state=0).importances_mean
    res = {"rooms": len(df), "train": len(Xtr), "test": len(Xte), "simulations": int(a.rooms * 9), "best_model": best,
           "cv_mae": {m: float(np.mean(list(v.values()))) for m, v in cvs.items()}, "test": test,
           "test_mean_mae": float(np.mean([v["mae_pct_points"] for v in test.values()])),
           "test_min_r2": float(min(v["r2"] for v in test.values())), "test_mean_r2": float(np.mean([v["r2"] for v in test.values()])),
           "top_fix_accuracy": acc, "top_fix_majority_baseline": major,
           "ms_per_room_physics_2cores": 1000 * gen / a.rooms, "ms_per_room_model": 1000 * pred_s / len(Xte),
           "importance_pkg_pro": dict(sorted(zip(SPACE, map(float, imp)), key=lambda k: -k[1]))}
    json.dump(res, open(f"{a.out}/metrics.json", "w"), indent=2); print(json.dumps(res, indent=2))

if __name__ == "__main__":
    main()
