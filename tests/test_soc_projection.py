"""Tests for the projected total state of charge."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.allocation import BatteryGroup
from custom_components.slems.consumer_targets import SurplusDemand
from custom_components.slems.soc_projection import ProjectionSettings, project_soc


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def midnight() -> datetime:
    return datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone())


# PV per hour of the day (Wh): 08:00-16:00, peak at noon.
PV_DAY = {8: 500, 9: 1500, 10: 2500, 11: 3500, 12: 4500, 13: 3500, 14: 2500, 15: 1500, 16: 500}


def forecasts(load_w: float = 400) -> tuple[dict, dict]:
    pv, consumption = {}, {}
    for day in (0, 1):
        for hour in range(24):
            start = midnight() + timedelta(days=day, hours=hour)
            pv[start] = PV_DAY.get(hour, 0)
            consumption[start] = load_w
    return pv, consumption


def battery(soc: float) -> BatteryGroup:
    return BatteryGroup(
        soc_pct=soc, capacity_wh=10000, max_charge_w=5000, max_discharge_w=5000, charge_efficiency=1.0
    )


def settings(**changes) -> ProjectionSettings:
    values = {
        "grid_friendly_charging": False,
        "charge_buffer_wh": 0.0,
        "night_buffer_wh": 0.0,
        "peak_shaving": False,
        "peak_shaving_grid_limit_w": 1000.0,
        "peak_shaving_soc_threshold_pct": 20.0,
        "night_discharge": False,
        "night_reserve_pct": 30.0,
    }
    values.update(changes)
    return ProjectionSettings(**values)


def at(hour: int, day: int = 0) -> datetime:
    return midnight() + timedelta(days=day, hours=hour)


def test_night_discharge_and_day_charge() -> None:
    pv, consumption = forecasts()
    now = at(2)
    result = project_soc(now, battery(50), pv, consumption, None, settings(), None)
    # 02:00-08:00: 6 h × 400 W out of 10 kWh.
    assert result.soc_pct[at(7)] == pytest.approx(26)
    # The surplus fills the battery; tomorrow it is full again after the night.
    assert result.soc_pct[at(16)] == pytest.approx(100)
    assert result.soc_pct[at(23, day=1)] < 100
    assert result.planned_charge_w[at(8, day=1)] > 0
    assert min(result.soc_pct.values()) >= 0
    assert at(1) not in result.soc_pct  # past hours
    # The batteries deliver the 400 W of the night; nothing while they charge.
    assert result.planned_discharge_w[at(3)] == pytest.approx(400)
    assert at(10) not in result.planned_discharge_w


def test_current_hour_counts_only_the_rest() -> None:
    pv, consumption = forecasts()
    now = at(2) + timedelta(minutes=30)
    result = project_soc(now, battery(50), pv, consumption, None, settings(), None)
    assert result.soc_pct[at(2)] == pytest.approx(48)


def test_grid_friendly_tomorrow_charges_the_peak() -> None:
    pv, consumption = forecasts()
    result = project_soc(
        at(20), battery(60), pv, consumption, None, settings(grid_friendly_charging=True), None
    )
    tomorrow = result.planned_charge_w
    # Only the surplus above the feed-in limit: nothing in the morning, most at noon.
    assert tomorrow[at(8, day=1)] == 0
    assert tomorrow[at(12, day=1)] == max(v for k, v in tomorrow.items() if k.date() == at(0, 1).date())
    assert result.soc_pct[at(16, day=1)] == pytest.approx(100, abs=0.5)


def test_battery_priority_before_grid_friendly_charging() -> None:
    pv, consumption = forecasts()
    grid_friendly = settings(grid_friendly_charging=True)
    priority = settings(grid_friendly_charging=True, battery_priority_soc_pct=30.0)
    normal = project_soc(at(8), battery(10), pv, consumption, None, grid_friendly, None)
    result = project_soc(at(8), battery(10), pv, consumption, None, priority, None)
    # Below 30 % the whole surplus, from 10:00 on the surplus above the feed-in limit.
    assert normal.planned_charge_w[at(9)] < 1100
    assert result.planned_charge_w[at(8)] == pytest.approx(100)
    assert result.planned_charge_w[at(9)] == pytest.approx(1100)
    assert result.soc_pct[at(9)] == pytest.approx(22)
    assert 800 < result.planned_charge_w[at(10)] < 2100
    assert result.soc_pct[at(16)] == pytest.approx(100, abs=0.5)


def test_battery_priority_of_tomorrow() -> None:
    pv, consumption = forecasts()
    tomorrow = ((at(0, day=1).date(), 30.0),)
    today_only = settings(grid_friendly_charging=True, battery_priority_soc_pct=0.0)
    with_tomorrow = settings(grid_friendly_charging=True, battery_priority_soc_pct=0.0, battery_priority_days=tomorrow)
    normal = project_soc(at(20), battery(10), pv, consumption, None, today_only, None)
    result = project_soc(at(20), battery(10), pv, consumption, None, with_tomorrow, None)
    # Empty after the night: tomorrow's threshold gives it the whole surplus at first.
    assert normal.planned_charge_w[at(8, day=1)] == 0
    assert result.planned_charge_w[at(8, day=1)] == pytest.approx(100)


def test_peak_shaving_keeps_the_low_battery() -> None:
    pv, consumption = forecasts(load_w=800)
    result = project_soc(
        at(0), battery(15), pv, consumption, None, settings(peak_shaving=True), None
    )
    # Below the threshold only the import above 1 kW is covered: nothing here.
    assert result.soc_pct[at(7)] == pytest.approx(15)


def test_discharging_stops_at_the_peak_shaving_threshold() -> None:
    pv, consumption = forecasts(load_w=800)
    peak = settings(peak_shaving=True, peak_shaving_soc_threshold_pct=30.0)
    # 34 % at 00:00: half an hour of 800 W, then nothing above the limit of 1 kW.
    result = project_soc(at(0), battery(34), pv, consumption, None, peak, None)
    assert result.soc_pct[at(0)] == pytest.approx(30)
    assert result.soc_pct[at(7)] == pytest.approx(30)
    assert result.planned_discharge_w[at(0)] == pytest.approx(400)
    # A load above the limit goes on with that part below the threshold.
    pv, consumption = forecasts(load_w=1400)
    result = project_soc(at(0), battery(37), pv, consumption, None, peak, None)
    # Half an hour of 1400 W down to 30 %, half an hour of 400 W above the limit.
    assert result.soc_pct[at(0)] == pytest.approx(28)
    assert result.soc_pct[at(1)] == pytest.approx(24)


def test_the_night_discharge_stops_at_the_peak_shaving_threshold() -> None:
    """As the control: below the threshold the batteries cover peaks only, so the
    night discharge plans down to it (and the morning reserve on top)."""
    pv, consumption = forecasts()
    both = settings(peak_shaving=True, peak_shaving_soc_threshold_pct=60.0, night_discharge=True, night_reserve_pct=5.0)
    result = project_soc(at(0), battery(90), pv, consumption, None, both, None)
    night = [result.soc_pct[at(hour)] for hour in range(8)]
    assert min(night) >= 60 - 1e-6
    # Target 60 % + 5 % of 9.6 kWh: 315 W on average, less than the house, so only the house.
    assert result.soc_pct[at(6)] == pytest.approx(62)
    assert result.soc_pct[at(7)] == pytest.approx(60)


def test_empty_battery_stays_at_zero() -> None:
    pv, consumption = forecasts(load_w=2000)
    result = project_soc(at(0), battery(5), pv, consumption, None, settings(), None)
    assert result.soc_pct[at(7)] == 0


def test_soc_window_bounds_the_projection() -> None:
    pv, consumption = forecasts(load_w=2000)
    group = BatteryGroup(
        soc_pct=30, capacity_wh=10000, max_charge_w=5000, max_discharge_w=5000,
        charge_efficiency=1.0, min_soc_pct=20, full_soc_pct=80,
    )
    result = project_soc(at(0), group, pv, consumption, None, settings(), None)
    assert result.soc_pct[at(7)] == pytest.approx(20)
    pv, consumption = forecasts(load_w=0)
    result = project_soc(at(0), group, pv, consumption, None, settings(), None)
    assert max(result.soc_pct.values()) == pytest.approx(80)


def test_no_planned_charging_when_full() -> None:
    # The buffer lowers the feed-in limit but is not charged into full batteries.
    pv, consumption = forecasts()
    result = project_soc(
        at(6), battery(95), pv, consumption, None, settings(charge_buffer_wh=5000), None
    )
    full_at = min(h for h, soc in result.soc_pct.items() if soc >= 100)
    # Until the end of today's PV (no discharge in between) nothing more is charged.
    assert all(
        charge == 0 for h, charge in result.planned_charge_w.items() if full_at < h < at(16)
    )
    assert full_at < at(16)


def test_charging_held_back_by_the_feed_in_cap_is_made_up_later() -> None:
    from custom_components.slems.feed_in_cap import CapSettings, plan_cap

    # Peak 5.85 kW, limit 4 kW: charging below the limit is held back before
    # the peak and has to be made up afterwards (the plan is made again every
    # hour, not once per day).
    pv, consumption = forecasts()
    pv = {k: v * 1.3 for k, v in pv.items()}
    now = at(6)
    group = BatteryGroup(
        soc_pct=12, capacity_wh=10000, max_charge_w=7500, max_discharge_w=7500,
        charge_efficiency=1.0, min_soc_pct=12,
    )
    cap = plan_cap(now, group, 7500, 7500, pv, consumption, CapSettings(4000, 20, 500))
    result = project_soc(now, group, pv, consumption, None, settings(), None, 0.0, cap)
    assert result.soc_pct[at(11)] < 80
    assert result.soc_pct[at(14)] == pytest.approx(100)


def test_daily_target_takes_the_surplus_left_after_charging() -> None:
    pv, consumption = forecasts()
    now = at(6)
    # Almost full: the batteries take little, the rest would be exported.
    without = project_soc(now, battery(95), pv, consumption, None, settings(), None)
    demand = SurplusDemand(energy_wh=3000, power_w=2000, start=at(6), end=at(18))
    result = project_soc(now, battery(95), pv, consumption, None, settings(), None, demands=[demand])
    assert sum(result.consumer_w.values()) == pytest.approx(3000)
    assert max(result.consumer_w.values()) <= 2000
    # Only from the surplus: nothing before the PV exceeds the consumption.
    assert all(hour >= at(8) for hour in result.consumer_w)
    # The export drops by what the consumer takes, the charging stays.
    assert sum(result.grid_w.values()) == pytest.approx(sum(without.grid_w.values()) + 3000)
    assert result.soc_pct == without.soc_pct


def test_after_the_night_discharge_the_limit_follows_the_lower_state_of_charge() -> None:
    pv, consumption = forecasts()
    # At midnight the controller's limit only fills the batteries from 77 %.
    result = project_soc(
        at(0), battery(77), pv, consumption, None,
        settings(grid_friendly_charging=True, night_discharge=True), today_limit_w=3000,
    )
    # The night discharge lowers the state of charge by the morning; later the
    # limit is computed from it (as the controller does), so they get full.
    assert result.soc_pct[at(7)] < 50
    assert max(result.soc_pct[at(hour)] for hour in range(8, 17)) == pytest.approx(100)


def test_bad_weather_mode() -> None:
    pv, consumption = forecasts()
    mode = settings(grid_friendly_charging=True, night_discharge=True, bad_weather_until=at(17, day=1))
    normal = project_soc(at(22), battery(80), pv, consumption, None, settings(
        grid_friendly_charging=True, night_discharge=True), None)
    result = project_soc(at(22), battery(80), pv, consumption, None, mode, None)
    # No night discharge: the night only takes the consumption.
    assert normal.soc_pct[at(7, day=1)] < result.soc_pct[at(7, day=1)]
    assert result.soc_pct[at(7, day=1)] == pytest.approx(80 - 10 * 4)  # 22:00-08:00 × 400 W
    # No grid friendly charging: the morning surplus is charged at once.
    assert normal.planned_charge_w[at(8, day=1)] == 0
    assert result.planned_charge_w[at(8, day=1)] > 0


def test_planned_grid_charging_is_shown_as_its_own_part() -> None:
    pv, consumption = forecasts()
    grid_charge = {at(3): 2000.0, at(8): 2000.0}
    result = project_soc(at(0), battery(20), pv, consumption, None, settings(), None, grid_charge=grid_charge)
    # At night all of it comes from the grid, at 08:00 the part beyond the surplus (100 W).
    assert result.planned_grid_charge_w[at(3)] == result.planned_charge_w[at(3)] == 2000
    assert result.planned_charge_w[at(8)] == 2000
    assert result.planned_grid_charge_w[at(8)] == pytest.approx(1900)
    # Charging from the surplus alone has no grid part.
    assert result.planned_charge_w[at(10)] > 0 and at(10) not in result.planned_grid_charge_w


def test_grid_charging_in_half_an_hour_is_projected_there() -> None:
    pv, consumption = forecasts()
    half = timedelta(minutes=30)
    # The price plan charges 4 kW in the second half of 03:00 (2 kW as the
    # hour's mean) and keeps the energy in the first.
    planned = {"grid_charge": {at(3): 2000.0}, "discharge_limits": {at(3): 0.0}}
    whole = project_soc(at(0), battery(20), pv, consumption, None, settings(), None, **planned)
    result = project_soc(
        at(0), battery(20), pv, consumption, None, settings(), None,
        **planned, grid_charge_half={at(3): 0.0, at(3) + half: 4000.0},
    )
    first, second = result.halves[at(3)], result.halves[at(3) + half]
    assert first.planned_grid_charge_w == 0 and second.planned_grid_charge_w == 4000
    assert first.planned_discharge_w == 0 and second.grid_w == pytest.approx(first.grid_w + 4000)
    # The hour is its halves together, the same energy as from the hour's mean.
    assert result.planned_grid_charge_w[at(3)] == pytest.approx(2000)
    assert result.soc_pct[at(3)] == pytest.approx(whole.soc_pct[at(3)])
    assert first.soc_pct < second.soc_pct
    # Hours without it stay whole.
    assert at(4) not in result.halves


def test_battery_support_loads() -> None:
    pv, consumption = forecasts()
    # A forced run of 2 kWh at 20:00 (part of the consumption).
    consumption[at(20)] += 2000
    base = project_soc(at(18), battery(80), pv, consumption, None, settings(), None)
    never = project_soc(
        at(18), battery(80), pv, consumption, None, settings(), None, grid_load={at(20): 2000}
    )
    # From the grid: the batteries only cover the house (400 W).
    assert base.soc_pct[at(20)] == pytest.approx(never.soc_pct[at(20)] - 20)
    assert never.grid_w[at(20)] == pytest.approx(2000)
    # Automatic with 500 Wh budget: a quarter from the batteries.
    auto = project_soc(
        at(18), battery(80), pv, consumption, None, settings(), None,
        budget_load={at(20): 2000}, budget_wh=500, budget_until=at(8, day=1),
    )
    assert auto.soc_pct[at(20)] == pytest.approx(never.soc_pct[at(20)] - 5)
    # Beyond the budget's horizon the batteries cover it.
    late = project_soc(
        at(18), battery(80), pv, consumption, None, settings(), None,
        budget_load={at(20): 2000}, budget_wh=500, budget_until=at(19),
    )
    assert late.soc_pct[at(20)] == pytest.approx(base.soc_pct[at(20)])


def test_battery_with_own_pv_charges_only_from_its_modules() -> None:
    from custom_components.slems.soc_projection import OwnPvBattery

    pv, consumption = forecasts()
    now = at(2)
    # 2.24 kWh of the 10 kWh with its own modules, half full like the others.
    plug_in = OwnPvBattery(stored_wh=1120, full_wh=2240, floor_wh=0, max_charge_w=800)
    result = project_soc(now, battery(50), pv, consumption, None, settings(), None, own=[plug_in])
    # The night drains both by their energy; without a forecast of its
    # modules it does not charge from the roof's surplus.
    assert result.soc_pct[at(7)] == pytest.approx(26)
    assert result.soc_pct[at(16)] == pytest.approx((7760 + 1120 * (1 - 2400 / 5000)) / 100)
    # With the forecast of its modules it fills up as well.
    own_pv = {at(hour, day): 800.0 for day in (0, 1) for hour in range(9, 15)}
    plug_in = OwnPvBattery(stored_wh=1120, full_wh=2240, floor_wh=0, max_charge_w=800, pv=own_pv)
    result = project_soc(now, battery(50), pv, consumption, None, settings(), None, own=[plug_in])
    assert result.soc_pct[at(16)] == pytest.approx(100)


def test_battery_with_own_pv_does_not_charge_from_the_grid() -> None:
    from custom_components.slems.soc_projection import OwnPvBattery

    pv, consumption = forecasts()
    now = at(2)
    plug_in = OwnPvBattery(stored_wh=1120, full_wh=2240, floor_wh=0, max_charge_w=800)
    result = project_soc(
        now, battery(50), pv, consumption, None, settings(), None,
        grid_charge={at(3): 3000.0}, own=[plug_in],
    )
    # 3 kWh from the grid, all into the others (room 3880 Wh after an hour of night).
    assert result.planned_grid_charge_w[at(3)] == pytest.approx(3000)
    full = project_soc(
        now, battery(50), pv, consumption, None, settings(), None,
        grid_charge={at(3): 9000.0}, own=[plug_in],
    )
    # More than the others' room: limited to it, the plug-in battery keeps its share.
    assert full.planned_grid_charge_w[at(3)] < 5000


@pytest.mark.parametrize(
    ("soc", "changes"),
    [
        (50, {}),
        (10, {}),
        (95, {}),
        (50, {"grid_friendly_charging": True}),
        (15, {"peak_shaving": True}),
        (80, {"night_discharge": True}),
    ],
)
def test_two_equal_halves_are_the_hour(soc: float, changes: dict) -> None:
    pv, consumption = forecasts()
    whole = project_soc(at(6), battery(soc), pv, consumption, None, settings(**changes), None)
    # Every hour of today in two parts with the consumption of the hour.
    fine = {at(hour): (400.0, 400.0) for hour in range(6, 24)}
    parts = project_soc(at(6), battery(soc), pv, consumption, None, settings(**changes), None, fine_load=fine)
    for name in ("soc_pct", "grid_w", "planned_charge_w", "planned_discharge_w", "planned_grid_charge_w", "consumer_w"):
        expected, result = getattr(whole, name), getattr(parts, name)
        assert result.keys() == expected.keys(), name
        for hour, value in expected.items():
            assert result[hour] == pytest.approx(value, abs=1e-6), (name, hour)
    assert whole.halves == {} and len(parts.halves) == 36


def test_a_run_in_half_an_hour_is_cut_at_the_peak_shaving_limit() -> None:
    pv, consumption = forecasts(2000)
    consumption[at(20)] = 4500.0
    peak = settings(peak_shaving=True, peak_shaving_grid_limit_w=4000.0, peak_shaving_soc_threshold_pct=60.0)
    # As an hour: 500 W above the limit.
    whole = project_soc(at(18), battery(50), pv, consumption, None, peak, None)
    assert whole.grid_w[at(20)] == pytest.approx(4000) and whole.planned_discharge_w[at(20)] == pytest.approx(500)
    # The run in the second half hour: 7 kW there, 3 kW above the limit.
    result = project_soc(at(18), battery(50), pv, consumption, None, peak, None, fine_load={at(20): (2000.0, 7000.0)})
    first, second = result.halves[at(20)], result.halves[at(20) + timedelta(minutes=30)]
    assert (first.grid_w, first.planned_discharge_w) == (pytest.approx(2000), 0.0)
    assert second.grid_w == pytest.approx(4000) and second.planned_discharge_w == pytest.approx(3000)
    # The hour is its parts together: more from the batteries than the hourly mean shows.
    assert result.grid_w[at(20)] == pytest.approx(3000) and result.planned_discharge_w[at(20)] == pytest.approx(1500)
    assert result.soc_pct[at(20)] == pytest.approx(50 - 15) and second.soc_pct == pytest.approx(35)
    assert result.soc_pct[at(20)] < whole.soc_pct[at(20)]


def test_a_run_in_half_an_hour_with_surplus() -> None:
    pv, consumption = forecasts()
    consumption[at(12)] = 2400.0
    fine = {at(12): (400.0, 4400.0)}
    # Charging everything (no grid friendly charging): the batteries take the
    # surplus of the first half, the second has none left.
    result = project_soc(at(11), battery(20), pv, consumption, None, settings(), None, fine_load=fine)
    first, second = result.halves[at(12)], result.halves[at(12) + timedelta(minutes=30)]
    assert first.planned_charge_w == pytest.approx(4100) and first.grid_w == pytest.approx(0)
    assert second.planned_charge_w == pytest.approx(100) and second.grid_w == pytest.approx(0)
    assert result.planned_charge_w[at(12)] == pytest.approx(2100)
    # Batteries full: the feed-in gives way, down to 100 W in the second half.
    result = project_soc(at(11), battery(100), pv, consumption, None, settings(), None, fine_load=fine)
    first, second = result.halves[at(12)], result.halves[at(12) + timedelta(minutes=30)]
    assert first.grid_w == pytest.approx(-4100) and second.grid_w == pytest.approx(-100)
    assert result.grid_w[at(12)] == pytest.approx(-2100)


def test_energy_kept_by_the_price_plan_stays_through_a_run_in_half_an_hour() -> None:
    pv, consumption = forecasts(2000)
    consumption[at(20)] = 4000.0
    fine = {at(20): (3000.0, 5000.0)}
    # The price plan keeps the energy in the hour of the run: as grid load
    # the hour's mean leaves 1 kW of the second half to the batteries.
    kept = {"grid_load": {at(20): 4000.0}, "fine_load": fine}
    result = project_soc(at(18), battery(50), pv, consumption, None, settings(), None, **kept)
    assert result.halves[at(20) + timedelta(minutes=30)].planned_discharge_w == pytest.approx(1000)
    result = project_soc(
        at(18), battery(50), pv, consumption, None, settings(), None, **kept, discharge_limits={at(20): 0.0}
    )
    first, second = result.halves[at(20)], result.halves[at(20) + timedelta(minutes=30)]
    assert (first.planned_discharge_w, second.planned_discharge_w) == (0.0, 0.0)
    assert second.grid_w == pytest.approx(5000)
    # A limit above nothing: the batteries deliver up to it in each half.
    result = project_soc(
        at(18), battery(100), pv, consumption, None, settings(), None, fine_load=fine, discharge_limits={at(20): 1500.0}
    )
    first, second = result.halves[at(20)], result.halves[at(20) + timedelta(minutes=30)]
    assert (first.planned_discharge_w, second.planned_discharge_w) == (pytest.approx(1500), pytest.approx(1500))


def test_the_running_hour_starts_within_a_half() -> None:
    pv, consumption = forecasts(2000)
    now = at(20) + timedelta(minutes=40)
    result = project_soc(now, battery(50), pv, consumption, None, settings(), None, fine_load={at(20): (1000.0, 3000.0)})
    # The first half is over: only the second one, from now.
    assert list(result.halves) == [at(20) + timedelta(minutes=30)]
    assert result.grid_w[at(20)] == pytest.approx(0) and result.planned_discharge_w[at(20)] == pytest.approx(3000)
