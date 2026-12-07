"""Energy of each battery by where it comes from and where it goes.

For the energy dashboard of Home Assistant, which takes a battery either with
its two total counters or with a counter per direction: charged from the grid,
charged from the PV, discharged into the home, discharged into the grid.

``split`` divides the measured powers of one moment:

* the charging takes the grid import first, the discharging feeds the export
  first. With the PV serving the house before the batteries this is the same
  as following the house consumption, and it needs no house power (which the
  balance gives late when the smart meter lags),
* the rest of the charging comes from the PV, the rest of the discharging
  goes into the home,
* what one battery discharges while another one charges beyond the PV is a
  transfer between batteries; it is in none of the four directions,
* each battery gets the share of its power in the charging or discharging of
  all of them.

The powers are the ones at the house installation (AC), for a battery with
own PV modules the power of the battery itself, so charging from its modules
is charging from the PV.

``FlowCounter`` adds the powers up over time (kWh). The counters are computed
from the power values and independent of the energy counters of the battery:
they do not follow their steps back or jumps, and they miss the time Home
Assistant did not run.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

FLOWS = ("from_grid", "from_solar", "to_home", "to_grid")
# A longer time between two values was not measured (restart, battery not read).
MAX_GAP_S = 60.0


@dataclass(frozen=True)
class Flow:
    """Powers of one battery (W, each >= 0)."""

    from_grid: float = 0.0
    from_solar: float = 0.0
    to_home: float = 0.0
    to_grid: float = 0.0


def split(grid_w: float, pv_w: float | None, battery_w: dict[str, float]) -> dict[str, Flow]:
    """Flow of each battery from the grid power (+import), the PV power and
    the battery powers (+charge / -discharge)."""
    charge = sum(max(0.0, power) for power in battery_w.values())
    discharge = sum(max(0.0, -power) for power in battery_w.values())
    from_grid = min(charge, max(0.0, grid_w))
    to_grid = min(discharge, max(0.0, -grid_w))
    charge_rest = charge - from_grid
    discharge_rest = discharge - to_grid
    transfer = min(discharge_rest, max(0.0, charge_rest - max(0.0, pv_w or 0.0)))
    from_solar = charge_rest - transfer
    to_home = discharge_rest - transfer
    flows = {}
    for key, power in battery_w.items():
        if power > 0:
            share = power / charge
            flows[key] = Flow(from_grid=from_grid * share, from_solar=from_solar * share)
        elif power < 0:
            share = -power / discharge
            flows[key] = Flow(to_home=to_home * share, to_grid=to_grid * share)
        else:
            flows[key] = Flow()
    return flows


@dataclass
class FlowCounter:
    """Running totals (kWh) of one battery."""

    from_grid: float = 0.0
    from_solar: float = 0.0
    to_home: float = 0.0
    to_grid: float = 0.0
    # When the last flow was added (unix time); not stored.
    at: float | None = None

    def add(self, flow: Flow | None, now: float) -> None:
        """The flow since the last call; None: the battery could not be read."""
        last, self.at = self.at, None if flow is None else now
        if flow is None or last is None or not 0 < now - last <= MAX_GAP_S:
            return
        hours = (now - last) / 3600
        for name in FLOWS:
            setattr(self, name, getattr(self, name) + getattr(flow, name) * hours / 1000)

    def as_dict(self) -> dict[str, float]:
        return {name: round(getattr(self, name), 5) for name in FLOWS}

    @classmethod
    def from_dict(cls, data: Any) -> FlowCounter:
        counter = cls()
        if isinstance(data, dict):
            for name in FLOWS:
                value = data.get(name)
                if isinstance(value, (int, float)) and value >= 0:
                    setattr(counter, name, float(value))
        return counter
