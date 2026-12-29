"""Tests for the daily targets of consumers."""

from datetime import datetime, time, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.const import TargetSensor, TargetSource, TargetType
from custom_components.slems.consumer_targets import (
    VEHICLE_CHARGE_EFFICIENCY,
    TargetMode,
    TargetProgress,
    TargetSettings,
    energy_to_target,
    next_period_energy,
    evaluate,
    forced_load,
    limit_shortfall_wh,
    period_end,
    start_below_limit,
    surplus_demand,
    window_opens,
)


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def local(hour: int, minute: int = 0, day: int = 1) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def state(settings, progress, now, **changes):
    values = {
        "power_w": 300.0,
        "temperature_c": None,
        "wh_per_k": None,
        "expected_surplus_wh": 10000.0,
        "battery_need_wh": 0.0,
        "battery_can_supply": True,
    }
    values.update(changes)
    return evaluate(settings, progress, now, **values)


def test_period_from_deadline_to_deadline() -> None:
    assert period_end(local(10), time(22, 0)) == local(22)
    assert period_end(local(23), time(22, 0)) == local(22, day=2)
    # Across midnight: until 06:00 the next morning.
    assert period_end(local(20), time(6, 0)) == local(6, day=2)


def test_changed_deadline_is_taken_over_also_while_declined() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=1.0, deadline=time(22, 0))
    progress = TargetProgress()
    progress.update(0.0, local(10), settings, 0.0, False)
    assert progress.end == local(22)
    # Moved to 06:00 while the storage is satisfied (declines): the period ends then.
    later = TargetSettings(type=TargetType.RUNTIME, hours=1.0, deadline=time(6, 0))
    progress.update(60.0, local(10, 1), later, 0.0, False, declined=True)
    assert progress.end == local(6, day=2)


def test_counting_and_rollover() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=1.0)
    progress = TargetProgress()
    t = 0.0
    moment = local(20)
    # 1.5 h: first hour running at 300 W, then off.
    for step in range(0, 5400, 60):
        power = 300.0 if step < 3600 else 0.0
        assert progress.update(t, moment, settings, power, commanded_on=step < 3600) is None
        t += 60
        moment += timedelta(seconds=60)
    assert progress.runtime_s == pytest.approx(3600)
    assert progress.enabled_s == pytest.approx(3600)
    assert progress.energy_wh == pytest.approx(300)
    # The deadline passes: the period ends met and counting starts again.
    moment = local(22, 1)
    assert progress.update(t, moment, settings, 0.0, False) == "met"
    assert progress.runtime_s == 0 and progress.end == local(22, day=2)
    # Stored and restored.
    assert TargetProgress.from_dict(progress.as_dict()).end == progress.end


def test_latest_start_and_sources() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=2.0, deadline=time(22, 0))
    progress = TargetProgress(end=local(22))
    # 2 h missing: latest start 22:00 − 2.4 h − 10 min = 19:26.
    early = state(settings, progress, local(19))
    assert early.mode is TargetMode.SURPLUS
    assert early.latest_start == local(19, 26)
    # Only surplus: never forced.
    assert state(settings, progress, local(20)).mode is TargetMode.SURPLUS
    settings.source = TargetSource.BATTERY
    assert state(settings, progress, local(20)).mode is TargetMode.FORCED
    # Batteries empty: not forced with "battery", forced with "grid".
    assert state(settings, progress, local(20), battery_can_supply=False).mode is TargetMode.SURPLUS
    settings.source = TargetSource.GRID
    assert state(settings, progress, local(20), battery_can_supply=False).mode is TargetMode.FORCED
    # Met: off until the next period.
    progress.runtime_s = 7200
    assert state(settings, progress, local(20)).mode is TargetMode.DONE


def test_priority_only_when_short() -> None:
    settings = TargetSettings(type=TargetType.ENERGY, energy_kwh=3.0, priority=True)
    progress = TargetProgress(end=local(22))
    # 3 kWh missing plus 5 kWh for the batteries.
    plenty = state(settings, progress, local(10), expected_surplus_wh=12000, battery_need_wh=5000)
    assert plenty.mode is TargetMode.SURPLUS
    short = state(settings, progress, local(10), expected_surplus_wh=6000, battery_need_wh=5000)
    assert short.mode is TargetMode.BOOST
    settings.priority = False
    assert state(settings, progress, local(10), expected_surplus_wh=6000, battery_need_wh=5000).mode is TargetMode.SURPLUS


def test_temperature_target() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55,
        deadline=time(18, 0), source=TargetSource.GRID,
    )
    progress = TargetProgress(end=local(18))
    # Below the minimum: priority over the batteries, forced from the latest start.
    # 10 K × 150 Wh/K at 3000 W = 30 min × 1.2 = 36 min, minus 10 min: 17:14.
    below = state(settings, progress, local(12), temperature_c=30, wh_per_k=150, power_w=3000)
    assert below.mode is TargetMode.BOOST
    assert below.latest_start == local(17, 14)
    assert state(settings, progress, local(17, 20), temperature_c=30, wh_per_k=150, power_w=3000).mode is TargetMode.FORCED
    # Without a learned energy per kelvin: 2 h before the deadline.
    assert state(settings, progress, local(12), temperature_c=30).latest_start == local(15, 50)
    # Between minimum and target: surplus only; at the target: done.
    assert state(settings, progress, local(12), temperature_c=45).mode is TargetMode.SURPLUS
    assert state(settings, progress, local(12), temperature_c=55).mode is TargetMode.DONE
    progress.mark_done(55)
    assert state(settings, progress, local(12), temperature_c=50).mode is TargetMode.DONE
    # A higher target temperature set later in the period: not reached yet.
    settings.target_temp_c = 60
    assert state(settings, progress, local(12), temperature_c=50).mode is TargetMode.SURPLUS
    # Lower again: still reached.
    settings.target_temp_c = 52
    assert state(settings, progress, local(12), temperature_c=50).mode is TargetMode.DONE


def test_below_the_minimum_the_target_is_open_again() -> None:
    settings = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55)
    progress = TargetProgress(end=local(18))
    progress.track_temperature(settings, 55)
    assert progress.done and progress.min_reached
    # Cooling a little: still reached, nothing needed.
    progress.track_temperature(settings, 50)
    assert state(settings, progress, local(12), temperature_c=50).mode is TargetMode.DONE
    assert energy_to_target(settings, progress, power_w=3000, temperature_c=50, wh_per_k=200) == 0
    # Hot water drawn: below the minimum it heats with priority, and the target is open again.
    below = state(settings, progress, local(12), temperature_c=28, wh_per_k=200, power_w=3000)
    assert below.mode is TargetMode.BOOST
    progress.track_temperature(settings, 28)
    assert not progress.done and progress.min_reached
    assert energy_to_target(settings, progress, power_w=3000, temperature_c=28, wh_per_k=200) == 5400
    # Above the minimum again: the surplus fills it up to the target.
    assert state(settings, progress, local(12), temperature_c=41).mode is TargetMode.SURPLUS


def test_another_sensor_starts_open() -> None:
    settings = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55)
    progress = TargetProgress(end=local(18))
    progress.use_sensor(settings.sensor)
    progress.mark_done(55)
    progress.min_reached = True
    assert progress.done_for(settings)
    other = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55, sensor=TargetSensor.SECOND
    )
    # Not reached for the new choice right away, and the flags are reset with the next poll.
    assert not progress.done_for(other)
    progress.use_sensor(other.sensor)
    assert not progress.done and not progress.min_reached
    assert TargetProgress.from_dict(progress.as_dict()).temperature_sensor == "second"


