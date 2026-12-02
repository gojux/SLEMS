"""The record per day of peak shaving with a power price."""

from datetime import datetime, timedelta

import pytest

from homeassistant.util import dt as dt_util

from custom_components.slems.grid_quarters import GridQuarters
from custom_components.slems.peak_history import KEEP_DAYS, PeakHistory, highest_quarter


@pytest.fixture(autouse=True)
def vienna() -> None:
    dt_util.set_default_time_zone(dt_util.get_time_zone("Europe/Vienna"))


def at(day: int, hour: int, minute: int = 0, second: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=dt_util.get_default_time_zone())


def observe(history: PeakHistory, moment: datetime, **changes) -> bool:
    values = {
        "limit_w": 4000.0, "threshold_pct": 25.0, "soc_pct": 40.0, "month_peak_kw": 2.39,
        "charge_w": 0.0, "discharge_w": 0.0,
    }
    values.update(changes)
    return history.observe(moment, **values)


def test_a_day_keeps_the_ranges_and_adds_up_the_energy() -> None:
    history = PeakHistory()
    assert observe(history, at(2, 9))  # the first observation is due for saving
    assert not observe(history, at(2, 9, 0, 30), threshold_pct=30.2, soc_pct=26.0, charge_w=1200.0)
    observe(history, at(2, 9, 1), limit_w=3444.0, soc_pct=27.0, charge_w=1200.0)
    observe(history, at(2, 9, 1, 30), discharge_w=600.0, month_peak_kw=2.45)
    day = history.summary()[0]
    assert day["day"] == "2026-12-02"
    assert (day["limit_w_min"], day["limit_w_max"]) == (3444, 4000)
    assert (day["threshold_pct_min"], day["threshold_pct_max"]) == (25.0, 30.2)
    assert (day["soc_pct_min"], day["soc_pct_max"]) == (26.0, 40.0)
    # Two times 30 s at 1200 W, once 30 s at 600 W.
    assert day["charged_wh"] == 20 and day["delivered_wh"] == 5
    assert day["month_peak_kw"] == 2.45
    # Saved again in the next quarter hour.
    assert observe(history, at(2, 9, 15))


def test_a_pause_is_not_counted_as_energy_and_a_new_day_starts_a_new_record() -> None:
    history = PeakHistory()
    observe(history, at(2, 23, 0), charge_w=1000.0)
    # An hour without observations (Home Assistant restarted): at most a minute counts.
    observe(history, at(3, 0, 0), charge_w=1000.0)
    days = history.summary()
    assert [day["day"] for day in days] == ["2026-12-02", "2026-12-03"]
    assert days[0]["charged_wh"] == 0 and days[1]["charged_wh"] == pytest.approx(17, abs=1)


def test_the_record_survives_a_restart_and_old_days_go() -> None:
    history = PeakHistory()
    observe(history, at(2, 9), soc_pct=33.0)
    restored = PeakHistory.from_dict(history.as_dict())
    assert restored.summary() == history.summary()
    assert PeakHistory.from_dict(None).summary() == []
    assert PeakHistory.from_dict({"days": {"no date": {"soc_pct_min": 1}, "2026-12-02": {"soc_pct_min": "x"}}}).days == {}
    restored.days["2026-10-01"] = {"soc_pct_min": 20.0}
    restored.prune(at(2, 9).date())
    assert "2026-10-01" not in restored.days and "2026-12-02" in restored.days
    assert KEEP_DAYS >= 31


def test_the_highest_quarter_hour_of_a_day_comes_from_the_recorded_quarters() -> None:
    quarters = GridQuarters()
    start = at(2, 8).timestamp()
    # 08:00 2 kW, 08:15 3.6 kW, 08:30 1 kW, a value every minute.
    for minute in range(46):
        power = 2000.0 if minute < 15 else 3600.0 if minute < 30 else 1000.0
        quarters.add(power, start + minute * 60)
    kw, moment = highest_quarter(quarters, at(2, 0).date())
    assert kw == pytest.approx(3.6) and moment == at(2, 8, 15)
    assert highest_quarter(quarters, at(3, 0).date()) is None
    history = PeakHistory()
    observe(history, at(2, 9))
    day = history.summary(quarters)[0]
    assert day["highest_quarter_kw"] == 3.6 and day["highest_quarter_start"] == "08:15"
    assert history.summary()[0]["highest_quarter_kw"] is None
