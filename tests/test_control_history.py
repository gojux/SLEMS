"""The record per day of how the controls worked and its report."""

from datetime import date, datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.control_history import (
    KEEP_DAYS,
    ControlHistory,
    acted,
    highest,
    interval_powers,
    judge_day,
    play_usual,
    power_shares,
    report,
    uncertainty_per_hour,
)
from custom_components.slems.power_peak import PowerPrice
from custom_components.slems.price_backtest import BacktestBattery
from custom_components.slems.tariff import Group, Side, TariffItem, Unit

BATTERY = BacktestBattery(
    capacity_wh=10000.0, min_wh=1000.0, full_wh=10000.0, max_charge_w=2500.0, max_discharge_w=2500.0,
    efficiency=0.9, wear_ct=0.0, grid_charge=False, grid_max_wh=9000.0,
)


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def at(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=dt_util.get_default_time_zone())


def observe(history: ControlHistory, moment: datetime, **changes) -> bool:
    values = {
        "strategy": "self_consumption", "enabled": ["peak_shaving"], "soc_pct": 50.0, "capacity_wh": 10000.0,
        "min_soc_pct": 10.0, "full_soc_pct": 100.0,
    }
    values.update(changes)
    return history.observe(moment, **values)


def test_a_day_adds_up_time_per_strategy_and_the_state_of_charge() -> None:
    history = ControlHistory()
    assert observe(history, at(2, 0, 0, 5))  # the first observation is due for saving
    assert not observe(history, at(2, 0, 0, 35), strategy="grid_friendly", soc_pct=60.0)
    observe(history, at(2, 0, 1, 5), strategy=None, soc_pct=40.0)
    observe(history, at(2, 0, 1, 35), soc_pct=100.0, full=True)
    observe(history, at(2, 0, 2, 5), soc_pct=99.0, full=True)
    day = history.days["2026-12-02"]
    assert day["observed_s"] == 120 and day["controlled_s"] == 90
    assert day["strategies"] == {"self_consumption": 60, "grid_friendly": 30}
    assert (day["soc_min"], day["soc_max"]) == (40.0, 100.0)
    assert (day["start_wh"], day["start_s"], day["end_wh"]) == (5000.0, 5, 9900.0)
    # The first time full counts.
    assert day["full_at"] == "00:01"
    assert day["enabled"] == ["peak_shaving"]
    assert observe(history, at(2, 0, 15))


def test_a_pause_counts_no_time_and_is_noted_also_after_a_restart() -> None:
    history = ControlHistory()
    observe(history, at(2, 9, 0))
    observe(history, at(2, 9, 0, 30))
    restored = ControlHistory.from_dict(history.as_dict())
    observe(restored, at(2, 10, 0))
    day = restored.days["2026-12-02"]
    # Of the hour without observations a minute counts at most.
    assert day["observed_s"] == 90 and day["pauses"] == 1


def test_the_feed_in_cap_counts_what_the_batteries_took_and_what_went_over() -> None:
    history = ControlHistory()
    observe(history, at(2, 12, 0), cap_limit_w=3000.0)
    # 1200 W charged, 600 W of them from above the limit; 600 W over it at the meter.
    observe(
        history, at(2, 12, 1), cap_limit_w=3000.0, strategy="feed_in_cap", battery_w=1200.0, grid_w=-3600.0,
        cap_charge_w=600.0,
    )
    observe(history, at(2, 12, 2), cap_limit_w=3000.0, strategy="shared", battery_w=1200.0, cap_excess_w=300.0)
    # Not curtailed: the 600 W nothing takes are the 600 W over the limit, counted once.
    observe(history, at(2, 12, 3), cap_limit_w=3000.0, grid_w=-3600.0, cap_excess_w=600.0)
    # Fed in from the batteries before a peak: 1000 W discharged, 800 W of them at the meter.
    observe(history, at(2, 12, 4), cap_limit_w=3000.0, strategy="feed_in_cap", battery_w=-1000.0, grid_w=-800.0)
    day = history.days["2026-12-02"]
    assert day["cap_absorbed_wh"] == pytest.approx(10)
    assert day["cap_over_wh"] == pytest.approx(25)
    assert day["cap_excess_wh"] == pytest.approx(15)
    assert day["cap_export_wh"] == pytest.approx(800 / 60)
    # Without the cap nothing of it is kept.
    observe(history, at(3, 12, 0), strategy="feed_in_cap", battery_w=1200.0)
    observe(history, at(3, 12, 1), strategy="feed_in_cap", battery_w=1200.0)
    assert "cap_absorbed_wh" not in history.days["2026-12-03"]