def test_temperature_target_waits_after_the_deadline_until_midnight() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55,
        deadline=time(16, 0), source=TargetSource.GRID,
    )
    # After 16:00 the period runs until 16:00 tomorrow, but starts at midnight.
    progress = TargetProgress(end=local(16, day=2))
    evening = state(settings, progress, local(17), temperature_c=30)
    assert evening.mode is TargetMode.WAITING
    assert state(settings, progress, local(1, day=2), temperature_c=30).mode is TargetMode.BOOST
    assert state(settings, progress, local(1, day=2), temperature_c=45).mode is TargetMode.SURPLUS
    # Deadline at midnight: the whole day.
    settings.deadline = time(0, 0)
    whole_day = TargetProgress(end=local(0, day=2))
    assert state(settings, whole_day, local(23), temperature_c=45).mode is TargetMode.SURPLUS



def test_safety_net_after_the_deadline() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55,
        deadline=time(16, 0), source=TargetSource.GRID, min_again_h=3,
    )
    progress = TargetProgress(end=local(16, day=2))
    # Above the minimum after the deadline: nothing, it waits as before.
    assert not progress.track_net(settings, 45, local(19))
    assert progress.net_until is None
    assert state(settings, progress, local(19), temperature_c=45).mode is TargetMode.WAITING
    # Below the minimum at 20:00: the minimum again by 23:00, fixed.
    assert not progress.track_net(settings, 35, local(20))
    assert (progress.net_since, progress.net_until) == (local(20), local(23))
    progress.track_net(settings, 34, local(21))
    assert progress.net_until == local(23)
    # 5 K × 200 Wh/K at 2000 W = 30 min × 1.2 = 36 min, minus 10 min: 22:14.
    evening = state(settings, progress, local(20, 30), temperature_c=35, wh_per_k=200, power_w=2000)
    assert evening.mode is TargetMode.BOOST
    assert (evening.latest_start, evening.end, evening.net_since) == (local(22, 14), local(23), local(20))
    assert state(settings, progress, local(22, 20), temperature_c=35, wh_per_k=200, power_w=2000).mode is TargetMode.FORCED
    # Its forced run is planned, its rest from the surplus from now on.
    assert forced_load(settings, evening, local(20, 30), power_w=2000, wh_per_k=200) == {local(22): 1000.0}
    demand = surplus_demand(settings, evening, local(20, 30), energy_wh=4000, forced_wh=1000, power_w=2000)
    assert (demand.start, demand.end, demand.energy_wh) == (local(20, 30), local(23), 3000)
    # Missed at 23:00: notified once, it stays forced until the minimum.
    assert progress.track_net(settings, 38, local(23))
    assert not progress.track_net(settings, 38, local(23, 5))
    assert state(settings, progress, local(23, 5), temperature_c=38).mode is TargetMode.FORCED
    # The minimum reached: over, waiting again.
    assert not progress.track_net(settings, 40, local(23, 30))
    assert progress.net_until is None and not progress.net_missed
    assert state(settings, progress, local(23, 30), temperature_c=40).mode is TargetMode.WAITING


def test_safety_net_within_the_period() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55,
        deadline=time(16, 0), source=TargetSource.GRID, min_again_h=3,
    )
    progress = TargetProgress(end=local(16))
    # The deadline within 3 h: the target itself covers it.
    progress.track_net(settings, 35, local(14))
    assert progress.net_until is None
    # Showering at 7:00: the minimum by 10:00, not only by the deadline.
    progress.track_net(settings, 35, local(7))
    assert progress.net_until == local(10)
    assert state(settings, progress, local(9), temperature_c=35).mode is TargetMode.FORCED
    # The daily target itself is not affected by it.
    progress.track_temperature(settings, 35)
    assert not progress.min_reached


def test_safety_net_across_midnight_and_before_the_earliest_start() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55, deadline=time(16, 0),
        source=TargetSource.GRID, earliest_enabled=True, earliest=time(11, 0), min_again_h=3,
    )
    progress = TargetProgress(end=local(16, day=2))
    progress.track_net(settings, 35, local(22, 30))
    assert progress.net_until == local(1, 30, day=2)
    # It goes on past midnight, before the earliest start.
    assert state(settings, progress, local(0, 30, day=2), temperature_c=35).end == local(1, 30, day=2)
    # Its release window is not bound to the earliest start.
    settings.release_window_min, settings.window_before_forced = 60, True
    assert window_opens(settings, local(23, 20), local(1, 30, day=2), net_since=local(22, 30)) == local(22, 30)
    assert window_opens(settings, local(23, 50), local(1, 30, day=2), net_since=local(22, 30)) == local(22, 50)
    assert state(settings, progress, local(22, 30), temperature_c=35).mode is TargetMode.WINDOW
    # Below the minimum before the earliest start, the deadline within the
    # hours set: the target itself covers it, it waits for its earliest start.
    settings.min_again_h, settings.force_to_target = 12, True
    progress = TargetProgress(end=local(16))
    progress.track_net(settings, 35, local(9, 50))
    assert progress.net_until is None
    waiting = state(settings, progress, local(9, 50), temperature_c=35)
    assert (waiting.mode, waiting.net_since) == (TargetMode.WAITING, None)
    taken_over = state(settings, progress, local(11), temperature_c=35)
    assert (taken_over.end, taken_over.net_since, taken_over.to_target) == (local(16), None, True)
    # A replacement target from the night ends once the deadline is within reach.
    progress.net_since, progress.net_until = local(5), local(17)
    progress.track_net(settings, 35, local(5, 30))
    assert progress.net_until is None



def test_safety_net_off_and_stored() -> None:
    settings = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40, deadline=time(16, 0))
    progress = TargetProgress(end=local(16, day=2))
    # Off (0 h): as before.
    progress.track_net(settings, 30, local(20))
    assert progress.net_until is None
    assert state(settings, progress, local(20), temperature_c=30).mode is TargetMode.WAITING
    # Only surplus: from the surplus with priority, never forced.
    settings.min_again_h = 2
    progress.track_net(settings, 30, local(20))
    assert state(settings, progress, local(21, 55), temperature_c=30).mode is TargetMode.BOOST
    # A missing temperature keeps it; switched off ends it.
    progress.track_net(settings, None, local(20, 5))
    assert progress.net_until == local(22)
    progress.update(0.0, local(20, 6), settings, 0.0, False, blocked=True)
    progress.update(60.0, local(20, 7), settings, 0.0, False, controlled=False)
    stored = TargetProgress.from_dict(progress.as_dict())
    assert (stored.net_since, stored.net_until, stored.net_blocked_s, stored.net_uncontrolled) == (
        local(20), local(22), 60.0, True
    )
    settings.min_again_h = 0
    stored.track_net(settings, 30, local(20, 10))
    assert stored.net_until is None and stored.net_blocked_s == 0


def test_temperature_target_with_an_earliest_start() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55, deadline=time(16, 0),
        source=TargetSource.GRID, earliest_enabled=True, earliest=time(11, 0),
    )
    progress = TargetProgress(end=local(16))
    # Before 11:00 it waits, also below the minimum.
    assert state(settings, progress, local(8), temperature_c=30).mode is TargetMode.WAITING
    assert state(settings, progress, local(12), temperature_c=30).mode is TargetMode.BOOST
    # Without the energy per kelvin 2 h before the deadline, never before the earliest start.
    late = TargetSettings(**{**settings.__dict__, "deadline": time(12, 0)})
    target = state(late, TargetProgress(end=local(12)), local(11, 30), temperature_c=30)
    assert target.latest_start == local(11)
    assert target.mode is TargetMode.FORCED



