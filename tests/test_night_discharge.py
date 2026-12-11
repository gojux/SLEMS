"""Tests for the night discharge planning."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.consumer_targets import SurplusDemand
from custom_components.slems.night_discharge import plan_night_discharge, pv_takeover
from custom_components.slems.pv_forecast import hourly


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def _day(offset: int = 0) -> datetime:
    return datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone()) + timedelta(days=offset)


def _forecasts(pv_per_hour: float) -> tuple[dict, dict]:
    """400 Wh consumption every hour; PV 08:00-16:00 of both days."""
    consumption = {}
    pv = {}
    for day in (0, 1):
        for hour in range(24):
            start = _day(day).replace(hour=hour)
            consumption[start] = 400
            pv[start] = pv_per_hour if 8 <= hour < 16 else 0
    return pv, consumption


def plan(
    soc: float,
    pv_per_hour: float,
    now: datetime | None = None,
    min_wh: float = 0.0,
    max_target=None,
    full_wh: float | None = None,
    **extra,
):
    pv, consumption = _forecasts(pv_per_hour)
    return plan_night_discharge(
        now or _day().replace(hour=22),
        soc_pct=soc,
        capacity_wh=10000,
        charge_efficiency=1.0,
        discharge_efficiency=1.0,
        pv_forecast=pv,
        consumption_forecast=consumption,
        reserve_pct_of_consumption=25,
        buffer_wh=1000,
        min_wh=min_wh,
        max_target=max_target,
        full_wh=full_wh,
        **extra,
    )


def test_discharge_to_reserve_when_pv_refills() -> None:
    # Tomorrow: 9.6 kWh consumption -> reserve 2.4 kWh. Surplus 8 h x 2 kWh = 16 kWh.
    result = plan(soc=80, pv_per_hour=2400)
    assert result.until == _day(1).replace(hour=8)
    assert result.target_wh == pytest.approx(2400)
    # (8000 - 2400) Wh over 10 h
    assert result.power_w == pytest.approx(560)


def test_higher_reserve_when_pv_is_not_enough() -> None:
    # Surplus 8 h x 600 Wh = 4.8 kWh, minus 1 kWh buffer -> 3.8 kWh rechargeable.
    result = plan(soc=80, pv_per_hour=1000)
    assert result.target_wh == pytest.approx(6200)
    assert result.power_w == pytest.approx(180)


def test_target_from_the_maximum_soc() -> None:
    # Maximum SoC 90 %: 3.8 kWh rechargeable up to 9 kWh, not up to 10 kWh.
    result = plan(soc=80, pv_per_hour=1000, full_wh=9000)
    assert result.target_wh == pytest.approx(5200)


def test_reserve_comes_on_top_of_the_minimum_soc() -> None:
    # 12 % of 10 kWh cannot be used: reserve 2.4 kWh above 1.2 kWh.
    result = plan(soc=80, pv_per_hour=2400, min_wh=1200)
    assert result.target_wh == pytest.approx(3600)
    assert result.power_w == pytest.approx(440)


def test_feed_in_cap_lowers_the_target() -> None:
    # The cap needs 9 kWh free space when PV takes over: at most 1 kWh stored,
    # but never below the minimum SoC.
    result = plan(soc=80, pv_per_hour=2400, min_wh=1200, max_target=lambda _: 1000)
    assert result.target_wh == pytest.approx(1200)
    result = plan(soc=80, pv_per_hour=2400, max_target=lambda _: 2000)
    assert result.target_wh == pytest.approx(2000)


def test_no_discharge_below_target() -> None:
    assert plan(soc=20, pv_per_hour=2400).power_w == 0


def test_not_applicable_while_pv_exceeds_consumption() -> None:
    assert plan(soc=80, pv_per_hour=2400, now=_day().replace(hour=12, minute=30)) is None


def test_takeover_beyond_the_consumption_forecast() -> None:
    # A dull tomorrow; the PV forecast reaches a day further and rises from
    # 06:00 on, the consumption forecast ends with tomorrow.
    pv, consumption = _forecasts(pv_per_hour=300)
    after = _day(2)
    pv |= {after.replace(hour=6): 50, after.replace(hour=7): 200}
    pv |= {after.replace(hour=hour): 2400 for hour in range(8, 16)}
    # Compared with tomorrow's consumption, not with none at all.
    assert pv_takeover(_day().replace(hour=22), pv, consumption) == after.replace(hour=8)


def test_half_hour_periods_are_summed() -> None:
    start = _day().replace(hour=10)
    assert hourly({start: 100, start + timedelta(minutes=30): 150}) == {start: 250}


def test_refill_limited_by_charge_power_and_daily_targets() -> None:
    # Surplus 8 h x 1 kWh = 8 kWh, minus 1 kWh buffer: 7 kWh -> target 3 kWh.
    assert plan(80, 1400).target_wh == pytest.approx(3000)
    # The batteries take only 500 W: 4 kWh - 1 kWh -> target 7 kWh.
    assert plan(80, 1400, max_charge_w=500).target_wh == pytest.approx(7000)
    # A daily target takes 3 kWh of the surplus that day: 5 kWh - 1 kWh -> 6 kWh.
    demand = SurplusDemand(3000, 2000, _day(1).replace(hour=8), _day(1).replace(hour=18))
    assert plan(80, 1400, demands=[demand]).target_wh == pytest.approx(6000)
    # One the surplus covers besides the refill changes nothing.
    small = SurplusDemand(500, 2000, _day(1).replace(hour=8), _day(1).replace(hour=18))
    assert plan(80, 1400, max_charge_w=500, demands=[small]).target_wh == pytest.approx(7000)


def test_target_not_below_what_the_price_plan_keeps() -> None:
    # Without the price plan: down to the reserve (2.4 kWh).
    crossover = _day(1).replace(hour=8)
    kept = {crossover: 5000.0}
    result = plan(soc=80, pv_per_hour=2400, keep=kept.get)
    assert result.target_wh == pytest.approx(5000)
    # Outside the price plan, or below the target: no change.
    assert plan(soc=80, pv_per_hour=2400, keep=lambda _moment: None).target_wh == pytest.approx(2400)
    assert plan(soc=80, pv_per_hour=2400, keep=lambda _moment: 1000.0).target_wh == pytest.approx(2400)


def test_only_what_the_price_plan_does_not_need_before_pv_takes_over() -> None:
    """The plan keeps energy for expensive hours in the morning, used up when
    PV takes over: the target stays, but that energy is not fed in before."""
    crossover = _day(1).replace(hour=8)
    free = plan(soc=80, pv_per_hour=2400)
    assert free.power_w > 0

    def kept(wh: float):
        return lambda moment: None if moment >= crossover else wh

    # 8 kWh stored, the plan still uses 6 kWh of them: 2 kWh instead of 5.6 kWh to feed in.
    limited = plan(soc=80, pv_per_hour=2400, keep=kept(6000.0))
    assert limited.target_wh == free.target_wh
    assert limited.power_w == pytest.approx(free.power_w * 2000 / 5600)
    # The plan uses all of it: nothing beyond the house.
    assert plan(soc=80, pv_per_hour=2400, keep=kept(9000.0)).power_w == 0
    # It needs less than the target anyway: as without it.
    assert plan(soc=80, pv_per_hour=2400, keep=kept(1000.0)).power_w == pytest.approx(free.power_w)


def test_refill_of_a_battery_with_own_pv_only_from_its_modules() -> None:
    from custom_components.slems.soc_projection import OwnPvBattery, own_charge_limit

    # 2000 W of 2500 W charge power are a battery with own PV whose modules
    # make 300 W: per hour at most 500 W + 300 W of the 1 kWh surplus.
    own = OwnPvBattery(
        stored_wh=1000, full_wh=2000, floor_wh=0, max_charge_w=2000,
        pv={_day(1).replace(hour=h): 300 for h in range(8, 16)},
    )
    limit = own_charge_limit([own], 2500)
    assert limit(_day(1).replace(hour=10)) == 800 and limit(_day(1).replace(hour=20)) == 500
    # 8 h x 800 Wh - 1 kWh buffer = 5.4 kWh -> target 4.6 kWh (3 kWh with the group).
    assert plan(80, 1400, max_charge_w=2500, charge_limit=limit).target_wh == pytest.approx(4600)
    assert plan(80, 1400, max_charge_w=2500).target_wh == pytest.approx(3000)
    assert own_charge_limit([], 2500) is None
