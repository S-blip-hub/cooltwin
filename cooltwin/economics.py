"""Ten-year cost of keeping one room cool: passive retrofit package vs a split AC.

All figures are per room and are planning assumptions, stated openly so a
reviewer can change them. AC unit prices: typical online prices of 1.5-ton
3-star inverter split ACs in India (Dec 2026) are about Rs 29,000-40,000;
rated input power of such units is about 0.9-1.8 kW.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Dict

from .retrofits import HOT_SEASON_NIGHTS, NIGHT_FAN_HOURS, TARIFF_INR_PER_KWH, Retrofit


@dataclass
class ACAssumptions:
    unit_cost_inr: float = 32000.0  # 1.5-ton 3-star inverter split, typical online price
    install_and_wiring_inr: float = 8000.0  # copper piping, stand, MCB/wiring upgrade (assumed)
    avg_power_kw: float = 1.0  # average draw while running at night (rated 0.9-1.8 kW)
    hours_per_night: float = NIGHT_FAN_HOURS
    nights_per_year: float = HOT_SEASON_NIGHTS
    service_inr_per_year: float = 1000.0
    tariff_inr_per_kwh: float = TARIFF_INR_PER_KWH
    years: int = 10


def ac_ten_year_cost(a: ACAssumptions = ACAssumptions()) -> Dict[str, float]:
    kwh = a.avg_power_kw * a.hours_per_night * a.nights_per_year
    energy = kwh * a.tariff_inr_per_kwh * a.years
    capital = a.unit_cost_inr + a.install_and_wiring_inr
    service = a.service_inr_per_year * a.years
    return {"capital_inr": capital, "energy_inr": energy, "upkeep_inr": service,
            "total_inr": capital + energy + service, "kwh_per_year": kwh,
            "added_load_kw": a.avg_power_kw}


def package_ten_year_cost(pkg: Retrofit, members: Dict[str, Retrofit], years: int = 10) -> Dict[str, float]:
    """First cost + renewals within the horizon + fan electricity."""
    capital = pkg.cost_inr
    renewals = 0.0
    for name in pkg.components or (pkg.name,):
        r = members.get(name, pkg)
        n_renew = int((years - 1e-9) // r.lifetime_years)
        renewals += n_renew * r.cost_inr
    kwh = pkg.kwh_per_year()
    energy = kwh * TARIFF_INR_PER_KWH * years
    upkeep = renewals + pkg.upkeep_inr_per_year * years
    return {"capital_inr": capital, "energy_inr": energy, "upkeep_inr": upkeep,
            "total_inr": capital + upkeep + energy, "kwh_per_year": kwh,
            "added_load_kw": pkg.fan_power_w / 1000.0}


def assumptions_table(a: ACAssumptions = ACAssumptions()) -> Dict[str, float]:
    return asdict(a)
