"""A record per day of how the controls worked, for the history tab.

Daily values only, kept in a store of their own and read by the dashboard
over the websocket: no entity, nothing in the recorder.

``ControlHistory.observe`` adds up one control cycle: the time per strategy,
the range of the state of charge and when the batteries were full, the energy
the batteries took above the feed-in cap and what still went over it, the grid
import of the morning until the PV took over, the energy of every consumer
and how much of it came from the grid, the protection charges of the batteries
(starts and the energy charged). Events are added as they happen: the
measured saving of a run of the price aware control (see price_savings) on
the day it ended, the result of a consumer's daily target.

Once a day is over and its statistics exist it is *closed* (``close``, values
computed in history_report): the recorded grid energy and its costs, and the
same day of the *usual* plant: the same batteries that take every surplus and
cover every deficit, without any other control of SLEMS (``play_usual``).

``report`` judges the days for the tab. The saving in energy costs is the sum
of what the controls did (price runs, energy kept from curtailment, minus the
costs of holding energy for peaks), not the difference between the model and
the measurement of whole days: the model's inaccuracy would add up on
ordinary days. The days without any action show that inaccuracy
(``uncertainty_eur``). The power price is compared per month, from the
highest intervals of each closed day of the plants; its saving is shared out
to the days whose peaks would have raised the bill (``power_shares``), so the
saving of a day and of any period holds energy and power price.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.util import dt as dt_util

from .power_peak import PowerPrice
from .price_backtest import BacktestBattery

KEEP_DAYS = 400
# A longer pause between two observations is not counted as time or energy.
MAX_GAP_S = 60.0
# A pause this long is noted on the day (restart, SLEMS reloaded).
PAUSE_S = 300.0
# Seconds between two savings while values change.
SAVE_EVERY_S = 900.0
# Days are closed as long as their 5 minute statistics exist (10 days by default).
CLOSE_BACK_DAYS = 9
# Version of the values of a closed day; a day closed with an older one is
# closed again while its statistics exist.
CLOSE_VERSION = 2
# The forecast of a day is taken in its first hour (later it covers only the rest).
FORECAST_UNTIL_HOUR = 1

# Strategies that differ from the usual plant.
INTERVENING = frozenset(
    {
        "peak_shaving", "peak_charge", "price_hold", "grid_charge", "battery_export",
        "price_room", "grid_friendly", "feed_in_cap", "night_discharge",
    }
)
# A day with less time in them counts as without action.
ACTED_S = 60.0
# Controls counted by the energy they moved instead (see ``acted``), and how
# much a day may hold to count as without action.
BY_ENERGY = frozenset({"peak_shaving", "peak_charge", "feed_in_cap"})
ACTED_WH = 300.0
# The batteries stand at the peak shaving threshold up to this above it (%).
FLOOR_MARGIN_PCT = 0.5

# Judging a day (``report``).
# Peak shaving: the highest interval may exceed the limit by this (kW, rounding).
PEAK_OVER_KW = 0.02
# The day was tight with the batteries this close to their minimum state of
# charge (%) while they delivered for peaks, or with this share of the held
# energy needed. A highest interval at the limit is not tight: the control
# keeps the import there.
PEAK_TIGHT_SOC_PCT = 2.0
PEAK_TIGHT_NEEDED_SHARE = 0.9
# Held at least this (Wh) beyond the cushion and needed less than this share
# of it: too much, if it was also more than this times what the days before
# let expect (else the day was quiet: held as planned).
PEAK_MUCH_MIN_WH = 500.0
PEAK_MUCH_SHARE = 0.3
PEAK_MUCH_EXPECTED = 1.5
# PV surplus the held energy left no room for (Wh): from this much too much.
PEAK_DISPLACED_WH = 300.0
# Feed-in cap: energy over the limit below this (Wh) does not count.
CAP_MIN_WH = 50.0
# Grid friendly charging is judged with at least this time in its strategy (s).
GRID_FRIENDLY_MIN_S = 300.0
# Morning reserve: more import than this (Wh) until the PV took over: too
# small; more than this share of the capacity left (at least the Wh): too large.
MORNING_IMPORT_WH = 200.0
MORNING_LEFT_SHARE = 0.1
MORNING_LEFT_MIN_WH = 500.0
# PV forecast: a larger error of the day (%) is marked.
FORECAST_OK_PCT = 25.0
# Days used for the inaccuracy of the model.
UNCERTAINTY_DAYS = 60


def _clock(moment: datetime) -> str:
    return dt_util.as_local(moment).strftime("%H:%M")


def _rounded(value: Any) -> Any:
    if isinstance(value, float):
        return round(value, 2)
    if isinstance(value, Mapping):
        return {key: _rounded(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(item) for item in value]
    return value


class ControlHistory:
    """Days (ISO date -> values) and the time of the last observation."""

    def __init__(self) -> None:
        self.days: dict[str, dict[str, Any]] = {}
        self._last: float | None = None
        self._saved_slot: int | None = None
        # Batteries in their protection charge at the last observation (kept
        # over a restart, so a running one is not counted again).
        self._protecting: frozenset[str] = frozenset()

    def observe(
        self,
        moment: datetime,
        *,
        strategy: str | None,
        enabled: Iterable[str],
        soc_pct: float | None,
        capacity_wh: float | None = None,
        min_soc_pct: float | None = None,
        full_soc_pct: float | None = None,
        full: bool = False,
        battery_w: float = 0.0,
        grid_w: float | None = None,
        cap_limit_w: float | None = None,
        cap_excess_w: float = 0.0,
        cap_charge_w: float = 0.0,
        morning_planned: datetime | None = None,
        consumers: Mapping[str, tuple[str, float]] | None = None,
        peak_cushion_wh: float | None = None,
        protecting: Mapping[str, tuple[str, float | None]] | None = None,
        price_floor_pct: float | None = None,
    ) -> bool:
        """The values of one control cycle at local ``moment``.

        ``strategy``: the one of the allocation, None while SLEMS does not
        control (operating mode); ``enabled``: the controls switched on;
        ``battery_w``: + charge / − discharge of all batteries; ``grid_w``:
        + import / − export; ``cap_limit_w``: the feed-in cap, None when off;
        ``cap_excess_w``: surplus above it nothing takes; ``cap_charge_w``:
        the part of the charging taken from above it; ``morning_planned``:
        the planned PV takeover of this morning while its gap is measured;
        ``consumers``: subentry id -> (name, power in W); ``peak_cushion_wh``:
        the cushion of peak shaving, None when off; ``protecting``: subentry id
        -> (name, AC power in W) of the batteries in their protection charge
        from the grid; ``price_floor_pct``: the peak shaving threshold the
        price aware control may not discharge below, while a run of it is
        active (else None). Returns whether the record is due for saving.
        """
        now = moment.timestamp()
        gap = None if self._last is None else max(0.0, now - self._last)
        seconds = 0.0 if gap is None else min(gap, MAX_GAP_S)
        self._last = now
        local = dt_util.as_local(moment)
        day = self.days.setdefault(local.date().isoformat(), {})
        hours = seconds / 3600
        day["observed_s"] = day.get("observed_s", 0.0) + seconds
        if gap is not None and gap >= PAUSE_S:
            day["pauses"] = day.get("pauses", 0) + 1
        day["enabled"] = sorted(set(day.get("enabled", ())) | set(enabled))
        protecting = dict(protecting or {})
        for key, (name, power_w) in protecting.items():
            record = day.setdefault("protect", {}).setdefault(key, {"name": name, "starts": 0})
            record["name"] = name
            record["wh"] = record.get("wh", 0.0) + max(0.0, power_w or 0.0) * hours
            if key not in self._protecting:
                record["starts"] += 1
        self._protecting = frozenset(protecting)
        if strategy is not None:
            day["controlled_s"] = day.get("controlled_s", 0.0) + seconds
            strategies = day.setdefault("strategies", {})
            strategies[strategy] = strategies.get(strategy, 0.0) + seconds
        grid_stored = self._grid_stored(local, day, strategy, battery_w, grid_w, hours)
        if soc_pct is not None:
            day["soc_min"] = min(day.get("soc_min", soc_pct), soc_pct)
            day["soc_max"] = max(day.get("soc_max", soc_pct), soc_pct)
            if capacity_wh:
                stored = soc_pct / 100 * capacity_wh
                if "start_wh" not in day:
                    day["start_wh"] = stored
                    day["start_s"] = local.hour * 3600 + local.minute * 60 + local.second
                day["end_wh"] = stored
                day["capacity_wh"] = capacity_wh
            if min_soc_pct is not None:
                day["min_soc_pct"] = min_soc_pct
            if full_soc_pct is not None:
                day["full_soc_pct"] = full_soc_pct
            if full and "full_at" not in day:
                day["full_at"] = _clock(moment)
                if grid_stored > 0:
                    day["grid_stored_full_wh"] = grid_stored
            # Export with full batteries: the surplus they could not take (see pv_displaced).
            if full and grid_w is not None and grid_w < 0:
                day["export_full_wh"] = day.get("export_full_wh", 0.0) - grid_w * hours
            # Import during a run of the price aware control while the batteries stand
            # at the peak shaving threshold: the energy below it is held for peaks.
            if price_floor_pct is not None and soc_pct <= price_floor_pct + FLOOR_MARGIN_PCT and (grid_w or 0.0) > 0:
                day["price_floor_import_wh"] = day.get("price_floor_import_wh", 0.0) + grid_w * hours
        if peak_cushion_wh is not None:
            day["peak_cushion_wh"] = max(day.get("peak_cushion_wh", 0.0), peak_cushion_wh)
        if cap_limit_w is not None:
            day["cap_limit_w"] = cap_limit_w
            if strategy == "feed_in_cap" and battery_w > 0 and cap_charge_w > 0:
                day["cap_absorbed_wh"] = day.get("cap_absorbed_wh", 0.0) + min(battery_w, cap_charge_w) * hours
            if strategy == "feed_in_cap" and battery_w < 0 and grid_w is not None and grid_w < 0:
                # Fed in from the batteries to make room before a peak.
                day["cap_export_wh"] = day.get("cap_export_wh", 0.0) + min(-battery_w, -grid_w) * hours
            # Measured over the limit or curtailed: where nothing curtails, the
            # surplus nothing takes is the export over the limit.
            measured = max(0.0, -grid_w - cap_limit_w) if grid_w is not None else 0.0
            if max(measured, cap_excess_w) > 0:
                day["cap_over_wh"] = day.get("cap_over_wh", 0.0) + max(measured, cap_excess_w) * hours
            if cap_excess_w > 0:
                day["cap_excess_wh"] = day.get("cap_excess_wh", 0.0) + cap_excess_w * hours
        if morning_planned is not None and moment >= morning_planned:
            morning = day.setdefault("morning", {"planned": _clock(morning_planned), "import_wh": 0.0})
            morning["import_wh"] += max(0.0, grid_w or 0.0) * hours
            morning["until"] = _clock(moment)
            if soc_pct is not None:
                morning["soc_pct"] = soc_pct
        powers = {key: (name, max(0.0, power)) for key, (name, power) in (consumers or {}).items()}
        total_w = sum(power for _name, power in powers.values())
        if total_w > 0 and hours > 0:
            # The grid import is shared out by power; the rest is PV or battery.
            grid_share = min(1.0, max(0.0, grid_w or 0.0) / total_w)
            records = day.setdefault("consumers", {})
            for key, (name, power) in powers.items():
                if power <= 0:
                    continue
                record = records.setdefault(key, {"name": name, "wh": 0.0, "grid_wh": 0.0})
                record["name"] = name
                record["wh"] += power * hours
                record["grid_wh"] += power * grid_share * hours
        slot = int(now // SAVE_EVERY_S)
        if slot == self._saved_slot:
            return False
        self._saved_slot = slot
        self.prune(local.date())
        return True

    def _grid_stored(
        self,
        local: datetime,
        day: dict[str, Any],
        strategy: str | None,
        battery_w: float,
        grid_w: float | None,
        hours: float,
    ) -> float:
        """Energy (AC Wh) the price aware control has charged from the grid and
        the batteries have not delivered again, going on from the day before:
        what takes the room of PV surplus later (see pv_displaced_wh)."""
        stored = day.get("grid_stored_wh")
        if stored is None:
            previous = self.days.get((local.date() - timedelta(days=1)).isoformat(), {})
            stored = previous.get("grid_stored_wh", 0.0)
        if strategy == "grid_charge":
            stored += max(0.0, battery_w if grid_w is None else min(battery_w, grid_w)) * hours
        elif battery_w < 0:
            stored = max(0.0, stored + battery_w * hours)
        if stored > 0 or "grid_stored_wh" in day:
            day["grid_stored_wh"] = stored
        return stored

    def set_forecast(self, moment: datetime, load_wh: float | None) -> None:
        """The forecast consumption of the day, kept once in its first hour."""
        local = dt_util.as_local(moment)
        if load_wh is None or local.hour >= FORECAST_UNTIL_HOUR:
            return
        self.days.setdefault(local.date().isoformat(), {}).setdefault("forecast_load_wh", load_wh)

    def set_cap_forecast(self, moment: datetime, excess_wh: float) -> None:
        """The energy above the feed-in cap the plan expects for the day (with
        the PV factor of the automatic buffer), kept once in its first hour:
        against the measured one it shows how large the buffer has to be."""
        local = dt_util.as_local(moment)
        if local.hour >= FORECAST_UNTIL_HOUR:
            return
        self.days.setdefault(local.date().isoformat(), {}).setdefault("cap_expected_wh", excess_wh)

    def add_price_run(
        self,
        start: datetime,
        end: datetime,
        saving_eur: float,
        acts: Sequence[str],
        peak_charged_wh: Mapping[str, float] | None = None,
    ) -> None:
        """A finished run of the price aware control, on the day it ended.
        ``peak_charged_wh``: energy charged for peaks while it ran, per day;
        ``saving_eur`` holds its losses and wear, so the costs of holding for
        peaks leave it out."""
        for key, energy_wh in (peak_charged_wh or {}).items():
            charged = self.days.setdefault(key, {})
            charged["peak_charged_in_runs_wh"] = charged.get("peak_charged_in_runs_wh", 0.0) + energy_wh
        day = self.days.setdefault(dt_util.as_local(end).date().isoformat(), {})
        day.setdefault("price_runs", []).append(
            {
                "start": dt_util.as_local(start).isoformat(),
                "end": dt_util.as_local(end).isoformat(),
                "saving_eur": saving_eur,
                "acts": sorted(acts),
            }
        )

    def add_target(self, moment: datetime, subentry_id: str, name: str, result: str, controlled: bool) -> None:
        """The result ("met" / "missed") of a consumer's daily target whose period ended at ``moment``."""
        day = self.days.setdefault(dt_util.as_local(moment).date().isoformat(), {})
        day.setdefault("targets", {})[subentry_id] = {"name": name, "result": result, "controlled": controlled}

    def needs_closing(self, today: date) -> list[date]:
        """The days before ``today`` not closed yet (or with an older
        ``CLOSE_VERSION``), oldest first."""
        oldest = (today - timedelta(days=CLOSE_BACK_DAYS)).isoformat()
        return [
            date.fromisoformat(day)
            for day in sorted(self.days)
            if oldest <= day < today.isoformat()
            and (self.days[day].get("closed") or {}).get("version", 0) < CLOSE_VERSION
        ]

    def usual_start_wh(self, day: date) -> float | None:
        """Stored energy of the usual plant at the start of ``day``: where it
        ended the day before, else the measured one."""
        before = self.days.get((day - timedelta(days=1)).isoformat(), {}).get("closed", {})
        if before.get("usual_end_wh") is not None:
            return before["usual_end_wh"]
        return self.days.get(day.isoformat(), {}).get("start_wh")

    def close(self, day: date, values: Mapping[str, Any]) -> None:
        if (record := self.days.get(day.isoformat())) is not None:
            record["closed"] = {**values, "version": CLOSE_VERSION}

    def prune(self, today: date) -> None:
        oldest = (today - timedelta(days=KEEP_DAYS)).isoformat()
        for day in [day for day in self.days if day < oldest]:
            del self.days[day]

    def as_dict(self) -> dict[str, Any]:
        return {"days": _rounded(self.days), "last": self._last, "protecting": sorted(self._protecting)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> ControlHistory:
        history = cls()
        for day, values in ((data or {}).get("days") or {}).items():
            try:
                date.fromisoformat(day)
            except (TypeError, ValueError):
                continue
            if isinstance(values, Mapping):
                history.days[day] = dict(values)
        last = (data or {}).get("last")
        history._last = float(last) if isinstance(last, (int, float)) else None
        history._protecting = frozenset(str(key) for key in (data or {}).get("protecting") or ())
        return history


@dataclass(frozen=True)
class UsualRun:
    """A stretch of the usual plant: W per step, Wh curtailed and stored at the end."""

    import_w: list[float]
    export_w: list[float]
    curtailed_wh: float
    end_wh: float
    full: bool


def play_usual(
    steps: Sequence[tuple[float, float]],
    step_h: float,
    battery: BacktestBattery,
    start_wh: float,
    export_limit_w: float | None = None,
) -> UsualRun:
    """The usual plant over ``steps`` of (house consumption, PV) in W, each
    ``step_h`` hours long: the batteries take every surplus and cover every
    deficit (state of charge window, power, efficiency); export above
    ``export_limit_w`` is curtailed."""
    eff = battery.efficiency or 1.0
    stored = start_wh
    imports: list[float] = []
    exports: list[float] = []
    curtailed = 0.0
    full = False
    for load_w, pv_w in steps:
        net = load_w - pv_w
        if net <= 0:
            take = min(-net, battery.max_charge_w, max(0.0, battery.full_wh - stored) / eff / step_h)
            stored += take * eff * step_h
            export = -net - take
            if export_limit_w is not None and export > export_limit_w:
                curtailed += (export - export_limit_w) * step_h
                export = export_limit_w
            imports.append(0.0)
            exports.append(export)
        else:
            deliver = min(net, battery.max_discharge_w, max(0.0, stored - battery.min_wh) * eff / step_h)
            stored -= deliver / eff * step_h
            imports.append(net - deliver)
            exports.append(0.0)
        full = full or stored >= battery.full_wh - 1.0
    return UsualRun(imports, exports, curtailed, stored, full)


def interval_powers(
    starts: Sequence[datetime], import_w: Sequence[float], step_s: int, interval_s: int
) -> dict[datetime, float]:
    """Mean import (kW) of the intervals all of whose steps are there."""
    sums: dict[int, tuple[float, int]] = {}
    for start, power in zip(starts, import_w, strict=True):
        slot = int(start.timestamp() // interval_s) * interval_s
        total, count = sums.get(slot, (0.0, 0))
        sums[slot] = (total + power, count + 1)
    needed = max(1, interval_s // step_s)
    return {
        dt_util.utc_from_timestamp(slot): total / count / 1000
        for slot, (total, count) in sums.items()
        if count >= needed
    }


def highest(price: PowerPrice, powers: Mapping[datetime, float]) -> list[float]:
    """The highest interval powers (kW) that count for the power price, as
    many as it bills."""
    values = sorted((power for start, power in powers.items() if price.counts(start)), reverse=True)
    return values[: max(1, price.base.peak_count)]


def acted(record: Mapping[str, Any], peak_row: Mapping[str, Any] | None = None) -> bool:
    """Whether a control changed the day against the usual plant noticeably.

    Peak shaving and the feed-in cap hold their strategy for most of a day
    even where they move hardly any energy, so they count by the energy they
    moved (``ACTED_WH``: for peaks charged and delivered, see peak_history;
    above the cap absorbed and fed in to make room); the other controls by
    their time, a price run always."""
    if record.get("price_runs"):
        return True
    strategies = record.get("strategies") or {}
    timed = sum(seconds for name, seconds in strategies.items() if name in INTERVENING - BY_ENERGY)
    moved = record.get("cap_absorbed_wh", 0.0) + record.get("cap_export_wh", 0.0)
    if peak_row is not None:
        moved += peak_row.get("charged_wh", 0.0) + peak_row.get("delivered_wh", 0.0)
    elif any(name in strategies for name in ("peak_shaving", "peak_charge")):
        # Without its record the energy of peak shaving is not known.
        moved += ACTED_WH
    return timed >= ACTED_S or moved >= ACTED_WH


def _peak(
    record: Mapping[str, Any],
    row: Mapping[str, Any] | None,
    before: Mapping[str, Any] | None,
    default_cushion_wh: float = 0.0,
) -> dict | None:
    """Peak shaving on a day; ``default_cushion_wh``: the cushion of a day that did not record it."""
    if row is None or row.get("highest_quarter_kw") is None:
        return None
    limit_kw = row["limit_w_max"] / 1000
    highest_kw = row["highest_quarter_kw"]
    capacity = record.get("capacity_wh")
    min_soc = record.get("min_soc_pct")
    held = (
        max(0.0, row["threshold_pct_max"] - min_soc) / 100 * capacity
        if capacity and min_soc is not None
        else None
    )
    # The cushion is held for a surprise on purpose: too much is what was
    # held beyond it for the expected peaks.
    cushion = record.get("peak_cushion_wh", default_cushion_wh) or 0.0
    expected_held = None if held is None else max(0.0, held - cushion)
    rose = before is not None and row["month_peak_kw"] > before["month_peak_kw"] + 0.005
    if highest_kw > limit_kw + PEAK_OVER_KW:
        verdict = "raised" if rose else "over"
    elif (
        min_soc is not None and row["delivered_wh"] > 0 and row["soc_pct_min"] <= min_soc + PEAK_TIGHT_SOC_PCT
    ) or (
        held is not None
        and held >= PEAK_MUCH_MIN_WH
        and row.get("above_wh") is not None
        and row["above_wh"] >= held * PEAK_TIGHT_NEEDED_SHARE
    ):
        verdict = "tight"
    elif (
        expected_held is not None
        and row.get("above_wh") is not None
        and expected_held >= PEAK_MUCH_MIN_WH
        and row["above_wh"] < expected_held * PEAK_MUCH_SHARE
        and expected_held > (row.get("expected_wh") or 0.0) * PEAK_MUCH_EXPECTED
    ):
        verdict = "much"
    else:
        verdict = "good"
    closed = record.get("closed") or {}
    displaced = closed.get("pv_displaced_wh") or 0.0
    # The held energy left no room for PV surplus: too much, whatever the peaks needed.
    if verdict == "good" and displaced >= PEAK_DISPLACED_WH:
        verdict = "much"
    # Held as the days before let expect, but hardly needed: a quiet day, not a misjudgement.
    quiet = (
        verdict == "good"
        and expected_held is not None
        and row.get("above_wh") is not None
        and expected_held >= PEAK_MUCH_MIN_WH
        and row["above_wh"] < expected_held * PEAK_MUCH_SHARE
    )
    # What was charged during a run of the price aware control is in the costs of the run.
    in_runs = record.get("peak_charged_in_runs_wh", 0.0)
    hold_share = max(0.0, 1 - in_runs / row["charged_wh"]) if row["charged_wh"] > 0 else 1.0
    return {
        "verdict": verdict,
        "quiet": quiet,
        "highest_kw": highest_kw,
        "at": row.get("highest_quarter_start"),
        "limit_kw": round(limit_kw, 2),
        "month_peak_kw": row["month_peak_kw"],
        "held_wh": None if held is None else round(held),
        "cushion_wh": round(cushion) if held is not None else None,
        "needed_wh": row.get("above_wh"),
        "expected_wh": row.get("expected_wh"),
        "charged_wh": row["charged_wh"],
        "delivered_wh": row["delivered_wh"],
        "soc_min_pct": row["soc_pct_min"],
        "displaced_wh": round(displaced),
        "displaced_eur": closed.get("pv_displaced_eur"),
        # Losses and wear of the energy charged for peaks, and the PV it displaced.
        "hold_cost_eur": (
            None
            if closed.get("hold_cost_eur") is None and closed.get("pv_displaced_eur") is None
            else (closed.get("hold_cost_eur") or 0.0) * hold_share + (closed.get("pv_displaced_eur") or 0.0)
        ),
    }


def _price(record: Mapping[str, Any]) -> dict | None:
    runs = record.get("price_runs") or []
    if not runs:
        return None
    saving = sum(run["saving_eur"] for run in runs)
    return {
        "verdict": "good" if saving > 0.005 else "loss" if saving < -0.005 else "even",
        "saving_eur": round(saving, 2),
        "runs": [{**run, "saving_eur": round(run["saving_eur"], 2)} for run in runs],
        # Imported during the runs while the batteries stood at the peak shaving
        # threshold: the energy below it was held for peaks, not for the plan.
        "floor_wh": round(record.get("price_floor_import_wh", 0.0)),
        # PV surplus exported with full batteries that held energy charged from the
        # grid: it is part of the measured saving of the runs.
        "displaced_wh": round(min(record.get("export_full_wh", 0.0), record.get("grid_stored_full_wh", 0.0))),
    }


def _cap(record: Mapping[str, Any]) -> dict | None:
    closed = record.get("closed") or {}
    absorbed = record.get("cap_absorbed_wh", 0.0)
    over = record.get("cap_over_wh", 0.0)
    exported = record.get("cap_export_wh", 0.0)
    usual = closed.get("usual_curtailed_wh") or 0.0
    if "feed_in_cap" not in record.get("enabled", ()) or max(absorbed, over, usual, exported) < CAP_MIN_WH:
        return None
    return {
        "verdict": "good" if over < CAP_MIN_WH else "over",
        "absorbed_wh": round(absorbed),
        "over_wh": round(over),
        "export_wh": round(exported),
        "export_cost_eur": closed.get("cap_export_cost_eur"),
        "expected_wh": None if record.get("cap_expected_wh") is None else round(record["cap_expected_wh"]),
        "above_wh": None if closed.get("cap_above_wh") is None else round(closed["cap_above_wh"]),
        "usual_curtailed_wh": round(usual),
        "saving_eur": closed.get("cap_saving_eur"),
    }


def _grid_friendly(record: Mapping[str, Any]) -> dict | None:
    if (record.get("strategies") or {}).get("grid_friendly", 0.0) < GRID_FRIENDLY_MIN_S:
        return None
    closed = record.get("closed") or {}
    full_at = record.get("full_at")
    missing = None
    if record.get("capacity_wh") and record.get("full_soc_pct") is not None and "soc_max" in record:
        missing = max(0.0, record["full_soc_pct"] - record["soc_max"]) / 100 * record["capacity_wh"]
    if full_at is not None:
        verdict = "good"
    elif not closed:
        verdict = "open"
    elif closed.get("usual_full") is False:
        # The usual plant would not have got full either.
        verdict = "same"
    else:
        verdict = "missed"
    return {"verdict": verdict, "full_at": full_at, "missing_wh": None if missing is None else round(missing)}


def _morning(record: Mapping[str, Any]) -> dict | None:
    morning = record.get("morning")
    if morning is None or "night_discharge" not in record.get("enabled", ()):
        return None
    left = None
    capacity = record.get("capacity_wh")
    if capacity and record.get("min_soc_pct") is not None and morning.get("soc_pct") is not None:
        left = max(0.0, morning["soc_pct"] - record["min_soc_pct"]) / 100 * capacity
    if morning["import_wh"] > MORNING_IMPORT_WH:
        verdict = "small"
    elif left is not None and left > max(MORNING_LEFT_MIN_WH, MORNING_LEFT_SHARE * capacity):
        verdict = "large"
    else:
        verdict = "good"
    return {
        "verdict": verdict,
        "planned": morning.get("planned"),
        "until": morning.get("until"),
        "import_wh": round(morning["import_wh"]),
        "left_wh": None if left is None else round(left),
    }


def _targets(record: Mapping[str, Any]) -> dict | None:
    targets = record.get("targets") or {}
    if not targets:
        return None
    consumers = record.get("consumers") or {}
    items = []
    for key, target in targets.items():
        # A target SLEMS could not work on all the time (control switched off,
        # operating mode) says nothing about the control.
        if not target.get("controlled", True):
            continue
        energy = consumers.get(key) or {}
        wh = energy.get("wh", 0.0)
        items.append(
            {
                "name": target["name"],
                "result": target["result"],
                "controlled": target.get("controlled", True),
                "wh": round(wh),
                "surplus_pct": round(100 * (1 - energy.get("grid_wh", 0.0) / wh)) if wh > 0 else None,
            }
        )
    if not items:
        return None
    met = sum(1 for item in items if item["result"] == "met")
    return {"verdict": "good" if met == len(items) else "missed", "met": met, "total": len(items), "items": items}


def _forecast(record: Mapping[str, Any]) -> dict | None:
    closed = record.get("closed") or {}
    pv, pv_forecast = closed.get("pv_wh"), closed.get("pv_forecast_wh")
    load, load_forecast = closed.get("load_wh"), record.get("forecast_load_wh")
    pv_pct = round((pv / pv_forecast - 1) * 100) if pv is not None and pv_forecast else None
    load_pct = round((load / load_forecast - 1) * 100) if load is not None and load_forecast else None
    if pv_pct is None and load_pct is None:
        return None
    return {
        "verdict": "good" if abs(pv_pct if pv_pct is not None else 0) <= FORECAST_OK_PCT else "off",
        "pv_pct": pv_pct,
        "pv_wh": None if pv is None else round(pv),
        "pv_forecast_wh": None if pv_forecast is None else round(pv_forecast),
        "load_pct": load_pct,
        "load_wh": None if load is None else round(load),
        "load_forecast_wh": None if load_forecast is None else round(load_forecast),
    }


def judge_day(
    day: str,
    record: Mapping[str, Any],
    peak_row: Mapping[str, Any] | None,
    peak_before: Mapping[str, Any] | None,
    today: date,
    cushion_wh: float = 0.0,
) -> dict[str, Any]:
    """The row of ``day`` for the tab; a part is None where its control was
    off or had nothing to do. ``cushion_wh``: the cushion of peak shaving of
    a day that did not record it."""
    closed = record.get("closed") or {}
    row: dict[str, Any] = {
        "day": day,
        "running": day == today.isoformat(),
        "observed_h": round(record.get("observed_s", 0.0) / 3600, 1),
        "pauses": record.get("pauses", 0),
        # The controls switched on that day (see ``observe``).
        "enabled": list(record.get("enabled") or ()),
        "cost_eur": closed.get("cost_eur"),
        "no_battery_cost_eur": closed.get("no_battery_cost_eur"),
        "peak": _peak(record, peak_row, peak_before, cushion_wh),
        "price": _price(record),
        "cap": _cap(record),
        "grid_friendly": _grid_friendly(record),
        "morning": _morning(record),
        "targets": _targets(record),
        "forecast": _forecast(record),
        "protect": _protect(record),
    }
    parts = [
        row["price"]["saving_eur"] if row["price"] else None,
        row["cap"]["saving_eur"] if row["cap"] else None,
        -row["peak"]["hold_cost_eur"] if row["peak"] and row["peak"]["hold_cost_eur"] is not None else None,
    ]
    known = [part for part in parts if part is not None]
    row["saving_eur"] = round(sum(known), 2) if known or closed else None
    row["usual_cost_eur"] = (
        round(row["cost_eur"] + row["saving_eur"], 2) if row["cost_eur"] is not None else None
    )
    return row


def _run_hours(run: Mapping[str, Any]) -> float:
    start, end = dt_util.parse_datetime(run["start"]), dt_util.parse_datetime(run["end"])
    return max(0.0, (end - start).total_seconds() / 3600) if start and end else 0.0


def _protect(record: Mapping[str, Any]) -> dict | None:
    """The protection charges from the grid of the day (a battery below its minimum)."""
    items = [
        {"name": item["name"], "starts": item["starts"], "wh": round(item.get("wh", 0.0))}
        for item in (record.get("protect") or {}).values()
        if item.get("starts") or item.get("wh")
    ]
    if not items:
        return None
    return {
        "starts": sum(item["starts"] for item in items),
        "wh": sum(item["wh"] for item in items),
        "items": items,
    }


@dataclass(frozen=True)
class PowerShare:
    """A closed day's share of the power price its month saved (€), by SLEMS
    and by the batteries (None while a day of the month lacks the plant without
    batteries), and the billed power (kW) of the month so far with SLEMS and
    in the uncontrolled plant."""

    slems_eur: float
    battery_eur: float | None
    month_actual_kw: float
    month_usual_kw: float


def _by_prevented(
    saved_eur: float, without: Mapping[str, Sequence[float]], with_: Mapping[str, Sequence[float]], count: int
) -> dict[str, float]:
    """``saved_eur`` of a month by day, in proportion to how far the intervals
    of a day without the control lie above the lowest interval billed with it
    (``count`` are billed), less the part that came with it as well: what would
    have raised the bill. Where the control made the month dearer, the other
    way round: by what its own intervals added."""
    higher, lower = (without, with_) if saved_eur >= 0 else (with_, without)
    billed = sorted((power for powers in lower.values() for power in powers), reverse=True)[:count]
    floor = billed[-1] if billed else 0.0

    def above(powers: Iterable[float]) -> float:
        return sum(max(0.0, power - floor) for power in powers)

    added = {day: max(0.0, above(powers) - above(lower.get(day, ()))) for day, powers in higher.items()}
    total = sum(added.values())
    return {day: saved_eur * kw / total if total > 0 else 0.0 for day, kw in added.items()}


def _with_measured(
    peaks: Mapping[str, Sequence[float]], measured: Mapping[str, Sequence[float]], month: str
) -> dict[str, Sequence[float]]:
    """``peaks`` of the closed days and the ``measured`` ones of the other days of ``month``."""
    return {**{day: powers for day, powers in measured.items() if day[:7] == month}, **peaks}


def power_shares(
    days: Mapping[str, Mapping[str, Any]],
    price: PowerPrice | None,
    measured: Mapping[str, Sequence[float]] | None = None,
) -> dict[str, PowerShare]:
    """What each closed day contributed to the power price its month saved so
    far (see ``_by_prevented``). The shares of a month add up to its saving;
    they change when a later day raises the billed power of either plant.
    ``measured``: the highest intervals (kW) of the days that were not closed,
    e.g. before the record started. They are billed, too, and count for every
    plant alike, as what it would have done then is not known."""
    if price is None:
        return {}

    def billed(peaks: Mapping[str, Sequence[float]]) -> float:
        values = [power for powers in peaks.values() for power in powers]
        return price.billed_kw(dict(enumerate(values)))  # type: ignore[arg-type]

    months: dict[str, list[str]] = {}
    for day in sorted(days):
        closed = days[day].get("closed") or {}
        if closed:
            months.setdefault(day[:7], []).append(day)
    shares: dict[str, PowerShare] = {}
    count = max(1, price.base.peak_count)
    for month, month_days in months.items():
        with_peaks = [
            day for day in month_days
            if (days[day]["closed"].get("usual_peaks_kw") and days[day]["closed"].get("peaks_kw"))
        ]
        if not with_peaks:
            continue

        def plant(key: str) -> dict[str, Sequence[float]]:
            return _with_measured({day: days[day]["closed"][key] for day in with_peaks}, measured or {}, month)

        usual, actual = plant("usual_peaks_kw"), plant("peaks_kw")
        usual_kw, actual_kw = billed(usual), billed(actual)
        saved = price.cost(usual_kw) - price.cost(actual_kw)
        by_slems = _by_prevented(saved, usual, actual, count)
        by_battery: dict[str, float] | None = None
        if all(days[day]["closed"].get("no_battery_peaks_kw") for day in with_peaks):
            no_battery = plant("no_battery_peaks_kw")
            battery_saved = price.cost(billed(no_battery)) - price.cost(usual_kw)
            by_battery = _by_prevented(battery_saved, no_battery, usual, count)
        for day in month_days:
            shares[day] = PowerShare(
                by_slems.get(day, 0.0),
                None if by_battery is None else by_battery.get(day, 0.0),
                actual_kw,
                usual_kw,
            )
    return shares


def uncertainty_per_hour(
    days: Mapping[str, Mapping[str, Any]],
    today: date,
    peaks: Mapping[str, Mapping[str, Any]] | None = None,
) -> tuple[float | None, int]:
    """Mean difference (€ per hour) between the usual plant of the model and
    the measurement on the closed days without action (``peaks``: the rows of
    peak_history by day), and their number."""
    oldest = (today - timedelta(days=UNCERTAINTY_DAYS)).isoformat()
    differences = [
        abs(record["closed"]["model_diff_eur"])
        for day, record in days.items()
        if day >= oldest
        and (record.get("closed") or {}).get("model_diff_eur") is not None
        and not acted(record, (peaks or {}).get(day))
    ]
    if not differences:
        return None, 0
    return sum(differences) / len(differences) / 24, len(differences)


def _power_price(
    days: Mapping[str, Mapping[str, Any]],
    month: str,
    price: PowerPrice | None,
    measured: Mapping[str, Sequence[float]] | None = None,
) -> dict[str, Any] | None:
    """The power price of ``month`` so far with each plant (``measured``: see ``power_shares``)."""
    if price is None:
        return None
    usual: list[float] = []
    actual: list[float] = []
    no_battery: list[float] = []
    count = 0
    complete = True
    recorded = set()
    for day, record in days.items():
        closed = record.get("closed") or {}
        if day.startswith(month) and closed.get("usual_peaks_kw") and closed.get("peaks_kw"):
            usual += closed["usual_peaks_kw"]
            actual += closed["peaks_kw"]
            no_battery += closed.get("no_battery_peaks_kw") or []
            complete = complete and bool(closed.get("no_battery_peaks_kw"))
            count += 1
            recorded.add(day)
    if not count:
        return None
    for day, powers in (measured or {}).items():
        if day.startswith(month) and day not in recorded:
            usual += powers
            actual += powers
            no_battery += powers

    def billed(values: list[float]) -> float:
        return price.billed_kw(dict(enumerate(values)))  # type: ignore[arg-type]

    usual_kw, actual_kw = billed(usual), billed(actual)
    # Without batteries only where every day has it, else the months differ.
    no_battery_kw = billed(no_battery) if complete else None
    return {
        "month": month,
        "days": count,
        "usual_kw": round(usual_kw, 2),
        "actual_kw": round(actual_kw, 2),
        "saving_eur": round(price.cost(usual_kw) - price.cost(actual_kw), 2),
        "no_battery_kw": None if no_battery_kw is None else round(no_battery_kw, 2),
        "battery_saving_eur": (
            None if no_battery_kw is None else round(price.cost(no_battery_kw) - price.cost(usual_kw), 2)
        ),
    }


def report(
    history: ControlHistory,
    peak_rows: Sequence[Mapping[str, Any]],
    today: date,
    first: date,
    price: PowerPrice | None = None,
    cushion_wh: float = 0.0,
    measured: Mapping[str, Sequence[float]] | None = None,
) -> dict[str, Any]:
    """The days from ``first`` until ``today`` (newest first) with their
    judgement, the totals of the period and the power price of the month of
    ``today``. ``peak_rows``: ``PeakHistory.summary``; ``cushion_wh``: the
    cushion of peak shaving now, for days that did not record theirs;
    ``measured``: see ``power_shares``."""
    peaks = {row["day"]: row for row in peak_rows}
    keys = sorted(
        {day for day in (*history.days, *peaks) if first.isoformat() <= day <= today.isoformat()},
        reverse=True,
    )
    rows = []
    for day in keys:
        before = peaks.get((date.fromisoformat(day) - timedelta(days=1)).isoformat())
        # The month's peak starts anew with the month.
        if before is not None and before["day"][:7] != day[:7]:
            before = None
        rows.append(judge_day(day, history.days.get(day, {}), peaks.get(day), before, today, cushion_wh))
    shares = power_shares(history.days, price, measured)
    for row in rows:
        share = shares.get(row["day"])
        # Kept finer than a cent, so the days of a month add up to its saving.
        row["power_eur"] = None if share is None else round(share.slems_eur, 4)
        row["battery_power_eur"] = (
            None if share is None or share.battery_eur is None else round(share.battery_eur, 4)
        )
        closed_values = history.days.get(row["day"], {}).get("closed") or {}
        # The highest intervals of the day that count for the power price, and
        # the billed power of its month so far with SLEMS and uncontrolled.
        row["peaks"] = {
            "month_actual_kw": None if share is None else round(share.month_actual_kw, 2),
            "month_usual_kw": None if share is None else round(share.month_usual_kw, 2),
            "actual_kw": max(closed_values.get("peaks_kw") or [None], key=lambda v: v or 0.0),
            "usual_kw": max(closed_values.get("usual_peaks_kw") or [None], key=lambda v: v or 0.0),
            "no_battery_kw": max(closed_values.get("no_battery_peaks_kw") or [None], key=lambda v: v or 0.0),
        }
        if row["peak"] is not None:
            row["peak"]["usual_kw"] = row["peaks"]["usual_kw"]
        parts = [value for value in (row["saving_eur"], row["power_eur"]) if value is not None]
        # The saving of the day by SLEMS: energy and its share of the power price.
        row["total_eur"] = round(sum(parts), 4) if parts else None
    closed = [row for row in rows if row["cost_eur"] is not None]

    def total(values: Iterable[float | None]) -> float:
        return round(sum(value for value in values if value is not None), 2)

    power_rows = [row for row in closed if row["power_eur"] is not None]
    battery_power = (
        total(row["battery_power_eur"] for row in power_rows)
        if power_rows and all(row["battery_power_eur"] is not None for row in power_rows)
        else None
    )
    saving = total(row["saving_eur"] for row in closed)
    cost = total(row["cost_eur"] for row in closed)
    per_hour, model_days = uncertainty_per_hour(history.days, today, peaks)
    run_hours = sum(
        _run_hours(run) for row in closed for run in (row["price"]["runs"] if row["price"] else [])
    )
    no_battery = [row["no_battery_cost_eur"] for row in closed]
    no_battery_cost = total(no_battery) if closed and all(v is not None for v in no_battery) else None
    return {
        "first": first.isoformat(),
        "today": today.isoformat(),
        "days": rows,
        "totals": {
            "days": len(closed),
            "cost_eur": cost,
            "usual_cost_eur": round(cost + saving, 2),
            "saving_eur": saving,
            "price_eur": total(row["price"]["saving_eur"] for row in closed if row["price"]),
            "cap_eur": total(row["cap"]["saving_eur"] for row in closed if row["cap"]),
            "hold_eur": total(row["peak"]["hold_cost_eur"] for row in closed if row["peak"]),
            "no_battery_cost_eur": no_battery_cost,
            # What the batteries save on their own: no batteries against the usual plant.
            "battery_eur": None if no_battery_cost is None else round(no_battery_cost - (cost + saving), 2),
            "uncertainty_eur": None if per_hour is None else round(per_hour * run_hours, 2),
            "model_days": model_days,
            # The shares of the power price of the days in the period (see power_shares).
            "power_eur": total(row["power_eur"] for row in power_rows) if power_rows else None,
            "battery_power_eur": battery_power,
            "total_eur": total(row["total_eur"] for row in closed),
            "protect_starts": sum(row["protect"]["starts"] for row in rows if row["protect"]),
            "protect_wh": sum(row["protect"]["wh"] for row in rows if row["protect"]),
        },
        "power_price": _power_price(history.days, today.isoformat()[:7], price, measured),
    }
