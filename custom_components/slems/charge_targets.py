"""Which battery gets the charge power first (pure computations).

The energy charged is spread in stages (see battery_distribution, which
still chooses how many batteries run by their losses):

1. Batteries below their minimum SoC.
2. A base (``BASE_PCT``): every battery up to the same state of charge, so
   each can deliver its power in the evening and none sinks below its minimum
   by its own consumption on days without surplus. Only an order: it never
   makes charging from the grid start.
3. With peak shaving and a power price, the energy up to the threshold, split
   by the power each battery delivers in a peak: the battery due for its full
   charge its whole discharge power, the others the rest of the expected peak
   by their discharge power. Each keeps at least its part of the cushion (see
   peak_shaving.cushion_wh); what does not fit into a battery goes to the
   others. So the batteries run empty about together, and the battery due for
   its full charge comes close to it on the way.
4. The rest: the battery due for its full charge first.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from .peak_shaving import cushion_wh

BASE_PCT = 20.0


@dataclass(frozen=True)
class TargetBattery:
    battery_id: str
    capacity_wh: float
    min_soc_pct: float
    # Highest SoC (100 for the battery due for its full charge).
    max_soc_pct: float
    max_discharge_w: float
    # One way (charging or discharging).
    efficiency: float = 1.0


@dataclass(frozen=True)
class ChargeTarget:
    # SoC up to which stage 2 charges (the base), and stage 3.
    base_pct: float
    target_pct: float


def charge_targets(
    batteries: Sequence[TargetBattery],
    threshold_pct: float | None = None,
    peak_power_w: float = 0.0,
    interval_s: float = 900.0,
    full_charge: str | None = None,
) -> dict[str, ChargeTarget]:
    """Base and target SoC per battery.

    ``threshold_pct``: peak shaving threshold of all batteries (None without
    peak shaving with a power price); ``peak_power_w``: power above the limit
    the batteries cover in the expected peaks; ``interval_s``: the measuring
    interval of the power price (the cushion); ``full_charge``: the battery
    due for its full charge.
    """
    base = {b.battery_id: max(b.min_soc_pct, min(BASE_PCT, b.max_soc_pct)) for b in batteries}
    shares = _peak_shares(batteries, threshold_pct, peak_power_w, interval_s, full_charge)
    return {
        b.battery_id: ChargeTarget(
            base_pct=base[b.battery_id],
            target_pct=b.min_soc_pct + shares.get(b.battery_id, 0.0) / b.capacity_wh * 100
            if b.capacity_wh > 0
            else b.min_soc_pct,
        )
        for b in batteries
    }


def _peak_shares(
    batteries: Sequence[TargetBattery],
    threshold_pct: float | None,
    peak_power_w: float,
    interval_s: float,
    full_charge: str | None,
) -> dict[str, float]:
    """Stored energy (Wh) above the minimum per battery for peak shaving."""
    if threshold_pct is None:
        return {}
    room = {
        b.battery_id: max(0.0, b.max_soc_pct - b.min_soc_pct) / 100 * b.capacity_wh for b in batteries
    }
    total = sum(
        min(room[b.battery_id], max(0.0, threshold_pct - b.min_soc_pct) / 100 * b.capacity_wh) for b in batteries
    )
    if total <= 0:
        return {}
    cushion = {
        b.battery_id: min(room[b.battery_id], cushion_wh(b.max_discharge_w, interval_s) / (b.efficiency or 1.0))
        for b in batteries
    }
    cushion_sum = sum(cushion.values())
    if cushion_sum >= total:
        return {key: wh * total / cushion_sum for key, wh in cushion.items()}
    # The power each battery covers in the expected peak.
    power_sum = sum(b.max_discharge_w for b in batteries)
    peak = min(max(0.0, peak_power_w), power_sum) or power_sum
    weights: dict[str, float] = {}
    due = next((b for b in batteries if b.battery_id == full_charge), None)
    first = min(peak, due.max_discharge_w) if due is not None else 0.0
    others = sum(b.max_discharge_w for b in batteries if b is not due)
    for b in batteries:
        if b is due:
            weights[b.battery_id] = first
        else:
            weights[b.battery_id] = (peak - first) * b.max_discharge_w / others if others else 0.0
    shares = dict(cushion)
    rest = total - cushion_sum
    # Water filling: what does not fit into a battery goes to the others.
    open_ids = [key for key in shares if room[key] - shares[key] > 1e-6]
    while rest > 1e-6 and open_ids:
        weight_sum = sum(weights[key] for key in open_ids)
        if weight_sum <= 0:
            weights = {key: room[key] - shares[key] for key in open_ids}
            weight_sum = sum(weights.values())
        add = {key: rest * weights[key] / weight_sum for key in open_ids}
        capped = [key for key in open_ids if add[key] >= room[key] - shares[key]]
        if not capped:
            for key in open_ids:
                shares[key] += add[key]
            break
        for key in capped:
            rest -= room[key] - shares[key]
            shares[key] = room[key]
        open_ids = [key for key in open_ids if key not in capped]
    return shares