def test_release_window_before_the_forced_run() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=48, deadline=time(15, 30),
        source=TargetSource.BATTERY, release_window_min=120,
    )
    progress = TargetProgress(end=local(15, 30))
    # Without the energy per kelvin: latest start 15:30 − 2 h − 10 min = 13:20.
    assert state(settings, progress, local(12), temperature_c=30).mode is TargetMode.BOOST
    settings.window_before_forced = True
    # From 13:20 − 2 h on released, not forced; forced from 13:20.
    assert window_opens(settings, local(13, 20), local(15, 30)) == local(11, 20)
    # Not before the earliest start.
    later = TargetSettings(**{**vars(settings), "earliest_enabled": True, "earliest": time(12, 0)})
    assert window_opens(later, local(13, 20), local(15, 30)) == local(12)
    assert state(settings, progress, local(11), temperature_c=30).mode is TargetMode.BOOST
    assert state(settings, progress, local(12), temperature_c=30).mode is TargetMode.WINDOW
    assert state(settings, progress, local(13, 30), temperature_c=30).mode is TargetMode.FORCED
    # Above the minimum nothing is forced, so there is no window either.
    assert state(settings, progress, local(12), temperature_c=42).mode is TargetMode.SURPLUS
    # Batteries empty with the source "battery": no forced run, no window.
    assert state(settings, progress, local(12), temperature_c=30, battery_can_supply=False).mode is TargetMode.BOOST
    # Only surplus: no forced run, no window.
    settings.source = TargetSource.SURPLUS
    assert window_opens(settings, local(13, 20), local(15, 30)) is None
    assert state(settings, progress, local(12), temperature_c=30).mode is TargetMode.BOOST
    # Runtime target: the window before its latest start (19:26).
    runtime = TargetSettings(
        type=TargetType.RUNTIME, hours=2.0, deadline=time(22, 0), source=TargetSource.GRID,
        release_window_min=60, window_before_forced=True,
    )
    assert state(runtime, TargetProgress(end=local(22)), local(18)).mode is TargetMode.SURPLUS
    assert state(runtime, TargetProgress(end=local(22)), local(18, 30)).mode is TargetMode.WINDOW
    assert state(runtime, TargetProgress(end=local(22)), local(19, 30)).mode is TargetMode.FORCED


def test_temperature_target_with_the_forecast_cooling() -> None:
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=48, deadline=time(15, 30),
        source=TargetSource.BATTERY, earliest_enabled=True, earliest=time(11, 0),
    )
    progress = TargetProgress(end=local(15, 30))
    # 45 °C now, 37 °C forecast at 15:30: 3 K missing, 100 Wh/K at 2500 W:
    # 7.2 min × 1.2 → latest start 15:30 − 8.64 min − 10 min.
    early = state(settings, progress, local(8), temperature_c=45, temperature_at_end_c=37, wh_per_k=100, power_w=2500)
    assert early.mode is TargetMode.WAITING
    assert early.missing == 3
    assert early.latest_start == local(15, 30) - timedelta(minutes=18.64)
    noon = state(settings, progress, local(12), temperature_c=45, temperature_at_end_c=37, wh_per_k=100, power_w=2500)
    assert noon.mode is TargetMode.SURPLUS
    late = state(settings, progress, local(15, 15), temperature_c=41, temperature_at_end_c=37, wh_per_k=100, power_w=2500)
    assert late.mode is TargetMode.FORCED
    # Stays above the minimum until the deadline: nothing forced, no latest start.
    warm = state(settings, progress, local(8), temperature_c=45, temperature_at_end_c=42)
    assert warm.mode is TargetMode.WAITING and warm.latest_start is None
    assert state(settings, progress, local(12), temperature_c=45, temperature_at_end_c=42).mode is TargetMode.SURPLUS
    # Reached the target, but it cools below the minimum: done until the forced run.
    full = state(settings, progress, local(12), temperature_c=49, temperature_at_end_c=38)
    assert full.mode is TargetMode.DONE and full.latest_start is not None
    assert forced_load(settings, full, local(12), power_w=2500, wh_per_k=100)


def test_forced_load_for_the_planning() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=2.0, source=TargetSource.BATTERY)
    progress = TargetProgress(end=local(22))
    now = local(12)
    target = state(settings, progress, now)
    # 2 h at 300 W from the latest start 19:26 until 22:00.
    load = forced_load(settings, target, now, power_w=300, wh_per_k=None)
    assert load[local(19)] == pytest.approx(300 * 34 / 60)
    assert load[local(20)] == pytest.approx(300)
    assert sum(load.values()) == pytest.approx(600)
    # Only surplus: nothing is planned.
    settings.source = TargetSource.SURPLUS
    assert forced_load(settings, state(settings, progress, now), now, power_w=300, wh_per_k=None) == {}
    # Temperature: missing kelvin × Wh/K, from the latest start.
    temperature = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55,
                                 deadline=time(18, 0), source=TargetSource.GRID)
    progress = TargetProgress(end=local(18))
    below = state(temperature, progress, now, temperature_c=30, wh_per_k=150, power_w=3000)
    load = forced_load(temperature, below, now, power_w=3000, wh_per_k=150)
    assert sum(load.values()) == pytest.approx(1500)
    assert min(load) == local(17)


def test_temperature_of_the_chosen_sensor() -> None:
    from custom_components.slems.const import TargetSensor
    from custom_components.slems.consumer_targets import target_temperature

    settings = TargetSettings(type=TargetType.TEMPERATURE)
    readings = (60.0, 42.0)  # at the heating rod, higher up
    assert target_temperature(settings, 51.0, readings) == 51.0
    settings.sensor = TargetSensor.FIRST
    assert target_temperature(settings, 51.0, readings) == 60.0
    settings.sensor = TargetSensor.SECOND
    assert target_temperature(settings, 51.0, readings) == 42.0
    # Only one sensor configured: the mean is that sensor.
    assert target_temperature(settings, 55.0, (55.0,)) == 55.0



def test_earliest_start() -> None:
    settings = TargetSettings(
        type=TargetType.ENABLED, hours=2.0, deadline=time(22, 0), source=TargetSource.GRID,
        earliest_enabled=True, earliest=time(10, 0),
    )
    progress = TargetProgress(end=local(22))
    # Before 10:00: off, also with surplus.
    assert state(settings, progress, local(9)).mode is TargetMode.WAITING
    assert state(settings, progress, local(11)).mode is TargetMode.SURPLUS
    # Deadline across midnight: the window starts the evening before.
    overnight = TargetSettings(
        type=TargetType.RUNTIME, hours=1.0, deadline=time(6, 0),
        earliest_enabled=True, earliest=time(20, 0),
    )
    night = TargetProgress(end=local(6, day=2))
    assert state(overnight, night, local(19)).mode is TargetMode.WAITING
    assert state(overnight, night, local(23)).mode is TargetMode.SURPLUS
    # The latest start is never before the earliest one.
    short = TargetSettings(
        type=TargetType.RUNTIME, hours=10.0, deadline=time(22, 0), source=TargetSource.GRID,
        earliest_enabled=True, earliest=time(16, 0),
    )
    late = state(short, TargetProgress(end=local(22)), local(16, 5))
    assert late.latest_start == local(16) and late.mode is TargetMode.FORCED
    # Switched off: no restriction.
    settings.earliest_enabled = False
    assert state(settings, progress, local(9)).mode is TargetMode.SURPLUS


