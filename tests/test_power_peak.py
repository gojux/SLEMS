"""Tests for the peak power with a power price (made-up prices)."""

from datetime import datetime

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.grid_quarters import SLOT_S, GridQuarters
from custom_components.slems.power_peak import (
    BUFFER_W,
    MIN_REST_S,
    interval_limits,
    peak_state,
    power_price,
)
from custom_components.slems.tariff import Group, Role, Side, Tariff, TariffItem, Unit


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def ts(day: int, hour: int, minute: int = 0, second: int = 0) -> float:
    return datetime(2026, 11, day, hour, minute, second, tzinfo=dt_util.get_default_time_zone()).timestamp()


def tariff(**fields) -> Tariff:
    """3 € per kW and month up to 10 kW, 6 € above, at least 2 kW, 20 % VAT."""
    return Tariff("Grid", Role.CURRENT, (
        TariffItem("Power", Side.IMPORT, Group.GRID, Unit.KW_MONTH, 3.0, min_kw=2.0, kw_to=10.0, **fields),
        TariffItem("Power above 10 kW", Side.IMPORT, Group.GRID, Unit.KW_MONTH, 6.0, min_kw=2.0, kw_from=10.0, **fields),
        TariffItem("Grid", Side.IMPORT, Group.GRID, Unit.KWH, 5.0),
    ), {(Side.IMPORT, Group.GRID): 20.0})


def recorded(*quarters: tuple[float, float]) -> GridQuarters:
    """Quarter hours (unix start, Wh) fully recorded, the rest of the month 0 Wh."""
    grid = GridQuarters()
    for slot in range(int(ts(1, 0)), int(ts(10, 12)), SLOT_S):
        grid.covered[slot] = SLOT_S
    for start, wh in quarters:
        grid.imported[int(start)] = wh
    return grid


def test_no_power_price() -> None:
    plain = Tariff("Fix", Role.CURRENT, (TariffItem("Grid", Side.IMPORT, Group.GRID, Unit.KWH, 5.0),), {})
    assert power_price(plain, datetime(2026, 11, 1).date()) is None
    assert power_price(None, datetime(2026, 11, 1).date()) is None


def test_below_the_minimum_the_minimum_is_free() -> None:
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    state = peak_state(price, recorded((ts(3, 18), 300)), ts(10, 12, 5))
    assert state.billed_kw == pytest.approx(2.0)
    assert state.measured_kw == pytest.approx(1.2)
    assert state.free_kw == pytest.approx(2.0, abs=0.01)
    assert state.limit_w == pytest.approx(2000 - BUFFER_W, abs=10)
    assert state.cost == pytest.approx(2 * 3.0 * 1.2)
    assert state.extra_cost == pytest.approx(0.0)


def test_a_higher_peak_raises_what_is_free_and_costs_extra() -> None:
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    state = peak_state(price, recorded((ts(3, 18), 875)), ts(10, 12, 5))
    assert state.billed_kw == pytest.approx(3.5)
    assert state.peak_start == dt_util.utc_from_timestamp(ts(3, 18))
    assert state.free_kw == pytest.approx(3.5, abs=0.01)
    assert state.extra_cost == pytest.approx(1.5 * 3.0 * 1.2)
    # Rounded up to whole kW: up to 4 kW is free.
    stepped = power_price(tariff(kw_step=1.0), datetime(2026, 11, 10).date())
    state = peak_state(stepped, recorded((ts(3, 18), 875)), ts(10, 12, 5))
    assert state.billed_kw == pytest.approx(4.0)
    assert state.free_kw == pytest.approx(4.0, abs=0.01)


def test_mean_of_two_peaks() -> None:
    price = power_price(tariff(peak_count=2), datetime(2026, 11, 10).date())
    state = peak_state(price, recorded((ts(3, 18), 1000), (ts(4, 18), 500)), ts(10, 12, 5))
    # (4 + 2) / 2 = 3 kW; a new quarter hour above the second highest (2 kW) raises the mean.
    assert state.billed_kw == pytest.approx(3.0)
    assert state.free_kw == pytest.approx(2.0, abs=0.01)


def test_budget_of_the_running_quarter_hour() -> None:
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    # 5 minutes into the quarter hour 12:00, 250 Wh imported (3 kW so far).
    state = peak_state(price, recorded((ts(10, 12), 250)), ts(10, 12, 5))
    assert state.elapsed_s == pytest.approx(300)
    assert state.mean_kw == pytest.approx(3.0)
    # Limit 2 kW: 500 Wh in the quarter hour, 250 Wh left for 10 minutes.
    assert state.allowed_w(2000) == pytest.approx(1500)
    # Over the budget: nothing more from the grid (feed-in does not count).
    assert state.allowed_w(800) == 0
    # At the end the time left counts as at least MIN_REST_S.
    late = state.running(recorded((ts(10, 12), 400)), ts(10, 12, 14, 30))
    assert late.allowed_w(2000) == pytest.approx(100 * 3600 / MIN_REST_S)


