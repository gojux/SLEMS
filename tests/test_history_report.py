"""Closing the days of the history and the report of the websocket."""

from datetime import date, datetime, timedelta
from types import SimpleNamespace

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems import history_report
from custom_components.slems.const import CONF_GRID_POWER_ENTITY
from custom_components.slems.control_history import ControlHistory
from custom_components.slems.energy_history import GridEnergy
from custom_components.slems.grid_quarters import GridQuarters
from custom_components.slems.power_peak import PowerPrice
from custom_components.slems.price_backtest import BacktestBattery
from custom_components.slems.tariff import Group, Side, TariffItem, Unit

BATTERY = BacktestBattery(
    capacity_wh=10000.0, min_wh=1000.0, full_wh=10000.0, max_charge_w=2500.0, max_discharge_w=2500.0,
    efficiency=0.9, wear_ct=0.0, grid_charge=False, grid_max_wh=9000.0,
)
DAY = date(2026, 12, 2)


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=dt_util.get_default_time_zone())


def _pv(moment: datetime) -> float:
    return 4000.0 if 11 <= moment.hour < 14 else 0.0


@pytest.fixture
def coordinator(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A plant with 1 kW of consumption all day and 4 kW of PV from 11 to 14."""
    history = ControlHistory()
    history.days["2026-12-02"] = {
        "start_wh": 1000.0, "start_s": 10, "end_wh": 1000.0, "enabled": ["feed_in_cap"], "cap_limit_w": 400.0,
    }
    price = PowerPrice(
        (TariffItem(name="Power", unit=Unit.KW_MONTH, price=5.0, side=Side.IMPORT, group=Group.GRID),),
        vat_pct=20.0, percent_pct=0.0,
    )

    async def means(_hass, _ids, start, end, period="hour"):
        step = timedelta(minutes=5) if period == "5minute" else timedelta(hours=1)
        starts = []
        moment = start
        while moment < end:
            starts.append(moment)
            moment += step
        return {
            "sensor.house": {dt_util.as_utc(s): 1000.0 for s in starts},
            "sensor.pv": {dt_util.as_utc(s): _pv(s) for s in starts},
        }

    async def grid_energy(_hass, start, end, **_kwargs):
        # As the usual plant from empty batteries: they cover six hours and a bit after the PV.
        imported = {at(2, hour): 1000.0 for hour in (*range(11), 21, 22, 23)} | {at(2, 20): 925.0}
        exported = {at(2, hour): 500.0 for hour in (11, 12, 13)}
        return GridEnergy(imported, exported, {}, counters=True)

    def prices(_tariff, _market, start, end, side=Side.IMPORT):
        return {at(2, hour): 30.0 if side is Side.IMPORT else 8.0 for hour in range(24)}

    monkeypatch.setattr(history_report, "async_statistic_means", means)
    monkeypatch.setattr(history_report, "async_grid_energy", grid_energy)
    monkeypatch.setattr(history_report, "hourly_import_prices", prices)
    monkeypatch.setattr(history_report, "configured_tariffs", lambda _entry: {"t": object()})
    monkeypatch.setattr(history_report, "power_price", lambda tariff, _day: price if tariff else None)
    monkeypatch.setattr(history_report, "recorded_powers", lambda *_args: {at(2, 18): 0.8, at(2, 19): 0.7})
    return SimpleNamespace(
        hass=None,
        config_entry=SimpleNamespace(options={CONF_GRID_POWER_ENTITY: "sensor.grid"}, data={}),
        control_history=history,
        peak_history=SimpleNamespace(days={"2026-12-02": {"charged_wh": 1000.0}}, summary=lambda _quarters: []),
        pv_accuracy=SimpleNamespace(days={"2026-12-02": {"forecast_wh": 10000.0, "actual_wh": 11800.0}}),
        grid_quarters=GridQuarters(),
        market_prices=None,
        history_sources=lambda: SimpleNamespace(house=("sensor.none", "sensor.house"), pv=("sensor.pv",)),
        backtest_battery=lambda: BATTERY,
    )


async def test_a_day_is_closed_with_costs_and_the_usual_plant(
    coordinator: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(dt_util, "now", lambda: at(3, 0, 40))
    # The statistics of the last hour are not there yet.
    assert not await history_report.async_close_days(coordinator)
    monkeypatch.setattr(dt_util, "now", lambda: at(3, 1, 40))
    assert await history_report.async_close_days(coordinator)
    closed = coordinator.control_history.days["2026-12-02"]["closed"]
    assert closed["hours"] == 24
    assert (closed["load_wh"], closed["import_wh"], closed["export_wh"]) == (24000.0, 14925.0, 1500.0)
    # The PV energy as the forecast accuracy recorded it.
    assert (closed["pv_wh"], closed["pv_forecast_wh"]) == (11800.0, 10000.0)
    assert closed["cost_eur"] == pytest.approx(14.925 * 0.30 - 1.5 * 0.08)
    assert closed["no_battery_cost_eur"] == pytest.approx(21 * 0.30 - 9 * 0.08)
    # The recorded day is the usual plant: the model agrees.
    assert closed["model_diff_eur"] == pytest.approx(0.0, abs=1e-6)
    assert closed["usual_full"] is False and closed["usual_end_wh"] == pytest.approx(1000.0, abs=1.0)
    # 500 W of export against a cap of 400 W for three hours, at 8 ct.
    assert closed["usual_curtailed_wh"] == pytest.approx(300.0)
    assert closed["cap_saving_eur"] == pytest.approx(0.024)
    # 4 kW of PV less 1 kW of consumption less the 400 W limit for three hours.
    assert closed["cap_above_wh"] == pytest.approx(7800.0)
    assert closed["usual_peaks_kw"] == [pytest.approx(1.0)] and closed["peaks_kw"] == [0.8]
    # Without batteries the house draws its whole consumption in the evening.
    assert closed["no_battery_peaks_kw"] == [pytest.approx(1.0)]
    assert closed["version"] == 2
    # 1 kWh charged for peaks: 19 % lost at 30 ct.
    assert closed["hold_cost_eur"] == pytest.approx(0.057)
    assert not await history_report.async_close_days(coordinator)


async def test_without_batteries_import_and_export_within_an_hour_do_not_cancel_out(
    coordinator: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    hourly_means = history_report.async_statistic_means

    async def means(hass, ids, start, end, period="hour"):
        result = await hourly_means(hass, ids, start, end, period)
        if period == "5minute":
            # From 15 to 16 a cloud: first 6 kW of PV for half an hour, then none.
            for moment in result["sensor.pv"]:
                if dt_util.as_local(moment).hour == 15:
                    result["sensor.pv"][moment] = 6000.0 if dt_util.as_local(moment).minute < 30 else 0.0
        else:
            for moment in result["sensor.pv"]:
                if dt_util.as_local(moment).hour == 15:
                    result["sensor.pv"][moment] = 3000.0
        return result

    monkeypatch.setattr(history_report, "async_statistic_means", means)
    monkeypatch.setattr(dt_util, "now", lambda: at(3, 1, 40))
    assert await history_report.async_close_days(coordinator)
    closed = coordinator.control_history.days["2026-12-02"]["closed"]
    # The hourly mean nets 2 kWh of export against 0 kWh of import in that hour; the
    # 5 minutes see 2.5 kWh exported and 0.5 kWh imported.
    assert closed["no_battery_cost_eur"] == pytest.approx(20.5 * 0.30 - 11.5 * 0.08)


def test_displaced_pv_is_at_most_what_slems_held_more_than_the_usual_plant() -> None:
    history = ControlHistory()
    history.days = {
        "2026-12-01": {"closed": {"usual_end_wh": 500.0, "version": 2}},
        "2026-12-02": {"enabled": ["peak_shaving"], "start_wh": 2000.0, "start_s": 10, "export_full_wh": 2400.0},
    }
    assert history_report.pv_displaced_wh(history, DAY) == 1500.0
    history.days["2026-12-02"]["export_full_wh"] = 800.0
    assert history_report.pv_displaced_wh(history, DAY) == 800.0
    # Energy charged from the grid by the price aware control took the room of 0.5 kWh: its runs count that.
    history.days["2026-12-02"]["grid_stored_full_wh"] = 500.0
    assert history_report.pv_displaced_wh(history, DAY) == 300.0
    history.days["2026-12-02"]["grid_stored_full_wh"] = 3000.0
    assert history_report.pv_displaced_wh(history, DAY) == 0.0
    del history.days["2026-12-02"]["grid_stored_full_wh"]
    # Not measured from the start of the day, or without peak shaving: unknown.
    history.days["2026-12-02"]["start_s"] = 3600
    assert history_report.pv_displaced_wh(history, DAY) is None
    history.days["2026-12-02"].update(start_s=10, enabled=[])
    assert history_report.pv_displaced_wh(history, DAY) is None


async def test_a_day_is_closed_with_the_costs_of_displaced_pv(
    coordinator: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    coordinator.control_history.days["2026-12-02"].update(enabled=["peak_shaving"], export_full_wh=800.0)
    coordinator.control_history.days["2026-12-01"] = {"closed": {"usual_end_wh": 0.0, "version": 2}}
    monkeypatch.setattr(dt_util, "now", lambda: at(3, 1, 40))
    assert await history_report.async_close_days(coordinator)
    closed = coordinator.control_history.days["2026-12-02"]["closed"]
    # Stored, 0.8 kWh would have saved 0.9 × 30 ct each instead of earning 8 ct.
    assert closed["pv_displaced_wh"] == 800.0
    assert closed["pv_displaced_eur"] == pytest.approx(0.8 * (0.9 * 0.30 - 0.08))


async def test_the_feed_in_cap_saving_is_less_what_was_fed_in_to_make_room(
    coordinator: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    coordinator.control_history.days["2026-12-02"]["cap_export_wh"] = 90.0
    monkeypatch.setattr(dt_util, "now", lambda: at(3, 1, 40))
    assert await history_report.async_close_days(coordinator)
    closed = coordinator.control_history.days["2026-12-02"]["closed"]
    # 90 Wh fed in need 90 / 0.81 = 111.1 Wh of the kept PV: 21.1 Wh at 8 ct are not a saving.
    assert closed["cap_export_cost_eur"] == pytest.approx(0.0211 * 0.08, abs=1e-5)
    assert closed["cap_saving_eur"] == pytest.approx(0.024 - 0.0211 * 0.08, abs=1e-5)


async def test_an_incomplete_day_waits_and_is_closed_with_what_there_is_later(
    coordinator: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def means(_hass, _ids, start, _end, period="hour"):
        return {"sensor.house": {dt_util.as_utc(start + timedelta(hours=h)): 1000.0 for h in range(6)}}

    monkeypatch.setattr(history_report, "async_statistic_means", means)
    monkeypatch.setattr(dt_util, "now", lambda: at(3, 1, 40))
    assert not await history_report.async_close_days(coordinator)
    monkeypatch.setattr(dt_util, "now", lambda: at(4, 1, 40))
    assert await history_report.async_close_days(coordinator)
    closed = coordinator.control_history.days["2026-12-02"]["closed"]
    assert closed["hours"] == 6 and "model_diff_eur" not in closed and "usual_end_wh" not in closed


def test_the_report_covers_the_period(coordinator: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dt_util, "now", lambda: at(20, 12))
    result = history_report.history_report(coordinator, "30")
    assert (result["period"], result["first"], result["today"]) == ("30", "2026-11-21", "2026-12-20")
    assert [row["day"] for row in result["days"]] == ["2026-12-02"]
    assert history_report.history_report(coordinator, "7")["days"] == []
    assert history_report.history_report(coordinator, "month")["first"] == "2026-12-01"


def test_the_measured_peaks_fill_the_days_without_a_record(
    coordinator: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    def powers(_quarters, start, end, _interval):
        asked.append(dt_util.as_local(dt_util.utc_from_timestamp(start)).date())
        return {at(1, 18): 4.3, at(1, 19): 2.0} if asked[-1] == date(2026, 12, 1) else {}

    monkeypatch.setattr(history_report, "recorded_powers", powers)
    coordinator.control_history.days["2026-12-02"]["closed"] = {"usual_peaks_kw": [5.0], "peaks_kw": [4.0]}
    price = history_report.power_price(object(), DAY)
    # From the start of the month until yesterday, without the closed day.
    assert history_report.measured_peaks(coordinator, price, DAY, date(2026, 12, 4)) == {"2026-12-01": [4.3]}
    assert asked == [date(2026, 12, 1), date(2026, 12, 3)]
    assert history_report.measured_peaks(coordinator, None, DAY, date(2026, 12, 4)) == {}
