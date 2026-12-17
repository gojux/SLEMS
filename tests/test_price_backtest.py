"""Tests for the backtest of the price aware control (made-up values)."""

from datetime import datetime, timedelta
import math

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.price_backtest import BacktestBattery, play


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def day_hours(days: int = 2) -> list[datetime]:
    start = datetime(2026, 11, 3, 0, 0, tzinfo=dt_util.get_default_time_zone())
    return [start + timedelta(hours=i) for i in range(24 * days)]


def battery(grid_charge: bool = False, export: bool = False, export_max_w: float = math.inf) -> BacktestBattery:
    return BacktestBattery(
        capacity_wh=5000, min_wh=500, full_wh=5000, max_charge_w=2000, max_discharge_w=2000,
        efficiency=0.95, wear_ct=1.0, grid_charge=grid_charge, grid_max_wh=4500,
        battery_export=export, export_max_w=export_max_w,
    )


def scenario():
    hours = day_hours()
    # 500 Wh per hour, PV 3 kWh per hour from 10 to 14.
    load = {h: 500.0 for h in hours}
    pv = {h: 3000.0 if 10 <= h.hour < 14 else 0.0 for h in hours}
    # Cheap at night, expensive in the evening.
    prices = {h: 40.0 if 17 <= h.hour < 21 else 15.0 if h.hour < 6 else 25.0 for h in hours}
    return hours, load, pv, prices


def cost(imported, prices) -> float:
    return sum(wh * prices[h] for h, wh in imported.items()) / 1000


def test_same_energy_balance_and_lower_costs_with_price_control() -> None:
    hours, load, pv, prices = scenario()
    usual = play(hours, load, pv, battery(), None, 2.0, start_wh=1500)
    aware = play(hours, load, pv, battery(), prices, 2.0, start_wh=1500)
    # Holding moves import to cheaper hours; the amount stays about the same.
    assert sum(aware[0].values()) == pytest.approx(sum(usual[0].values()), rel=0.05)
    assert cost(aware[0], prices) < cost(usual[0], prices)


def test_grid_charging_adds_import_but_saves() -> None:
    hours, load, pv, prices = scenario()
    # Little PV: the batteries never fill, cheap night charging pays for the evening.
    pv = {h: 0.0 for h in hours}
    hold = play(hours, load, pv, battery(), prices, 2.0, start_wh=500)
    charged = play(hours, load, pv, battery(grid_charge=True), prices, 2.0, start_wh=500)
    assert sum(charged[0].values()) > sum(hold[0].values())
    assert cost(charged[0], prices) < cost(hold[0], prices)


def test_surplus_is_stored_then_exported() -> None:
    hours, load, pv, _ = scenario()
    imported, exported = play(hours, load, pv, battery(), None, 2.0, start_wh=500)
    noon = hours[11]
    assert imported[noon] == 0 and exported[noon] >= 0
    assert sum(exported.values()) > 0


def test_measured_saving_of_a_held_night() -> None:
    from custom_components.slems.price_backtest import measured_saving

    hours = day_hours(1)[:8]  # 0–8
    load = {h: 500.0 for h in hours}
    pv = {h: 0.0 for h in hours}
    prices = {h: 40.0 if h.hour >= 6 else 20.0 for h in hours}
    # As usual the battery (1 kWh usable) covers 0–2, the grid 2–8.
    # Recorded: held until 6, the grid took 0–6 at 20 ct, the battery 6–8.
    actual = {h: (500.0 if h.hour < 6 else 0.0) for h in hours}
    saving = measured_saving(
        hours, load, pv, battery(), 500 + 1000 / 0.95, actual, {}, prices, {}
    )
    usual_cost = (4 * 500 * 20 + 2 * 500 * 40) / 1000  # 2–6 at 20 ct, 6–8 at 40 ct
    real_cost = 6 * 500 * 20 / 1000
    assert saving == pytest.approx((usual_cost - real_cost) / 100, abs=0.01)


