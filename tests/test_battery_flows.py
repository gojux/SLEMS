"""Energy of the batteries per direction (see battery_flows)."""

import pytest

from custom_components.slems.battery_flows import MAX_GAP_S, Flow, FlowCounter, split


def test_charging_takes_the_import_first_and_the_rest_from_the_pv():
    flows = split(300.0, 1000.0, {"a": 500.0})
    assert flows["a"] == Flow(from_grid=300.0, from_solar=200.0)


def test_charging_below_the_import_is_all_from_the_grid():
    # House 800 W, PV 500 W, 200 W into the battery: the PV stays in the house.
    assert split(500.0, 500.0, {"a": 200.0})["a"] == Flow(from_grid=200.0)


def test_charging_while_feeding_in_is_all_from_the_pv():
    assert split(-200.0, 1000.0, {"a": 500.0})["a"] == Flow(from_solar=500.0)


def test_discharging_covers_the_export_first_and_the_rest_goes_into_the_home():
    assert split(-300.0, 0.0, {"a": -1000.0})["a"] == Flow(to_home=700.0, to_grid=300.0)


def test_discharging_while_importing_goes_into_the_home():
    assert split(4100.0, 0.0, {"a": -600.0})["a"] == Flow(to_home=600.0)


def test_each_battery_gets_the_share_of_its_power():
    flows = split(600.0, 2000.0, {"a": 900.0, "b": 300.0, "c": 0.0})
    assert flows["a"] == Flow(from_grid=450.0, from_solar=450.0)
    assert flows["b"] == Flow(from_grid=150.0, from_solar=150.0)
    assert flows["c"] == Flow()


def test_a_transfer_between_batteries_is_in_no_direction():
    # No PV, no grid: what "a" charges comes from "b".
    flows = split(0.0, 0.0, {"a": 400.0, "b": -1000.0})
    assert flows["a"] == Flow()
    assert flows["b"] == Flow(to_home=600.0)


def test_with_enough_pv_a_discharging_battery_feeds_the_home():
    flows = split(0.0, 2000.0, {"a": 400.0, "b": -1000.0})
    assert flows["a"] == Flow(from_solar=400.0)
    assert flows["b"] == Flow(to_home=1000.0)


def test_without_a_pv_value_the_rest_of_the_charging_counts_as_pv():
    assert split(0.0, None, {"a": 400.0})["a"] == Flow(from_solar=400.0)


def test_the_directions_add_up_to_the_power_of_the_battery():
    flows = split(-250.0, 800.0, {"a": 700.0, "b": -1200.0})
    a, b = flows["a"], flows["b"]
    transfer = 700.0 - a.from_grid - a.from_solar
    assert transfer == pytest.approx(1200.0 - b.to_home - b.to_grid)
    assert b.to_grid == 250.0


def test_the_counter_adds_the_flow_over_the_time():
    counter = FlowCounter()
    counter.add(Flow(from_grid=1800.0), 1000.0)
    assert counter.from_grid == 0.0
    counter.add(Flow(from_grid=1800.0, to_home=0.0), 1010.0)
    assert counter.from_grid == pytest.approx(0.005)
    assert counter.to_home == 0.0


def test_a_gap_is_not_counted():
    counter = FlowCounter()
    counter.add(Flow(to_home=1000.0), 1000.0)
    counter.add(Flow(to_home=1000.0), 1000.0 + MAX_GAP_S + 1)
    assert counter.to_home == 0.0
    counter.add(Flow(to_home=1000.0), 1000.0 + MAX_GAP_S + 6)
    assert counter.to_home > 0.0


def test_an_unread_battery_starts_anew():
    counter = FlowCounter()
    counter.add(Flow(to_home=1000.0), 1000.0)
    counter.add(None, 1005.0)
    counter.add(Flow(to_home=1000.0), 1010.0)
    assert counter.to_home == 0.0


def test_the_totals_survive_storing():
    counter = FlowCounter(from_grid=1.25, from_solar=2.5, to_home=3.0, to_grid=0.125, at=5.0)
    restored = FlowCounter.from_dict(counter.as_dict())
    assert restored == FlowCounter(from_grid=1.25, from_solar=2.5, to_home=3.0, to_grid=0.125)
    assert FlowCounter.from_dict(None) == FlowCounter()
    assert FlowCounter.from_dict({"from_grid": "x", "to_home": -1}) == FlowCounter()
