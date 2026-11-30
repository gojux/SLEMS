"""Charging from the grid for peak shaving (pure computations).

With a power price, import below this month's peak costs no power price, so
the batteries are topped up to the peak shaving threshold from the grid, in
up to three parts (see staged_peak_charge):

* the cushion for an unexpected peak (see peak_shaving.cushion_wh) at once,
  in the earliest quarter hours, only below the month's peak,
* the energy for the expected peaks before the first of them, in the
  cheapest quarter hours (with equal prices the latest, home storage ages with
  time at a high state of charge), below the month's peak,
* what does not fit there in time between the month's peak and the limit:
  that raises the month's peak for sure, but the expected peak would raise it
  further.

Only with the room the forecast import leaves below that power; the control
keeps the import below it too (``limits``), so charging below the month's
peak never raises it.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta

from homeassistant.util import dt as dt_util

from .grid_charge import QUARTER, slot_start
from .local_time import next_start

QUARTER_H = QUARTER / timedelta(hours=1)


def _share(start: datetime, first: datetime, local_now: datetime) -> float:
    """Part of the quarter hour still to come."""
    return (start + QUARTER - local_now) / QUARTER if start == first else 1.0


def plan_peak_charge(
    now: datetime,
    missing_wh: float,
    efficiency: float,
    max_charge_w: float,
    room_w: Mapping[datetime, float],
    prices: Mapping[datetime, float | None],
    deadline: datetime,
    earliest: bool = False,
) -> dict[datetime, float]:
    """AC charge power (W) per local quarter hour start from now until ``deadline``.

    ``missing_wh``: stored energy missing to the threshold; ``room_w``: import
    the forecast leaves below the limit per quarter hour; ``prices``: import
    price per quarter hour (a quarter hour without one comes last);
    ``earliest``: the earliest quarter hours instead of the cheapest.
    """
    if missing_wh <= 0 or max_charge_w <= 0:
        return {}
    local_now = dt_util.as_local(now)
    first = slot_start(local_now)
    periods: list[tuple[datetime, float]] = []  # (start, AC Wh possible)
    start = first
    while start < deadline:
        share = _share(start, first, local_now)
        power = min(max_charge_w, max(0.0, room_w.get(start, 0.0)))
        if power > 0 and share > 0:
            periods.append((start, power * share * QUARTER_H))
        start = next_start(start, QUARTER)
    if not earliest:
        periods.sort(
            key=lambda entry: (
                prices.get(entry[0]) is None,
                prices.get(entry[0]) or 0.0,
                -entry[0].timestamp(),
            )
        )
    plan: dict[datetime, float] = {}
    needed = missing_wh / (efficiency or 1.0)
    for start, possible in periods:
        if needed <= 0:
            break
        energy = min(possible, needed)
        plan[start] = energy / (_share(start, first, local_now) * QUARTER_H)
        needed -= energy
    return plan


def staged_peak_charge(
    now: datetime,
    cushion_wh: float,
    peak_wh: float,
    efficiency: float,
    max_charge_w: float,
    nets_wh: Mapping[datetime, float],
    month_peak_w: float,
    limit_w: float,
    prices: Mapping[datetime, float | None],
    deadline: datetime,
    horizon: datetime,
) -> tuple[dict[datetime, float], dict[datetime, float]]:
    """The charging in its three parts (see the module) and the import it may
    reach per quarter hour (the month's peak, or the limit where the last part
    charges).

    ``cushion_wh`` / ``peak_wh``: stored energy missing for the cushion and
    for the expected peaks; ``nets_wh``: forecast import (+) or surplus (−)
    per quarter hour; ``month_peak_w``: import that does not raise the
    month's peak; ``deadline``: the first expected peak; ``horizon``: the end
    of the forecast.
    """
    local_now = dt_util.as_local(now)
    first = slot_start(local_now)
    free_w = min(month_peak_w, limit_w)
    plan: dict[datetime, float] = {}

    def room(below_w: float) -> dict[datetime, float]:
        return {
            start: min(below_w - wh / QUARTER_H, max_charge_w) - plan.get(start, 0.0)
            for start, wh in nets_wh.items()
        }

    def add(part: dict[datetime, float]) -> float:
        """Adds ``part`` to the plan; the stored energy it charges."""
        for start, power in part.items():
            plan[start] = plan.get(start, 0.0) + power
        return sum(power * _share(start, first, local_now) * QUARTER_H for start, power in part.items()) * (
            efficiency or 1.0
        )

    add(plan_peak_charge(now, cushion_wh, efficiency, max_charge_w, room(free_w), prices, horizon, earliest=True))
    left_wh = peak_wh - add(plan_peak_charge(now, peak_wh, efficiency, max_charge_w, room(free_w), prices, deadline))
    above = plan_peak_charge(now, left_wh, efficiency, max_charge_w, room(limit_w), prices, deadline)
    add(above)
    limits = {start: limit_w if start in above else free_w for start in plan}
    return plan, limits
