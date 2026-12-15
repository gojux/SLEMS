"""Tests for the order in which the batteries get the charge power."""

import pytest

from custom_components.slems.charge_targets import TargetBattery, charge_targets


def venus(battery_id: str, max_soc: float = 100.0) -> TargetBattery:
    """5 kWh, minimum 12 %, 2.5 kW, no losses."""
    return TargetBattery(battery_id, 5000, 12, max_soc, 2500)


def test_base_only_without_peak_shaving() -> None:
    targets = charge_targets([venus("a"), venus("b")])
    assert targets["a"].base_pct == 20
    assert targets["a"].target_pct == 12
    # A minimum above the base: no base.
    high = TargetBattery("h", 5000, 25, 100, 2500)
    assert charge_targets([high])["h"].base_pct == 25


def test_equal_batteries_share_the_threshold_equally() -> None:
    targets = charge_targets([venus("a"), venus("b"), venus("c")], threshold_pct=40, peak_power_w=4000)
    assert all(t.target_pct == pytest.approx(40) for t in targets.values())


def test_split_by_the_power_in_the_peak_with_a_full_charge() -> None:
    # 6 kWh above the minimum (52 % of 15 kWh = 40 % + 12 %), peak 4 kW:
    # the full charge battery 2.5 kW, the others 0.75 kW each.
    batteries = [venus("a"), venus("b"), venus("c")]
    targets = charge_targets(batteries, threshold_pct=52, peak_power_w=4000, full_charge="a")
    cushion = 2500 * 10 / 60  # 10 minutes at the discharge power
    rest = 6000 - 3 * cushion
    a = cushion + rest * 2500 / 4000
    b = cushion + rest * 750 / 4000
    assert targets["a"].target_pct == pytest.approx(12 + a / 50)
    assert targets["b"].target_pct == pytest.approx(12 + b / 50)
    assert targets["c"].target_pct == pytest.approx(targets["b"].target_pct)


def test_a_full_battery_passes_the_rest_on() -> None:
    # 9 kWh above the minimum: the full charge battery gets full (4.4 kWh), the rest to the others.
    batteries = [venus("a"), venus("b"), venus("c")]
    targets = charge_targets(batteries, threshold_pct=72, peak_power_w=4000, full_charge="a")
    assert targets["a"].target_pct == pytest.approx(100)
    assert targets["b"].target_pct == pytest.approx(12 + (9000 - 4400) / 2 / 50)


def test_only_the_cushion_when_the_threshold_is_low() -> None:
    # 1.2 kWh above the minimum, less than the cushions (3 × 417 Wh): shared like them.
    batteries = [venus("a"), venus("b"), venus("c")]
    targets = charge_targets(batteries, threshold_pct=20, peak_power_w=4000, full_charge="a")
    assert all(t.target_pct == pytest.approx(20) for t in targets.values())
