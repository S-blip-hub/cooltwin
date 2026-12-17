"""CoolTwin: sensor-calibrated digital twin for low-cost architectural cooling retrofits."""

from .calibrate import ASHRAE14_HOURLY, CalibrationResult, calibrate, fit_metrics, validate
from .comfort import comfort_metrics, heat_index_c, imac_limits, outdoor_running_mean
from .economics import ACAssumptions, ac_ten_year_cost, package_ten_year_cost
from .model import RoomParams, simulate
from .retrofits import CATALOGUE, DEFAULT_RETROFITS, PACKAGES, Retrofit, compare_retrofits
from .uncertainty import bootstrap
from .weather import kharagpur_weather, load_sensor_csv, synthetic_hot_spell

__version__ = "0.2.0"

__all__ = [
    "RoomParams", "simulate", "calibrate", "validate", "fit_metrics", "CalibrationResult", "ASHRAE14_HOURLY",
    "comfort_metrics", "heat_index_c", "imac_limits", "outdoor_running_mean",
    "Retrofit", "CATALOGUE", "PACKAGES", "DEFAULT_RETROFITS", "compare_retrofits",
    "bootstrap", "ACAssumptions", "ac_ten_year_cost", "package_ten_year_cost",
    "kharagpur_weather", "load_sensor_csv", "synthetic_hot_spell",
]