def test_next_period_energy() -> None:
    def next_energy(settings, forecast_c=None, wh_per_k=None, estimate_wh=None):
        return next_period_energy(settings, power_w=2000, forecast_c=forecast_c, wh_per_k=wh_per_k, estimate_wh=estimate_wh)

    assert next_energy(TargetSettings(type=TargetType.RUNTIME, hours=2.0)) == 4000
    assert next_energy(TargetSettings(type=TargetType.ENABLED, hours=1.0)) == 2000
    assert next_energy(TargetSettings(type=TargetType.ENERGY, energy_kwh=3.0)) == 3000
    assert next_energy(TargetSettings(type=TargetType.SOC)) is None
    temperature = TargetSettings(type=TargetType.TEMPERATURE, target_temp_c=50.0)
    # From the forecast at that deadline, at least the daily energy of the last days.
    assert next_energy(temperature, forecast_c=40.0, wh_per_k=100.0) == 1000
    assert next_energy(temperature, forecast_c=40.0, wh_per_k=100.0, estimate_wh=1500.0) == 1500
    assert next_energy(temperature, forecast_c=55.0, wh_per_k=100.0) == 0
    # Not learned yet.
    assert next_energy(temperature) is None
    assert next_energy(temperature, estimate_wh=800.0) == 800


def test_energy_to_target() -> None:
    runtime = TargetSettings(type=TargetType.RUNTIME, hours=2.0)
    progress = TargetProgress(end=local(22), runtime_s=1800)
    assert energy_to_target(runtime, progress, power_w=2000, temperature_c=None, wh_per_k=None) == 3000
    energy = TargetSettings(type=TargetType.ENERGY, energy_kwh=3.0)
    assert energy_to_target(
        energy, TargetProgress(end=local(22), energy_wh=1000), power_w=0, temperature_c=None, wh_per_k=None
    ) == 2000
    temperature = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40, target_temp_c=55)
    progress = TargetProgress(end=local(18))
    # Up to the target temperature with the learned energy per kelvin.
    assert energy_to_target(temperature, progress, power_w=2000, temperature_c=45, wh_per_k=200) == 2000
    # Not known before the energy per kelvin is learned, 0 once reached.
    assert energy_to_target(temperature, progress, power_w=2000, temperature_c=45, wh_per_k=None) is None
    done = TargetProgress(end=local(18), done=True)
    assert energy_to_target(temperature, done, power_w=2000, temperature_c=45, wh_per_k=None) == 0


def test_surplus_demand_is_what_the_forced_run_leaves() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=2.0)
    progress = TargetProgress(end=local(22))
    now = local(9)
    current = state(settings, progress, now, power_w=2000)
    demand = surplus_demand(settings, current, now, energy_wh=4000, forced_wh=0, power_w=2000)
    assert (demand.energy_wh, demand.start, demand.end) == (4000, now, local(22))
    # A forced run covering everything leaves nothing for the surplus.
    assert surplus_demand(settings, current, now, energy_wh=4000, forced_wh=4000, power_w=2000) is None
    earliest = TargetSettings(type=TargetType.RUNTIME, hours=2.0, earliest_enabled=True, earliest=time(11, 0))
    demand = surplus_demand(
        earliest, state(earliest, progress, now, power_w=2000), now, energy_wh=4000, forced_wh=0, power_w=2000
    )
    assert demand.start == local(11)


def test_missed_period_remembers_whether_slems_could_control() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=1.0)
    progress = TargetProgress()
    # Control switched off for a while in the period: missed, but not controlled.
    progress.update(0.0, local(20), settings, 0.0, False)
    progress.update(60.0, local(20, 1), settings, 0.0, False, controlled=False)
    progress.update(120.0, local(20, 2), settings, 0.0, False)
    assert progress.update(180.0, local(22, 1), settings, 0.0, False) == "missed"
    assert progress.last_controlled is False
    # The next period under control all the time: a missed target counts.
    assert progress.update(240.0, local(22, 1, day=2), settings, 0.0, False) == "missed"
    assert progress.last_controlled is True
    restored = TargetProgress.from_dict(progress.as_dict())
    assert restored.last_controlled is True and restored.uncontrolled is False


def test_blocked_time_of_the_period() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=1.0)
    progress = TargetProgress()
    t, moment = 0.0, local(20)
    # 30 minutes blocked, then free.
    for step in range(0, 3600, 60):
        progress.update(t, moment, settings, 0.0, False, blocked=step < 1800)
        t += 60
        moment += timedelta(seconds=60)
    assert progress.blocked_s == pytest.approx(1800)
    assert progress.update(t, local(22, 1), settings, 0.0, False) == "missed"
    assert progress.last_blocked_s == pytest.approx(1800) and progress.blocked_s == 0


def test_unplugged_time_of_the_period() -> None:
    settings = TargetSettings(type=TargetType.ENERGY, energy_kwh=10.0)
    progress = TargetProgress()
    t, moment = 0.0, local(20)
    # 40 minutes without a car, then plugged in.
    for step in range(0, 3600, 60):
        progress.update(t, moment, settings, 0.0, False, unplugged=step < 2400)
        t += 60
        moment += timedelta(seconds=60)
    assert progress.unplugged_s == pytest.approx(2400) and progress.blocked_s == 0
    assert TargetProgress.from_dict(progress.as_dict()).unplugged_s == pytest.approx(2400)
    assert progress.update(t, local(22, 1), settings, 0.0, False) == "missed"
    assert progress.last_unplugged_s == pytest.approx(2400) and progress.unplugged_s == 0


def test_state_of_charge_target() -> None:
    settings = TargetSettings(
        type=TargetType.SOC, target_soc_pct=80.0, deadline=time(7, 0), source=TargetSource.GRID
    )
    progress = TargetProgress(end=local(7, day=2))
    capacity = 60000.0
    # 40 % of 60 kWh with the charging losses, at 11 kW.
    missing = 0.4 * capacity / VEHICLE_CHARGE_EFFICIENCY
    evening = state(settings, progress, local(20), power_w=11000.0, soc_pct=40.0, capacity_wh=capacity)
    assert evening.mode is TargetMode.SURPLUS
    assert evening.missing == pytest.approx(missing)
    hours = missing / 11000 * 1.2
    assert evening.latest_start == local(7, day=2) - timedelta(hours=hours) - timedelta(minutes=10)
    assert state(settings, progress, local(5, day=2), power_w=11000.0, soc_pct=40.0, capacity_wh=capacity).mode is TargetMode.FORCED
    assert energy_to_target(
        settings, progress, power_w=11000.0, temperature_c=None, wh_per_k=None, soc_pct=40.0, capacity_wh=capacity
    ) == pytest.approx(missing)
    forced = forced_load(settings, evening, local(20), power_w=11000.0, wh_per_k=None)
    assert sum(forced.values()) == pytest.approx(missing)
    # Without the state of charge (or the capacity) nothing is known: from the surplus.
    unknown = state(settings, progress, local(5, day=2), power_w=11000.0, soc_pct=None, capacity_wh=capacity)
    assert unknown.mode is TargetMode.SURPLUS and unknown.latest_start is None
    assert state(settings, progress, local(5, day=2), power_w=11000.0, soc_pct=40.0).latest_start is None
    # Reached: done for the rest of the period, also when the car is used a little.
    progress.track_soc(settings, 80.5)
    assert progress.met(settings)
    assert state(settings, progress, local(6, day=2), power_w=11000.0, soc_pct=78.0, capacity_wh=capacity).mode is TargetMode.DONE
    assert energy_to_target(
        settings, progress, power_w=11000.0, temperature_c=None, wh_per_k=None, soc_pct=78.0, capacity_wh=capacity
    ) == 0.0
    assert TargetProgress.from_dict(progress.as_dict()).done_soc_pct == 80.0
    # A higher target set later in the period is open again.
    settings.target_soc_pct = 90.0
    assert not progress.met(settings)
    # A new period starts open.
    assert progress.update(0.0, local(7, 1, day=2), settings, 0.0, False) == "missed"
    assert progress.done_soc_pct is None