def test_hold_this_months_peak_when_it_takes_little_energy() -> None:
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    # The minimum (2 kW) is kept from 1.94 kW on (3 % below it): 485 Wh budget; after
    # 5 minutes 150 Wh imported, 335 Wh left for 10 minutes (2.01 kW).
    state = peak_state(price, recorded((ts(10, 12), 150)), ts(10, 12, 5))
    assert state.hold_limit_w == pytest.approx(1940, abs=5)
    allowed = state.allowed_w(state.hold_limit_w)
    assert allowed == pytest.approx(2010, abs=10)
    # Cushion 1.9 kWh: a quarter of it is 475 Wh.
    # The house draws 3.1 kW: 1.1 kW × 10 minutes = 182 Wh: held.
    assert state.hold_w(3100, 5000, 7500, 1900) == pytest.approx(allowed)
    # Below the budget: held as well.
    assert state.hold_w(1000, 5000, 7500, 1900) == pytest.approx(allowed)
    # 5 kW: 498 Wh, more than a quarter of the cushion.
    assert state.hold_w(5000, 5000, 7500, 1900) is None
    # More than the discharge power.
    assert state.hold_w(3100, 5000, 1000, 1900) is None
    # A quarter of the cushion must stay (475 Wh): 600 - 182 Wh are less, 700 - 182 Wh enough.
    assert state.hold_w(3100, 600, 7500, 1900) is None
    assert state.hold_w(3100, 700, 7500, 1900) == pytest.approx(allowed)


def test_interval_limits_of_the_control() -> None:
    inf = float("inf")
    # Without a power price nothing changes.
    assert interval_limits(None, True, 4000, 500, inf, 3000, 5000, 7500, 1900) == (4000, inf)
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    # The minimum (limit 1.8 kW); 5 minutes at 3 kW so far (250 Wh of the 450 Wh budget).
    state = peak_state(price, recorded((ts(10, 12), 250)), ts(10, 12, 5))
    budget = state.allowed_w(state.limit_w)
    assert budget == pytest.approx(1200, abs=10)
    # Charging below the month's peak keeps its budget, not only the 1.8 kW now.
    control, charge = interval_limits(state, True, 4000, 500, state.limit_w, 400, 5000, 7500, 1900)
    assert charge == pytest.approx(budget)
    # The house below the budget: the month's peak is held instead of the limit of 4 kW,
    # closer to the peak than the charging goes.
    assert control == pytest.approx(state.allowed_w(state.hold_limit_w))
    assert control > budget
    # A peak too large to hold: the limit of peak shaving, over the interval.
    control, _ = interval_limits(state, True, 4000, 0, inf, 6000, 5000, 7500, 1900)
    assert control == pytest.approx(state.allowed_w(4000))
    # The plan charges above the month's peak in this interval: nothing held.
    control, charge = interval_limits(state, True, 4000, 2000, 4000, 400, 5000, 7500, 1900)
    assert control == pytest.approx(state.allowed_w(4000))
    assert charge == pytest.approx(4000)
    # Peak shaving off: the charging at low prices still keeps its budget, the limit is untouched.
    assert interval_limits(state, False, 4000, 0, inf, 400, 5000, 7500, 1900) == (4000, inf)


def test_only_the_time_window_of_the_power_price_counts() -> None:
    from datetime import time

    evening = power_price(tariff(time_from=time(17), time_to=time(20)), datetime(2026, 11, 10).date())
    # A 4 kW quarter hour at noon does not count, 3 kW in the evening does.
    grid = recorded((ts(3, 12), 1000), (ts(3, 18), 750))
    state = peak_state(evening, grid, ts(10, 12, 5))
    assert state.billed_kw == pytest.approx(3.0)
    assert state.peak_start == dt_util.utc_from_timestamp(ts(3, 18))
    # Now (noon) outside the window: no budget.
    assert not state.counted
    assert state.allowed_w(2000) == float("inf")
    assert state.free_kw == pytest.approx(3.0, abs=0.01)


