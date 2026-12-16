"""Tests for the operating limits of a battery."""

import pytest

from custom_components.slems.battery_limits import (
    BatteryLimitSettings,
    SocWindow,
    TemperatureLimit,
    power_limits,
    temperature_factor,
)

ON = TemperatureLimit(enabled=True)


def test_soc_window_with_reentry_margin() -> None:
    settings = BatteryLimitSettings(min_soc_pct=12, max_soc_pct=90)
    window = SocWindow()
    window.update(12.0, settings)
    assert window.discharge_blocked
    window.update(13.5, settings)  # rebound after the load
    assert window.discharge_blocked
    window.update(14.0, settings)
    assert not window.discharge_blocked
    window.update(90.0, settings)
    assert window.charge_blocked
    window.update(88.5, settings)
    assert window.charge_blocked
    window.update(88.0, settings)
    assert not window.charge_blocked


def test_full_charge_is_left_to_the_bms() -> None:
    window = SocWindow()
    window.update(100.0, BatteryLimitSettings(max_soc_pct=100))
    assert not window.charge_blocked


def test_temperature_factor() -> None:
    assert temperature_factor(None, ON) == 1.0
    assert temperature_factor(60, TemperatureLimit()) == 1.0  # disabled
    assert temperature_factor(-1, ON) == 0.0
    assert temperature_factor(2.5, ON) == pytest.approx(0.5)
    assert temperature_factor(25, ON) == 1.0
    assert temperature_factor(45, ON) == pytest.approx(0.7)
    assert temperature_factor(55, ON) == pytest.approx(0.4)


def test_power_limits_combine() -> None:
    settings = BatteryLimitSettings(charge_limit_w=800, discharge_limit_w=800)
    window = SocWindow()
    limits = power_limits(2500, 2500, settings, window, 45, ON)
    assert limits.charge_w == pytest.approx(560) and limits.charge_reason == "temperature"
    assert limits.discharge_w == 800 and limits.discharge_reason == "power"
    window.discharge_blocked = True
    limits = power_limits(2500, 2500, settings, window, 20, ON)
    assert limits.discharge_w == 0 and limits.discharge_reason == "soc"
    # Cell balancing ignores the SoC window.
    limits = power_limits(2500, 2500, settings, window, 20, ON, use_soc_window=False)
    assert limits.discharge_w == 800


def test_full_charge_may_exceed_the_maximum_soc() -> None:
    settings = BatteryLimitSettings(max_soc_pct=90)
    window = SocWindow()
    window.update(92.0, settings)
    assert power_limits(2500, 2500, settings, window, None, TemperatureLimit()).charge_w == 0
    due = power_limits(2500, 2500, settings, window, None, TemperatureLimit(), full_charge=True)
    assert due.charge_w == 2500


def test_top_taper_with_hysteresis() -> None:
    from custom_components.slems.battery_limits import TOP_TAPER_W, TopTaper

    taper = TopTaper()
    taper.update(3.40)
    assert not taper.active
    taper.update(3.48)
    assert taper.active
    taper.update(3.45)  # relaxes after the power dropped: still limited
    assert taper.active
    taper.update(None)  # no reading: unchanged
    assert taper.active
    taper.update(3.43)
    assert not taper.active
    settings = BatteryLimitSettings()
    limits = power_limits(2500, 2500, settings, SocWindow(), None, TemperatureLimit(), top_taper_w=TOP_TAPER_W)
    assert limits.charge_w == TOP_TAPER_W and limits.charge_reason == "top"
    assert limits.discharge_w == 2500
    # A lower user limit stays the reason.
    low = BatteryLimitSettings(charge_limit_w=150)
    assert power_limits(2500, 2500, low, SocWindow(), None, TemperatureLimit(), top_taper_w=200).charge_w == 150