def test_declined_power_is_remembered_for_the_period() -> None:
    settings = TargetSettings(type=TargetType.RUNTIME, hours=1.0)
    progress = TargetProgress()
    progress.update(0.0, local(20), settings, 0.0, True)
    progress.update(60.0, local(20, 1), settings, 0.0, True, declined=True)
    assert progress.update(120.0, local(22, 1), settings, 0.0, False) == "missed"
    assert progress.last_declined is True and progress.declined is False
    assert progress.update(180.0, local(22, 1, day=2), settings, 0.0, False) == "missed"
    assert progress.last_declined is False


def _no_power_day(watch, day: int, commanded_minutes: int, power: float = 0.0) -> None:
    """One day: switched on for ``commanded_minutes`` from 10:00, polled every minute."""
    base = (day - 1) * 86400.0
    for minute in range(0, 120):
        moment = local(10, day=day) + timedelta(minutes=minute)
        watch.update(base + 36000 + minute * 60, moment, minute < commanded_minutes, power, 1800)


def test_no_power_for_three_days_although_switched_on() -> None:
    from custom_components.slems.consumer_targets import NoPowerWatch

    watch = NoPowerWatch()
    for day in (1, 2, 3):
        _no_power_day(watch, day, 60)
    assert not watch.active  # day 3 is not over yet
    # A day it was hardly switched on does not count either way.
    _no_power_day(watch, 4, 10)
    assert watch.days == 3 and watch.active and watch.since == local(0, day=1).date()
    # Drawing power again ends it at once.
    _no_power_day(watch, 5, 60, power=500.0)
    assert not watch.active and watch.days == 0
    assert NoPowerWatch.from_dict(watch.as_dict()).days == 0


def test_no_power_threshold_follows_a_short_target() -> None:
    from custom_components.slems.consumer_targets import no_power_threshold_s

    assert no_power_threshold_s(TargetSettings(type=TargetType.RUNTIME, hours=0.25), 500) == 900
    assert no_power_threshold_s(TargetSettings(type=TargetType.RUNTIME, hours=2), 500) == 1800
    assert no_power_threshold_s(TargetSettings(type=TargetType.ENERGY, energy_kwh=0.1), 1000) == 360


def test_target_window_and_fit() -> None:
    from custom_components.slems.consumer_targets import no_power_threshold_s, target_fits

    # Enabled time 3 h, only from 14:00 to 16:00: does not fit.
    settings = TargetSettings(
        type=TargetType.ENABLED, hours=3.0, deadline=time(16, 0), earliest_enabled=True, earliest=time(14, 0)
    )
    end = local(16)
    assert not target_fits(settings, end, 500)
    assert target_fits(TargetSettings(type=TargetType.ENABLED, hours=1.5, deadline=time(16, 0),
                                      earliest_enabled=True, earliest=time(14, 0)), end, 500)
    # A 20 minute window caps the time that makes a no-power day count.
    short = TargetSettings(type=TargetType.ENABLED, hours=2.0, deadline=time(16, 0),
                           earliest_enabled=True, earliest=time(15, 40))
    assert no_power_threshold_s(short, 500, end) == pytest.approx(1200)
    # Energy: 3 kWh at 1 kW need 3 h.
    energy = TargetSettings(type=TargetType.ENERGY, energy_kwh=3.0, deadline=time(16, 0),
                            earliest_enabled=True, earliest=time(14, 0))
    assert not target_fits(energy, end, 1000) and target_fits(energy, end, 2000)


def test_daily_energy_estimate_from_the_last_days() -> None:
    from custom_components.slems.consumer_targets import daily_energy_estimate

    today = local(12, day=8).date()
    hourly = {}
    # Days 1–7: 3 kWh on days 5 and 6 (in two hours each), nothing else; day 8 (today) not counted.
    for day, wh in ((5, 1500.0), (6, 1500.0), (8, 9999.0)):
        for hour in (10, 11):
            hourly[local(hour, day=day)] = wh
    assert daily_energy_estimate(hourly, today) == pytest.approx(3000)
    # One day with consumption is not enough.
    assert daily_energy_estimate({local(10, day=5): 2000.0}, today) is None
    # A vacation day is left out as long as two days are left, otherwise all count.
    hourly[local(10, day=4)] = 300.0
    assert daily_energy_estimate(hourly, today) == pytest.approx(2100)
    assert daily_energy_estimate(hourly, today, {local(10, day=4).date()}) == pytest.approx(3000)
    vacation = {local(10, day=d).date() for d in (4, 5)}
    assert daily_energy_estimate(hourly, today, vacation) == pytest.approx(2100)


def test_next_period_demand() -> None:
    from custom_components.slems.consumer_targets import next_period_demand

    end = local(16)
    temperature = TargetSettings(type=TargetType.TEMPERATURE, deadline=time(16, 0))
    # A temperature target: the daily energy of the last days, from midnight to the deadline.
    demand = next_period_demand(temperature, end, power_w=3500, estimate_wh=8000)
    assert (demand.energy_wh, demand.start, demand.end) == (8000, local(0, day=2), local(16, day=2))
    assert next_period_demand(temperature, end, power_w=3500, estimate_wh=None) is None
    # A runtime with an earliest start: hours at the power, from the earliest start.
    runtime = TargetSettings(
        type=TargetType.RUNTIME, hours=2, deadline=time(16, 0), earliest_enabled=True, earliest=time(10, 0)
    )
    demand = next_period_demand(runtime, end, power_w=300, estimate_wh=None)
    assert (demand.energy_wh, demand.start, demand.end) == (600, local(10, day=2), local(16, day=2))
    # An energy target without an earliest start: from the deadline on.
    energy = TargetSettings(type=TargetType.ENERGY, energy_kwh=3, deadline=time(16, 0))
    demand = next_period_demand(energy, end, power_w=2000, estimate_wh=None)
    assert (demand.energy_wh, demand.start, demand.end) == (3000, end, local(16, day=2))


def test_daily_demands_without_a_target() -> None:
    from custom_components.slems.consumer_targets import daily_demands

    today, tomorrow = daily_demands(5000, 2000, local(12), power_w=3000)
    assert (today.energy_wh, today.start, today.end) == (3000, local(12), local(0, day=2))
    assert (tomorrow.energy_wh, tomorrow.start, tomorrow.end) == (5000, local(0, day=2), local(0, day=3))
    # Today's share already taken: only tomorrow.
    assert [d.energy_wh for d in daily_demands(5000, 6000, local(12), power_w=3000)] == [5000]
    # Over the change from summer time (25 hours): midnight to midnight.
    _, longer = daily_demands(5000, 0, local(12, day=24), power_w=3000)
    assert (longer.start, longer.end) == (local(0, day=25), local(0, day=26))


def test_planned_surplus_window() -> None:
    from custom_components.slems.consumer_targets import plan_surplus_window

    # Forecast surplus: 1 kW at 10:00, 3 kW at 11:00 and 12:00, 2 kW at 13:00.
    surplus = {local(10): 1000.0, local(11): 3000.0, local(12): 3000.0, local(13): 2000.0}
    window = plan_surplus_window(
        surplus, local(9), local(15, 30), run=timedelta(hours=1), power_w=2800, window=timedelta(minutes=150)
    )
    # All starts in the 150 min count: the low 10:00 and 13:00 weigh least here.
    assert window == (local(10, 45), local(13, 15))
    # Kept within the bounds: from 11:30 on.
    window = plan_surplus_window(
        surplus, local(11, 30), local(15, 30), run=timedelta(hours=1), power_w=2800, window=timedelta(minutes=150)
    )
    assert window == (local(11, 30), local(14))
    # Without a window: just the run.
    assert plan_surplus_window(
        surplus, local(9), local(15, 30), run=timedelta(hours=1), power_w=2800, window=timedelta(0)
    ) == (local(11), local(12))
    # No surplus: no window.
    assert plan_surplus_window({}, local(9), local(15), run=timedelta(hours=1), power_w=2800, window=timedelta(0)) is None