def test_the_expected_energy_above_the_cap_is_kept_from_the_first_hour() -> None:
    history = ControlHistory()
    history.set_cap_forecast(at(2, 0, 10), 2400.0)
    history.set_cap_forecast(at(2, 0, 50), 2600.0)
    history.set_cap_forecast(at(3, 9, 0), 1000.0)
    assert history.days["2026-12-02"]["cap_expected_wh"] == 2400.0
    assert "2026-12-03" not in history.days


def test_the_morning_counts_the_import_from_the_planned_takeover() -> None:
    history = ControlHistory()
    planned = at(2, 9, 0)
    observe(history, at(2, 8, 59), morning_planned=planned, grid_w=900.0)
    observe(history, at(2, 9, 0), morning_planned=planned, grid_w=600.0, soc_pct=14.0)
    observe(history, at(2, 9, 1), morning_planned=planned, grid_w=-50.0, soc_pct=13.0)
    observe(history, at(2, 9, 2), grid_w=600.0)
    morning = history.days["2026-12-02"]["morning"]
    assert morning == {"planned": "09:00", "import_wh": pytest.approx(10), "until": "09:01", "soc_pct": 13.0}


def test_consumers_share_the_grid_import_by_power() -> None:
    history = ControlHistory()
    observe(history, at(2, 12, 0))
    observe(history, at(2, 12, 1), grid_w=1500.0, consumers={"a": ("Boiler", 2000.0), "b": ("Wallbox", 1000.0)})
    observe(history, at(2, 12, 2), grid_w=-200.0, consumers={"a": ("Boiler", 2000.0), "b": ("Wallbox", 0.0)})
    consumers = history.days["2026-12-02"]["consumers"]
    assert consumers["a"]["wh"] == pytest.approx(2000 / 60 * 2)
    assert consumers["a"]["grid_wh"] == pytest.approx(2000 / 60 / 2)
    assert consumers["b"] == {"name": "Wallbox", "wh": pytest.approx(1000 / 60), "grid_wh": pytest.approx(500 / 60)}


def test_events_forecast_and_round_trip() -> None:
    history = ControlHistory()
    history.set_forecast(at(2, 0, 30), 21000.0)
    history.set_forecast(at(2, 0, 40), 5.0)  # kept once
    history.set_forecast(at(3, 6, 0), 5.0)  # too late: only the rest of the day
    history.add_price_run(at(1, 22), at(2, 8), 0.4123, ["price_hold", "grid_charge"])
    history.add_target(at(2, 18), "a", "Boiler", "missed", True)
    observe(history, at(2, 12, 0))
    restored = ControlHistory.from_dict(history.as_dict())
    day = restored.days["2026-12-02"]
    assert day["forecast_load_wh"] == 21000.0 and "2026-12-03" not in restored.days
    assert day["price_runs"][0]["saving_eur"] == 0.41
    assert day["price_runs"][0]["acts"] == ["grid_charge", "price_hold"]
    assert day["targets"] == {"a": {"name": "Boiler", "result": "missed", "controlled": True}}
    assert ControlHistory.from_dict({"days": {"x": {}, "2026-12-02": 5}}).days == {}


def test_closing_and_pruning() -> None:
    history = ControlHistory()
    observe(history, at(1, 12))
    observe(history, at(2, 12))
    observe(history, at(3, 12))
    assert history.needs_closing(date(2026, 12, 3)) == [date(2026, 12, 1), date(2026, 12, 2)]
    assert history.usual_start_wh(date(2026, 12, 2)) == 5000.0
    history.close(date(2026, 12, 1), {"usual_end_wh": 1234.0})
    assert history.needs_closing(date(2026, 12, 3)) == [date(2026, 12, 2)]
    # The usual plant goes on where it ended.
    assert history.usual_start_wh(date(2026, 12, 2)) == 1234.0
    # A day closed by an older version is closed again while its statistics exist.
    history.days["2026-12-01"]["closed"]["version"] = 1
    assert history.needs_closing(date(2026, 12, 3)) == [date(2026, 12, 1), date(2026, 12, 2)]
    # Too old to close: the 5 minute statistics are gone.
    assert history.needs_closing(date(2026, 12, 20)) == []
    history.prune(date(2026, 12, 2) + timedelta(days=KEEP_DAYS))
    assert sorted(history.days) == ["2026-12-02", "2026-12-03"]


