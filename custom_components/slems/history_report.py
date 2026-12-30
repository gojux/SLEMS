"""The history tab: closing the days of the record and the report for the dashboard.

``async_close_days`` closes the days of ``control_history`` that are over,
once their statistics exist (called every hour):

* the recorded grid import and export of the day and their costs with the
  current tariff (per hour, as the measured saving of the price aware control),
* the plant without batteries per 5 minutes (per hour where those are
  missing, which nets import and export within the hour): its costs and,
  with a power price, its highest intervals,
* the usual plant per hour from the measured state of charge at midnight:
  on a day without any action its costs should equal the recorded ones, the
  difference (with the energy left in the batteries at its import price) is
  the inaccuracy of the model,
* the usual plant per 5 minutes, going on where it ended the day before:
  whether it got full, what the feed-in cap would have curtailed and, with a
  power price, its highest intervals next to the recorded ones,
* the costs of holding energy for peaks: the losses and the wear of what was
  charged from the grid for them, and the PV surplus the held energy left no
  room for (``pv_displaced_wh``),
* the feed-in cap: the energy kept from curtailment at the credit, less the
  losses and the wear of the battery energy fed in to make room for it.

``slems/history`` returns ``control_history.report`` for a period.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .const import (
    CONF_GRID_EXPORT_ENERGY_ENTITY,
    CONF_GRID_IMPORT_ENERGY_ENTITY,
    CONF_GRID_POWER_ENTITY,
    CONF_GRID_POWER_INVERTED,
    DOMAIN,
)
from .control_history import ControlHistory, highest, interval_powers, play_usual, report
from .energy_history import async_grid_energy
from .forecast import async_statistic_means, sum_series
from .local_time import HOUR, next_start
from .peak_shaving import cushion_wh
from .power_peak import PowerPrice, power_price, recorded_powers
from .price_backtest import BacktestBattery, run_cost
from .price_chart import hourly_import_prices
from .pv_forecast import hourly
from .tariff import Side, Tariff
from .tariff_comparison import configured_tariffs
from .util import async_register_websocket_once

if TYPE_CHECKING:
    from .coordinator import SlemsCoordinator

STEP_S = 300
# A day counts as complete with this many hours of house consumption; an
# incomplete one is closed with what there is once it is older than yesterday.
COMPLETE_HOURS = 23
# The measured state of charge at midnight counts when the first observation
# of the day came this early (s).
START_WITHIN_S = 600
# The usual plant per 5 minutes needs this many of them.
MIN_STEPS = 20 * 12
PERIODS = {"7": 7, "14": 14, "30": 30}


def _tariff(coordinator: SlemsCoordinator) -> Tariff | None:
    return next(iter(configured_tariffs(coordinator.config_entry).values()), None)


async def async_close_days(coordinator: SlemsCoordinator) -> bool:
    """Close the days that are over; returns whether one was closed."""
    history = coordinator.control_history
    now = dt_util.now()
    # The statistics of the last hour of a day exist a while after midnight.
    if now.hour < 1:
        return False
    days = history.needs_closing(now.date())
    if not days:
        return False
    tariff = _tariff(coordinator)
    battery = coordinator.backtest_battery()
    closed = False
    for day in days:
        values = await _async_day_values(coordinator, day, now.date(), tariff, battery)
        if values is not None:
            history.close(day, values)
            closed = True
    return closed


async def _async_day_values(
    coordinator: SlemsCoordinator,
    day: date,
    today: date,
    tariff: Tariff | None,
    battery: BacktestBattery | None,
) -> dict[str, Any] | None:
    hass = coordinator.hass
    config = coordinator.config_entry.options or coordinator.config_entry.data
    record = coordinator.control_history.days.get(day.isoformat(), {})
    start = dt_util.start_of_local_day(day)
    end = dt_util.start_of_local_day(day + timedelta(days=1))
    sources = coordinator.history_sources()
    means = await async_statistic_means(hass, [*sources.house, *sources.pv], start, end)
    load_means = next((means[i] for i in sources.house if means.get(i)), None)
    if not load_means or (len(load_means) < COMPLETE_HOURS and day >= today - timedelta(days=1)):
        return None
    load = hourly({h: max(0.0, v) for h, v in load_means.items()})
    pv = hourly({h: max(0.0, v) for h, v in sum_series(means.get(p, {}) for p in sources.pv).items()})
    energy = await async_grid_energy(
        hass, start, end,
        import_entity=config.get(CONF_GRID_IMPORT_ENERGY_ENTITY),
        export_entity=config.get(CONF_GRID_EXPORT_ENERGY_ENTITY),
        grid_power_entity=config[CONF_GRID_POWER_ENTITY],
        grid_inverted=config.get(CONF_GRID_POWER_INVERTED, False),
        quarters=coordinator.grid_quarters,
    )
    imported = hourly(energy.imported)
    exported = hourly(energy.exported)
    hours: list[datetime] = []
    hour = start
    while hour < end:
        if hour in load:
            hours.append(hour)
        hour = next_start(hour, HOUR)
    values: dict[str, Any] = {
        "hours": len(hours),
        "load_wh": sum(load[h] for h in hours),
        "pv_wh": sum(pv.get(h, 0.0) for h in hours),
        "import_wh": sum(imported.values()),
        "export_wh": sum(exported.values()),
    }
    forecast = coordinator.pv_accuracy.days.get(day.isoformat())
    if forecast is not None:
        values["pv_forecast_wh"] = forecast.get("forecast_wh")
        if forecast.get("actual_wh") is not None:
            values["pv_wh"] = forecast["actual_wh"]

    import_ct: float | None = None
    export_ct: float | None = None
    import_prices: dict[datetime, float | None] = {}
    export_prices: dict[datetime, float | None] = {}
    if tariff is not None:
        import_prices = hourly_import_prices(tariff, coordinator.market_prices, start, end)
        export_prices = hourly_import_prices(tariff, coordinator.market_prices, start, end, Side.EXPORT)
        values["cost_eur"] = run_cost(imported, exported, import_prices, export_prices) / 100
        values["no_battery_cost_eur"] = (
            run_cost(
                {h: max(0.0, load[h] - pv.get(h, 0.0)) for h in hours},
                {h: max(0.0, pv.get(h, 0.0) - load[h]) for h in hours},
                import_prices,
                export_prices,
            )
            / 100
        )
        import_ct = _mean_price(import_prices, imported)
        export_ct = _mean_price(export_prices, exported)

    if battery is not None and tariff is not None and len(hours) >= COMPLETE_HOURS:
        start_wh = record.get("start_wh")
        if start_wh is not None and record.get("start_s", START_WITHIN_S) < START_WITHIN_S:
            usual = play_usual([(load[h], pv.get(h, 0.0)) for h in hours], 1.0, battery, start_wh)
            cost = run_cost(
                dict(zip(hours, usual.import_w, strict=True)),
                dict(zip(hours, usual.export_w, strict=True)),
                import_prices,
                export_prices,
            )
            # What the usual plant has left in the batteries saves import later.
            left_wh = usual.end_wh - record.get("end_wh", usual.end_wh)
            left_eur = left_wh / 1000 * battery.efficiency * (import_ct or 0.0) / 100
            values["model_diff_eur"] = cost / 100 - left_eur - values["cost_eur"]

    if battery is not None:
        await _async_usual_steps(
            coordinator, day, start, end, tariff, battery, record, export_ct, values, (import_prices, export_prices)
        )
        peak = coordinator.peak_history.days.get(day.isoformat())
        if peak is not None and import_ct is not None:
            losses = 1 - battery.efficiency**2
            values["hold_cost_eur"] = (
                peak.get("charged_wh", 0.0) / 1000 * (import_ct * losses + battery.wear_ct) / 100
            )
        displaced = pv_displaced_wh(coordinator.control_history, day)
        if displaced is not None:
            values["pv_displaced_wh"] = displaced
            if import_ct is not None and export_ct is not None:
                # Stored, the surplus would have replaced import later; exported it earned the credit.
                values["pv_displaced_eur"] = (
                    displaced / 1000 * max(0.0, import_ct * battery.efficiency - export_ct) / 100
                )
    return values


def pv_displaced_wh(history: ControlHistory, day: date) -> float | None:
    """PV surplus the batteries could not take because of the energy held for
    peaks: exported with full batteries, at most what SLEMS had more in them at
    the start of the day than the usual plant. Not what the energy charged from
    the grid by the price aware control took the room of (in the batteries when
    they got full): that is in the measured saving of its runs. None without
    peak shaving or without a measured start."""
    record = history.days.get(day.isoformat(), {})
    start_wh = record.get("start_wh")
    usual_wh = history.usual_start_wh(day)
    if (
        "peak_shaving" not in record.get("enabled", ())
        or start_wh is None
        or usual_wh is None
        or record.get("start_s", START_WITHIN_S) >= START_WITHIN_S
    ):
        return None
    exported = max(0.0, record.get("export_full_wh", 0.0) - record.get("grid_stored_full_wh", 0.0))
    return min(exported, max(0.0, start_wh - usual_wh))


def _mean_price(prices: dict[datetime, float | None], energy: dict[datetime, float]) -> float | None:
    """Mean price (ct/kWh) weighted with ``energy``, without it the plain mean."""
    known = {hour: price for hour, price in prices.items() if price is not None}
    weight = sum(energy.get(hour, 0.0) for hour in known)
    if weight > 0:
        return sum(price * energy.get(hour, 0.0) for hour, price in known.items()) / weight
    return sum(known.values()) / len(known) if known else None


async def _async_usual_steps(
    coordinator: SlemsCoordinator,
    day: date,
    start: datetime,
    end: datetime,
    tariff: Tariff | None,
    battery: BacktestBattery,
    record: dict[str, Any],
    export_ct: float | None,
    values: dict[str, Any],
    prices: tuple[dict[datetime, float | None], dict[datetime, float | None]],
) -> None:
    """The plant without batteries and the usual plant per 5 minutes: costs
    without batteries (within an hour import and export do not cancel out as
    in the hourly means), full or not, curtailed energy, highest intervals.
    ``prices``: import price and feed-in credit per local hour."""
    sources = coordinator.history_sources()
    means = await async_statistic_means(coordinator.hass, [*sources.house, *sources.pv], start, end, "5minute")
    load = next((means[i] for i in sources.house if means.get(i)), None)
    if not load or len(load) < MIN_STEPS:
        return
    pv = sum_series(means.get(p, {}) for p in sources.pv)
    starts = sorted(load)
    net_w = [max(0.0, load[s]) - max(0.0, pv.get(s, 0.0)) for s in starts]
    price = power_price(tariff, day)
    if tariff is not None and len(starts) * STEP_S >= COMPLETE_HOURS * 3600:
        step_h = STEP_S / 3600
        import_prices, export_prices = prices
        cost_ct = 0.0
        for moment, net in zip(starts, net_w, strict=True):
            hour = dt_util.as_local(moment).replace(minute=0, second=0, microsecond=0)
            if net > 0:
                cost_ct += net * step_h / 1000 * (import_prices.get(hour) or 0.0)
            else:
                cost_ct += net * step_h / 1000 * (export_prices.get(hour) or 0.0)
        values["no_battery_cost_eur"] = cost_ct / 100
    if price is not None:
        no_battery_peaks = highest(
            price, interval_powers(starts, [max(0.0, net) for net in net_w], STEP_S, price.interval_s)
        )
        if no_battery_peaks:
            values["no_battery_peaks_kw"] = no_battery_peaks
    start_wh = coordinator.control_history.usual_start_wh(day)
    if start_wh is None:
        return
    cap_limit_w = record.get("cap_limit_w") if "feed_in_cap" in record.get("enabled", ()) else None
    usual = play_usual(
        [(max(0.0, load[s]), max(0.0, pv.get(s, 0.0))) for s in starts],
        STEP_S / 3600,
        battery,
        start_wh,
        cap_limit_w,
    )
    values["usual_end_wh"] = usual.end_wh
    values["usual_full"] = usual.full
    if cap_limit_w is not None:
        values["usual_curtailed_wh"] = usual.curtailed_wh
        # The measured surplus above the limit, against cap_expected_wh of the plan.
        values["cap_above_wh"] = sum(
            max(0.0, pv.get(s, 0.0) - max(0.0, load[s]) - cap_limit_w) for s in starts
        ) * STEP_S / 3600
        kept_wh = max(0.0, usual.curtailed_wh - record.get("cap_excess_wh", 0.0))
        if export_ct is not None:
            # Battery energy fed in to make room: refilled with the kept PV,
            # whose losses are not credited, and cycled once more.
            exported_kwh = record.get("cap_export_wh", 0.0) / 1000
            losses = 1 / battery.efficiency**2 - 1 if battery.efficiency > 0 else 0.0
            export_cost = exported_kwh * (export_ct * losses + battery.wear_ct) / 100
            values["cap_export_cost_eur"] = export_cost
            values["cap_saving_eur"] = kept_wh / 1000 * export_ct / 100 - export_cost
    if price is None:
        return
    usual_peaks = highest(price, interval_powers(starts, usual.import_w, STEP_S, price.interval_s))
    peaks = highest(
        price,
        recorded_powers(
            coordinator.grid_quarters, int(start.timestamp()), int(end.timestamp()), price.interval_s
        ),
    )
    if usual_peaks and peaks:
        values["usual_peaks_kw"] = usual_peaks
        values["peaks_kw"] = peaks


def measured_peaks(
    coordinator: SlemsCoordinator, price: PowerPrice | None, first: date, today: date
) -> dict[str, list[float]]:
    """The highest measured intervals (kW) of the days from the start of the
    month of ``first`` until yesterday that were not closed with theirs, from
    the recorded quarter hours (kept longer than the record of the tab)."""
    result: dict[str, list[float]] = {}
    day = first.replace(day=1)
    while price is not None and day < today:
        closed = coordinator.control_history.days.get(day.isoformat(), {}).get("closed") or {}
        if not (closed.get("usual_peaks_kw") and closed.get("peaks_kw")):
            start = dt_util.start_of_local_day(day)
            end = dt_util.start_of_local_day(day + timedelta(days=1))
            peaks = highest(
                price,
                recorded_powers(
                    coordinator.grid_quarters, int(start.timestamp()), int(end.timestamp()), price.interval_s
                ),
            )
            if peaks:
                result[day.isoformat()] = peaks
        day += timedelta(days=1)
    return result


def history_report(coordinator: SlemsCoordinator, period: str) -> dict[str, Any]:
    """The report for ``period``: "7", "14", "30" (days until today) or "month"."""
    today = dt_util.now().date()
    first = today.replace(day=1) if period == "month" else today - timedelta(days=PERIODS[period] - 1)
    price = power_price(_tariff(coordinator), today)
    battery = coordinator.backtest_battery()
    result = report(
        coordinator.control_history,
        coordinator.peak_history.summary(coordinator.grid_quarters),
        today,
        first,
        price,
        # For the days recorded before the cushion was.
        cushion_wh(battery.max_discharge_w, price.interval_s) if price is not None and battery is not None else 0.0,
        measured_peaks(coordinator, price, first, today),
    )
    result["period"] = period
    result["has_tariff"] = _tariff(coordinator) is not None
    return result


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    """Register ``slems/history`` once per Home Assistant run."""
    async_register_websocket_once(hass, "history", _ws_history)


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/history",
        vol.Optional("period", default="14"): vol.In([*PERIODS, "month"]),
    }
)
@callback
def _ws_history(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    entries = [
        entry
        for entry in hass.config_entries.async_entries(DOMAIN)
        if getattr(entry, "runtime_data", None) is not None
    ]
    if not entries:
        connection.send_error(msg["id"], "not_loaded", "SLEMS is not loaded")
        return
    connection.send_result(msg["id"], history_report(entries[0].runtime_data, msg["period"]))
