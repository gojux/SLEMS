"""Tests for charging from the grid for peak shaving."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.peak_charge import (
    charge_hysteresis_wh,
    charging_active,
    eager_quarters,
    missing_parts,
    plan_peak_charge,
    staged_peak_charge,
)


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 11, 10, hour, minute, tzinfo=dt_util.get_default_time_zone())


def quarters(start: datetime, end: datetime) -> list[datetime]:
    result = []
    while start < end:
        result.append(start)
        start += timedelta(minutes=15)
    return result


def test_charges_the_latest_quarter_hours_with_a_fixed_price() -> None:
    room = {start: 1500.0 for start in quarters(at(12), at(18))}
    # 750 Wh missing, 100 % efficiency, 1000 W: three quarter hours of 1000 W, the latest before 18:00.
    plan = plan_peak_charge(at(12), 750, 1.0, 1000, room, {start: 25.0 for start in room}, at(18))
    assert plan == {at(17, 15): 1000, at(17, 30): 1000, at(17, 45): 1000}


def test_cheapest_quarter_hours_and_the_room_below_the_limit() -> None:
    room = {start: 400.0 for start in quarters(at(12), at(18))}
    prices = {start: 30.0 for start in room}
    prices[at(13)] = 10.0
    # Only 400 W below the limit; the cheap quarter hour first, the losses on top.
    plan = plan_peak_charge(at(12), 180, 0.9, 1000, room, prices, at(18))
    assert plan[at(13)] == pytest.approx(400)
    assert sum(plan.values()) * 0.25 == pytest.approx(200)
    assert plan_peak_charge(at(12), 0, 0.9, 1000, room, prices, at(18)) == {}


def test_earliest_quarter_hours() -> None:
    room = {start: 1000.0 for start in quarters(at(12), at(18))}
    plan = plan_peak_charge(at(12), 500, 1.0, 1000, room, {start: 25.0 for start in room}, at(18), earliest=True)
    assert plan == {at(12): 1000, at(12, 15): 1000}


def staged(cushion_wh: float, peak_wh: float, house_w: float = 1500.0) -> tuple[dict, dict]:
    """House 1500 W, month's peak 1800 W, limit 4400 W, a peak expected at 18:00."""
    nets = {start: house_w / 4 for start in quarters(at(12), at(23))}
    prices = {start: 25.0 for start in nets}
    return staged_peak_charge(at(12), cushion_wh, peak_wh, 1.0, 7500, nets, 1800, 4400, prices, at(18), at(23))


def test_cushion_at_once_below_the_months_peak() -> None:
    plan, limits = staged(150, 0)
    # 300 W below the month's peak: two quarter hours from now.
    assert plan == {at(12): pytest.approx(300), at(12, 15): pytest.approx(300)}
    assert set(limits.values()) == {1800}


def test_peak_energy_below_the_months_peak_first() -> None:
    # 6 h × 300 W = 1.8 kWh fit below the month's peak before 18:00.
    plan, limits = staged(0, 1500)
    assert sum(plan.values()) / 4 == pytest.approx(1500)
    assert all(power == pytest.approx(300) for power in plan.values())
    assert set(limits.values()) == {1800}


def test_only_what_does_not_fit_raises_the_months_peak() -> None:
    plan, limits = staged(0, 2400)
    # 1.8 kWh below the month's peak, the remaining 0.6 kWh above it, the latest quarter hours.
    above = sorted(start for start, limit in limits.items() if limit == 4400)
    assert sum(plan.values()) / 4 == pytest.approx(2400)
    assert above == [at(17, 45)]
    assert plan[at(17, 45)] == pytest.approx(300 + 2400)
    # The cushion first takes room below the month's peak (12:00-13:00): 0.9 kWh above it,
    # 650 Wh at 17:45 (2600 W more) and the rest at 17:30.
    plan, limits = staged(300, 2400)
    assert sum(plan.values()) / 4 == pytest.approx(2700)
    assert all(plan[start] == pytest.approx(300) for start in quarters(at(12), at(13)))
    assert sorted(start for start, limit in limits.items() if limit == 4400) == [at(17, 30), at(17, 45)]