def test_the_usual_plant_charges_the_surplus_and_covers_the_deficit() -> None:
    run = play_usual([(500.0, 3000.0), (500.0, 4500.0), (3000.0, 0.0), (4000.0, 0.0)], 1.0, BATTERY, 9000.0, 1500.0)
    # 1000 Wh fit (1111 W at 90 %), the rest is exported, above the cap curtailed.
    assert run.export_w == pytest.approx([1388.9, 1500.0, 0.0, 0.0], abs=0.1)
    assert run.curtailed_wh == pytest.approx(2500.0)
    assert run.full
    # 2500 W at most, and no more than the batteries hold above the minimum.
    assert run.import_w == pytest.approx([0.0, 0.0, 500.0, 1500.0], abs=0.1)
    assert run.end_wh == pytest.approx(10000 - 2 * 2500 / 0.9, abs=0.1)
    assert not play_usual([(500.0, 600.0)], 1.0, BATTERY, 2000.0).full


def _power_price(count: int = 1) -> PowerPrice:
    item = TariffItem(
        name="Power", unit=Unit.KW_MONTH, price=5.0, side=Side.IMPORT, group=Group.GRID,
        peak_minutes=15, peak_count=count,
    )
    return PowerPrice((item,), vat_pct=20.0, percent_pct=0.0)


def test_the_highest_intervals_of_a_day() -> None:
    starts = [at(2, 18, minute) for minute in (0, 5, 10, 15, 20)]
    powers = interval_powers(starts, [3000.0, 6000.0, 3000.0, 9000.0, 9000.0], 300, 900)
    # The second quarter hour is not complete.
    assert powers == {dt_util.as_utc(at(2, 18)): pytest.approx(4.0)}
    assert highest(_power_price(), {at(2, 18): 4.0, at(2, 19): 5.5, at(2, 20): 1.0}) == [5.5]
    assert highest(_power_price(2), {at(2, 18): 4.0, at(2, 19): 5.5, at(2, 20): 1.0}) == [5.5, 4.0]


def _peak_row(**changes) -> dict:
    row = {
        "day": "2026-12-02", "limit_w_max": 4500, "threshold_pct_max": 30.0, "soc_pct_min": 25.0,
        "charged_wh": 700, "delivered_wh": 900, "month_peak_kw": 4.2, "highest_quarter_kw": 4.0,
        "highest_quarter_start": "18:15", "above_wh": 1500, "expected_wh": 1100,
    }
    row.update(changes)
    return row


RECORD = {"capacity_wh": 10000.0, "min_soc_pct": 10.0, "full_soc_pct": 100.0, "enabled": ["peak_shaving"]}


@pytest.mark.parametrize(
    ("changes", "before", "verdict"),
    [
        ({}, None, "good"),
        # At the limit is where the control keeps the import: not tight.
        ({"highest_quarter_kw": 4.5}, None, "good"),
        ({"above_wh": 1900}, None, "tight"),
        ({"soc_pct_min": 11.5}, None, "tight"),
        ({"above_wh": 300}, None, "much"),
        ({"highest_quarter_kw": 4.9, "month_peak_kw": 4.9}, {"month_peak_kw": 4.2}, "raised"),
        ({"highest_quarter_kw": 4.9, "month_peak_kw": 5.2}, {"month_peak_kw": 5.2}, "over"),
    ],
)
def test_peak_shaving_is_judged(changes: dict, before: dict | None, verdict: str) -> None:
    row = judge_day("2026-12-02", RECORD, _peak_row(**changes), before, date(2026, 12, 5))
    assert row["peak"]["verdict"] == verdict
    assert row["peak"]["held_wh"] == 2000 and row["peak"]["limit_kw"] == 4.5