def test_planned_surplus_window_stays_unless_clearly_better() -> None:
    from custom_components.slems.consumer_targets import plan_surplus_window

    surplus = {local(10): 1000.0, local(11): 3000.0, local(12): 3000.0, local(13): 2000.0}

    def plan(start: datetime, keep: datetime | None, forecast: dict = surplus) -> tuple[datetime, datetime]:
        return plan_surplus_window(
            forecast, start, local(15, 30), run=timedelta(hours=1), power_w=2800,
            window=timedelta(minutes=150), keep=keep,
        )

    assert plan(local(9), None) == (local(10, 45), local(13, 15))
    # Covered about as well: the planned one stays, also with a forecast that
    # wavers between the two.
    assert plan(local(9), local(11)) == (local(11), local(13, 30))
    wavering = {hour: watts * 1.01 for hour, watts in surplus.items()}
    assert plan(local(9), local(11), wavering) == (local(11), local(13, 30))
    # Clearly worse covered: it moves.
    assert plan(local(9), local(9)) == (local(10, 45), local(13, 15))
    # No longer possible: planned anew.
    assert plan(local(11, 30), local(10, 45)) == (local(11, 30), local(14))
    # Little surplus: a large share more is still only a few Wh, it stays.
    little = {hour: watts * 0.05 for hour, watts in surplus.items()}
    assert plan(local(9), None, little) == (local(10, 30), local(13))
    assert plan(local(9), local(9), little) == (local(9), local(11, 30))


def test_surplus_window_counts_all_starts_in_it() -> None:
    from custom_components.slems.consumer_targets import plan_surplus_window

    # Both 11:00–12:00 and 14:00–15:00 cover a run at its start; only around
    # 14:00 the surplus also lasts for later starts in the window.
    surplus = {local(11): 3000.0, local(14): 3000.0, local(15): 3000.0}
    opens, closes = plan_surplus_window(
        surplus, local(9), local(18), run=timedelta(hours=1), power_w=2800, window=timedelta(hours=2)
    )
    assert (opens, closes) == (local(14), local(16))


def test_surplus_window_prefers_the_margin_of_equally_covered_ones() -> None:
    from custom_components.slems.consumer_targets import plan_surplus_window

    surplus = {local(9): 2900.0, local(12): 6000.0}
    assert plan_surplus_window(
        surplus, local(8), local(15), run=timedelta(hours=1), power_w=2800, window=timedelta(0)
    ) == (local(12), local(13))


def test_surplus_window_counts_the_run_after_it_closes() -> None:
    from custom_components.slems.consumer_targets import plan_surplus_window

    # Surplus only until 12:00. A run that ends with the window can use it up
    # to its close; one that goes on needs the surplus for the later starts too.
    surplus = {local(10): 3000.0, local(11): 3000.0}
    plan = dict(run=timedelta(hours=2), power_w=2800, window=timedelta(hours=2))
    assert plan_surplus_window(surplus, local(9), local(15), **plan) == (local(10), local(12))
    goes_on = plan_surplus_window(surplus, local(9), local(15), runs_on=timedelta(hours=2), **plan)
    assert goes_on == (local(9), local(11))
    # A minimum runtime shorter than the run: only that far.
    assert plan_surplus_window(surplus, local(9), local(15), runs_on=timedelta(hours=1), **plan) == (local(9, 30), local(11, 30))


def test_consumption_without_the_own_charge() -> None:
    from custom_components.slems.consumer_targets import without_own_charge

    total = {local(10): 1000.0, local(11): 1500.0, local(12): 300.0}
    heat_pump = {local(10): 500.0, local(11): 1500.0}
    # 1 kWh of the 2 kWh of the day: half of each hour.
    assert without_own_charge(total, heat_pump, 1000.0) == {local(10): 750.0, local(11): 750.0, local(12): 300.0}
    # More than the heat pump forecast holds: all of it, no more.
    assert without_own_charge(total, heat_pump, 5000.0) == {local(10): 500.0, local(11): 0.0, local(12): 300.0}


WALLBOX_W = 11040.0
WALLBOX_MIN_W = 4140.0


def _night_room(room_w: float, **hours: float) -> dict[datetime, float]:
    """Import left below the limit from 18:00 to 07:00; ``h3=...`` sets an hour of the morning."""
    room = {local(hour): room_w for hour in range(18, 24)} | {local(hour, day=2): room_w for hour in range(8)}
    for name, value in hours.items():
        room[local(int(name[1:]), day=2)] = value
    return room


def _wallbox(now: datetime, **changes):
    """22 kWh until 07:00 from the grid, at a wallbox with 6 to 16 A on 3 phases."""
    settings = TargetSettings(type=TargetType.ENERGY, energy_kwh=22.0, deadline=time(7, 0), source=TargetSource.GRID)
    progress = TargetProgress(end=local(7, day=2))
    values = {"power_w": WALLBOX_W, "min_power_w": WALLBOX_MIN_W, "expected_surplus_wh": 0.0}
    return settings, state(settings, progress, now, **(values | changes))


def test_latest_start_without_a_limiting_hour_is_the_one_at_full_power() -> None:
    now = local(18)
    _, free = _wallbox(now)
    # 22 kWh at 11.04 kW × 1.2 and 10 minutes before 07:00.
    assert free.latest_start == local(7, day=2) - timedelta(hours=22000 / WALLBOX_W * 1.2, minutes=10)
    assert not free.limited
    _, roomy = _wallbox(now, room_w=_night_room(WALLBOX_W + 500))
    assert abs(roomy.latest_start - free.latest_start) < timedelta(seconds=1)
    assert not roomy.limited and roomy.short_wh == 0
    assert roomy.mode is TargetMode.SURPLUS


def test_latest_start_counts_with_the_power_below_the_import_limit() -> None:
    now = local(18)
    _, target = _wallbox(now, room_w=_night_room(5520.0))
    # 26.4 kWh (with the margin) at 5.52 kW back from 06:50: 4.6 kWh in the
    # last 50 minutes, three full hours, the rest of 5.24 kWh before 03:00.
    assert abs(target.latest_start - (local(3, day=2) - timedelta(hours=5240 / 5520))) < timedelta(seconds=1)
    assert target.limited and target.short_wh == 0
    assert target.mode is TargetMode.SURPLUS
    # From then on it is forced.
    _, forced = _wallbox(local(2, 30, day=2), room_w=_night_room(5520.0))
    assert forced.mode is TargetMode.FORCED and forced.limited


def test_hours_below_the_minimum_power_do_not_count() -> None:
    # 3 kW left from 03:00 to 05:00: less than 6 A on 3 phases, the wallbox is off then.
    _, target = _wallbox(local(18), room_w=_night_room(5520.0, h3=3000.0, h4=3000.0))
    assert abs(target.latest_start - (local(1, day=2) - timedelta(hours=5240 / 5520))) < timedelta(seconds=1)
    assert target.limited and target.short_wh == 0