def test_eager_quarters_use_the_room_while_energy_is_missing() -> None:
    plan, limits = staged(0, 2400)
    nets = quarters(at(12), at(23))
    fixed = {start: 25.0 for start in nets}
    eager = eager_quarters(nets, plan, limits, fixed, 1800, at(18))
    # With a fixed price every quarter hour until the peak, but not the one above the month's peak.
    assert at(12) in eager and at(17, 30) in eager
    assert at(17, 45) not in eager and at(18) not in eager
    # Nothing missing: nothing eager.
    assert eager_quarters(nets, {}, {}, fixed, 1800, at(18)) == set()
    # Not at a higher price than the planned quarter hours.
    dynamic = {start: 30.0 for start in nets}
    dynamic[at(13)] = 10.0
    plan, limits = staged_peak_charge(at(12), 0, 75, 1.0, 7500, {s: 375.0 for s in nets}, 1800, 4400, dynamic, at(18), at(23))
    assert set(plan) == {at(13)}
    assert eager_quarters(nets, plan, limits, dynamic, 1800, at(18)) == {at(13)}


def test_only_the_bad_day_raises_the_months_peak() -> None:
    nets = {start: 375.0 for start in quarters(at(12), at(23))}
    prices = {start: 25.0 for start in nets}

    def charge(above_wh: float | None) -> tuple[dict, dict]:
        return staged_peak_charge(
            at(12), 0, 3600, 1.0, 7500, nets, 1800, 4400, prices, at(18), at(23), above_wh, at(20)
        )

    # 1.8 kWh fit below the month's peak before 18:00 (the worst day's first peak),
    # another 0.6 kWh until 20:00 (the bad day's first peak).
    # The bad day needs no more than that: nothing above the month's peak.
    plan, limits = charge(1000)
    assert set(limits.values()) == {1800}
    assert sum(plan.values()) / 4 == pytest.approx(2400)
    assert plan[at(19)] == pytest.approx(300)
    # The bad day needs 3 kWh: 0.6 kWh above the month's peak, right before 20:00.
    plan, limits = charge(3000)
    above = sorted(start for start, limit in limits.items() if limit == 4400)
    assert sum(plan.values()) / 4 == pytest.approx(3000)
    assert above == [at(19, 45)]
    # None: all of it may.
    plan, _ = charge(None)
    assert sum(plan.values()) / 4 == pytest.approx(3600)


def test_charge_hysteresis() -> None:
    # 1 % of the capacity, at least 100 Wh.
    assert charge_hysteresis_wh(15360) == pytest.approx(153.6)
    assert charge_hysteresis_wh(5000) == pytest.approx(100)
    # Starts above the hysteresis, then goes on until less is missing than a plan charges.
    assert not charging_active(120, 15360, False)
    assert charging_active(160, 15360, False)
    assert charging_active(20, 15360, True)
    assert not charging_active(2, 15360, True)
    assert not charging_active(0, 15360, True)


def test_missing_parts() -> None:
    # Minimum at 1800 Wh, cushion up to 3800 Wh, the bad day 1000 Wh, threshold 6000 Wh.
    # Empty: 2000 Wh cushion, 2200 Wh for the peaks, of which the bad day's 1000 Wh may go above.
    assert missing_parts(1800, 6000, 3800, 0, 1000) == (2000, 2200, 1000)
    # Half the cushion there.
    assert missing_parts(2800, 6000, 3800, 0, 1000) == (1000, 2200, 1000)
    # Above the cushion: what is there counts for the bad day first.
    assert missing_parts(4300, 6000, 3800, 0, 1000) == (0, 1700, 500)
    # The bad day covered: the rest of the worst day only below the month's peak.
    assert missing_parts(5000, 6000, 3800, 0, 1000) == (0, 1000, 0)
    # A PV surplus before the peak counts for the peaks, not for the cushion.
    assert missing_parts(1800, 6000, 3800, 700, 1000) == (2000, 1500, 300)
    # The bad day's need not known: all of it may go above.
    assert missing_parts(1800, 6000, 3800, 0, None) == (2000, 2200, None)
    # At the threshold: nothing.
    assert missing_parts(6000, 6000, 3800, 0, 1000) == (0, 0, 0)