def test_the_cushion_is_not_held_too_much() -> None:
    # 2 kWh held, 0.5 kWh needed: too much only beyond the cushion.
    row = judge_day("2026-12-02", RECORD, _peak_row(above_wh=500), None, date(2026, 12, 5))
    assert row["peak"]["verdict"] == "much" and row["peak"]["cushion_wh"] == 0
    record = {**RECORD, "peak_cushion_wh": 1250.0}
    row = judge_day("2026-12-02", record, _peak_row(above_wh=500), None, date(2026, 12, 5))
    assert row["peak"]["verdict"] == "good" and row["peak"]["cushion_wh"] == 1250
    # A day without its own cushion takes the one of now.
    row = judge_day("2026-12-02", RECORD, _peak_row(above_wh=500), None, date(2026, 12, 5), 1250.0)
    assert row["peak"]["verdict"] == "good"
    assert not judge_day("2026-12-02", RECORD, _peak_row(), None, date(2026, 12, 5))["peak"]["quiet"]
    # Held as the days before let expect (2 against 1.5 kWh) but hardly needed: a quiet day.
    row = judge_day("2026-12-02", RECORD, _peak_row(above_wh=20, expected_wh=1500), None, date(2026, 12, 5))
    assert row["peak"]["verdict"] == "good" and row["peak"]["quiet"]
    # The cushion of the day is the largest of its cycles.
    history = ControlHistory()
    observe(history, at(2, 12, 0), peak_cushion_wh=1000.0)
    observe(history, at(2, 12, 1), peak_cushion_wh=1250.0)
    observe(history, at(2, 12, 2), peak_cushion_wh=900.0)
    assert history.days["2026-12-02"]["peak_cushion_wh"] == 1250.0


def test_protection_charges_count_their_starts_also_over_a_restart() -> None:
    history = ControlHistory()
    observe(history, at(2, 3, 0))
    observe(history, at(2, 3, 1), protecting={"a": ("Venus 1", 600.0)})
    observe(history, at(2, 3, 2), protecting={"a": ("Venus 1", 600.0), "b": ("Venus 2", 480.0)})
    # Venus 1 is still charging after a restart: not a new start; its power was not read.
    restored = ControlHistory.from_dict(history.as_dict())
    observe(restored, at(2, 3, 3), protecting={"a": ("Venus 1", None)})
    observe(restored, at(2, 3, 4))
    observe(restored, at(2, 5, 0), protecting={"a": ("Venus 1", 600.0)})
    observe(restored, at(2, 5, 1))
    row = judge_day("2026-12-02", restored.days["2026-12-02"], None, None, date(2026, 12, 5))
    assert row["protect"] == {
        "starts": 3,
        "wh": 38,
        # Of the pause before 05:00 a minute counts, as for every value of the record.
        "items": [{"name": "Venus 1", "starts": 2, "wh": 30}, {"name": "Venus 2", "starts": 1, "wh": 8}],
    }
    assert judge_day("2026-12-03", {}, None, None, date(2026, 12, 5))["protect"] is None


def test_every_day_gets_its_share_of_the_power_price() -> None:
    history = ControlHistory()
    history.days = {
        # The uncontrolled plant would have reached 5 kW, SLEMS held 4.
        "2026-12-01": {"closed": {"cost_eur": 3.0, "usual_peaks_kw": [5.0], "peaks_kw": [4.0], "no_battery_peaks_kw": [6.0]}},
        # Uncontrolled above what SLEMS is billed for in the month (4.1 kW), too.
        "2026-12-02": {"closed": {"cost_eur": 3.0, "usual_peaks_kw": [4.5], "peaks_kw": [4.0], "no_battery_peaks_kw": [5.0]}},
        # The uncontrolled plant would have raised it to 7 kW.
        "2026-12-03": {"closed": {"cost_eur": 3.0, "usual_peaks_kw": [7.0], "peaks_kw": [4.1], "no_battery_peaks_kw": [8.0]}},
        # A new month starts anew.
        "2027-01-01": {"closed": {"cost_eur": 3.0, "usual_peaks_kw": [5.0], "peaks_kw": [4.0]}},
    }
    shares = power_shares(history.days, _power_price())
    # December: 7 instead of 4.1 kW at 6 € per kW with VAT, 17.40 €, shared out by how
    # far the uncontrolled peaks lie above 4.1 kW: 0.9, 0.4 and 2.9 kW.
    assert [shares[f"2026-12-0{day}"].slems_eur for day in (1, 2, 3)] == pytest.approx(
        [17.4 * 0.9 / 4.2, 17.4 * 0.4 / 4.2, 17.4 * 2.9 / 4.2]
    )
    # The batteries 8 against 7 kW: only the 3rd lies above what the uncontrolled plant is billed for.
    assert [shares[f"2026-12-0{day}"].battery_eur for day in (1, 2, 3)] == pytest.approx([0.0, 0.0, 6.0])
    assert (shares["2026-12-01"].month_actual_kw, shares["2026-12-01"].month_usual_kw) == (4.1, 7.0)
    # A new month starts anew; without the plant without batteries on every day, no share of them.
    assert shares["2027-01-01"].slems_eur == pytest.approx(6.0) and shares["2027-01-01"].battery_eur is None
    result = report(history, [], date(2026, 12, 4), date(2026, 12, 1), _power_price())
    assert result["totals"]["power_eur"] == result["power_price"]["saving_eur"] == 17.4
    assert result["totals"]["battery_power_eur"] == 6.0
    assert result["days"][1]["peaks"] == {
        "actual_kw": 4.0, "usual_kw": 4.5, "no_battery_kw": 5.0, "month_actual_kw": 4.1, "month_usual_kw": 7.0,
    }


