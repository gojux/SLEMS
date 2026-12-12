"""Tests for the distribution of power between batteries and consumers."""

from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.allocation import (
    AllocationSettings,
    BatteryGroup,
    CapControl,
    ConsumerRequest,
    Strategy,
    allocate,
    battery_full,
    damped_battery_power,
    expected_surplus_wh,
    limit_charge_to_surplus,
    limit_discharge_export,
    max_discharge_export_w,
    remaining_pv_wh,
)
from custom_components.slems.const import CapMode, ControlMode

SETTINGS = AllocationSettings(
    battery_priority_soc_pct=30,
    battery_share_when_secured_pct=75,
    charge_secured_buffer_wh=1000,
    charge_grid_target_w=0,
    discharge_grid_target_w=0,
    discharge_max_grid_export_w=200,
    peak_shaving=False,
    peak_shaving_grid_limit_w=3000,
    peak_shaving_soc_threshold_pct=20,
)

ROD = ConsumerRequest(
    subentry_id="rod", priority=1, control_mode=ControlMode.POWER,
    min_power_w=300, max_power_w=3000,
)
PUMP = ConsumerRequest(
    subentry_id="pump", priority=2, control_mode=ControlMode.SWITCH, nominal_power_w=500,
)


def battery(soc: float) -> BatteryGroup:
    return BatteryGroup(
        soc_pct=soc, capacity_wh=10000, max_charge_w=5000, max_discharge_w=5000,
        charge_efficiency=0.95,
    )


def test_group_is_full_only_when_every_battery_is() -> None:
    # Mean SoC 99.5 %, but one battery at 98.5 % still charges.
    group = replace(battery(99.5), max_charge_w=2500, all_full=False)
    assert not group.is_full
    result = allocate(4000, group, [ROD], SETTINGS, expected_surplus_wh=50000)
    assert result.battery_power_w > 0
    assert replace(battery(99.0), all_full=True).is_full
    assert battery_full(99.5, 100.0)
    assert not battery_full(98.5, 100.0)
    assert battery_full(89.5, 90.0)


def test_battery_has_priority_below_soc_threshold() -> None:
    result = allocate(4000, battery(20), [ROD], SETTINGS, expected_surplus_wh=50000)
    assert result.strategy is Strategy.BATTERY_PRIORITY
    assert result.battery_power_w == 4000
    assert result.consumer_power_w["rod"] == 0


def test_battery_priority_when_forecast_is_not_enough() -> None:
    # 60 % missing of 10 kWh / 0.95 = 6.3 kWh, with buffer 7.3 kWh needed.
    result = allocate(4000, battery(40), [ROD], SETTINGS, expected_surplus_wh=7000)
    assert not result.charge_secured
    assert result.battery_power_w == 4000


def test_unknown_forecast_is_not_secured() -> None:
    result = allocate(4000, battery(40), [ROD], SETTINGS, expected_surplus_wh=None)
    assert result.strategy is Strategy.BATTERY_PRIORITY


def test_split_when_charge_is_secured() -> None:
    result = allocate(4000, battery(40), [ROD, PUMP], SETTINGS, expected_surplus_wh=20000)
    assert result.strategy is Strategy.SHARED
    assert result.consumer_power_w == {"rod": 1000, "pump": 0}
    assert result.battery_power_w == 3000


def test_grid_friendly_charging_replaces_the_share() -> None:
    settings = replace(SETTINGS, grid_friendly_charging=True)
    # Above the feed-in limit the batteries take the whole surplus (not 75 %),
    # the consumers the surplus below it.
    result = allocate(6000, battery(40), [ROD], settings, 20000, feed_in_limit_w=2000)
    assert result.strategy is Strategy.GRID_FRIENDLY
    assert result.battery_power_w == 4000
    assert result.consumer_power_w["rod"] == 2000
    # Without a limit (bad weather mode) the batteries take the whole surplus.
    result = allocate(4000, battery(40), [ROD], settings, 20000)
    assert result.battery_power_w == 4000
    assert result.consumer_power_w["rod"] == 0


