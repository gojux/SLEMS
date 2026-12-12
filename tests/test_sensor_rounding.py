"""Tests for the rounding of sensor states (each change is a recorder row)."""

from datetime import datetime, timedelta, timezone

from custom_components.slems.sensor import SystemSensor, rounded_state, whole_minute, without_small_dip


def test_rounded_to_the_display_precision() -> None:
    assert rounded_state(0.500073969733255, 1) == 0.5
    assert rounded_state(94.8466312722701, 0) == 95
    assert isinstance(rounded_state(94.8, 0), int)
    # 0 and 0.0 are the same state.
    assert str(rounded_state(0.0, 0)) == str(rounded_state(0, 0)) == "0"
    # No "-0.0".
    assert str(rounded_state(-0.001, 1)) == "0.0"
    assert rounded_state(None, 1) is None
    assert rounded_state("charging", 1) == "charging"
    assert rounded_state(True, 0) is True
    assert rounded_state(1.23456, None) == 1.23456


def test_a_counter_keeps_its_value_over_a_small_step_back() -> None:
    assert without_small_dip(210.71, None, 0.1) == 210.71
    # A Venus stepped back from 210.71 to 210.67 kWh.
    assert without_small_dip(210.67, 210.71, 0.1) == 210.71
    assert without_small_dip(210.72, 210.71, 0.1) == 210.72
    # A larger drop is a reset of the counter.
    assert without_small_dip(210.5, 210.71, 0.1) == 210.5
    assert without_small_dip(0.0, 210.71, 0.1) == 0.0
    assert without_small_dip(None, 210.71, 0.1) is None


def test_a_planned_moment_has_no_seconds() -> None:
    """The latest start of a hot water run moved from 15:12:43.181731 to
    15:12:46.222308 in five minutes, a new attribute in every cycle of the control."""
    zone = timezone(timedelta(hours=1))
    assert whole_minute(datetime(2026, 12, 7, 15, 12, 43, 181731, tzinfo=zone)) == datetime(2026, 12, 7, 15, 12, tzinfo=zone)
    assert whole_minute(datetime(2026, 12, 7, 15, 12, 46, 222308, tzinfo=zone)) == datetime(2026, 12, 7, 15, 12, tzinfo=zone)
    assert whole_minute(None) is None


def test_the_export_of_the_feed_in_cap_has_no_seconds() -> None:
    # While the export runs it starts "now", which changed with every refresh.
    from custom_components.slems.sensor import _time

    zone = timezone(timedelta(hours=1))
    assert _time(datetime(2026, 6, 1, 9, 30, 12, 345678, tzinfo=zone)) == "2026-06-01T09:30:00+01:00"
    assert _time(None) is None


def test_the_running_interval_of_the_peak_power_is_not_recorded() -> None:
    # Updated every 10 s for the overview: each change was a new row of attributes.
    assert {"interval_start", "interval_mean_kw", "allowed_w"} <= SystemSensor._unrecorded_attributes