def test_days_before_the_record_count_with_their_measured_peak() -> None:
    history = ControlHistory()
    history.days = {
        "2026-12-12": {"closed": {"cost_eur": 3.0, "usual_peaks_kw": [4.2], "peaks_kw": [2.6], "no_battery_peaks_kw": [4.4]}},
        "2026-12-13": {"closed": {"cost_eur": 3.0, "usual_peaks_kw": [4.8], "peaks_kw": [4.1], "no_battery_peaks_kw": [4.8]}},
    }
    # 4.3 kW on the 10th are billed in any case: 4.8 instead of 4.3 kW, not instead of 4.1.
    measured = {"2026-12-10": [4.3], "2026-11-30": [9.0], "2026-12-13": [9.0]}
    result = report(history, [], date(2026, 12, 14), date(2026, 12, 8), _power_price(), 0.0, measured)
    assert (result["power_price"]["usual_kw"], result["power_price"]["actual_kw"]) == (4.8, 4.3)
    assert result["power_price"]["saving_eur"] == result["totals"]["power_eur"] == 3.0
    # The 12th stays below 4.3 kW without SLEMS, too.
    assert [row["power_eur"] for row in result["days"]] == pytest.approx([3.0, 0.0])


def test_with_several_billed_peaks_a_peak_both_plants_have_gets_nothing() -> None:
    days = {
        "2026-12-01": {"closed": {"usual_peaks_kw": [10.0], "peaks_kw": [10.0]}},
        "2026-12-02": {"closed": {"usual_peaks_kw": [5.0], "peaks_kw": [1.0]}},
        "2026-12-03": {"closed": {"usual_peaks_kw": [3.0], "peaks_kw": [3.0]}},
    }
    # The mean of the two highest: 7.5 instead of 6.5 kW, all by the 2nd.
    shares = power_shares(days, _power_price(2))
    assert [share.slems_eur for share in shares.values()] == pytest.approx([0.0, 6.0, 0.0])


def test_a_month_slems_made_dearer_counts_on_the_days_of_its_own_peaks() -> None:
    days = {
        "2026-12-01": {"closed": {"usual_peaks_kw": [4.0], "peaks_kw": [3.0]}},
        "2026-12-02": {"closed": {"usual_peaks_kw": [3.5], "peaks_kw": [4.5]}},
    }
    shares = power_shares(days, _power_price())
    assert [share.slems_eur for share in shares.values()] == pytest.approx([0.0, -3.0])
    # Equal bills: nothing to share out.
    days["2026-12-02"]["closed"]["peaks_kw"] = [4.0]
    assert [share.slems_eur for share in power_shares(days, _power_price()).values()] == [0.0, 0.0]