def test_what_does_not_fit_below_the_limit_before_the_deadline() -> None:
    # Plugged in at 04:00: three hours at 5.52 kW are 16.56 kWh of the 22 kWh.
    now = local(4, day=2)
    _, target = _wallbox(now, room_w=_night_room(5520.0))
    assert target.short_wh == pytest.approx(22000 - 3 * 5520)
    assert target.latest_start == now
    assert target.mode is TargetMode.FORCED
    # Notified unless the batteries hold most of it: 10 % of the rest may be missing.
    assert limit_shortfall_wh(target, 0.0) == pytest.approx(5440)
    assert limit_shortfall_wh(target, 4000.0) == 0
    # Within the margin of the latest start only: nothing is short.
    start, short = start_below_limit(
        local(7, day=2), 16000.0, power_w=WALLBOX_W, min_power_w=WALLBOX_MIN_W,
        room_w=_night_room(5520.0), not_before=now,
    )
    assert (start, short) == (now, 0.0)


def test_the_import_limit_only_counts_for_energy_from_the_grid() -> None:
    now = local(18)
    room = _night_room(5520.0)
    # From the batteries the import does not rise.
    settings = TargetSettings(type=TargetType.ENERGY, energy_kwh=22.0, deadline=time(7, 0), source=TargetSource.BATTERY)
    progress = TargetProgress(end=local(7, day=2))
    battery = state(settings, progress, now, power_w=WALLBOX_W, min_power_w=WALLBOX_MIN_W, room_w=room)
    assert not battery.limited and battery.short_wh == 0
    # A runtime counts the time the consumer draws power, also with less of it.
    runtime = TargetSettings(type=TargetType.RUNTIME, hours=2.0, deadline=time(7, 0), source=TargetSource.GRID)
    timed = state(runtime, progress, now, power_w=WALLBOX_W, min_power_w=WALLBOX_MIN_W, room_w=room)
    assert not timed.limited
    assert timed.latest_start == local(7, day=2) - timedelta(hours=2.4, minutes=10)


def test_forced_load_of_a_run_below_the_import_limit() -> None:
    now = local(18)
    room = _night_room(5520.0, h3=3000.0)
    settings, target = _wallbox(now, room_w=room)
    load = forced_load(
        settings, target, now, power_w=WALLBOX_W, wh_per_k=None, room_w=room, min_power_w=WALLBOX_MIN_W
    )
    assert sum(load.values()) == pytest.approx(22000)
    assert max(load.values()) == pytest.approx(5520)
    # Nothing in the hour below the minimum power.
    assert load[local(3, day=2)] == 0
    # Not limited: at full power, whatever the room says.
    _, free = _wallbox(now)
    full = forced_load(
        settings, free, now, power_w=WALLBOX_W, wh_per_k=None, room_w=room, min_power_w=WALLBOX_MIN_W
    )
    assert max(full.values()) == pytest.approx(WALLBOX_W)


def test_charge_target_of_a_released_storage() -> None:
    from custom_components.slems.consumer_targets import TargetState, charge_target_c

    settings = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40.0, target_temp_c=48.0)
    # From the surplus up to the target temperature.
    for mode in (TargetMode.SURPLUS, TargetMode.PLANNED, TargetMode.BOOST, TargetMode.DONE):
        assert charge_target_c(settings, TargetState(mode), 1.2) == 48.0
    # For the minimum: plus the cooling until the deadline, up by 0.5 K.
    for mode in (TargetMode.FORCED, TargetMode.WINDOW):
        assert charge_target_c(settings, TargetState(mode), 1.2) == 41.5
    forced = TargetState(TargetMode.FORCED)
    assert charge_target_c(settings, forced, 0.1) == 40.5
    # A float just above a step adds no step.
    assert charge_target_c(settings, forced, 0.1 + 0.2 + 0.7) == 41.0
    # Not learned yet: 1 K.
    assert charge_target_c(settings, forced, None) == 41.0
    # Warming up (a negative drop) lowers nothing.
    assert charge_target_c(settings, forced, -0.4) == 40.0
    # At most the target temperature, at least the minimum.
    assert charge_target_c(settings, forced, 12.0) == 48.0
    odd = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=50.0, target_temp_c=48.0)
    assert charge_target_c(odd, forced, 1.2) == 50.0
    # Safety net: it ends at the minimum, no reserve.
    net = TargetState(TargetMode.FORCED, net_since=local(20))
    assert charge_target_c(settings, net, 5.0) == 40.0
    assert charge_target_c(settings, TargetState(TargetMode.BOOST, net_since=local(20)), 5.0) == 40.0
    # Without a temperature target or its state: unknown.
    assert charge_target_c(settings, None, 1.2) is None
    runtime = TargetSettings(type=TargetType.RUNTIME, hours=2.0)
    assert charge_target_c(runtime, forced, 1.2) is None


def test_charge_target_counts_the_learned_cooling_until_the_deadline() -> None:
    from types import SimpleNamespace

    from custom_components.slems.consumer_targets import TargetState
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.learning import CoolingLearner

    cooling = CoolingLearner(drops={hour: [0.5, 0.5, 0.5] for hour in range(24)})
    settings = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40.0, target_temp_c=48.0)
    coordinator = SimpleNamespace(
        consumer_released=lambda subentry_id: released,
        consumer_targets={"boiler": settings},
        target_states={"boiler": TargetState(TargetMode.WINDOW, end=local(15, 30))},
        cooling_learners={"boiler": cooling},
        consumers=[SimpleNamespace(subentry_id="boiler", switch_diff_k=6.0)],
        _release_lowest_c={},
        data=None,
    )
    coordinator._cooling_until_end_k = lambda *args: SlemsCoordinator._cooling_until_end_k(coordinator, *args)
    released = True
    # Opened at 12:45: 2.75 h × 0.5 K/h until 15:30.
    assert SlemsCoordinator.consumer_charge_target_c(coordinator, "boiler", local(12, 45)) == 41.5
    # The reserve shrinks as the deadline comes closer.
    assert SlemsCoordinator.consumer_charge_target_c(coordinator, "boiler", local(15, 10)) == 40.5
    # Compensating the switching differential: from the lowest temperature
    # since the release opened.
    settings.compensate_switch_diff = True
    coordinator._release_lowest_c["boiler"] = 39.2
    assert SlemsCoordinator.consumer_charge_target_c(coordinator, "boiler", local(15, 10)) == 45.5
    # Not released: unknown.
    released = False
    assert SlemsCoordinator.consumer_charge_target_c(coordinator, "boiler", local(12, 45)) is None


