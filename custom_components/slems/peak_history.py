"""A record per day of peak shaving with a power price.

Raw values only, for judging later how a day went: the limit and the
threshold that applied (lowest and highest of the day), the state of charge
of all batteries (lowest and highest), the energy charged from the grid for
peaks and delivered for them, and the peak power of the month at the end of
the day. The highest quarter hour of a day comes from the recorded quarter
hours (see grid_quarters) when the record is read.

Once a day is over it is judged (``judge``): the energy of the house
consumption above the limit on that day, and what the days before it in the
statistics let expect (the worst of them, at the same limit). The difference
is the surprise the cushion of the threshold is for (see
peak_shaving.cushion_wh); over some weeks it shows how large that has to be.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time as day_time, timedelta
from typing import Any

from homeassistant.util import dt as dt_util

from .grid_quarters import SLOT_S, GridQuarters

KEEP_DAYS = 35
# A longer pause between two observations is not counted as energy.
MAX_GAP_S = 60.0
# Seconds between two savings while values change.
SAVE_EVERY_S = 900.0

RANGES = ("limit_w", "threshold_pct", "soc_pct")


class PeakHistory:
    """Days (ISO date -> values) and the time of the last observation."""

    def __init__(self) -> None:
        self.days: dict[str, dict[str, float]] = {}
        self._last: float | None = None
        self._saved_slot: int | None = None

    def observe(
        self,
        moment: datetime,
        *,
        limit_w: float,
        threshold_pct: float,
        soc_pct: float,
        month_peak_kw: float,
        charge_w: float,
        discharge_w: float,
    ) -> bool:
        """The values of one control cycle at local ``moment``; ``charge_w``:
        power charged from the grid for peaks, ``discharge_w``: delivered for
        them (both 0 or more). Returns whether the record is due for saving."""
        now = moment.timestamp()
        seconds = 0.0 if self._last is None else min(max(0.0, now - self._last), MAX_GAP_S)
        self._last = now
        day = self.days.setdefault(dt_util.as_local(moment).date().isoformat(), {})
        for name, value in (("limit_w", limit_w), ("threshold_pct", threshold_pct), ("soc_pct", soc_pct)):
            day[f"{name}_min"] = min(day.get(f"{name}_min", value), value)
            day[f"{name}_max"] = max(day.get(f"{name}_max", value), value)
        day["charged_wh"] = day.get("charged_wh", 0.0) + max(0.0, charge_w) * seconds / 3600
        day["delivered_wh"] = day.get("delivered_wh", 0.0) + max(0.0, discharge_w) * seconds / 3600
        day["month_peak_kw"] = month_peak_kw
        day["observed_s"] = day.get("observed_s", 0.0) + seconds
        slot = int(now // SAVE_EVERY_S)
        if slot == self._saved_slot:
            return False
        self._saved_slot = slot
        self.prune(dt_util.as_local(moment).date())
        return True

    def needs_judging(self, day: date) -> bool:
        """Whether ``day`` has a record that was not judged yet."""
        values = self.days.get(day.isoformat())
        return values is not None and "above_wh" not in values

    def judge(self, day: date, above_wh: float, expected_wh: float, limit_w: float, days_before: int) -> None:
        """``day`` is over: the energy above ``limit_w`` on it, the most on one
        of the ``days_before`` days before it in the statistics."""
        values = self.days.get(day.isoformat())
        if values is None:
            return
        values["above_wh"] = above_wh
        values["expected_wh"] = expected_wh
        values["judged_limit_w"] = limit_w
        values["judged_days"] = float(days_before)

    def prune(self, today: date) -> None:
        oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
        for day in [day for day in self.days if day < oldest]:
            del self.days[day]

    def as_dict(self) -> dict[str, Any]:
        return {"days": {day: dict(values) for day, values in self.days.items()}}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> PeakHistory:
        history = cls()
        for day, values in ((data or {}).get("days") or {}).items():
            try:
                date.fromisoformat(day)
                history.days[day] = {str(name): float(value) for name, value in values.items()}
            except (TypeError, ValueError, AttributeError):
                continue
        return history

    def summary(self, quarters: GridQuarters | None = None) -> list[dict[str, Any]]:
        """The days, oldest first, rounded; with the highest recorded quarter
        hour of the grid import of each day (kW) and when it started."""
        result = []
        for day in sorted(self.days):
            values = self.days[day]
            row: dict[str, Any] = {"day": day}
            for name in RANGES:
                digits = 0 if name.endswith("_w") else 1
                row[f"{name}_min"] = round(values.get(f"{name}_min", 0.0), digits)
                row[f"{name}_max"] = round(values.get(f"{name}_max", 0.0), digits)
            row["charged_wh"] = round(values.get("charged_wh", 0.0))
            row["delivered_wh"] = round(values.get("delivered_wh", 0.0))
            row["month_peak_kw"] = round(values.get("month_peak_kw", 0.0), 2)
            row["observed_h"] = round(values.get("observed_s", 0.0) / 3600, 1)
            judged = "above_wh" in values
            # Above the limit on that day, the most on one of the days before, both at this limit.
            row["above_wh"] = round(values["above_wh"]) if judged else None
            row["expected_wh"] = round(values.get("expected_wh", 0.0)) if judged else None
            row["judged_limit_w"] = round(values.get("judged_limit_w", 0.0)) if judged else None
            row["judged_days"] = round(values.get("judged_days", 0.0)) if judged else None
            highest = highest_quarter(quarters, date.fromisoformat(day)) if quarters is not None else None
            row["highest_quarter_kw"] = None if highest is None else round(highest[0], 2)
            row["highest_quarter_start"] = None if highest is None else highest[1].strftime("%H:%M")
            result.append(row)
        return result


class QuarterTrace:
    """The values of the running quarter hour for the debug log: what the
    batteries did for the peaks and where threshold and limit stood."""

    def __init__(self) -> None:
        self._slot: int | None = None
        self._last: float | None = None
        self._values: dict[str, float] = {}
        self._strategies: dict[str, float] = {}
        self._energies: dict[str, float] = {}
        self._first: Mapping[str, Any] | None = None

    def observe(
        self,
        moment: datetime,
        *,
        limit_w: float,
        threshold_pct: float,
        soc_pct: float,
        battery_w: float,
        strategy: str,
    ) -> dict[str, Any] | None:
        """One control cycle (``battery_w``: + charge / - discharge). Returns
        the finished quarter hour when a new one begins: its start, lowest and
        highest limit, threshold and state of charge, the energy charged and
        discharged (Wh), the number of changes between the two and the
        seconds per strategy."""
        return self.observe_values(
            moment,
            {"limit_w": limit_w, "threshold_pct": threshold_pct, "soc_pct": soc_pct},
            battery_w=battery_w,
            strategy=strategy,
        )

    def observe_values(
        self,
        moment: datetime,
        ranges: Mapping[str, float],
        *,
        battery_w: float,
        strategy: str,
        powers: Mapping[str, float] | None = None,
        first: Mapping[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """As observe, with any values: of ``ranges`` the lowest and highest
        are kept (``<name>_min`` / ``_max``), ``powers`` (W) are added up as
        energy (``energies``, Wh), ``first`` is kept as given in the first
        cycle of the quarter hour (what was decided for it)."""
        now = moment.timestamp()
        slot = int(now - now % SLOT_S)
        finished = None
        if self._slot is not None and slot != self._slot:
            finished = {
                "start": dt_util.as_local(dt_util.utc_from_timestamp(self._slot)),
                **{name: round(value, 1) for name, value in self._values.items() if name != "direction"},
                "strategies": {name: round(seconds) for name, seconds in sorted(self._strategies.items())},
                "energies": {name: round(energy) for name, energy in sorted(self._energies.items())},
                "first": dict(self._first or {}),
            }
            self._values, self._strategies, self._energies, self._first = {}, {}, {}, None
            self._last = None
        self._slot = slot
        seconds = 0.0 if self._last is None else min(max(0.0, now - self._last), MAX_GAP_S)
        self._last = now
        values = self._values
        if self._first is None:
            self._first = dict(first or {})
        for name, value in ranges.items():
            values[f"{name}_min"] = min(values.get(f"{name}_min", value), value)
            values[f"{name}_max"] = max(values.get(f"{name}_max", value), value)
        for name, power in (powers or {}).items():
            self._energies[name] = self._energies.get(name, 0.0) + power * seconds / 3600
        values["charged_wh"] = values.get("charged_wh", 0.0) + max(0.0, battery_w) * seconds / 3600
        values["discharged_wh"] = values.get("discharged_wh", 0.0) + max(0.0, -battery_w) * seconds / 3600
        direction = (battery_w > 0) - (battery_w < 0)
        values.setdefault("changes", 0.0)
        if direction and values.get("direction", direction) != direction:
            values["changes"] += 1
        if direction:
            values["direction"] = direction
        self._strategies[strategy] = self._strategies.get(strategy, 0.0) + seconds
        return finished


def highest_quarter(quarters: GridQuarters, day: date) -> tuple[float, datetime] | None:
    """Highest complete quarter hour of the grid import of a local day (kW) and its local start."""
    start = datetime.combine(day, day_time.min, tzinfo=dt_util.get_default_time_zone())
    first, end = int(start.timestamp()), int((start + timedelta(days=1)).timestamp())
    best: tuple[float, int] | None = None
    for slot, energy_wh in quarters.imported.items():
        if first <= slot < end and quarters.complete(slot) and (best is None or energy_wh > best[0]):
            best = (energy_wh, slot)
    # A complete quarter hour without any import does not appear among the imported ones.
    if best is None:
        if any(first <= slot < end and quarters.complete(slot) for slot in quarters.covered):
            return 0.0, start
        return None
    return best[0] * 3600 / SLOT_S / 1000, dt_util.as_local(dt_util.utc_from_timestamp(best[1]))