def test_energy_charged_from_the_grid_takes_the_room_of_pv_surplus() -> None:
    history = ControlHistory()
    observe(history, at(1, 23, 0))
    # The evening before: 30 minutes of charging from the grid at 2 kW.
    for minute in range(1, 31):
        observe(history, at(1, 23, minute), strategy="grid_charge", battery_w=2000.0, grid_w=3000.0)
    assert history.days["2026-12-01"]["grid_stored_wh"] == pytest.approx(1000)
    # The next day goes on from it: 0.4 kWh delivered, 12 minutes at 1.5 kW of which 1 kW is PV.
    for minute in range(1, 13):
        observe(history, at(2, 7, minute), battery_w=-2000.0)
    for minute in range(1, 13):
        observe(history, at(2, 11, minute), strategy="grid_charge", battery_w=1500.0, grid_w=500.0)
    # Charging from PV adds nothing.
    observe(history, at(2, 12, 0), battery_w=3000.0, grid_w=0.0)
    observe(history, at(2, 12, 1), battery_w=3000.0, grid_w=0.0)
    day = history.days["2026-12-02"]
    assert day["grid_stored_wh"] == pytest.approx(1000 - 400 + 100)
    assert "grid_stored_full_wh" not in day
    # Full: what is in the batteries from the grid then; 0.3 kWh exported afterwards.
    observe(history, at(2, 13, 0), full=True, soc_pct=100.0)
    for minute in range(1, 31):
        observe(history, at(2, 13, minute), full=True, soc_pct=100.0, grid_w=-600.0)
    assert day["grid_stored_full_wh"] == pytest.approx(700)
    assert day["export_full_wh"] == pytest.approx(300)
    run = {"start": at(2, 0).isoformat(), "end": at(2, 15).isoformat(), "saving_eur": 0.1, "acts": ["grid_charge"]}
    assert judge_day("2026-12-02", {**day, "price_runs": [run]}, None, None, date(2026, 12, 5))["price"]["displaced_wh"] == 300
    # A day without charging from the grid records nothing.
    plain = ControlHistory()
    observe(plain, at(2, 12, 0))
    observe(plain, at(2, 12, 1), battery_w=-500.0)
    assert "grid_stored_wh" not in plain.days["2026-12-02"]


def test_export_with_full_batteries_and_import_at_the_threshold_are_recorded() -> None:
    history = ControlHistory()
    observe(history, at(2, 12, 0))
    observe(history, at(2, 12, 1), full=True, grid_w=-600.0, soc_pct=100.0)
    observe(history, at(2, 12, 2), full=False, grid_w=-600.0)
    # A run of the price aware control: import at the threshold (30 %) counts, above it not.
    observe(history, at(2, 18, 0), soc_pct=30.3, grid_w=1200.0, price_floor_pct=30.0)
    observe(history, at(2, 18, 1), soc_pct=30.3, grid_w=1200.0, price_floor_pct=30.0)
    observe(history, at(2, 18, 2), soc_pct=45.0, grid_w=1200.0, price_floor_pct=30.0)
    observe(history, at(2, 18, 3), soc_pct=30.0, grid_w=1200.0)
    day = history.days["2026-12-02"]
    assert day["export_full_wh"] == pytest.approx(10)
    # Two minutes at 1.2 kW at the threshold.
    assert day["price_floor_import_wh"] == pytest.approx(40)
    record = {**day, "price_runs": [{"start": at(2, 17).isoformat(), "end": at(2, 21).isoformat(), "saving_eur": 0.2, "acts": []}]}
    assert judge_day("2026-12-02", record, None, None, date(2026, 12, 5))["price"]["floor_wh"] == 40


def test_displaced_pv_makes_the_holding_too_much_and_costs() -> None:
    record = {**RECORD, "closed": {"hold_cost_eur": 0.05, "pv_displaced_wh": 800.0, "pv_displaced_eur": 0.15}}
    peak = judge_day("2026-12-02", record, _peak_row(), None, date(2026, 12, 5))["peak"]
    assert peak["verdict"] == "much" and peak["displaced_wh"] == 800
    assert peak["hold_cost_eur"] == pytest.approx(0.2)
    # Little displaced: as before.
    record["closed"]["pv_displaced_wh"] = 100.0
    assert judge_day("2026-12-02", record, _peak_row(), None, date(2026, 12, 5))["peak"]["verdict"] == "good"


def test_energy_charged_for_peaks_during_a_price_run_costs_only_once() -> None:
    history = ControlHistory()
    history.days["2026-12-02"] = {**RECORD, "closed": {"hold_cost_eur": 0.07, "pv_displaced_eur": 0.02}}

    def cost() -> float:
        record = history.days["2026-12-02"]
        return judge_day("2026-12-02", record, _peak_row(), None, date(2026, 12, 5))["peak"]["hold_cost_eur"]

    assert cost() == pytest.approx(0.09)
    # 400 of the 700 Wh charged during a run that ended on the next day.
    history.add_price_run(at(2, 20), at(3, 8), 0.3, ["price_hold"], {"2026-12-02": 400.0})
    assert cost() == pytest.approx(0.03 + 0.02)
    history.add_price_run(at(2, 10), at(2, 14), 0.1, ["price_hold"], {"2026-12-02": 350.0})
    assert cost() == pytest.approx(0.02)


