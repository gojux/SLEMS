"""Tests for the hot water of a heat pump in the consumption forecast."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.hot_water_history import (
    expected_start,
    hot_water_spans,
    hour_profile,
    hourly_energy,
    moved_load,
)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def power(days: range, runs: dict[int, tuple[datetime, datetime]]) -> dict[datetime, float]:
    """5 minute means: 800 W of heating all day, 4000 W during the run of a day."""
    means = {}
    for day in days:
        slot = at(day, 0)
        while slot < at(day, 0) + timedelta(days=1):
            run = runs.get(day)
            means[dt_util.as_utc(slot)] = 4000.0 if run and run[0] <= slot < run[1] else 800.0
            slot += timedelta(minutes=5)
    return means


def test_spans_of_the_hot_water_states() -> None:
    changes = [
        (at(4, 12, 11), "heating"),
        (at(4, 12, 35), "hot_water"),
        (at(4, 14, 0), "defrost"),
        (at(4, 14, 11), "heating"),
        (at(5, 12, 39), "hot_water"),
    ]
    spans = hot_water_spans(changes, {"hot_water"}, at(5, 13))
    assert spans == [(at(4, 12, 35), at(4, 14, 0)), (at(5, 12, 39), at(5, 13))]
    assert hot_water_spans(changes[:2], {"cooling"}, at(5, 13)) == []


def test_energy_per_hour_counts_only_the_hot_water_time() -> None:
    means = power(range(4, 5), {4: (at(4, 12, 30), at(4, 13, 30))})
    # 12:35 to 13:20 in the hot water state: 25 minutes of the first hour, 20 of the second.
    energy = hourly_energy([(at(4, 12, 35), at(4, 13, 20))], means)
    assert energy[dt_util.as_utc(at(4, 12))] == pytest.approx(4000 * 25 / 60)
    assert energy[dt_util.as_utc(at(4, 13))] == pytest.approx(4000 * 20 / 60)
    # A part of a 5 minute slot counts with its share.
    energy = hourly_energy([(at(4, 12, 32), at(4, 12, 35))], means)
    assert energy[dt_util.as_utc(at(4, 12))] == pytest.approx(4000 * 3 / 60)
    # The heating outside the state is not counted.
    assert hourly_energy([], means) == {}


def test_profile_is_the_mean_of_the_days() -> None:
    runs = {4: (at(4, 12), at(4, 13)), 5: (at(5, 12), at(5, 13)), 6: (at(6, 14), at(6, 15)), 7: (at(7, 12), at(7, 13))}
    means = power(range(4, 8), runs)
    energy = hourly_energy(runs.values(), means)
    profile = hour_profile(energy, means)
    assert profile == {12: pytest.approx(3000), 14: pytest.approx(1000)}
    # An excluded day counts neither with its run nor as a day.
    assert hour_profile(energy, means, {at(6, 0).date()}) == {12: pytest.approx(4000)}
    # Too few days: no profile.
    assert hour_profile(energy, power(range(4, 6), runs)) == {}


def test_moved_load_takes_the_share_of_the_hours_ahead() -> None:
    profile = {12: 1500.0, 13: 1000.0, 15: 600.0}
    forecast = {at(7, hour): 2000.0 for hour in range(24)} | {at(7, 13): 400.0}
    moved = moved_load(profile, forecast, at(7, 12, 30), at(7, 15, 30))
    assert moved == {
        # Half of the running hour is ahead.
        at(7, 12): pytest.approx(-750),
        # Not more than the forecast of the heat pump has.
        at(7, 13): pytest.approx(-400),
        # Up to the deadline only.
        at(7, 15): pytest.approx(-300),
    }
    assert moved_load(profile, forecast, at(7, 16), at(7, 15, 30)) == {}


def test_the_run_is_expected_at_the_release_then_now_then_forced() -> None:
    opens, latest = at(7, 12, 43), at(7, 15, 13)
    # Before the window: when the release opens.
    assert expected_start(at(7, 9), opens, latest, False) == opens
    # Released and not started: now.
    assert expected_start(at(7, 13, 30), opens, latest, False) == at(7, 13, 30)
    # At the latest the forced start.
    assert expected_start(at(7, 15, 20), opens, latest, False) == latest
    # Without a window before the forced start: the forced start.
    assert expected_start(at(7, 9), None, latest, False) == latest
    # Running: the rest from now.
    assert expected_start(at(7, 15, 20), opens, latest, True) == at(7, 15, 20)


def moving(
    now: datetime, target, *, energy_wh: float | None = 0.0, drawn_w: float | None = 0.0, window=None, days=(7,),
    source=None, halves: dict | None = None,
):
    """The loads ``SlemsCoordinator._move_hot_water`` leaves for a heat pump of 4 kW."""
    from types import SimpleNamespace

    from custom_components.slems.consumer_targets import TargetSettings, TargetSource, TargetType
    from custom_components.slems.coordinator import SlemsCoordinator

    control = SimpleNamespace(
        # 3 kWh a day: mostly at noon, some in the afternoon.
        hot_water_profile={"boiler": {12: 1500.0, 13: 900.0, 14: 600.0}},
        forecaster=SimpleNamespace(
            forecast=SimpleNamespace(heat_pump={at(day, hour): 2000.0 for day in days for hour in range(24)})
        ),
        surplus_windows={"boiler": window} if window else {},
        target_load={},
        target_moved={},
        target_hot_water={},
        target_load_half={} if halves is None else halves,
    )
    control._add_hot_water_run = lambda *args: SlemsCoordinator._add_hot_water_run(control, *args)
    control._move_next_hot_water = lambda *args: SlemsCoordinator._move_next_hot_water(control, *args)
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, source=source or TargetSource.GRID, window_before_forced=True,
        release_window_min=150,
    )
    SlemsCoordinator._move_hot_water(
        control, SimpleNamespace(subentry_id="boiler"), settings, target, now,
        power_w=4000.0, energy_wh=energy_wh, drawn_w=drawn_w,
    )
    return control.target_load, control.target_moved


def test_the_run_moves_to_the_release_window() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetState

    target = TargetState(TargetMode.WAITING, 0.0, at(7, 15, 13), at(7, 15, 30))
    # In the morning: the run of 3 kWh at 4 kW from 12:43, the bump of the last days gone.
    load, moved = moving(at(7, 9), target)
    assert load == {at(7, 12): pytest.approx(4000 * 17 / 60), at(7, 13): pytest.approx(3000 - 4000 * 17 / 60)}
    assert moved == {at(7, 12): pytest.approx(-1500), at(7, 13): pytest.approx(-900), at(7, 14): pytest.approx(-600)}
    assert sum(load.values()) == pytest.approx(-sum(moved.values()))
    # Released since 12:43 and not started at 14:10: expected now.
    load, moved = moving(at(7, 14, 10), target)
    assert load == {at(7, 14): pytest.approx(3000)}
    assert moved == {at(7, 14): pytest.approx(-500)}
    # The storage misses more now than a run of the last days took: that much.
    load, _ = moving(at(7, 14, 10), target, energy_wh=3400.0)
    assert load == {at(7, 14): pytest.approx(4000 * 50 / 60), at(7, 15): pytest.approx(3400 - 4000 * 50 / 60)}
    # Running with 1.2 kWh to go: the rest from now.
    load, _ = moving(at(7, 14, 40), target, energy_wh=1200.0, drawn_w=3900.0)
    assert load == {at(7, 14): pytest.approx(1200)}


def test_the_feed_in_cap_plans_with_the_hot_water_run_not_with_forced_runs() -> None:
    from types import SimpleNamespace

    from custom_components.slems.coordinator import SlemsCoordinator

    # The profile's bump at noon moved to the run at 11; a wallbox's forced run counted at noon as well.
    control = SimpleNamespace(
        target_hot_water={at(7, 11): 3000.0},
        target_moved={at(7, 12): -1500.0, at(7, 13): -900.0, at(7, 14): -600.0},
        target_load={at(7, 11): 3000.0, at(7, 12): 11000.0},
    )
    consumption = {at(7, hour): 2000.0 for hour in range(10, 16)}
    planned = SlemsCoordinator._with_hot_water(control, consumption)
    assert planned[at(7, 11)] == pytest.approx(5000)
    assert planned[at(7, 12)] == pytest.approx(500)
    assert planned[at(7, 14)] == pytest.approx(1400)
    # The other plans count the forced run too.
    assert SlemsCoordinator._with_target_load(control, consumption)[at(7, 12)] == pytest.approx(11500)


def test_after_the_run_nothing_is_left_of_it_today() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetState

    # Reached, and warm enough until the deadline: no run, the bump of the afternoon is taken out.
    load, moved = moving(at(7, 13, 30), TargetState(TargetMode.DONE, 0.0, None, at(7, 15, 30)))
    assert load == {}
    assert moved == {at(7, 13): pytest.approx(-450), at(7, 14): pytest.approx(-600)}
    # Not reached and nothing planned (surplus only on a dark day): left as it is.
    load, moved = moving(at(7, 9), TargetState(TargetMode.SURPLUS, 10.0, None, at(7, 15, 30)), energy_wh=2500.0)
    assert load == {} and moved == {}
    # A planned surplus window: the run is expected there.
    window = (at(7, 11), at(7, 13), at(7, 15, 30))
    load, _ = moving(at(7, 9), TargetState(TargetMode.SURPLUS, 10.0, None, at(7, 15, 30)), energy_wh=2500.0, window=window)
    assert load == {at(7, 11): pytest.approx(3000)}


def test_the_run_of_the_next_day_is_a_mean_one_before_its_deadline() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetSource, TargetState

    target = TargetState(TargetMode.WAITING, 0.0, at(7, 15, 13), at(7, 15, 30))
    load, moved = moving(at(7, 9), target, days=(7, 8))
    # 3 kWh at 4 kW take 45 minutes: forced at 14:45, released 150 minutes before, at 12:15.
    assert load[at(8, 12)] == pytest.approx(3000)
    assert {hour: wh for hour, wh in moved.items() if hour.day == 8} == {
        at(8, 12): pytest.approx(-1500), at(8, 13): pytest.approx(-900), at(8, 14): pytest.approx(-600),
    }
    # Today as without the next day.
    assert load[at(7, 12)] == pytest.approx(4000 * 17 / 60)
    assert sum(load.values()) == pytest.approx(-sum(moved.values()))
    # Today's run done: the one of tomorrow stays.
    load, _ = moving(at(7, 13, 30), TargetState(TargetMode.DONE, 0.0, None, at(7, 15, 30)), days=(7, 8))
    assert load == {at(8, 12): pytest.approx(3000)}
    # Surplus only: when it runs tomorrow is not planned yet.
    load, moved = moving(at(7, 9), target, days=(7, 8), source=TargetSource.SURPLUS)
    assert all(hour.day == 7 for hour in (*load, *moved))
    # A replacement target (safety net) has no next day.
    net = TargetState(TargetMode.WAITING, 0.0, at(7, 15, 13), at(7, 15, 30), net_since=at(7, 8))
    load, _ = moving(at(7, 9), net, days=(7, 8))
    assert all(hour.day == 7 for hour in load)


def test_the_run_is_known_per_half_hour() -> None:
    from custom_components.slems.consumer_targets import TargetMode, TargetState, run_load

    halves: dict = {}
    load, _ = moving(at(7, 9), TargetState(TargetMode.WAITING, 0.0, at(7, 15, 13), at(7, 15, 30)), halves=halves)
    # From 12:43: 17 minutes in the half hour from 12:30, the rest of the 3 kWh from 13:00.
    assert halves == {at(7, 12, 30): pytest.approx(4000 * 17 / 60), at(7, 13): pytest.approx(3000 - 4000 * 17 / 60)}
    assert sum(halves.values()) == pytest.approx(sum(load.values()))
    assert run_load(at(7, 12, 10), None, energy_wh=1000.0, power_w=4000.0, period=timedelta(minutes=30)) == {
        at(7, 12): pytest.approx(1000)
    }


def test_the_day_plan_has_half_hours_around_a_run() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator

    consumption = {at(7, hour): 2000.0 + (3000.0 if hour == 12 else 0.0) for hour in range(24)}
    rows = SlemsCoordinator._day_plan(
        {}, consumption, None, at(7, 9),
        target_load={at(7, 12): 3000.0}, target_half={at(7, 12): 1000.0, at(7, 12, 30): 2000.0},
    )
    assert rows[12]["consumption_half_w"] == [4000, 6000] and rows[12]["consumer_half_w"] == [2000, 4000]
    # The hours next to it as two equal halves, the others hourly.
    assert rows[11]["consumption_half_w"] == [2000, 2000] and rows[13]["consumer_half_w"] == [0, 0]
    assert "consumption_half_w" not in rows[10] and "consumption_half_w" not in rows[14]
    assert rows[12]["consumption_wh"] == 5000 and rows[12]["consumer_wh"] == 3000


def test_the_day_plan_has_the_projection_of_each_half() -> None:
    from custom_components.slems.coordinator import SlemsCoordinator
    from custom_components.slems.soc_projection import HalfHour, SocProjection

    consumption = {at(7, hour): 2000.0 + (3000.0 if hour == 12 else 0.0) for hour in range(24)}
    projection = SocProjection(
        soc_pct={at(7, hour): 40.0 for hour in range(24)},
        grid_w={at(7, hour): 2000.0 + (1500.0 if hour == 12 else 0.0) for hour in range(24)},
        planned_discharge_w={at(7, 12): 1500.0},
        halves={
            at(7, 12): HalfHour(soc_pct=40.0, grid_w=3000.0),
            at(7, 12, 30): HalfHour(soc_pct=31.2, grid_w=4000.0, planned_discharge_w=3000.0),
        },
    )
    rows = SlemsCoordinator._day_plan(
        {}, consumption, projection, at(7, 9),
        target_load={at(7, 12): 3000.0}, target_half={at(7, 12): 500.0, at(7, 12, 30): 2500.0},
    )
    assert rows[12]["grid_half_w"] == [3000, 4000] and rows[12]["planned_discharge_half_w"] == [None, 3000]
    assert rows[12]["planned_charge_half_w"] == [None, None] and rows[12]["soc_half_pct"] == [40.0, 31.2]
    assert rows[12]["consumption_half_w"] == [3000, 7000] and rows[12]["grid_w"] == 3500
    # Next to the run: the hour's values twice, the state of charge as of the hour.
    assert rows[11]["grid_half_w"] == [2000, 2000] and rows[13]["planned_discharge_half_w"] == [None, None]
    assert "soc_half_pct" not in rows[11] and "grid_half_w" not in rows[10]
    # Hours before now are not projected: no halves of the projection.
    assert "grid_half_w" not in SlemsCoordinator._day_plan(
        {}, consumption, SocProjection(), at(7, 14), target_load={}, target_half={at(7, 12): 500.0}
    )[12]


def test_the_consumption_of_each_half_for_the_projection() -> None:
    from types import SimpleNamespace

    from custom_components.slems.coordinator import SlemsCoordinator

    control = SimpleNamespace(target_load_half={at(7, 12, 30): 1133.0, at(7, 13): 1867.0})
    consumption = {at(7, 12): 3133.0, at(7, 13): 3867.0}
    assert SlemsCoordinator._fine_load(control, consumption) == {
        at(7, 12): (pytest.approx(2000), pytest.approx(4266)),
        at(7, 13): (pytest.approx(5734), pytest.approx(2000)),
    }
    assert SlemsCoordinator._fine_load(control, None) == {}