def test_battery_limit_gives_rest_to_consumers() -> None:
    result = allocate(8000, battery(20), [ROD, PUMP], SETTINGS, expected_surplus_wh=None)
    assert result.battery_power_w == 5000
    assert result.consumer_power_w == {"rod": 3000, "pump": 0}


def test_consumer_leftover_goes_back_to_battery() -> None:
    # Share for consumers is 1000 W, but the only consumer needs 1500 W to start.
    big_pump = ConsumerRequest(
        subentry_id="pump", priority=1, control_mode=ControlMode.SWITCH, nominal_power_w=1500,
    )
    result = allocate(4000, battery(40), [big_pump], SETTINGS, expected_surplus_wh=20000)
    assert result.consumer_power_w == {"pump": 0}
    assert result.battery_power_w == 4000


def test_full_battery_gives_everything_to_consumers() -> None:
    result = allocate(1200, battery(100), [ROD], SETTINGS, expected_surplus_wh=0)
    assert result.charge_secured
    assert result.consumer_power_w["rod"] == 1200
    assert result.battery_power_w == 0


def test_minimum_runtime_keeps_consumer_running() -> None:
    running = ConsumerRequest(
        subentry_id="pump", priority=1, control_mode=ControlMode.SWITCH,
        nominal_power_w=500, must_stay_on=True,
    )
    result = allocate(200, battery(50), [running], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["pump"] == 500
    # The missing 300 W come from the battery.
    assert result.battery_power_w == -300


def test_running_on_off_consumer_counts_with_what_it_draws() -> None:
    # A heat pump learned at 2860 W draws 3190 W: the available power holds
    # its 3190 W, the house without it needs 1860 W.
    pump = ConsumerRequest(
        subentry_id="pump", priority=1, control_mode=ControlMode.RELEASE,
        nominal_power_w=2860, must_stay_on=True, running=True, drawing_w=3190,
    )
    result = allocate(3190 - 1860, battery(50), [pump], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["pump"] == 2860
    # The batteries cover the whole house, not 330 W less.
    assert result.battery_power_w == -1860
    # Drawing less than learned: nothing fed in from the batteries.
    pump = replace(pump, drawing_w=2130)
    result = allocate(2130 - 1860, battery(50), [pump], SETTINGS, expected_surplus_wh=None)
    assert result.battery_power_w == -1860


def test_running_on_off_consumer_takes_what_it_draws_from_a_surplus() -> None:
    pump = replace(PUMP, running=True, drawing_w=350)
    # 2000 W surplus with the pump drawing 350 W of its nominal 500 W.
    result = allocate(2000, battery(100), [pump], SETTINGS, expected_surplus_wh=0)
    assert result.consumer_power_w["pump"] == 500
    # A pump switched off draws nothing yet: its nominal power is planned.
    off = replace(PUMP, drawing_w=0)
    assert allocate(2000, battery(50), [off], replace(SETTINGS, battery_share_when_secured_pct=0),
                    expected_surplus_wh=50000).battery_power_w == 1500
    result = allocate(2000, battery(50), [pump], replace(SETTINGS, battery_share_when_secured_pct=0),
                      expected_surplus_wh=50000)
    assert result.battery_power_w == 1650


def test_minimum_pause_keeps_consumer_off() -> None:
    paused = ConsumerRequest(
        subentry_id="rod", priority=1, control_mode=ControlMode.POWER,
        min_power_w=300, max_power_w=3000, must_stay_off=True,
    )
    result = allocate(3000, battery(100), [paused], SETTINGS, expected_surplus_wh=0)
    assert result.consumer_power_w["rod"] == 0


def test_deficit_is_covered_by_battery() -> None:
    result = allocate(-1500, battery(50), [], SETTINGS, expected_surplus_wh=None)
    assert result.strategy is Strategy.SELF_CONSUMPTION
    assert result.battery_power_w == -1500


def test_forced_consumers_give_way_to_the_peak_limit() -> None:
    settings = AllocationSettings(**{**SETTINGS.__dict__, "peak_shaving": True, "peak_shaving_grid_limit_w": 2000})
    small = replace(battery(50), max_discharge_w=800)
    rod = replace(ROD, forced=True)
    # 1000 W house + 3000 W rod; the battery covers 800 W of the 2000 W above the limit.
    result = allocate(-1000, small, [rod], settings, expected_surplus_wh=None)
    assert result.consumer_power_w["rod"] == pytest.approx(1800)
    assert result.battery_power_w == pytest.approx(-800)
    # Not enough at its minimum power: an on/off consumer outside its minimum runtime switches off first.
    pump = replace(PUMP, forced=True, running=True, drawing_w=500)
    result = allocate(-2500, small, [rod, pump], settings, expected_surplus_wh=None)
    assert result.consumer_power_w["pump"] == 0
    assert result.consumer_power_w["rod"] == pytest.approx(300)
    # Within its minimum runtime it stays on.
    result = allocate(-2500, small, [rod, replace(pump, must_stay_on=True)], settings, expected_surplus_wh=None)
    assert result.consumer_power_w["pump"] == 500
    # Without peak shaving nothing gives way.
    result = allocate(-1000, small, [rod], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["rod"] == 3000


def test_peak_charge_within_the_limit() -> None:
    settings = AllocationSettings(**{**SETTINGS.__dict__, "peak_shaving": True, "peak_shaving_grid_limit_w": 2000})
    result = allocate(-500, battery(15), [], settings, expected_surplus_wh=None, peak_charge_w=3000)
    assert result.strategy is Strategy.PEAK_CHARGE
    # 500 W house: 1500 W left below the limit.
    assert result.battery_power_w == pytest.approx(1500)
    # Below this month's peak of 1200 W: only 700 W, the peak does not rise.
    below = allocate(
        -500, battery(15), [], settings, expected_surplus_wh=None, peak_charge_w=3000, peak_charge_limit_w=1200
    )
    assert below.battery_power_w == pytest.approx(700)
    # A larger charge at low prices keeps its own limit.
    priced = allocate(
        -500, battery(15), [], settings, expected_surplus_wh=None, peak_charge_w=1000, grid_charge_w=3000,
        peak_charge_limit_w=1200,
    )
    assert priced.battery_power_w == pytest.approx(1500)
    # Charging at low prices with a power price: also below this month's peak.
    cheap = allocate(-500, battery(15), [], settings, expected_surplus_wh=None, grid_charge_w=3000, grid_charge_limit_w=1200)
    assert cheap.strategy is Strategy.GRID_CHARGE
    assert cheap.battery_power_w == pytest.approx(700)
    # Protecting batteries well below their minimum is not held back.
    protect = allocate(
        -500, battery(15), [], settings, expected_surplus_wh=None, protect_charge_w=3000, grid_charge_limit_w=1200
    )
    assert protect.battery_power_w == pytest.approx(1500)


def test_peak_shaving_only_covers_import_above_limit() -> None:
    settings = AllocationSettings(**{**SETTINGS.__dict__, "peak_shaving": True})
    low = allocate(-4000, battery(15), [], settings, expected_surplus_wh=None)
    assert low.strategy is Strategy.PEAK_SHAVING
    assert low.battery_power_w == -1000
    normal = allocate(-4000, battery(50), [], settings, expected_surplus_wh=None)
    assert normal.battery_power_w == -4000


@pytest.fixture
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def _forecast(day: datetime) -> dict:
    return {day.replace(hour=h): wh for h, wh in ((10, 1000), (11, 2000), (12, 2000), (13, 0))}


def test_remaining_pv_is_pro_rata(vienna) -> None:
    day = datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone())
    now = day.replace(hour=11, minute=30)
    # half of 11:00 period + 12:00 period
    assert remaining_pv_wh(_forecast(day), now) == pytest.approx(3000)


def test_expected_surplus_subtracts_load_until_pv_ends(vienna) -> None:
    day = datetime(2026, 6, 1, tzinfo=dt_util.get_default_time_zone())
    now = day.replace(hour=11, minute=30)
    # PV ends 13:00 -> 1.5 h at 400 W = 600 Wh
    assert expected_surplus_wh(_forecast(day), now, 400) == pytest.approx(2400)
    assert expected_surplus_wh(_forecast(day), day.replace(hour=20), 400) == 0
    assert expected_surplus_wh(None, now, 400) is None


def _with(**changes) -> AllocationSettings:
    return AllocationSettings(**{**SETTINGS.__dict__, **changes})


def test_charge_keeps_grid_surplus_target() -> None:
    result = allocate(1000, battery(50), [], _with(charge_grid_target_w=100), None)
    assert result.battery_power_w == 900


def test_idle_band_between_targets() -> None:
    settings = _with(charge_grid_target_w=100, discharge_grid_target_w=-50)
    assert allocate(60, battery(50), [], settings, None).strategy is Strategy.IDLE
    assert allocate(-20, battery(50), [], settings, None).strategy is Strategy.IDLE
    assert allocate(-80, battery(50), [], settings, None).battery_power_w == -30


def test_discharge_target_with_export() -> None:
    # Keep 50 W export while discharging: cover the 400 W deficit plus 50 W.
    result = allocate(-400, battery(50), [], _with(discharge_grid_target_w=50), None)
    assert result.battery_power_w == -450


def test_discharge_target_is_capped_by_max_export() -> None:
    settings = _with(discharge_grid_target_w=500, discharge_max_grid_export_w=100)
    result = allocate(-400, battery(50), [], settings, None)
    assert result.battery_power_w == -500


def test_night_discharge_ignores_discharge_target() -> None:
    # House needs 300 W, night plan wants 600 W, export limit 200 W allows 500 W.
    result = allocate(-300, battery(80), [], SETTINGS, None, night_discharge_w=600)
    assert result.strategy is Strategy.NIGHT_DISCHARGE
    assert result.battery_power_w == -500


def test_night_discharge_covers_larger_house_load() -> None:
    result = allocate(-1500, battery(80), [], SETTINGS, None, night_discharge_w=600)
    assert result.battery_power_w == -1500


def test_night_discharge_not_during_surplus() -> None:
    result = allocate(2000, battery(80), [], SETTINGS, None, night_discharge_w=600)
    assert result.strategy is Strategy.BATTERY_PRIORITY


def test_export_limit_reduces_discharge() -> None:
    # Battery discharges 1000 W, grid exports 300 W, limit 100 W.
    assert limit_discharge_export(-1000, -1000, -300, 100) == -800
    # Within the limit nothing changes.
    assert limit_discharge_export(-1000, -1000, 200, 100) == -1000
    # Never turns a discharge into charging, charging is untouched.
    assert limit_discharge_export(-200, 0, -900, 100) == 0
    assert limit_discharge_export(500, 0, -900, 100) == 500


CAP = CapControl(limit_w=3000, margin_w=100)
SUPPORT_ROD = ConsumerRequest(
    subentry_id="rod", priority=2, control_mode=ControlMode.POWER,
    min_power_w=300, max_power_w=3000, cap_mode=CapMode.SUPPORT,
)
SUPPORT_PUMP = ConsumerRequest(
    subentry_id="pump", priority=1, control_mode=ControlMode.SWITCH, nominal_power_w=500,
    cap_mode=CapMode.SUPPORT,
)
SMALL = BatteryGroup(
    soc_pct=20, capacity_wh=10000, max_charge_w=1000, max_discharge_w=1000,
    charge_efficiency=0.95,
)


def test_feed_in_cap_batteries_first() -> None:
    # 3100 W above 2900 W: the batteries take it, the supporting rod nothing.
    result = allocate(6000, battery(20), [SUPPORT_ROD], SETTINGS, None, cap=CAP)
    assert result.strategy is Strategy.FEED_IN_CAP
    assert result.consumer_power_w["rod"] == 0
    assert result.battery_power_w == 5000


def test_feed_in_cap_planned_support_before_the_batteries() -> None:
    early = CapControl(limit_w=3000, margin_w=100, support_w=2000)
    result = allocate(6000, battery(20), [SUPPORT_ROD], SETTINGS, None, cap=early)
    assert result.consumer_power_w["rod"] == 2000
    # 1100 W above the limit plus the surplus below it (battery priority).
    assert result.battery_power_w == 4000


def test_feed_in_cap_order_after_the_batteries() -> None:
    # Everything is above the limit: batteries, supporting pump, normal rod.
    rod = replace(SUPPORT_ROD, cap_mode=CapMode.NORMAL)
    no_room = CapControl(limit_w=100, margin_w=100)
    result = allocate(2100, SMALL, [SUPPORT_PUMP, rod], SETTINGS, None, cap=no_room)
    assert result.battery_power_w == 1000
    assert result.consumer_power_w["pump"] == 500
    assert result.consumer_power_w["rod"] == 600
    never = replace(rod, cap_mode=CapMode.NEVER)
    result = allocate(2100, SMALL, [SUPPORT_PUMP, never], SETTINGS, None, cap=no_room)
    assert result.consumer_power_w["rod"] == 0


def test_feed_in_cap_holds_charging_below_the_limit() -> None:
    hold = CapControl(limit_w=3000, margin_w=100, hold_charging=True)
    pump = replace(SUPPORT_PUMP, cap_mode=CapMode.NEVER)
    result = allocate(4000, battery(20), [pump], SETTINGS, None, cap=hold)
    # Only the 1100 W above the limit are charged; the pump gets surplus below it.
    assert result.battery_power_w == 1100
    assert result.consumer_power_w["pump"] == 500


def test_feed_in_cap_supporting_consumers_get_no_normal_surplus() -> None:
    # Surplus below the limit, charge secured: the share left for consumers is exported.
    result = allocate(
        2000, battery(80), [SUPPORT_PUMP], SETTINGS, expected_surplus_wh=50000, cap=CAP
    )
    assert result.consumer_power_w["pump"] == 0
    # Without the feed-in cap the pump takes surplus as usual.
    result = allocate(2000, battery(80), [SUPPORT_PUMP], SETTINGS, expected_surplus_wh=50000)
    assert result.consumer_power_w["pump"] == 500


def test_feed_in_cap_overrides_grid_friendly_and_share() -> None:
    result = allocate(
        5000, battery(80), [], SETTINGS, expected_surplus_wh=50000, feed_in_limit_w=4000,
        cap=CAP,
    )
    # Grid friendly would not charge at all; the part above the limit is charged anyway.
    assert result.battery_power_w == pytest.approx(2100)


def test_feed_in_cap_export_before_the_peak() -> None:
    export = CapControl(limit_w=3000, margin_w=100, export_w=1500)
    result = allocate(1000, battery(80), [], SETTINGS, None, cap=export)
    assert result.strategy is Strategy.FEED_IN_CAP
    assert result.battery_power_w == -1500
    # Never above the limit.
    result = allocate(2000, battery(80), [], SETTINGS, None, cap=export)
    assert result.battery_power_w == -900


def test_feed_in_cap_export_limit() -> None:
    assert max_discharge_export_w(SETTINGS, None) == 200
    assert max_discharge_export_w(SETTINGS, CAP) == 200
    assert max_discharge_export_w(SETTINGS, CapControl(3000, export_w=500)) == 2900


def test_remaining_pv_with_half_hour_periods() -> None:
    now = datetime(2026, 6, 1, 12, 40, tzinfo=dt_util.get_default_time_zone())
    start = now.replace(hour=11, minute=0)
    # 500 Wh per half hour from 11:00 to 14:00.
    forecast = {start + timedelta(minutes=30 * i): 500.0 for i in range(6)}
    # 12:40–13:00 is a third of the hour 12:00 (1000 Wh), then 13:00–14:00.
    assert remaining_pv_wh(forecast, now) == pytest.approx(1000 / 3 + 1000)


def test_boost_before_the_batteries() -> None:
    # Below the battery priority threshold the batteries would take everything.
    boosted = replace(ROD, boost=True)
    result = allocate(2000, battery(20), [boosted], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["rod"] == 2000
    assert result.battery_power_w == 0
    result = allocate(4000, battery(20), [boosted], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["rod"] == 3000
    assert result.battery_power_w == 1000


def test_forced_without_surplus() -> None:
    forced = replace(PUMP, forced=True)
    # No surplus: the pump runs, the batteries cover it (grid target 0).
    result = allocate(0, battery(60), [forced], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["pump"] == 500
    assert result.battery_power_w == -500


def test_done_target_switches_off() -> None:
    done = replace(PUMP, must_stay_off=True)
    result = allocate(3000, battery(80), [done], SETTINGS, expected_surplus_wh=50000)
    assert result.consumer_power_w["pump"] == 0


def test_forced_from_the_batteries_only_limited() -> None:
    forced = replace(ROD, forced=True, forced_max_w=2500)
    result = allocate(0, battery(60), [forced], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["rod"] == 2500


def test_unsupported_consumer_runs_from_the_grid() -> None:
    forced = replace(PUMP, forced=True)
    # House 300 W, forced pump 500 W: the batteries only cover the house.
    result = allocate(-300, battery(60), [forced], SETTINGS, None, unsupported=frozenset({"pump"}))
    assert result.consumer_power_w["pump"] == 500
    assert result.battery_power_w == -300
    # A measured consumer SLEMS does not control: its power is in the house load.
    measured = allocate(-1300, battery(60), [], SETTINGS, None, unsupported_measured_w=1000)
    assert measured.battery_power_w == -300
    # Never below zero: the batteries do not charge from the grid for it.
    small = allocate(-200, battery(60), [], SETTINGS, None, unsupported_measured_w=1000)
    assert small.battery_power_w == 0


def test_unsupported_keeps_peak_shaving_and_night_discharge() -> None:
    settings = AllocationSettings(**{**SETTINGS.__dict__, "peak_shaving": True})
    low = allocate(-4000, battery(15), [], settings, None, unsupported_measured_w=2000)
    assert low.battery_power_w == -1000
    # Night discharge keeps its planned power; the house part shrinks.
    night = allocate(-1300, battery(80), [], SETTINGS, None, night_discharge_w=600, unsupported_measured_w=1000)
    assert night.strategy is Strategy.NIGHT_DISCHARGE
    assert night.battery_power_w == -600


def test_price_hold_leaves_the_deficit_to_the_grid() -> None:
    held = allocate(-800, battery(50), [], SETTINGS, None, discharge_limit_w=0.0)
    assert held.strategy is Strategy.PRICE_HOLD
    assert held.battery_power_w == 0
    partly = allocate(-800, battery(50), [], SETTINGS, None, discharge_limit_w=300.0)
    assert partly.battery_power_w == -300
    # With a power price not beyond this month's peak: of 3 kW the house draws 2 kW from the grid.
    capped = allocate(-3000, battery(50), [], SETTINGS, None, discharge_limit_w=0.0, grid_charge_limit_w=2000.0)
    assert capped.strategy is Strategy.PRICE_HOLD
    assert capped.battery_power_w == -1000
    # Below it the hold is as planned.
    below = allocate(-800, battery(50), [], SETTINGS, None, discharge_limit_w=0.0, grid_charge_limit_w=2000.0)
    assert below.battery_power_w == 0
    # Peak shaving at low state of charge still covers the import above its limit.
    peak = _with(peak_shaving=True)
    shaved = allocate(-4000, battery(10), [], peak, None, discharge_limit_w=0.0)
    assert shaved.strategy is Strategy.PEAK_SHAVING and shaved.battery_power_w == -1000


def test_peak_shaving_limit_holds_above_its_threshold() -> None:
    peak = _with(peak_shaving=True)
    # The price plan keeps the energy, the import above the limit still comes from the batteries.
    held = allocate(-4000, battery(60), [], peak, None, discharge_limit_w=0.0)
    assert held.strategy is Strategy.PEAK_SHAVING and held.battery_power_w == -1000
    assert allocate(-2500, battery(60), [], peak, None, discharge_limit_w=0.0).battery_power_w == 0
    # An unsupported consumer is left to the grid only up to the limit.
    unsupported = allocate(-4000, battery(60), [], peak, None, unsupported_measured_w=3500)
    assert unsupported.strategy is Strategy.PEAK_SHAVING and unsupported.battery_power_w == -1000
    night = allocate(-4000, battery(80), [], peak, None, night_discharge_w=600, unsupported_measured_w=3500)
    assert night.battery_power_w == -1000
    # Planned grid charging pauses while the house alone is above the limit.
    charging = allocate(-4000, battery(30), [], peak, None, grid_charge_w=1500.0, discharge_limit_w=0.0)
    assert charging.strategy is Strategy.PEAK_SHAVING and charging.battery_power_w == -1000


def test_grid_charge_outside_a_surplus_below_the_import_limit() -> None:
    charging = allocate(-800, battery(30), [], SETTINGS, None, grid_charge_w=1500.0)
    assert charging.strategy is Strategy.GRID_CHARGE and charging.battery_power_w == 1500
    # Peak shaving: house 800 W + charging at most up to the 2000 W limit.
    limited = allocate(-800, battery(30), [], _with(peak_shaving=True, peak_shaving_grid_limit_w=2000), None, grid_charge_w=1500.0)
    assert limited.battery_power_w == pytest.approx(1200)
    # A surplus larger than the planned charging: the normal allocation applies.
    assert allocate(2000, battery(30), [], SETTINGS, None, grid_charge_w=1500.0).strategy is not Strategy.GRID_CHARGE


def test_protection_charge_from_the_grid_within_the_peak_limit() -> None:
    charging = allocate(-800, battery(8), [], SETTINGS, None, discharge_limit_w=0.0, protect_charge_w=500.0)
    assert charging.strategy is Strategy.PROTECT_CHARGE and charging.battery_power_w == 500
    # Peak shaving: house 1800 W, only 200 W left up to the 2000 W limit.
    peak = _with(peak_shaving=True, peak_shaving_grid_limit_w=2000)
    limited = allocate(-1800, battery(8), [], peak, None, protect_charge_w=500.0)
    assert limited.strategy is Strategy.PROTECT_CHARGE
    assert limited.battery_power_w == pytest.approx(200)
    # The house above the limit: no charging from the grid.
    assert allocate(-2500, battery(8), [], peak, None, protect_charge_w=500.0).battery_power_w <= 0
    # A larger planned grid charge wins.
    assert allocate(-800, battery(8), [], SETTINGS, None, grid_charge_w=1500.0, protect_charge_w=500.0).strategy is Strategy.GRID_CHARGE
    # A surplus: the normal allocation charges the batteries.
    assert allocate(2000, battery(8), [], SETTINGS, None, protect_charge_w=500.0).strategy is not Strategy.PROTECT_CHARGE


def test_battery_export_covers_the_deficit_and_feeds_in_on_top() -> None:
    feeding = allocate(-800, battery(60), [], SETTINGS, None, battery_export_w=1500.0)
    assert feeding.strategy is Strategy.BATTERY_EXPORT
    assert feeding.battery_power_w == -2300
    assert allocate(-800, battery(60), [], SETTINGS, None, battery_export_w=6000.0).battery_power_w == -5000


def test_running_switch_consumer_is_not_pushed_off_by_a_power_controlled_one() -> None:
    rod = ConsumerRequest(
        subentry_id="rod", priority=1, control_mode=ControlMode.POWER, min_power_w=0, max_power_w=3500,
    )
    dryer = ConsumerRequest(
        subentry_id="dryer", priority=2, control_mode=ControlMode.SWITCH, nominal_power_w=300,
    )
    full = battery(100)
    # Off: the rod (higher priority) takes the whole surplus.
    result = allocate(1500, full, [rod, dryer], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["dryer"] == 0
    # Running: the dryer keeps its 300 W, the rod takes the rest.
    running = replace(dryer, running=True)
    result = allocate(1500, full, [rod, running], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["dryer"] == 300
    assert result.consumer_power_w["rod"] == pytest.approx(1200)
    # Too little surplus for the dryer itself: it goes off.
    result = allocate(200, full, [rod, running], SETTINGS, expected_surplus_wh=None)
    assert result.consumer_power_w["dryer"] == 0


def test_without_batteries_the_surplus_goes_to_the_consumers() -> None:
    result = allocate(1500, None, [ROD], SETTINGS, expected_surplus_wh=None)
    assert result.strategy is Strategy.SELF_CONSUMPTION
    assert result.consumer_power_w["rod"] == 1500
    assert result.battery_power_w == 0


def test_room_kept_and_grid_charging_in_a_surplus() -> None:
    # Room kept: the battery takes at most 300 W of the 2 kW surplus.
    capped = allocate(2000, battery(50), [], SETTINGS, None, charge_cap_w=300.0)
    assert capped.battery_power_w == 300 and capped.strategy is Strategy.PRICE_ROOM
    # Negative import price: 800 W surplus plus import, at most 1000 W import.
    charged = allocate(800, battery(50), [], SETTINGS, None, grid_charge_w=4000.0, grid_import_limit_w=1000.0)
    assert charged.strategy is Strategy.GRID_CHARGE
    assert charged.battery_power_w == pytest.approx(1800)


def test_feed_in_cap_charges_above_the_limit_where_room_is_kept() -> None:
    # Room kept with 0 W: the 2100 W above 2900 W would be curtailed otherwise.
    kept = allocate(5000, battery(50), [], SETTINGS, None, cap=CAP, charge_cap_w=0.0)
    assert kept.strategy is Strategy.FEED_IN_CAP
    assert kept.battery_power_w == pytest.approx(2100)
    assert kept.cap_excess_w == 0
    # The charging counts against the room: 2500 W kept, 400 W of it left below the limit.
    some = allocate(5000, battery(50), [], SETTINGS, None, cap=CAP, charge_cap_w=2500.0)
    assert some.battery_power_w == pytest.approx(2500)
    # More room than the part above the limit: as before.
    small = allocate(3000, battery(50), [], SETTINGS, None, cap=CAP, charge_cap_w=1000.0)
    assert small.battery_power_w == pytest.approx(1000)


def test_release_is_planned_like_a_switch() -> None:
    release = ConsumerRequest(
        subentry_id="boiler", priority=1, control_mode=ControlMode.RELEASE, nominal_power_w=1500,
    )
    result = allocate(2000, battery(100), [release], SETTINGS, expected_surplus_wh=0)
    assert result.consumer_power_w["boiler"] == 1500
    result = allocate(1000, battery(100), [release], SETTINGS, expected_surplus_wh=0)
    assert result.consumer_power_w["boiler"] == 0


def test_the_rest_towards_zero_is_dropped_within_the_deadband() -> None:
    # Half the way to the target with every cycle.
    assert damped_battery_power(1000, 400, 0.5, 25) == 700
    assert damped_battery_power(0, 469, 0.5, 25) == 234.5
    # After a protection charge the command went 58 -> 29 W and then only with
    # each keep-alive on to 14, 7, 4, 2, 1 W: a step below the deadband is
    # not written.
    assert damped_battery_power(0, 58, 0.5, 25) == 29
    assert damped_battery_power(0, 29, 0.5, 25) == 0
    assert damped_battery_power(0, -40, 0.5, 25) == 0
    # A small target other than 0 W is approached as before.
    assert damped_battery_power(10, 30, 0.5, 25) == 20


def test_charging_stays_within_the_surplus_at_the_meter() -> None:
    # After a restart a heat pump drawing 2390 W counted as off: the
    # allocation gave its power to the batteries, while without the batteries
    # the meter showed 530 W import. Nothing to charge from.
    assert limit_charge_to_surplus(1790, -530, 40) == 0
    # Once it really stops, the surplus is there and the batteries take it.
    assert limit_charge_to_surplus(1790, 1860, 40) == 1790
    # A part of it: what is left after the charge target.
    assert limit_charge_to_surplus(1790, 1000, 40) == 960
    # Discharging is not limited.
    assert limit_charge_to_surplus(-800, -530, 40) == -800
