"""Estimate of what the price aware control would have saved (backtest).

The recorded hourly house consumption and PV production are played through a
simple battery model twice:

* *as usual*: the batteries take the PV surplus and cover the deficits in
  order (minimum and maximum state of charge, power, efficiency),
* *price aware*: the same, but every deficit run (until PV takes over again,
  at most ``MAX_RUN``) is planned with ``grid_charge.plan_grid_charge`` with
  the hourly import prices and feed-in credits of the tariff (the recordings
  are hourly): holding for the expensive hours, charging from the grid and
  feeding in from the batteries if those options are on (feeding in at most
  the export limit; without the morning reserve, as the plan knows the
  morning exactly).

Both give hourly grid import and export; priced with the tariff, their
difference is the estimated saving. The plan knows the consumption and PV of
the run exactly (perfect forecast), so the estimate is an upper bound; the
batteries' own losses at rest and the controller's deviations are left out.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
import math

from .grid_charge import HOUR, ChargeBattery, plan_grid_charge

MAX_RUN = timedelta(hours=36)
PERIOD = timedelta(hours=1)
# Judging a run (``measured_saving``): stored energies this close count as the
# same (Wh), and how long after the run they are followed until they are.
SAME_WH = 50.0
SETTLE = timedelta(hours=24)


@dataclass(frozen=True)
class BacktestBattery:
    capacity_wh: float
    min_wh: float
    full_wh: float
    max_charge_w: float
    max_discharge_w: float
    # One way efficiency.
    efficiency: float
    wear_ct: float
    grid_charge: bool
    grid_max_wh: float
    # Feeding in from the batteries beyond the deficit (option of the price
    # aware control), at most this AC power.
    battery_export: bool = False
    export_max_w: float = math.inf


def play(
    hours: Sequence[datetime],
    load_wh: Mapping[datetime, float],
    pv_wh: Mapping[datetime, float],
    battery: BacktestBattery,
    prices: Mapping[datetime, float | None] | None,
    min_gain_ct: float,
    start_wh: float | None = None,
    export_prices: Mapping[datetime, float | None] | None = None,
    stored_wh: dict[datetime, float] | None = None,
) -> tuple[dict[datetime, float], dict[datetime, float]]:
    """Grid import and export (Wh) per hour; ``prices`` None: as usual.

    ``hours`` are consecutive local hour starts; ``export_prices``: the feed-in
    credit per hour (only used with ``battery.battery_export``);
    ``stored_wh``: filled with the stored energy at the end of every hour.
    """
    eff = battery.efficiency or 1.0
    stored = (battery.min_wh + battery.full_wh) / 2 if start_wh is None else start_wh
    levels = stored_wh if stored_wh is not None else {}
    imported: dict[datetime, float] = {}
    exported: dict[datetime, float] = {}
    charge: Mapping[datetime, float] = {}
    limits: Mapping[datetime, float] = {}
    exports: Mapping[datetime, float] = {}
    planned_until: datetime | None = None
    for index, hour in enumerate(hours):
        if hour not in load_wh:
            continue
        net = load_wh[hour] - pv_wh.get(hour, 0.0)
        if net <= 0:
            # Surplus: the batteries take what fits, the rest is exported.
            take = min(-net, battery.max_charge_w, max(0.0, battery.full_wh - stored) / eff)
            stored += take * eff
            levels[hour] = stored
            imported[hour], exported[hour] = 0.0, -net - take
            planned_until = None
            continue
        if prices is not None and (planned_until is None or hour >= planned_until):
            charge, limits, exports, planned_until = _plan_run(
                hours, index, load_wh, pv_wh, battery, stored, prices, export_prices, min_gain_ct
            )
        if hour in charge:
            charged = min(charge[hour], max(0.0, battery.full_wh - stored) / eff)
            stored += charged * eff
            levels[hour] = stored
            imported[hour], exported[hour] = net + charged, 0.0
            continue
        wanted = net + exports.get(hour, 0.0)
        deliver = min(wanted, battery.max_discharge_w, max(0.0, stored - battery.min_wh) * eff)
        if hour in limits:
            deliver = min(deliver, limits[hour])
        stored -= deliver / eff
        levels[hour] = stored
        imported[hour], exported[hour] = max(0.0, net - deliver), max(0.0, deliver - net)
    return imported, exported


def _plan_run(
    hours: Sequence[datetime],
    index: int,
    load_wh: Mapping[datetime, float],
    pv_wh: Mapping[datetime, float],
    battery: BacktestBattery,
    stored: float,
    prices: Mapping[datetime, float | None],
    export_prices: Mapping[datetime, float | None] | None,
    min_gain_ct: float,
) -> tuple[Mapping[datetime, float], Mapping[datetime, float], Mapping[datetime, float], datetime]:
    """Plan of the deficit run starting at ``hours[index]`` (perfect forecast)."""
    start = hours[index]
    deficits: dict[datetime, float] = {}
    until = None
    for hour in hours[index:]:
        if hour >= start + MAX_RUN:
            break
        net = load_wh.get(hour, 0.0) - pv_wh.get(hour, 0.0)
        if net <= 0:
            until = hour
            break
        deficits[hour] = net
    end = until or start + MAX_RUN
    plan = plan_grid_charge(
        start,
        ChargeBattery(
            capacity_wh=battery.capacity_wh,
            stored_wh=stored,
            floor_wh=battery.min_wh,
            grid_max_wh=battery.grid_max_wh,
            max_charge_w=battery.max_charge_w,
            grid_charge_w=battery.max_charge_w if battery.grid_charge else 0.0,
            max_discharge_w=battery.max_discharge_w,
            efficiency=battery.efficiency,
            wear_ct=battery.wear_ct,
        ),
        deficits,
        prices,
        until,
        min_gain_ct,
        export_prices=export_prices,
        export_floor_wh=battery.min_wh,
        export_max_w=battery.export_max_w,
        battery_export=battery.battery_export and export_prices is not None,
        period=HOUR,
    )
    if plan is None:
        return {}, {}, {}, end
    return plan.charge_w, plan.limits_w, plan.export_w, end


def run_cost(
    imported: Mapping[datetime, float],
    exported: Mapping[datetime, float],
    import_prices: Mapping[datetime, float | None],
    export_prices: Mapping[datetime, float | None],
) -> float:
    """Costs (ct) of grid import minus the feed-in credit; hours without price count 0."""
    total = 0.0
    for hour, wh in imported.items():
        total += wh * (import_prices.get(hour) or 0.0) / 1000
    for hour, wh in exported.items():
        total -= wh * (export_prices.get(hour) or 0.0) / 1000
    return total


def _cost_with_wear(
    hours: Sequence[datetime],
    load_wh: Mapping[datetime, float],
    pv_wh: Mapping[datetime, float],
    grid: tuple[Mapping[datetime, float], Mapping[datetime, float]],
    battery: BacktestBattery,
    import_prices: Mapping[datetime, float | None],
    export_prices: Mapping[datetime, float | None],
) -> float:
    """Costs (ct) of ``grid`` (import, export) with the wear of the batteries: half a
    cycle for what they take and half for what they give, from the balance of each hour."""
    imported, exported = grid
    moved = sum(
        abs(load_wh[hour] - pv_wh.get(hour, 0.0) - imported.get(hour, 0.0) + exported.get(hour, 0.0))
        for hour in hours
        if hour in load_wh
    )
    return run_cost(imported, exported, import_prices, export_prices) + moved / 2 * battery.wear_ct / 1000


def measured_saving(
    hours: Sequence[datetime],
    load_wh: Mapping[datetime, float],
    pv_wh: Mapping[datetime, float],
    battery: BacktestBattery,
    start_wh: float,
    actual_import: Mapping[datetime, float],
    actual_export: Mapping[datetime, float],
    import_prices: Mapping[datetime, float | None],
    export_prices: Mapping[datetime, float | None],
    end_wh: float | None = None,
    after: Sequence[datetime] = (),
) -> float | None:
    """Saving (€) of a run: its costs *as usual* (model) minus the recorded ones,
    both with the wear of the batteries.

    ``end_wh``: the stored energy at its end. The batteries of the usual plant
    hold another amount then, and what that is worth depends on what follows
    (a sunny day fills both, on a dull one the energy replaces import). So
    both go on as usual over the hours ``after`` the run until they hold the
    same, and those costs count, too. None: ``after`` does not reach that far
    yet. After ``SETTLE`` the rest is valued at the mean import price.
    """
    stored: dict[datetime, float] = {}
    usual = play(hours, load_wh, pv_wh, battery, None, 0.0, start_wh=start_wh, stored_wh=stored)
    real = {hour: actual_import.get(hour, 0.0) for hour in hours}, {hour: actual_export.get(hour, 0.0) for hour in hours}

    def cost(period: Sequence[datetime], grid: tuple[Mapping[datetime, float], Mapping[datetime, float]]) -> float:
        return _cost_with_wear(period, load_wh, pv_wh, grid, battery, import_prices, export_prices)

    saving = cost(hours, usual) - cost(hours, real)
    usual_end_wh = stored[max(stored)] if stored else start_wh
    if end_wh is None or abs(end_wh - usual_end_wh) < SAME_WH:
        return saving / 100
    levels: list[dict[datetime, float]] = [{}, {}]
    grids = [
        play(after, load_wh, pv_wh, battery, None, 0.0, start_wh=level, stored_wh=levels[index])
        for index, level in enumerate((usual_end_wh, end_wh))
    ]
    period: list[datetime] = []
    difference = end_wh - usual_end_wh
    for hour in after:
        if hour not in load_wh:
            continue
        period.append(hour)
        difference = levels[1][hour] - levels[0][hour]
        if abs(difference) < SAME_WH:
            break
    else:
        if not after or after[-1].timestamp() + 3600 - after[0].timestamp() < SETTLE.total_seconds():
            return None
        prices = [price for hour in after if (price := import_prices.get(hour)) is not None]
        if prices:
            saving += difference / 1000 * (battery.efficiency or 1.0) * sum(prices) / len(prices)
    for sign, (imported, exported) in zip((1, -1), grids, strict=True):
        part = {h: imported[h] for h in period}, {h: exported[h] for h in period}
        saving += sign * cost(period, part)
    return saving / 100