def test_charging_ahead_leaves_room_for_the_house() -> None:
    """The night to 2026-12-03: the heat pump paused for a few minutes, the
    batteries charged with all the room below the month's peak and had to
    discharge when it ran on (about 320 Wh in a night, 100 changes of direction)."""
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    # The minimum (limit 1.8 kW, 450 Wh budget). The last quarter hour the house drew 1.7 kW.
    # A new quarter hour, the heat pump just stopped: 600 W now.
    start = peak_state(price, recorded(), ts(10, 12, 0))
    args = (True, 4000, 7500, start.limit_w, 600, 5000, 7500, 1900)
    _, charge = interval_limits(start, *args)
    assert charge - 600 == pytest.approx(1200, abs=10)  # as before: all the room at once
    _, charge = interval_limits(start, *args, recent_import_w=1700)
    # Room only for what is left if the house draws 1.7 kW again: 100 W.
    assert charge - 600 == pytest.approx(100, abs=10)
    # 6 minutes later, still 600 W: 60 Wh imported, 390 Wh left for 9 minutes (2.6 kW).
    later = peak_state(price, recorded((ts(10, 12), 60)), ts(10, 12, 6))
    _, charge = interval_limits(later, *args, recent_import_w=1700)
    assert charge - 600 == pytest.approx(2600 - 1700, abs=15)
    # The house draws more now than in the last quarter hour: what it draws now counts.
    busy = (True, 4000, 7500, start.limit_w, 2000, 5000, 7500, 1900)
    assert interval_limits(start, *busy, recent_import_w=1700) == interval_limits(start, *busy)
    # A quiet last quarter hour takes nothing away.
    assert interval_limits(start, *args, recent_import_w=400) == interval_limits(start, *args)


def test_the_mean_import_of_the_last_full_quarter_hour() -> None:
    from custom_components.slems.power_peak import RecentImport

    recent = RecentImport()
    start = ts(10, 12)
    # The first quarter hour began in the middle: no mean yet.
    for second in range(600, 900, 10):
        assert recent.add(start + second, 2000.0, 900) is None
    assert recent.add(start + 900, 1000.0, 900) is None
    # A full quarter hour at 1 kW, then 3 kW; feed-in counts as no import.
    for second in range(910, 1800, 10):
        recent.add(start + second, 1000.0, 900)
    assert recent.add(start + 1800, -500.0, 900) == pytest.approx(1000)
    for second in range(1810, 2700, 10):
        recent.add(start + second, -500.0 if second < 2250 else 3000.0, 900)
    assert recent.add(start + 2700, 0.0, 900) == pytest.approx(1500, abs=30)
    # A quarter hour without values in between: the old mean no longer counts.
    assert recent.add(start + 4500, 0.0, 900) is None


def test_between_charging_and_holding_the_batteries_do_neither() -> None:
    """The night to 2026-12-03: a month's peak of 2.39 kW, the house between 2.2
    and 2.39 kW in 18 quarter hours. Both the charging and the holding went
    by the line 200 W below the peak: every one of them was held down to it
    (863 Wh) although only one quarter hour would have raised the peak."""
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    quarters = recorded((ts(9, 12), 2393 / 4))
    start = peak_state(price, quarters, ts(10, 12, 0))
    assert start.billed_kw == pytest.approx(2.393, abs=0.005)
    # Charging up to 2.2 kW, holding from 2.32 kW on (3 % below the peak).
    assert start.limit_w == pytest.approx(2197, abs=5)
    assert start.hold_limit_w == pytest.approx(2325, abs=5)
    for house in (2250, 2300):
        control, charge = interval_limits(start, True, 3600, 7500, start.limit_w, house, 5000, 7500, 1900)
        # Nothing to charge with (the house is above the line of the charging) ...
        assert charge - house < 0
        # ... and nothing to discharge for (it is below the line of the holding).
        assert control - house > 0
    # 2.6 kW would raise the peak: held.
    control, _ = interval_limits(start, True, 3600, 7500, start.limit_w, 2600, 5000, 7500, 1900)
    assert control == pytest.approx(start.hold_limit_w, abs=5)
    # A large peak: at most half the buffer of the charging, so the band between the two stays.
    high = peak_state(price, recorded((ts(9, 12), 8000 / 4)), ts(10, 12, 0))
    assert high.free_kw * 1000 - high.hold_limit_w == pytest.approx(100)
    assert high.hold_limit_w - high.limit_w == pytest.approx(100)