def test_top_taper_halves_the_power_each_time_the_voltage_is_reached() -> None:
    from custom_components.slems.battery_limits import TOP_TAPER_W, TopTaper

    taper = TopTaper()
    taper.update(3.40, 88.0, 2500.0)
    assert taper.limit_w is None
    soc = 88.0
    for released in (1250.0, 625.0, 312.5, TOP_TAPER_W, TOP_TAPER_W):
        soc += 0.5
        taper.update(3.48, soc, taper.limit_w or 2500.0)
        assert taper.limit_w == TOP_TAPER_W
        taper.update(3.50, soc, 200.0)  # the low power meanwhile does not count
        taper.update(3.43, soc, 200.0)
        assert taper.limit_w == released
    # A little discharged: still limited; 2 points below the highest SoC no longer.
    taper.update(3.35, soc - 1.9, -500.0)
    assert taper.limit_w == TOP_TAPER_W
    taper.update(3.35, soc - 2.0, -500.0)
    assert taper.limit_w is None
    # With less surplus than allowed the power reached counts.
    taper.update(3.48, 95.0, 900.0)
    taper.update(3.43, 95.0, 200.0)
    assert taper.limit_w == 450
    # Without a measured power only the voltage counts, as before.
    taper = TopTaper()
    taper.update(3.48)
    taper.update(3.43)
    assert taper.limit_w is None


def test_bms_stop_limits_or_blocks_discharging() -> None:
    settings = BatteryLimitSettings()
    limits = power_limits(2500, 2500, settings, SocWindow(), 20, ON, bms_limit_w=0)
    assert limits.discharge_w == 0 and limits.discharge_reason == "bms"
    assert limits.charge_w == 2500
    limits = power_limits(2500, 2500, settings, SocWindow(), 20, ON, bms_limit_w=1250)
    assert limits.discharge_w == 1250 and limits.discharge_reason == "bms"
    # A lower user limit stays the reason.
    low = BatteryLimitSettings(discharge_limit_w=800)
    limits = power_limits(2500, 2500, low, SocWindow(), 20, ON, bms_limit_w=1250)
    assert limits.discharge_w == 800 and limits.discharge_reason == "power"
    # Cell balancing ignores it like the SoC window.
    limits = power_limits(
        2500, 2500, settings, SocWindow(), 20, ON, bms_limit_w=0, use_soc_window=False
    )
    assert limits.discharge_w == 2500


def test_own_pv_limits_charging_and_shares_the_output() -> None:
    settings = BatteryLimitSettings()
    window = SocWindow()
    limits = power_limits(
        1800, 1800, settings, window, None, ON, own_pv_w=600, ac_charge=False, max_output_w=800
    )
    assert limits.charge_w == 600 and limits.charge_reason == "pv"
    assert limits.discharge_w == 200 and limits.discharge_reason == "pv"
    # At night: no charging, the whole output for discharging.
    limits = power_limits(1800, 1800, settings, window, None, ON, own_pv_w=0, ac_charge=False, max_output_w=800)
    assert limits.charge_w == 0 and limits.charge_reason == "pv"
    assert limits.discharge_w == 800 and limits.discharge_reason == "pv"
    # More PV than the output: no discharging.
    limits = power_limits(1800, 1800, settings, window, None, ON, own_pv_w=1000, ac_charge=False, max_output_w=800)
    assert limits.discharge_w == 0
    # A battery that charges from the grid as well is not limited by its PV.
    limits = power_limits(1800, 1800, settings, window, None, ON, own_pv_w=100, max_output_w=2000)
    assert limits.charge_w == 1800 and limits.charge_reason is None
    # The SoC window wins.
    window.charge_blocked = window.discharge_blocked = True
    limits = power_limits(1800, 1800, settings, window, None, ON, own_pv_w=600, ac_charge=False, max_output_w=800)
    assert limits.charge_reason == "soc" and limits.discharge_reason == "soc"


def test_own_pv_above_the_output_charges_in_any_case() -> None:
    settings = BatteryLimitSettings()
    window = SocWindow()
    limits = power_limits(1800, 1800, settings, window, None, ON, own_pv_w=1000, ac_charge=False, max_output_w=800)
    assert limits.min_charge_w == 200 and limits.charge_w == 1000
    # Also above the maximum SoC: SLEMS cannot stop it.
    window.charge_blocked = True
    limits = power_limits(1800, 1800, settings, window, None, ON, own_pv_w=1000, ac_charge=False, max_output_w=800)
    assert limits.charge_w == 200 and limits.charge_reason == "pv" and limits.min_charge_w == 200
    # A full battery takes nothing: the device curtails.
    limits = power_limits(
        1800, 1800, settings, window, None, ON, own_pv_w=1000, ac_charge=False, max_output_w=800, full=True
    )
    assert limits.charge_w == 0 and limits.min_charge_w == 0