def test_peak_shaving_and_the_cap_act_by_the_energy_they_move() -> None:
    # Peak shaving held its strategy all day but moved little: no action.
    record = {"strategies": {"peak_shaving": 83000.0, "peak_charge": 240.0}}
    assert not acted(record, {"charged_wh": 168, "delivered_wh": 32})
    assert acted(record, {"charged_wh": 1047, "delivered_wh": 357})
    # Without its record the energy of peak shaving is not known.
    assert acted(record)
    assert acted({"strategies": {"feed_in_cap": 3600.0}, "cap_absorbed_wh": 400.0})
    assert not acted({"strategies": {"feed_in_cap": 3600.0}, "cap_absorbed_wh": 100.0})
    # The other controls by their time, a price run always.
    assert acted({"strategies": {"night_discharge": 120.0}})
    assert acted({"strategies": {}, "price_runs": [{"saving_eur": 0.1}]})
    days = {
        "2026-12-14": {"strategies": record["strategies"], "closed": {"model_diff_eur": -0.07}},
        "2026-12-13": {"strategies": record["strategies"], "closed": {"model_diff_eur": -0.11}},
    }
    peaks = {"2026-12-14": {"charged_wh": 168, "delivered_wh": 32}, "2026-12-13": {"charged_wh": 1047, "delivered_wh": 357}}
    assert uncertainty_per_hour(days, date(2026, 12, 16), peaks) == (pytest.approx(0.07 / 24), 1)


def test_the_other_controls_are_judged() -> None:
    record = {
        **RECORD,
        "enabled": ["feed_in_cap", "night_discharge"],
        "observed_s": 86400.0,
        "strategies": {"grid_friendly": 3600.0, "feed_in_cap": 1800.0},
        "soc_max": 96.0,
        "cap_absorbed_wh": 1600.0,
        "cap_over_wh": 20.0,
        "cap_excess_wh": 20.0,
        "cap_export_wh": 300.0,
        "morning": {"planned": "09:10", "until": "10:40", "import_wh": 1800.0, "soc_pct": 10.0},
        "price_runs": [
            {"start": at(1, 22).isoformat(), "end": at(2, 8).isoformat(), "saving_eur": 0.5, "acts": ["price_hold"]},
            {"start": at(2, 12).isoformat(), "end": at(2, 13).isoformat(), "saving_eur": -0.62, "acts": []},
        ],
        "targets": {
            "a": {"name": "Boiler", "result": "missed", "controlled": True},
            "b": {"name": "Wallbox", "result": "met", "controlled": True},
            # Its control is switched off: not judged.
            "c": {"name": "Dehumidifier", "result": "missed", "controlled": False},
        },
        "consumers": {"a": {"name": "Boiler", "wh": 3000.0, "grid_wh": 3000.0}, "b": {"name": "W", "wh": 4000.0, "grid_wh": 1000.0}},
        "forecast_load_wh": 20000.0,
        "closed": {
            "cost_eur": 4.1, "usual_curtailed_wh": 1500.0, "cap_saving_eur": 0.09, "cap_export_cost_eur": 0.01,
            "usual_full": True,
            "pv_wh": 6200.0, "pv_forecast_wh": 10000.0, "load_wh": 21000.0,
        },
    }
    row = judge_day("2026-12-02", record, None, None, date(2026, 12, 5))
    assert row["peak"] is None and not row["running"]
    assert row["enabled"] == ["feed_in_cap", "night_discharge"]
    assert row["price"]["verdict"] == "loss" and row["price"]["saving_eur"] == -0.12
    assert row["cap"] == {
        "verdict": "good", "absorbed_wh": 1600, "over_wh": 20, "export_wh": 300, "export_cost_eur": 0.01,
        "expected_wh": None, "above_wh": None, "usual_curtailed_wh": 1500, "saving_eur": 0.09,
    }
    assert row["grid_friendly"] == {"verdict": "missed", "full_at": None, "missing_wh": 400}
    assert row["morning"]["verdict"] == "small" and row["morning"]["left_wh"] == 0
    assert (row["targets"]["met"], row["targets"]["total"], row["targets"]["verdict"]) == (1, 2, "missed")
    assert [item["surplus_pct"] for item in row["targets"]["items"]] == [0, 75]
    assert row["forecast"]["verdict"] == "off" and row["forecast"]["pv_pct"] == -38
    assert row["forecast"]["load_pct"] == 5
    assert row["saving_eur"] == -0.03
    # Too much left in the morning; the usual plant would not have got full either.
    record["morning"] = {"planned": "09:10", "until": "09:20", "import_wh": 50.0, "soc_pct": 40.0}
    record["closed"]["usual_full"] = False
    row = judge_day("2026-12-02", record, None, None, date(2026, 12, 5))
    assert row["morning"]["verdict"] == "large" and row["morning"]["left_wh"] == 3000
    assert row["grid_friendly"]["verdict"] == "same"
    # Controls that are off or had nothing to do have no part.
    row = judge_day("2026-12-05", {"enabled": [], "morning": record["morning"]}, None, None, date(2026, 12, 5))
    assert row["running"] and row["saving_eur"] is None
    assert all(row[part] is None for part in ("price", "cap", "grid_friendly", "morning", "targets", "forecast"))