def test_an_interval_on_its_budget_ends_on_it() -> None:
    """Keeping the month's peak on 2026-12-04, the quarter hours ended at 2.21
    instead of 2.32 kW: in the last two minutes the time left counted as two
    minutes, the import allowed fell and the batteries delivered more."""
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    # 14 minutes at 2 kW: 467 Wh of the 500 Wh a limit of 2 kW allows.
    late = peak_state(price, recorded((ts(10, 12), 2000 * 14 / 60)), ts(10, 12, 14))
    assert late.allowed_w(2000) == pytest.approx(2000)
    # Behind the budget: what is left over the time left.
    behind = peak_state(price, recorded((ts(10, 12), 480)), ts(10, 12, 14))
    assert behind.allowed_w(2000) == pytest.approx(20 * 60)
    # Budget left over: at least the limit, over two minutes at least (no burst in the last seconds).
    spare = peak_state(price, recorded((ts(10, 12), 400)), ts(10, 12, 14, 30))
    assert spare.allowed_w(2000) == pytest.approx(100 * 3600 / MIN_REST_S)
    nearly = peak_state(price, recorded((ts(10, 12), 465)), ts(10, 12, 14, 30))
    assert nearly.allowed_w(2000) == pytest.approx(2000)


def test_a_run_still_due_keeps_the_threshold_and_is_held_evenly() -> None:
    """The hot water run of 2026-12-04: 4.1 kW for more than an hour at a
    month's peak of 2.39 kW. The threshold had fallen from 38 to 30 % half an
    hour before, the batteries kept the peak for three quarter hours, were
    down then and the peak rose to 3.26 kW."""
    from custom_components.slems.power_peak import run_reserve_wh, sustainable_hold_w, threshold_with_run

    # 4 kWh still to take at 3.4 kW, the house draws 400 W beside it, the peak is kept at 2325 W.
    reserve = run_reserve_wh(3400, 4000, 400, 2325)
    assert reserve == pytest.approx((3400 + 400 - 2325) * 4000 / 3400)
    assert run_reserve_wh(1500, 4000, 400, 2325) == 0  # fits below the peak
    assert run_reserve_wh(0, 4000, 400, 2325) == 0
    # The threshold computed now fell to 30.5 %, since the run became due it was at 39.2 %.
    assert threshold_with_run(30.5, 39.2, 12.0, 100) == 39.2
    # Not more than the run needs above the value of now ...
    assert threshold_with_run(30.5, 60.0, 12.0, 100) == 42.5
    # ... a threshold that rises counts at once, and never above full.
    assert threshold_with_run(41.0, 39.2, 12.0, 100) == 41.0
    assert threshold_with_run(95.0, 99.0, 12.0, 98) == 98
    # Keeping: 2.4 kWh for 1.2 hours at 4.3 kW import cover the run at the peak.
    assert sustainable_hold_w(4300, 1.2, 2400, 2325) == 2325
    # 1.6 kWh do not: evenly 4.3 kW less 1.33 kW, instead of the peak first and all of it later.
    assert sustainable_hold_w(4300, 1.2, 1600, 2325) == pytest.approx(4300 - 1600 / 1.2)
    # Nothing left to keep with; the run over.
    assert sustainable_hold_w(4300, 1.2, 0, 2325) == float("inf")
    assert sustainable_hold_w(4300, 0, 1600, 2325) == 2325
    # In the control: the level replaces the judging of the single quarter hour.
    price = power_price(tariff(), datetime(2026, 11, 10).date())
    start = peak_state(price, recorded(), ts(10, 12, 0))
    args = (start, True, 4000, 0, float("inf"), 4300, 5000, 7500, 1900)
    # 4.3 kW for a whole quarter hour is too much for the single quarter hour: the limit of 4 kW ...
    assert interval_limits(*args)[0] == pytest.approx(4000)
    # ... but with the run known the batteries keep 2.97 kW from its first minute.
    assert interval_limits(*args, run_hold_w=2967)[0] == pytest.approx(2967)
    assert interval_limits(*args, run_hold_w=float("inf"))[0] == pytest.approx(4000)


def test_the_load_for_a_run_still_due_is_smoothed_and_falls_late() -> None:
    from custom_components.slems.power_peak import SmoothedLoad

    load = SmoothedLoad()
    now = 1000.0
    assert load.add(now, 800) == 800

    def run(seconds: int, power_w: float) -> list[float]:
        nonlocal now
        values = []
        for _ in range(seconds):
            now += 1
            values.append(load.add(now, power_w))
        return values

    assert run(1800, 800)[-1] == pytest.approx(800)
    # One minute 3 kW more (a heat pump defrosting): not 3 kW but about 200 W.
    peak = run(60, 3800)[-1]
    assert 950 < peak < 1050
    # It stays for a quarter hour, so what was charged for it is not given away at once.
    assert min(run(880, 800)) == peak
    # Then it falls slowly with the mean.
    assert run(900, 800)[-1] < 900
    # A lasting change counts after a while; unknown values change nothing.
    high = run(2700, 2500)[-1]
    assert high > 2400
    assert load.add(now + 1, None) == high
    # After a long pause it starts over.
    assert load.add(now + 5000, 500) == 500
