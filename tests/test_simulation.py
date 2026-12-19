"""Tests for the key figures of the simulation."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.coordinator import _charge_peak_w
from custom_components.slems.grid_charge import QUARTER, GridChargePlan
from custom_components.slems.simulation import _metrics, battery_values


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def rows(grid: dict[int, float], soc: dict[int, float]) -> list[dict]:
    day = datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone())
    return [
        {
            "start": (day + timedelta(hours=h)).isoformat(),
            "grid_w": grid.get(h),
            "soc_pct": soc.get(h),
        }
        for h in range(24)
    ]


def test_metrics_of_the_projected_hours() -> None:
    day = datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone())
    plan = rows({10: 400, 11: -2000, 12: -5000, 20: 1500}, {11: 60, 23: 40})
    # From 10:30 on: half of the 10 o'clock hour counts.
    result = _metrics(plan, day + timedelta(hours=10, minutes=30), cap_limit_w=4000)
    assert result["import_kwh"] == pytest.approx(0.2 + 1.5)
    assert result["export_kwh"] == pytest.approx(2 + 4)
    assert result["curtailed_kwh"] == pytest.approx(1)
    assert result["max_import_w"] == 1500
    assert result["max_export_w"] == 4000
    assert result["soc_end_pct"] == 40


def test_highest_import_within_an_hour() -> None:
    day = datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone())
    plan = rows({20: 1500, 21: 1700, 22: 1600}, {})
    # A run in the second half of 21:00, the price plan charging in the last quarter hour of 22:00.
    plan[21]["grid_half_w"] = [1000, 2400]
    plan[22]["grid_half_w"] = [1200, 2000]
    plan[22]["grid_peak_w"] = 2800
    assert _metrics(plan, day, None)["max_import_w"] == 2800
    del plan[22]["grid_peak_w"]
    assert _metrics(plan, day, None)["max_import_w"] == 2400
    # A half that is over has no value.
    plan[21]["grid_half_w"] = [None, 2400]
    assert _metrics(plan, day + timedelta(hours=21, minutes=30), None)["max_import_w"] == 2400


def test_highest_import_of_a_quarter_hour_the_price_plan_charges_in() -> None:
    hour = datetime(2026, 6, 1, 22, tzinfo=dt_util.get_default_time_zone())
    quarters = [hour + QUARTER * index for index in range(4)]
    # 4 kW in the last quarter hour: 2 kW as the mean of its half.
    price_plan = GridChargePlan(
        charge_w={quarters[3]: 4000.0}, limits_w={}, until=hour + timedelta(hours=1), saving_ct=1.0,
        keep_wh=dict.fromkeys(quarters, 0.0),
    )
    row = {"grid_w": 2500, "planned_grid_charge_w": 1000}
    row |= {"grid_half_w": [1500, 3500], "planned_grid_charge_half_w": [None, 2000]}
    # The house at 1.5 kW and 4 kW of charging.
    assert _charge_peak_w(row, hour, price_plan) == pytest.approx(5500)
    # The projection charges less than planned (batteries nearly full): in proportion.
    row |= {"grid_half_w": [1500, 2500], "planned_grid_charge_half_w": [None, 1000]}
    assert _charge_peak_w(row, hour, price_plan) == pytest.approx(3500)
    # Without halves from the hour's mean; evenly charged or not projected: nothing to add.
    assert _charge_peak_w({"grid_w": 2500, "planned_grid_charge_w": 1000}, hour, price_plan) == pytest.approx(5500)
    even = GridChargePlan(
        charge_w=dict.fromkeys(quarters, 1000.0), limits_w={}, until=hour + timedelta(hours=1), saving_ct=1.0,
        keep_wh=dict.fromkeys(quarters, 0.0),
    )
    assert _charge_peak_w({"grid_w": 2500, "planned_grid_charge_w": 1000}, hour, even) is None
    assert _charge_peak_w({"grid_w": None}, hour, price_plan) is None
    assert _charge_peak_w({"grid_w": 1500, "planned_grid_charge_w": None}, hour, price_plan) is None


def test_costs_of_the_planned_grid_energy() -> None:
    day = datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone())
    plan = rows({10: 400, 11: -2000, 20: 1500}, {})
    hours = {day + timedelta(hours=h): h for h in range(24)}
    import_prices = {hour: 30.0 for hour in hours}
    credits = {hour: 10.0 for hour in hours}
    result = _metrics(plan, day + timedelta(hours=10, minutes=30), None, (import_prices, credits))
    # 0.2 + 1.5 kWh at 30 ct, 2 kWh at 10 ct.
    assert result["import_cost"] == pytest.approx(0.51)
    assert result["export_credit"] == pytest.approx(0.2)
    # A missing price where energy flows: unknown.
    import_prices[day + timedelta(hours=20)] = None
    result = _metrics(plan, day, None, (import_prices, credits))
    assert result["import_cost"] is None and result["export_credit"] == pytest.approx(0.2)
    assert "import_cost" not in _metrics(plan, day, None)


def test_simulated_battery_values_stay_within_their_bounds() -> None:
    base = {"capacity_kwh": 5.0, "min_soc_pct": 10.0, "max_soc_pct": 100.0, "max_charge_w": 2500.0, "max_discharge_w": 2500.0}
    values = battery_values(base, {"capacity_kwh": 0, "min_soc_pct": -5, "max_soc_pct": 150, "max_charge_w": -100, "other": 1})
    assert values == {
        "capacity_kwh": 0.1, "min_soc_pct": 0.0, "max_soc_pct": 100.0, "max_charge_w": 0.0, "max_discharge_w": 2500.0,
    }
