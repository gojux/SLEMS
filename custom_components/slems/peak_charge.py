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
peak never raises it. Where the house draws less than forecast, the control
charges with all the room below the month's peak (``eager_quarters``).
Charging starts once more than ``charge_hysteresis_wh`` is missing and then
goes on until less than ``PEAK_CHARGE_MIN_WH`` is missing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta
import math

from homeassistant.util import dt as dt_util

from .grid_charge import QUARTER, slot_start
from .local_time import next_start

QUARTER_H = QUARTER / timedelta(hours=1)
# A plan charging less than this in total (Wh) is none.
PEAK_CHARGE_MIN_WH = 10.0
# Hysteresis: charging starts once this much is missing (the larger one), then
# goes on up to the threshold.
HYSTERESIS_MIN_WH = 100.0
HYSTERESIS_PCT = 1.0


def charge_hysteresis_wh(capacity_wh: float) -> float:
    """Stored energy missing to the threshold before charging for peak shaving starts."""
    return max(HYSTERESIS_MIN_WH, HYSTERESIS_PCT / 100 * capacity_wh)


def charging_active(missing_wh: float, capacity_wh: float, was_active: bool) -> bool:
    """Charging for peak shaving runs: it starts once more than the hysteresis
    is missing and then goes on up to the threshold. A battery a few Wh below
    the threshold would otherwise swing between charging and covering the house.
    It ends with less missing than a plan charges (``PEAK_CHARGE_MIN_WH``):
    left active, the next few Wh started it again at full power for seconds."""
    return missing_wh > charge_hysteresis_wh(capacity_wh) or (was_active and missing_wh >= PEAK_CHARGE_MIN_WH)


def missing_parts(
    stored_wh: float,
    threshold_wh: float,
    cushion_top_wh: float,
    surplus_wh: float,
    expected_wh: float | None,
) -> tuple[float, float, float | None]:
    """What is missing to the threshold in its parts (stored Wh): for the
    cushion, for the expected peaks, and of the latter what may charge above
    the month's peak (None: all).

    Above the minimum the batteries hold the cushion (up to
    ``cushion_top_wh``), then what the bad day needs (``expected_wh``, None:
    not known), then the rest of the worst day up to ``threshold_wh``.
    ``surplus_wh``: PV surplus before the first peak, which charges the
    batteries anyway (it counts for the peaks, the cushion is charged at once).
    """
    missing = max(0.0, threshold_wh - stored_wh)
    cushion_missing = min(missing, max(0.0, cushion_top_wh - stored_wh))
    peak_missing = max(0.0, missing - cushion_missing - surplus_wh)
    above = (
        None
        if expected_wh is None
        else max(0.0, cushion_top_wh + expected_wh - max(stored_wh, cushion_top_wh) - surplus_wh)
    )
    return cushion_missing, peak_missing, above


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
    above_wh: float | None = None,
    above_deadline: datetime | None = None,
) -> tuple[dict[datetime, float], dict[datetime, float]]:
    """The charging in its three parts (see the module) and the import it may
    reach per quarter hour (the month's peak, or the limit where the last part
    charges).

    ``cushion_wh`` / ``peak_wh``: stored energy missing for the cushion and
    for the expected peaks; ``nets_wh``: forecast import (+) or surplus (−)
    per quarter hour; ``month_peak_w``: import that does not raise the
    month's peak; ``deadline``: the first expected peak; ``horizon``: the end
    of the forecast; ``above_wh``: of what is missing, the most the last part
    may charge above the month's peak (None: all), before ``above_deadline``
    (default ``deadline``).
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
    free_wh = add(plan_peak_charge(now, peak_wh, efficiency, max_charge_w, room(free_w), prices, deadline))
    # What did not fit before the first peak of the worst day still charges
    # below the month's peak until the bad day's first peak.
    later = above_deadline or deadline
    free_wh += add(plan_peak_charge(now, peak_wh - free_wh, efficiency, max_charge_w, room(free_w), prices, later))
    left_wh = peak_wh - free_wh
    if above_wh is not None:
        # What charges below the month's peak fills the batteries from below:
        # first the part that may go above it.
        left_wh = min(left_wh, max(0.0, above_wh - free_wh))
    above = plan_peak_charge(now, left_wh, efficiency, max_charge_w, room(limit_w), prices, later)
    add(above)
    limits = {start: limit_w if start in above else free_w for start in plan}
    return plan, limits


def eager_quarters(
    quarters: Iterable[datetime],
    plan: Mapping[datetime, float],
    limits: Mapping[datetime, float],
    prices: Mapping[datetime, float | None],
    month_peak_w: float,
    until: datetime,
) -> set[datetime]:
    """Those of ``quarters`` (and the planned ones) before ``until`` in which the
    control may charge with all the room below the month's peak instead of
    the planned power.

    The plan comes from the hourly forecast; when the house draws less, the
    room is larger, and what is charged now the plan (made again with every
    update) leaves out later, also the part above the month's peak. Not at a
    higher price than the planned quarter hours, and not where the plan
    charges above the month's peak.
    """
    if not plan:
        return set()
    planned = [prices.get(start) for start in plan]
    ceiling = math.inf if None in planned else max(price for price in planned if price is not None)
    return {
        start
        for start in {*quarters, *plan}
        if start < until
        and limits.get(start, month_peak_w) <= month_peak_w
        and (prices.get(start) is None or prices[start] <= ceiling)
    }
