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


def moving(now: datetime, target, *, energy_wh: float | None = 0.0, drawn_w: float | None = 0.0, window=None):
    """The loads ``SlemsCoordinator._move_hot_water`` leaves for a heat pump of 4 kW."""
    from types import SimpleNamespace

    from custom_components.slems.consumer_targets import TargetSettings, TargetSource, TargetType
    from custom_components.slems.coordinator import SlemsCoordinator

    control = SimpleNamespace(
        # 3 kWh a day: mostly at noon, some in the afternoon.
        hot_water_profile={"boiler": {12: 1500.0, 13: 900.0, 14: 600.0}},
        forecaster=SimpleNamespace(
            forecast=SimpleNamespace(heat_pump={at(day, hour): 2000.0 for day in (7, 8) for hour in range(24)})
        ),
        surplus_windows={"boiler": window} if window else {},
        target_load={},
        target_moved={},
    )
    settings = TargetSettings(
        type=TargetType.TEMPERATURE, source=TargetSource.GRID, window_before_forced=True, release_window_min=150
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