def held_night(**changes):
    """A night the batteries were held through (0–8 at 20 ct): with 1 kWh more than as usual."""
    from custom_components.slems.price_backtest import measured_saving

    hours = day_hours(2)
    after = hours[8 : 8 + changes.get("after", 24)]
    load = {h: changes.get("load_after", 500.0) if h in after else 500.0 for h in hours}
    pv = {h: changes.get("pv_after", 0.0) if h in after else 0.0 for h in hours}
    prices = {h: changes.get("price_after", 40.0) if h in after else 20.0 for h in hours}
    end_wh = changes.get("end_wh", 500 + 1000 / 0.95)
    return measured_saving(
        hours[:8], load, pv, battery(), 500 + 1000 / 0.95, {h: 500.0 for h in hours[:8]}, {},
        prices, dict.fromkeys(hours, 8.0), end_wh, after,
    )


def test_energy_left_at_the_end_counts_by_what_follows() -> None:
    # Left out, holding only costs: 8 instead of 6 hours at 20 ct (and 1 kWh less discharged, 0.5 ct of wear).
    assert held_night(end_wh=None) == pytest.approx(-0.195)
    # It replaces import at 40 ct in the morning; discharged all the same, so no difference in wear.
    assert held_night() == pytest.approx(0.20, abs=0.001)
    # With PV from the morning it only leaves less room: 1.1 kWh more are fed in at 8 ct.
    assert held_night(pv_after=3000.0) == pytest.approx(-0.20 + 0.089 + 0.0105, abs=0.002)
    # Never needed for a day: at the mean import price.
    assert held_night(load_after=0.0, price_after=30.0) == pytest.approx(-0.20 + 0.30 + 0.005, abs=0.001)


def test_a_run_waits_until_the_energy_left_is_settled() -> None:
    assert held_night(after=0) is None
    assert held_night(after=1) is None
    assert held_night(after=2) == pytest.approx(0.20, abs=0.001)
    # Nothing left over: judged at once.
    assert held_night(after=0, end_wh=500.0) is not None


def test_charging_from_the_grid_counts_its_wear() -> None:
    from custom_components.slems.price_backtest import measured_saving

    hours = day_hours(1)[:2]
    load = dict.fromkeys(hours, 500.0)
    prices = {hours[0]: 10.0, hours[1]: 40.0}
    # Charged 500 Wh in the first hour, given back in the second (lossless here).
    saving = measured_saving(hours, load, {}, battery(), 500.0, {hours[0]: 1000.0}, {}, prices, {})
    assert saving == pytest.approx((500 * 40 - 500 * 10 - 500 * 1.0) / 1000 / 100)


def export_scenario():
    hours, load, pv, prices = scenario()
    # A credit following the market: very high at 18, low otherwise.
    credits = {h: 60.0 if h.hour == 18 else 5.0 for h in hours}
    return hours, load, pv, prices, credits


def net_cost(result, prices, credits) -> float:
    imported, exported = result
    return cost(imported, prices) - sum(wh * credits[h] for h, wh in exported.items()) / 1000


def evening_export(result, hours) -> float:
    return sum(wh for h, wh in result[1].items() if not 10 <= h.hour < 14)


def test_feeding_in_from_the_batteries_at_a_high_credit() -> None:
    hours, load, pv, prices, credits = export_scenario()
    held = play(hours, load, pv, battery(), prices, 2.0, start_wh=1500, export_prices=credits)
    fed = play(hours, load, pv, battery(export=True), prices, 2.0, start_wh=1500, export_prices=credits)
    # Without the option the batteries never feed in outside the PV surplus.
    assert evening_export(held, hours) == 0
    # With it they feed in at 18 (power left after the 500 W house) and it pays.
    first_evening = hours[18]
    assert fed[1][first_evening] == pytest.approx(1500, abs=60)
    assert fed[0][first_evening] == 0
    assert net_cost(fed, prices, credits) < net_cost(held, prices, credits)


def test_feeding_in_respects_the_export_limit() -> None:
    hours, load, pv, prices, credits = export_scenario()
    fed = play(
        hours, load, pv, battery(export=True, export_max_w=800), prices, 2.0, start_wh=1500, export_prices=credits
    )
    assert 0 < fed[1][hours[18]] <= 800 + 1e-6
    # No feed-in at all with a limit of 0.
    none = play(hours, load, pv, battery(export=True, export_max_w=0), prices, 2.0, start_wh=1500, export_prices=credits)
    assert evening_export(none, hours) == 0


def test_feeding_in_needs_the_credits() -> None:
    hours, load, pv, prices, _ = export_scenario()
    fed = play(hours, load, pv, battery(export=True), prices, 2.0, start_wh=1500)
    assert evening_export(fed, hours) == 0