def test_the_report_adds_up_the_period_and_the_power_price() -> None:
    history = ControlHistory()
    run = {"start": at(2, 22).isoformat(), "end": at(3, 8).isoformat(), "saving_eur": 0.8, "acts": ["grid_charge"]}
    history.days = {
        # A day without action: the model differs by 0.24 € from the measurement.
        "2026-12-01": {
            "strategies": {"self_consumption": 80000.0},
            "closed": {"cost_eur": 3.0, "no_battery_cost_eur": 4.0, "model_diff_eur": -0.24, "usual_peaks_kw": [5.0], "peaks_kw": [5.0]},
        },
        "2026-12-03": {
            **RECORD,
            "strategies": {"grid_charge": 7200.0, "peak_shaving": 600.0},
            "price_runs": [run],
            "closed": {
                "cost_eur": 2.5, "no_battery_cost_eur": 4.5, "model_diff_eur": 0.9, "hold_cost_eur": 0.1,
                "usual_peaks_kw": [6.1], "peaks_kw": [4.5],
            },
        },
        "2026-12-04": {"strategies": {"self_consumption": 600.0}},
        # Not in the period, but in the month of the power price.
        "2026-11-30": {"closed": {"cost_eur": 9.0, "usual_peaks_kw": [9.0], "peaks_kw": [9.0]}},
    }
    assert not acted(history.days["2026-12-01"]) and acted(history.days["2026-12-03"])
    assert uncertainty_per_hour(history.days, date(2026, 12, 4)) == (pytest.approx(0.01), 1)
    result = report(
        history, [_peak_row(day="2026-12-03"), _peak_row(day="2026-12-02")], date(2026, 12, 4),
        date(2026, 12, 1), _power_price(),
    )
    assert [row["day"] for row in result["days"]] == ["2026-12-04", "2026-12-03", "2026-12-02", "2026-12-01"]
    assert result["days"][0]["running"] and result["days"][0]["cost_eur"] is None
    # A day only peak shaving recorded has its judgement, but no costs.
    assert result["days"][2]["peak"]["verdict"] == "good" and result["days"][2]["saving_eur"] is None
    assert result["days"][1]["saving_eur"] == 0.7 and result["days"][1]["usual_cost_eur"] == 3.2
    assert result["totals"] == {
        "days": 2, "cost_eur": 5.5, "usual_cost_eur": 6.2, "saving_eur": 0.7, "price_eur": 0.8, "cap_eur": 0.0,
        "hold_eur": 0.1, "no_battery_cost_eur": 8.5, "battery_eur": 2.3, "uncertainty_eur": 0.1, "model_days": 1,
        # 6.1 instead of 5.0 kW saved 6.60 € in December, all of it on the 3rd.
        "power_eur": 6.6, "battery_power_eur": None, "total_eur": 7.3, "protect_starts": 0, "protect_wh": 0,
    }
    # The higher of the two days counts on both sides: 6.1 against 5.0 kW; without
    # batteries only once every day has it.
    assert result["power_price"] == {
        "month": "2026-12", "days": 2, "usual_kw": 6.1, "actual_kw": 5.0, "saving_eur": pytest.approx(6.6),
        "no_battery_kw": None, "battery_saving_eur": None,
    }
    history.days["2026-12-01"]["closed"]["no_battery_peaks_kw"] = [7.5]
    history.days["2026-12-03"]["closed"]["no_battery_peaks_kw"] = [6.9]
    power = report(history, [], date(2026, 12, 4), date(2026, 12, 1), _power_price())["power_price"]
    assert power["no_battery_kw"] == 7.5 and power["battery_saving_eur"] == pytest.approx(1.4 * 5 * 1.2)
    assert report(history, [], date(2026, 12, 4), date(2026, 12, 1))["power_price"] is None