def test_charge_target_compensates_the_switching_differential() -> None:
    from custom_components.slems.consumer_targets import TargetState, charge_starts, charge_target_c

    settings = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40.0, target_temp_c=48.0)
    forced = TargetState(TargetMode.FORCED)
    net = TargetState(TargetMode.FORCED, net_since=local(20))
    surplus = TargetState(TargetMode.SURPLUS)
    # Not compensated: the charge target as without a differential.
    assert charge_target_c(settings, forced, 1.2, switch_diff_k=6.0, lowest_c=39.0) == 41.5
    # The heat pump starts only the differential below the charge target.
    assert not charge_starts(settings, forced, 39.0, 1.2, 6.0)
    assert charge_starts(settings, forced, 35.5, 1.2, 6.0)
    assert not charge_starts(settings, net, 34.5, None, 6.0)
    assert charge_starts(settings, net, 34.0, None, 6.0)
    # A release still open while the target waits for its period: the minimum.
    assert charge_target_c(settings, TargetState(TargetMode.WAITING), 1.2) == 40.0
    # From the surplus: the differential below the target temperature.
    assert not charge_starts(settings, surplus, 42.1, None, 6.0)
    assert charge_starts(settings, surplus, 42.0, None, 6.0)
    assert charge_starts(settings, surplus, 47.9, None, 0.0)
    settings.compensate_switch_diff = True
    # Compensated: at least the lowest temperature plus the differential, up by 0.5 K.
    assert charge_target_c(settings, forced, 1.2, switch_diff_k=6.0, lowest_c=39.0) == 45.0
    assert charge_target_c(settings, forced, 1.2, switch_diff_k=6.0, lowest_c=39.2) == 45.5
    assert charge_target_c(settings, net, None, switch_diff_k=6.0, lowest_c=34.5) == 40.5
    # Never below the charge target without it, at most the target temperature.
    assert charge_target_c(settings, forced, 1.2, switch_diff_k=6.0, lowest_c=30.0) == 41.5
    assert charge_target_c(settings, forced, 1.2, switch_diff_k=6.0, lowest_c=43.0) == 48.0
    # From the surplus the target temperature, as without it.
    assert charge_target_c(settings, surplus, 1.2, switch_diff_k=6.0, lowest_c=39.0) == 48.0
    assert charge_starts(settings, forced, 39.0, 1.2, 6.0)
    assert charge_starts(settings, net, 34.5, None, 6.0)
    # Capped at the target temperature the charge does not start.
    assert not charge_starts(settings, forced, 43.0, 1.2, 6.0)
    assert not charge_starts(settings, surplus, 42.1, None, 6.0)


def test_release_waits_for_the_switching_differential() -> None:
    from dataclasses import replace
    from types import SimpleNamespace

    from custom_components.slems.consumer_targets import TargetState
    from custom_components.slems.coordinator import SlemsCoordinator

    settings = TargetSettings(type=TargetType.TEMPERATURE, min_temp_c=40.0, target_temp_c=48.0)
    consumer = SimpleNamespace(subentry_id="boiler", switch_diff_k=6.0)
    on = False
    coordinator = SimpleNamespace(
        _runtime=SimpleNamespace(is_on=lambda subentry_id: on),
        _release_lowest_c={},
        _start_ready={},
        _cooling_until_end_k=lambda *args: 1.2,
        target_start_below_c={},
        surplus_windows={"boiler": (local(11), local(13), local(15, 30))},
    )

    def check(
        state: TargetState, temperature_c: float | None, keep: bool = False
    ) -> tuple[TargetState, bool]:
        coordinator.target_start_below_c.clear()
        if not keep:
            coordinator._start_ready.clear()
        return SlemsCoordinator._await_start(
            coordinator, consumer, settings, state, temperature_c, local(12), real=True
        )

    surplus = TargetState(TargetMode.SURPLUS, end=local(15, 30))
    # Above the target temperature minus the differential: not released, no window.
    state, forced_starts = check(surplus, 43.0)
    assert (state.mode, state.awaits_start, forced_starts) == (TargetMode.SURPLUS, True, False)
    assert coordinator.target_start_below_c == {"boiler": 42.0}
    assert "boiler" not in coordinator.surplus_windows
    for mode in (TargetMode.PLANNED, TargetMode.BOOST):
        state, _ = check(replace(surplus, mode=mode), 43.0)
        assert (state.mode, state.awaits_start) == (TargetMode.SURPLUS, True)
    # Far enough below: released as before.
    state, _ = check(surplus, 42.0)
    assert (state.mode, state.awaits_start) == (TargetMode.SURPLUS, False)
    assert coordinator.target_start_below_c == {}
    # A sensor wavering at the threshold does not switch back: only once the
    # storage is 0.5 K warmer again.
    assert not check(surplus, 42.3, keep=True)[0].awaits_start
    assert not check(surplus, 42.5, keep=True)[0].awaits_start
    assert check(surplus, 42.6, keep=True)[0].awaits_start
    assert check(surplus, 42.3, keep=True)[0].awaits_start
    # Forced: stays forced, but the run is not expected while it would not start.
    forced = TargetState(TargetMode.FORCED, 1.0, local(12), local(15, 30))
    state, forced_starts = check(forced, 39.0)
    assert (state.mode, state.awaits_start, forced_starts) == (TargetMode.FORCED, True, False)
    assert coordinator.target_start_below_c == {"boiler": 35.5}
    state, forced_starts = check(forced, 35.5)
    assert (state.awaits_start, forced_starts) == (False, True)
    # Compensated: the forced run starts, also the one still to come.
    settings.compensate_switch_diff = True
    state, forced_starts = check(forced, 39.0)
    assert (state.awaits_start, forced_starts) == (False, True)
    state, forced_starts = check(surplus, 43.0)
    assert (state.awaits_start, forced_starts) == (True, False)
    state, forced_starts = check(surplus, 41.0)
    assert (state.awaits_start, forced_starts) == (False, True)
    settings.compensate_switch_diff = False
    # An open release stays open, and a charge under way has started: counted
    # with the lowest temperature since the release opened.
    on = True
    state, _ = check(surplus, 43.0)
    assert (state.mode, state.awaits_start) == (TargetMode.SURPLUS, False)
    assert check(forced, 35.0) == (forced, True)
    assert check(forced, 39.0) == (forced, True)
    assert coordinator._release_lowest_c == {"boiler": 35.0}
    on = False
    check(forced, 39.0)
    assert coordinator._release_lowest_c == {}
    # Without a differential, a temperature or an open target: nothing changes.
    consumer.switch_diff_k = 0.0
    assert check(surplus, 43.0) == (surplus, True)
    consumer.switch_diff_k = 6.0
    assert check(surplus, None) == (surplus, True)
    done = TargetState(TargetMode.DONE, end=local(15, 30))
    assert check(done, 47.0) == (done, True)


def test_forced_run_up_to_the_target_temperature() -> None:
    from custom_components.slems.consumer_targets import charge_target_c

    settings = TargetSettings(
        type=TargetType.TEMPERATURE, min_temp_c=40.0, target_temp_c=48.0, deadline=time(15, 30),
        earliest_enabled=True, earliest=time(10, 30), source=TargetSource.GRID,
    )
    progress = TargetProgress()
    values = {"temperature_c": 44.0, "wh_per_k": 300.0, "power_w": 2000.0}
    # Off: above the minimum only the surplus heats, no forced run.
    off = state(settings, progress, local(15), **values)
    assert (off.mode, off.latest_start, off.to_target) == (TargetMode.SURPLUS, None, False)
    settings.force_to_target = True
    # On: 4 K to the target temperature, 1.2 kWh at 2 kW with the margins.
    early = state(settings, progress, local(11), **values)
    assert (early.mode, early.missing, early.to_target) == (TargetMode.SURPLUS, 4.0, True)
    assert early.latest_start == local(15, 30) - timedelta(minutes=43.2) - timedelta(minutes=10)
    forced = state(settings, progress, local(15), **values)
    assert forced.mode is TargetMode.FORCED
    # The charge target is the target temperature, also with a small reserve.
    assert charge_target_c(settings, forced, 0.5) == 48.0
    # Before the earliest start it waits, with the latest start known.
    assert state(settings, progress, local(9), **values).mode is TargetMode.WAITING
    # The storage cools until the deadline: counted from the forecast then.
    assert state(settings, progress, local(11), temperature_at_end_c=42.0, **values).missing == 6.0
    # Reached once in the period: done, also when it cooled down again.
    progress.mark_done(48.0)
    done = state(settings, progress, local(15), **values)
    assert (done.mode, done.to_target) == (TargetMode.DONE, False)
    # Surplus only: nothing is forced.
    settings.source = TargetSource.SURPLUS
    surplus = state(settings, TargetProgress(), local(15), **values)
    assert (surplus.mode, surplus.to_target, surplus.latest_start) == (TargetMode.SURPLUS, False, None)
