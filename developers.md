# SLEMS – developer notes

## Conventions

- All code, identifiers and comments are in English. User facing texts live in
  `translations/en.json` and `translations/de.json`, which hold the same keys
  (there is no `strings.json`: the Marketplace takes a custom integration's
  texts from `translations/` only).
- Both READMEs (`README.md`, `README.de.md`) are kept in sync, as are the
  user guides in `docs/guide/` (`<topic>.md` / `<topic>.de.md`). The README
  is written for someone seeing SLEMS for the first time: what it does for
  them, whether it fits their installation, how to start, and a short
  overview per area. Terms are explained where they first appear; details go
  into a guide, linked from the README: installation and setup into
  `setup`, the complete feature list into `features` (a new feature is added
  there, and to the README only if it changes the overview). Longer guides
  have a table of contents between `<!-- toc -->` and `<!-- /toc -->`; after
  changing their headings run `python3 dev/guide_toc.py` (`--check` reports
  an outdated one).
- Code comments contain only lasting information (what, conventions, hardware
  facts, reasons for non-obvious decisions), never development history or
  status notes; those belong here or in commit messages.
- Code kept only for older versions of Home Assistant or a library gets a
  comment at the line itself:
  `# Compat: <Home Assistant | library> < <version> (<what differs>); remove once that is the minimum version.`
  Whenever the Home Assistant version of development and tests or the
  minimum version in `hacs.json` changes, check every such line
  (`grep -rn "Compat:" custom_components/`) against the minimum version and
  the library versions it pins (`homeassistant/package_constraints.txt` in
  its image) and remove those no longer needed.
- Sign conventions used everywhere:
  - grid power: **+ import / − export**
  - battery power: **+ charge / − discharge**
  - house power = grid + PV − battery (everything behind the smart meter);
    the smart meter often reports a change later than PV and batteries, so
    a negative result is replaced by the last valid value for at most 30 s,
    then unknown (`HousePowerHold`; the control does not use it)
  - base load = house power − consumers inside the smart meter
  - total consumption = house power + consumers outside the smart meter
- Local time: adding a timedelta to a local datetime counts on the wall
  clock, and two local datetimes in the same zone compare and subtract on it
  too. Plans step through local hours and quarter hours with
  `local_time.next_start`, which turns the time the clock skips in spring
  (02:00) into the real one; the local buckets (`pv_forecast.hourly`, which
  sums, never a dict comprehension, which overwrites) hold both runs of the
  hour repeated in autumn, which the wall clock visits once. Real durations
  across a clock change with `local_time.real_duration`; series that must
  have every hour of a local day (23 to 25) are built from
  `local_time.hours_of_day` with UTC keys.
- License: GPL-3.0 (compatible with Omnibattery, from which the Marstek
  register map and control sequence are taken).

### Texts

User facing texts (translations, panel, READMEs, docs) follow the Home
Assistant [translation](https://developers.home-assistant.io/docs/translations/)
and [style](https://developers.home-assistant.io/docs/documenting/general-style-guide)
guidelines:

- Address the user directly: "you" in English, "du" (lower case) in German,
  never "Sie"; correct German imperatives ("gib", not "gebe").
- Names of UI elements (settings, switches, options, menu items, steps,
  sensors) in **bold**, also in translations and form help; italics only for
  real emphasis or a term being introduced. Form errors show no Markdown:
  there UI names go in quotes („…“ in German, “…” in English).
- "Select" / "auswählen" instead of "click" / "klicken" (also touch screens).
- Sentence case for titles, headings and labels: only the first word and
  proper names capitalised.
- German terms: "Batterie(n)" for the home batteries (not "Akku" or
  "Speicher"); "Entität", "Entitäten", "Entitäts-ID" as in Home Assistant;
  "Vorgabe" for what SLEMS commands ("Sollwert" only for the control type of
  a battery from entities); "Standby" for an idle battery (not "Ruhe").
- No URLs in translations (hassfest): pass them as description placeholders.
- English and German stay alike in structure (READMEs, translations).

## Development environment

Everything runs in Docker Compose; no local Python setup is needed.

```bash
docker compose up -d                  # Home Assistant + two simulated batteries
docker compose logs -f homeassistant  # follow logs
docker compose restart homeassistant  # after code changes
docker compose --profile tests run --rm tests   # run the test suite
docker compose --profile tests run --rm tests --cov=custom_components/slems --cov-report=term-missing:skip-covered   # with the coverage per module
docker compose down
```

| Service | Purpose |
|---|---|
| `homeassistant` | HA 2026.12.3 (same version as production) on <http://localhost:8123>. `custom_components/slems` is mounted read-only. |
| `venus-sim-1`, `venus-sim-2` | Modbus TCP simulators of a Venus E 3.0 (`dev/venus_sim/simulator.py`), reachable as host `venus-sim-1` / `venus-sim-2`, port 502. |
| `venus-sim-3` | The same, controlled through Modbus and template entities of the dev instance (a battery from entities). |
| `venus-sim-4` | The same, for a battery from the Venus profile (model `modbus_profile`; the profile is offered because `SLEMS_DEV_PROFILES` is set for `homeassistant`), to compare it with the direct driver. |
| `evcc` (profile `evcc`) | evcc 0.321 for the [evcc guide](docs/wallbox-evcc.md), host network, configured in its web UI (data in `dev/evcc`, not committed); start with `docker compose --profile evcc up -d evcc`. Home Assistant reaches it at the bridge gateway (e.g. `http://10.240.6.1:7070`), the browser at the host IP, which evcc also uses for the Home Assistant login. [ha-evcc](https://github.com/marq24/ha-evcc) is copied into `dev/config/custom_components` by hand. |
| `huawei-sim` | Modbus TCP simulator of a Huawei SUN2000-8K-MAP0 hybrid inverter with LUNA2000-14-S1 (`dev/huawei_sim/simulator.py`), host `huawei-sim`, port 502, unit ID 1: a battery from a Modbus profile with own PV. Forcible charge/discharge (47083, 47100, 47246, 47247/47249), otherwise self-consumption (`SIM_WORKING_MODE`); only function codes 3, 6 and 16. An automation of the dev instance writes the PV power (`input_number.sim_hybrid_pv_power`) and the grid power through port 5021 every second; the smart meter reads its AC power through port 5020. |
| `sunspec-meter` | SunSpec meter in the layout of a SolarEdge inverter with two meters (`dev/sunspec_meter/meter_sim.py`), host `sunspec-meter`, port 502, export positive. An automation of the dev instance writes the simulated grid power through port 5021 at every change of `sensor.smart_meter_power`. |
| `tests` | pytest in an image based on the HA image, so Python and HA versions match production. It runs as root on the mounted repository, so it writes no bytecode and no pytest cache (they would be owned by root). |

`dev/config/configuration.yaml` provides simulated measurements driven by
`input_number` sliders. The smart meter is a closed loop: house load + heat
pump + heating rod + both wallboxes − PV − AC power of the simulated batteries, updated every
second. The AC power is read by the HA Modbus integration from a read-only
port of the simulators (5020) every second, so the loop behaves like a real
installation with a fast meter. Further: PV, a heat pump (power + energy;
`input_select.sim_heat_pump_status` and `input_number.sim_boiler_temperature`
for a consumer with a hot water release) and a
heating rod controlled via `input_number.sim_heating_rod_setpoint` that can be
blocked via `input_boolean.sim_heating_rod_blocked`, and a wallbox
(`sensor.wallbox_power` = `input_number.sim_wallbox_current` × 230 V ×
`input_number.sim_wallbox_phases` while `input_boolean.sim_wallbox_enabled`
and `input_boolean.sim_car_connected` are on) for a consumer with current
control (start/stop entity: the enable switch). A second wallbox simulates a
go-e Charger Flex 2.0 22 kW with entities like the go-e integration's:
`number.go_e_flex_requested_current` (6–32 A), `select.go_e_flex_force_state`
(Neutral / Off / On), `select.go_e_flex_phase_switch_mode` with
`sensor.go_e_flex_active_phases`, `sensor.go_e_flex_power` and the car state
`sensor.go_e_flex_car_state` (Idle / Charging / Complete); it draws only while
`input_boolean.sim_goe_car_connected` is on (off at start), and the car's
state of charge `input_number.sim_goe_car_soc` (77 kWh, 90 % of the energy
stored) rises with its power. For the evcc demo charger,
`input_number.sim_ev_soc` (60 kWh) is the state of charge evcc reads for its
vehicle "Sim car" (a custom vehicle reading it over the Home Assistant REST
API); it rises while evcc charges in a mode other than off (the demo charger
reports 4.14 kW and charging in every mode, so SLEMS sees it running on its
own and does not control it). For a PV forecast add the
integration **Simulated solar forecast** (`dev/sim_solar_forecast`, mounted
in the dev and end-to-end instances): a fixed day curve from 06:00 to 20:00
with the peak power of the entry, for today and tomorrow, without internet
(`input_number.sim_solar_forecast_shift` shifts it by hours, e.g. to have sun
at night); or Forecast.Solar (no account needed).

A simulated plug-in battery with its own PV modules (2.24 kWh, 800 W output,
1200 W input from the grid) is built from template entities:
`input_number.sim_plug_in_pv` sets the power its modules could produce,
`number.plug_in_battery_output_limit` and `number.plug_in_battery_input_limit`
are its set points, `input_select.sim_plug_in_ac_mode` its mode (Input:
charging from the grid, Output: feeding the house), `sensor.plug_in_battery_output`
and `sensor.plug_in_battery_input` the measured powers (empty: at most its PV).
Full, it passes its PV through while `input_boolean.sim_plug_in_passes_through`
is on; off, it curtails the modules to the output and
`sensor.plug_in_battery_pv_power` shows only that. An automation integrates
the state of charge every second. Add it in SLEMS as **Existing Home
Assistant entities** with **Own PV modules at the battery** and the control
**Output** (mode options Input / Output); the smart meter subtracts its
output and adds its input. The end-to-end test (`dev/e2e`) sets it up that
way, with a simulated forecast "Roof" (3 kW) for the system and "Balcony"
(600 W) as the forecast of its modules.

`dev/seed_statistics.py` imports 60 days of synthetic hourly statistics (see
its docstring) so the consumption forecast has history to learn from. An
access token can be created in the user profile of the dev instance. Everything else in
`dev/config` is created by Home Assistant and ignored by git. To start from
scratch, stop the stack and delete everything in `dev/config` except
`configuration.yaml`.

The simulator deliberately has no dependencies (plain asyncio Modbus TCP) so it
is independent of pymodbus API changes. Its control port has the quirks of a
real Venus E 3.0 measured with `tools/venus_quirks.py` (see *Marstek Venus
E 3.0*): a single TCP connection (refused while taken and 0.5 s after it
closed), one answer every 150 ms, exception 2 for reads over unassigned
registers and writes outside the control registers, exception frames with
the MBAP length 4. While `SIM_OFF_FILE` (default `/tmp/venus_off`) exists it
is switched off: it accepts the connection but answers nothing
(`docker compose exec venus-sim-1 touch /tmp/venus_off`). For the trial of a
profile (all off by default): `SIM_FOREIGN_FILE` (`/tmp/venus_foreign`) makes
"another system" write 42020 every 10 s, `SIM_FIRMWARE_FILE`
(`/tmp/venus_firmware`) sets the EMS version to its content,
`SIM_WATCHDOG_S` ends RS485 control after that many seconds without a write
(a real Venus does not) and `SIM_CLAMP_W` cuts a set point to it 15 s after
the last write. At rest 42000 is
0x55BB like on the device. The set points drive the AC power; the DC power (30001)
differs by conversion losses (same shape as the SLEMS default loss model), so
the loss learning can be tested.

## Architecture

```
custom_components/slems/
  __init__.py        setup/unload, builds batteries and consumers from subentries
  config_flow.py     main entry (system), options flow, battery and consumer subentry flows
  coordinator.py     SlemsCoordinator → SystemSnapshot; ControlSettings (runtime settings)
  consumers.py       ConsumerConfig (from subentry), ConsumerState (measured)
  pv_forecast.py     PV forecast via the HA energy platform (provider independent)
  forecast/          consumption forecast (history, models, forecaster)
  night_discharge.py night discharge planning
  grid_friendly.py   feed-in limit for grid friendly charging, PV forecast correction
  feed_in_cap.py     feed-in cap planning (space needed, export before the peak)
  battery_distribution.py  split of the battery power between batteries (rotation, ramps)
  own_pv.py          batteries with own PV: input/output, probe for curtailed PV, curtailing for the feed-in cap
  controller.py      real-time controller (active mode): commands to batteries and consumers
  panel.py           registration of the sidebar dashboard
  frontend/slems-panel.js  dashboard web component (no build step)
  response.py        learned meter cadence and response times
  adaptive_gain.py   automatic adaptation of the control gain
  allocation.py      distribution of available power between batteries and consumers
  grid_filter.py     conservative moving average of the grid power without the batteries
  ha_modbus.py       requests to a unit of HA's Modbus backend: retry on a lost connection, drop after no answer
  efficiency.py      round trip efficiency (battery counters / learned / manual)
  entity.py          base classes (system device, battery devices, consumer devices, settings of a daily target)
  language.py        language (German / English) and number format of the texts built outside the translation files
  sensor.py          system and battery sensors
  diagnostics.py     diagnostics download (entry and battery devices), incl. internal states
  simulation.py      websocket command slems/simulate for the simulation tab
  learning.py        learned values: forecast buffers, capacity, grid targets, timing, consumers
  select.py          operating mode (off / simulation / active)
  switch.py          vacation, import peak shaving
  number.py          numeric runtime settings (averaging window, allocation, peak shaving)
  binary_sensor.py   battery charge secured
  util.py            unit conversion of HA states, clamping to number entities, device of a subentry, websocket commands registered once
  entity_match.py    suggests the entities of a battery, consumer, smart meter or PV device per role (config flow)
  energy_dashboard.py  grid, PV and device sensors of HA's energy dashboard (config flow suggestions)
  phases.py          phase of a battery or consumer learned from the smart meter's phases
  netting.py         whether the smart meter's energy counters net the phases
  repairs.py         dialogs of the repair issues that ask (phase, unclear trial, sign of a sensor, newer prices of a tariff)
  button.py          learn the phase again
  drivers/
    base.py          BatteryDriver contract (read_telemetry, apply_power, release_control, own PV state)
    marstek_venus_e3.py
    modbus_client.py Modbus TCP link with Venus firmware quirks
    ha_entities.py   battery backed by HA entities (read-only, set point, split, script, output with own PV)
```

Runtime settings (operating mode, vacation, peak shaving) live in
`ControlSettings` on the coordinator. They are changed via entities and
restored after a restart by those entities (`RestoreEntity` / `RestoreNumber`).

### Allocation

Every coordinator update (operating mode *simulation* or *active*) computes an
`Allocation` (`allocation.py`); in simulation mode it is only shown via
sensors. Inputs:

- **Available power** = −(filtered grid power without the batteries) + power
  of the controllable, unblocked consumers behind the meter. It is what SLEMS
  could distribute if it controlled everything it is allowed to.
- **Grid filter** (`grid_filter`): every meter report is stored minus the
  battery power the meter shows at that moment (`_battery_seen_w`: the
  controller's `seen_battery_power`, otherwise the telemetry of the batteries
  in the planning), i.e. what house and PV do on their own. Filtering the raw
  grid power kept the controller's own corrections in the average while the
  corrected battery power already counted in the balance: a correction
  counted twice and pushed the grid to the other side. Of that power the
  larger import (= smaller surplus) of two values is used: the lowest value
  of the hold time (`grid_hold_s` = 2 × battery response time, at most 2 s)
  and the time weighted average of that held value over 0–300 s (0 = off).
  A load switching on or a PV drop counts after the hold time, a PV rise or
  a load switching off after the window. Load pulses shorter than the hold
  time are ignored: the reaction would arrive after their end and only feed
  their energy into the grid. `grid_power_filtered_w` (sensor, diagnostics)
  is the filtered value plus the current battery power.
- **Charge secured**: SoC ≥ *battery priority SoC* and expected PV surplus
  today ≥ energy to full (divided by the charge efficiency) + *safety buffer* (kWh).
  With *automatic battery priority* (`battery_priority.py`) the threshold is
  the minimum SoC + the night consumption ÷ efficiency ÷ capacity, between the
  minimum SoC + 10 % and 90 %. The night runs from the end of today's PV
  surplus to the takeover tomorrow (first hour with PV above consumption; a
  missing forecast of tomorrow: today's takeover time; a missing consumption
  hour: the one a day earlier) and counts the consumption forecast with the
  forced runs of the daily targets, without the runs on battery support never
  or automatic (`_support_loads`) and without the heat pump series while no
  heat pump has support always. It is computed at today's takeover (from
  today's PV forecast corrected by the production so far, as the day plan; at once
  if nothing is kept yet; then again at the takeover) and stored as Wh with
  its day (store key `battery_priority`), so the threshold holds over the day
  and over restarts and the simulation derives it with its batteries and its
  consumption change. The day plan uses the values the takeovers still to
  come (today's before it, tomorrow's) will compute from the forecasts now
  (`ProjectionSettings.battery_priority_days`); the surplus hours of a day
  follow its takeover. An installation
  from before the switch keeps it off: on setup, a registered number
  `battery_priority_soc` without a registered switch `battery_priority_auto`
  sets it off before the switch restores (none to restore there).
  The expected surplus is the remaining PV forecast today minus the current
  uncontrolled load until the end of PV production (persistence forecast; the
  consumption forecast will replace it).
- **Grid targets** (surplus, +export / −import): charging only uses the power
  above the *charge target* (0…5000 W), so at least that much is exported;
  discharging aims at the *discharge target* (−1000…+1000 W), capped by the
  *maximum grid export while discharging* (range 0 … sum of the maximum
  discharge power of all batteries, default 5000 W). Between the two targets the
  batteries stay idle. The real-time controller also uses the maximum export
  as hard limit: if the measured export exceeds it while discharging, the
  discharge power is reduced immediately.
- **Order**: consumers within their minimum runtime keep their power; not
  secured → battery first; secured → *battery share* to the batteries, the
  rest to consumers by priority (1 first). Unused power of one side goes to
  the other. Deficit → batteries discharge (self consumption), with import
  peak shaving only the import above the limit.
- **Running on/off consumers in the balance**: an on/off consumer is
  allocated its nominal power (= on), but once running it takes what it
  draws from the balance (`ConsumerRequest.drawing_w`, the power the
  available power holds: the controller's `consumer_power_seen`, otherwise
  the measured power; `drawn_power_w`). The nominal power only decides
  whether it is switched on.
- **Charging within the surplus at the meter** (`limit_charge_to_surplus`):
  the allocation counts the power of controllable consumers as available, as
  if they stopped when allotted less. A planned charge (except grid charging)
  is therefore capped at the export without the batteries, with the
  consumers as they draw now, minus the charge target: power taken from a
  consumer reaches the batteries once it really draws less. A consumer that
  does not follow (a released heat pump finishes its run) no longer lets the
  batteries charge from the grid; the price is a short export while a
  consumer that does follow ramps down.
- **Consumers running at start**: the on/off state of a consumer is the one
  SLEMS allocated and is not stored. An on/off consumer that draws at least
  10 % of its nominal power while its state is still unknown (after a start)
  counts as switched on from then (`RuntimeTracker.adopt_running`), so a run
  in progress is protected by *avoid cycling* and its minimum runtime.
- **Disabled batteries** (switch per battery): still read and part of the
  energy balance (their power is treated like an uncontrolled load/source),
  but excluded from the battery group, total SoC, available power, planning
  and control. Disabling one in active mode hands it back to its internal
  logic immediately.
- **Minimum runtime / pause** are tracked on the state commanded by SLEMS
  (`RuntimeTracker`), in simulation mode on the virtual state.

### Distribution between batteries

`battery_distribution.py` splits the planned battery power (AC) between the
enabled batteries; result per battery in the sensor *Planned power*.

- **How many**: each battery has a loss model
  `loss(P) = fixed + linear·P + quadratic·P²`. The number of batteries with
  the lowest total loss is used (current number kept within 5 %). The model is
  learned per battery from AC and DC power (`LossCurveLearner`, 250 W bins,
  moving average, quadratic fit once 3 bins have 20 samples); until then the
  default 15 W + 4 % + 1e-5·P² applies (sharing pays off above ~1.7 kW). It
  requires that the driver reports both AC and DC power; the Venus registers
  30006 (AC) and 30001 (DC) are exactly that (verified, see *Marstek Venus E
  3.0*).
- **Which**: discharging highest SoC first, charging lowest first. An active
  battery is replaced when it is more than the *rotation threshold* (default
  5 %) worse than the best inactive one, at most once per *minimum interval*
  (default 15 min).
- **Smooth transition**: weights ramp between 0 and 1; the power is split by
  weight × maximum power, the sum always matches the plan. The ramp moves the
  power with the *ramp rate* (default 100 W/s), but takes at most the *maximum
  ramp time* (default 30 s): 600 W move in 6 s, 5 kW in 30 s. In active mode
  the controller applies it in steps of the settle time. If the weighted
  batteries cannot deliver the power, the others help immediately.
- **Disabling a discharging battery** (active mode): it ramps out within
  3.5 s (`LEAVE_RAMP_S`, its share limited to the remaining time fraction);
  the controller follows every second and places the last step exactly at
  the end. After the battery was
  commanded to 0 W it is released in a separate cycle; with the Modbus writes
  the handover takes about 4–5 s. Other batteries are released at once.
- With equal losses (below 1 W, e.g. a battery that reports AC = DC) the
  smallest number of batteries is used.
- Learned loss curves are stored with the efficiency data in `.storage`.

Efficiency: `EfficiencyTracker` per battery. *Battery counters* uses the
lifetime counters (Venus: registers 33000/33002), *learned* integrates the AC
battery power (persisted in `.storage/slems.<entry_id>.efficiency`), *manual*
uses the configured value, which is also the start value of the other modes
until 3 full cycles of throughput exist. Charge and discharge efficiency are
each √RTE.

### Battery support

`battery_support.py`, per consumer behind the meter (select `battery_support`,
default *always*). `SlemsCoordinator._update_unsupported` collects the
consumers the batteries must not cover right now (*never*; *automatic* while
`SupportBudget` is used up; not a forced run with the source *battery*):
controllable ones by id (their planned power), the others by measured power.
`forecast_plan` computes the budget (`_support_budget`, only with a consumer
on *automatic*) and passes the forced runs with the source *grid* of
*never* / *automatic* consumers to the projection (`grid_load`,
`budget_load`).

### Tariffs

`tariff.py`: a tariff (config subentry type `tariff`) is a list of bill lines
(side, group, unit ct/kWh or €/year per day, optional months / weekdays / time
window, `valid_from`) with VAT per side and group. Per hour the most specific
matching line of a name counts, so a window line replaces the general line of
the same name in its window. `compute_bill` prices hourly import / export
(`energy_history.async_grid_energy`: changes of the energy counters, else the
hourly mean of the grid power). The subentry flow is an assistant: lines are
added from a menu, and *check* compares a bill period with the recorded energy.

Power prices (unit `kw_month`, € per kW and month): per calendar month the
mean of the `peak_count` highest interval powers (`peak_minutes` 15 or 60,
in the window of the line) of the import, at least `min_kw`, rounded up to
`kw_step`; `kw_from` / `kw_to` charge a tier of it. The interval powers come
from the period lengths `compute_bill` gets (`GridEnergy.lengths`: recorded
quarter hours, else hours); an hour standing in for quarter hours sets
`Bill.peak_from_hours` only if it could hide a quarter hour above the billed
power (its mean × 4 is above it). `TariffItem.as_dict` writes the power fields only
for `kw_month`, so stored lines of the other units stay unchanged (template
updates compare them). Percent lines apply to the power price of their month.

`power_peak.py` (pure): with a power price in the current tariff
(`power_price`, the lines in effect today; the lowest tier defines the
measurement) the month part of `PeakState` (billed power, highest interval,
`free_kw`: the highest mean of a new interval that leaves the billed power
unchanged, found by bisection so that minimum, step and the mean of several
peaks need no cases, cost and extra cost with levies and VAT) from the
finished intervals in `grid_quarters`. The coordinator keeps it per interval
(`peak_state`, about 15 ms at the end of a month) and adds the running
interval each cycle (`running`, µs). The plan floors the peak shaving limit at
`limit_w` (`free_kw` − `BUFFER_W`) in every mode; the control passes
`allowed_w(limit)` to the allocation instead of the limit (budget left over
the time left, at least `MIN_REST_S`, never below 0; infinite outside the
time window of the power price, `PeakState.counted`). `allocate` lets forced
consumers give way (`_yield_to_peak`) when the import above that limit
exceeds the discharge power of the batteries. With a power price the peak
profile is `with_quantile()` (per hour the 90 % nearest-rank quantile of the
days instead of their mean) in every mode. `peak_charge.py` (pure, switch
`peak_grid_charge`): the stored energy missing to the threshold (minus a PV
surplus before) charged in the cheapest quarter hours (ties: the latest)
before the next quarter hour with an expected peak, at most the room the
forecast import leaves below the limit (`_quarter_nets`); the coordinator
passes the power of the current quarter hour as `peak_charge_w` to
`allocate` (strategy `PEAK_CHARGE`, like `GRID_CHARGE` within the import
limit, not cut to the surplus) and adds it to the projection
(`_with_peak_charge`). With it the threshold horizon ends with the first
block of peaks (`peak_shaving.first_block`) and `economic_limit` adds
`cycle_cost` (import price × both losses + wear) per kWh of peak energy.
`peak_backtest.py` (pure): per recorded month (`powers_by_month` from
`grid_quarters`) the lowest limit from the minimum power up in 0.1 kW steps
that the discharge power covers in every interval and whose energy above it
fits into the usable energy each day; saving = power price of the recorded
peak − of the limit − losses and wear. `tariff_comparison.add_peak_savings`
adds it per month and power priced tariff (`peak_saving`, `peak_limit_kw`).
Simulation with a tariff: the chosen tariff reaches everything that uses
prices (`forecast_plan(tariff=…)` → price plan, `_peak_shaving`,
`_economic_limit`, `_peak_charge`, `peak_state(tariff=…)`, not cached); the
daily targets are planned anew with the simulated settings and tariff inside
`SlemsCoordinator.simulated_targets`, which swaps the target fields for the
duration of the synchronous simulation in the event loop and restores them
(the control cannot run in between). Diagnostics: `peak_shaving` (limit, threshold, budget, `PeakState`, the
economic candidates in `EconomicLimit.candidates`, the block of peaks the
threshold covers in `block`: hours of the day, energy above the limit, highest
5 minute mean; the day it is from only in the debug log, the charging plan);
debug log lines on a new economic limit, on the block the threshold covers and
when charging is planned or not. Sensor `power_peak` (kW,
attributes every 10 s) feeds the overview tile.

Peak shaving mode (select `peak_shaving_mode`, replaces the switch
`peak_shaving_auto`, whose last state chooses the mode once: on → automatic
limit, off → manual; read from the restore state in `_remove_old_settings`
before the entity is removed): `economic` (default; `peak_shaving.economic_limit`:
limits in 100 W steps from the month's floor to the highest expected peak,
each with its automatic threshold, cost = power price of the month for the
limit + days left × energy left at the refill × (mean import price − mean
feed-in credit of the next 24 h); kept per minute in `_economic_cache`;
without a power price it works as `auto_limit`, sensor attribute
`economic_fallback`, the panel greys the option out), `auto_limit`
(`peak_shaving.auto_limit`), `auto_threshold` (`peak_shaving.auto_threshold`:
a few rounds of threshold and refill horizon, as the refill depends on the
threshold) or `manual`.

### Market prices

`market_prices.py`: day-ahead prices (€/MWh per quarter hour, hourly prices
repeated per quarter) from APG (one local day per request; rows by position,
so the clock change needs no parsing of "2A"/"2B"), SMARD (weekly files from
`index_quarterhour.json`) or Energy-Charts (`bzn` AT / DE-LU / CH, 28 days per
request). Nothing is fetched while the switch `market_prices` is off; the
select `price_source` defaults by `hass.config.country`. `MarketPrices` keeps
the last 365 days in a store (dense array from the first quarter hour),
fetches the missing days newest first (first request only today and
tomorrow) and checks every hour at :17, the next day from 13:00. Dynamic
tariff units `spot` and `market_month` use the stored prices of each period
(the means over it, `period_means`, for periods longer than the prices); the
monthly market price is the mean weighted by the export unless entered per month.

### Tariff comparison

`tariff_comparison.py` (websocket `slems/tariff_comparison`): the hourly
import / export of the last 12 months (`energy_history`) split per local month
and priced with each tariff (`compute_bill` in the executor, dynamic items with
the stored market prices as means per period). The result is cached for 30 minutes on the
coordinator; a changed tariff clears it (`tariffs_changed`).

Backtest (`price_backtest.play`): hourly house consumption (first house
statistic with data, as the forecast) and PV through a battery model (current
battery group: capacity, SoC window, power, efficiency, wear), once as usual
and once with `plan_grid_charge` per deficit run with the tariff's hourly
import prices (perfect forecast). Both priced with `compare`; the difference
per month and tariff is `savings`. Runs in the executor (about half a second
for a year), cached with the comparison (30 minutes).

Other hardware (`hardware_comparison.py`, websocket
`slems/hardware_comparison`, the switch *Hardware* of the tariff comparison
in the view *Recorded months* of the simulation tab): the battery values, `pv_pct` and `consumption_pct` of the
simulation form and, with the price aware control on, its price settings
(`HW_PRICE_SETTINGS` in the panel). The same helpers as `slems/simulate`
(`simulated_settings`, `battery_values`, `simulated_group`, the latter
replacing only changed values so unchanged ones keep their exact value) feed
`backtest_battery(settings, group)` for both sides, so unchanged values give
the same battery. `hardware_rows` plays the recorded hours as usual with both
batteries (PV and consumption scaled for the simulated one) and prices them
with `compare`; per month `current` / `simulated` import and export (kWh)
and per tariff the import costs, the feed-in credit and the total. With the
price aware control on, each tariff is also played with its hourly prices on
both sides (`price_costs`, totals). Both sides are model runs, so the
difference is only the hardware. The panel (`_hwMonths`) adds that
difference (simulated minus current) to every recorded value of the tariff
comparison (kWh floored at 0) and shows it below as *hardware …*; the saving
of the price control becomes `costs − price_costs` of the simulated side,
the peak shaving estimate (current batteries) is left out, months the model
has no data for stay as recorded and are named. Not modelled (named below
the table): hourly values, grid friendly charging, feed-in cap, orientation
of more PV. The panel asks only in the view *Recorded months* and again only
when those values change (600 ms debounce); until the answer it keeps the
last usable result dimmed with a spinner (`_hw.last`), so the switch stays; the last result is cached on the
coordinator (30 minutes, cleared with the tariffs).

`BacktestBattery.max_charge_w` is the charge power for the surplus and from
the grid. Batteries with own PV and without an input are left out of it.

### Recorded quarter hours

`grid_quarters.py`: every grid value (entity or Modbus, via
`_integrate_export`) counts until the next one, at most 300 s, split at the
quarter hour boundaries of the wall clock into import and export. A quarter
counts with 90 % coverage. Kept for 400 days in its own store
(`slems.<entry>.grid_quarters`, dense arrays), saved every 15 minutes and at
unload (`Store.async_delay_save` would restart its timer with every value).
`energy_history.async_grid_energy` uses an hour per quarter when all four are
complete, scaled to the hourly change of the energy counters if configured;
otherwise the hour from the counters or the hourly mean of the grid power.
`GridEnergy.lengths` says the length of every period, so
`MarketPrices.period_means` gives the matching market price.

### Price hold

`price_hold.py`: until the next refill (`battery_support.next_refill`: the
first surplus hour of a day whose forecast surplus, per hour at most the
charge power, reaches the AC energy from the minimum to the maximum SoC;
also the end of the support budget) the
usable energy (above the minimum SoC, AC) against the hourly deficits
(consumption incl. target load minus PV minus the grid load of battery
support). If it does not last, the most expensive hours are covered (greedy
by import price; `price_chart.hourly_import_prices` of the first current
tariff, cached per quarter hour), the hours cheaper by the minimum gain are
held (limit 0 W), and the partly covered hour gets its allotted mean power if
a more expensive covered hour follows. `forecast_plan` adds the limits as
grid load to the projection; `allocate(discharge_limit_w=…)` caps the deficit
cover (strategy `price_hold`), the night discharge is off in such an hour,
peak shaving stays. Without a price for every hour until the refill: no hold.

Daily targets with the source "grid": `SlemsCoordinator._price_window` moves
`TargetState.latest_start` to `price_hold.cheapest_start` (quarter hour
candidates from now to the latest start, run length = deadline − margin −
latest start, mean of the hourly prices) when the forecast surplus is short
for the target plus filling the batteries, and marks `price_window`. The mode
becomes forced from that start; `forced_load` and the plans follow it.

### Grid charging

`grid_charge.py`: dynamic programming over the stored energy (1 % steps of
the capacity, at least 25 Wh) per hour from now until the refill
(`next_refill`) or the last known price (no refill within 36 h: winter).
Smaller PV surpluses before the refill are periods of the plan (absorb, cap,
charge on top), also when the current period is a surplus.
Options per hour: cover the whole deficit (exact; the cost to go is
interpolated between the levels, so rounding does not favour a part), a part
in steps, hold, or charge in steps. Costs: price × import, per kWh charged
wear + minimum gain + a tiny early-charging cost (later wins), per kWh kept the
minimum gain, which decides in its period only and is no cost of the plan
before it (the cost to go leaves it out); energy left at the end is worth
nothing at a refill, else the lowest price × efficiency. Limits: grid charge
SoC (also below the space of the feed-in cap at the horizon), charge power,
import limit of peak shaving.
The plan replaces the price hold when grid charging is on; `forecast_plan`
passes its charging to `project_soc(grid_charge=…)` and its limits as grid
load, `allocate(grid_charge_w=…)` charges outside a surplus (strategy
`grid_charge`). `GridChargePlan.keep_wh` / `PriceHold.delivered_from` give
the stored energy the plan still needs at a moment (the level minus the
lowest level after it, plus the minimum; for the hold the minimum plus the
energy of the covered periods after it); `coordinator._price_keep` passes it
to `plan_night_discharge(keep=…)` and `project_soc(night_keep=…)`, the
night discharge target is at least that at the PV takeover (the feed-in cap
goes first).

Feeding in from the batteries (`battery_export`): an extra option per hour
after the whole deficit is covered, in steps, valued with the hour's export
credit (`hourly_import_prices(..., Side.EXPORT)`) minus the minimum gain; not
below `export_floor_wh` (minimum SoC + morning reserve of tomorrow's
consumption), at most `discharge_max_grid_export_w` and the cap limit.
`allocate(battery_export_w=…)` covers the deficit and feeds in the planned
power on top (strategy `battery_export`); `project_soc(battery_export=…)`.
`battery_export_effective`: the current tariff has a spot feed-in item.

### Measured saving

`price_savings.PriceSavings` follows runs: from the first cycle with a price
plan (hold, grid charging, feed-in) until it is gone (PV takeover) or 24 h,
with the stored energy at the start; `acted` once the strategy was
`price_hold`, `grid_charge` or `battery_export` in active mode. Finished runs
with an action wait until their hourly statistics exist (evaluated at :40);
`price_backtest.measured_saving` compares the recorded import / export
(`async_grid_energy`, quarter hours summed per hour) priced with the current
tariff against `play(..., prices=None)` from the start energy. Both sides
hold the wear (`wear_ct`, half for what the batteries take and half for what
they give, from the balance of each hour). The energy left at the end
(`PriceRun.end_wh`) differs from the one of the model, with peak shaving by all
it holds back, and is worth what follows: import saved on a dull day, only the
credit when PV fills the batteries anyway. So both go on as usual after the
run until they hold the same (`SAME_WH`), and those costs count too; the run
waits for that, at most a day (`SETTLE`), then the rest is valued at the mean
import price. A fixed price for it would be wrong on one kind of day or the
other. The monthly
total is kept in the coordinator store (`price_savings`), sensor
`price_saving`.

### History of the controls

`control_history.ControlHistory` keeps a record per local day (400 days, store
`control_history`, saved every quarter hour while it changes). Daily values
only, read by the dashboard over `slems/history`: no entity, nothing in the
recorder. Per control cycle (`SlemsCoordinator._observe_control_history`): time
per strategy, range of the state of charge, the first time all batteries were
full, energy the batteries took from above the cap (`Allocation.cap_charge_w`,
at most the battery power), battery energy fed in to make room
(`cap_export_wh`: strategy `feed_in_cap` while discharging, at most the grid
export), what went over the cap (`cap_over_wh`: per cycle the larger of the
export above it and `cap_excess_w`, which are the same energy where nothing
curtails) and `cap_excess_w`, grid import from the planned PV takeover until the
morning gap is measured (`MorningGapLearner.planned`), energy per consumer and
its share from the grid (the import shared out by power). Events: a measured
price run on the day it ended (with the strategies that acted, `PriceRun.acts`),
the result of a daily target, the consumption forecast and the energy above
the feed-in cap the plan expects for the day (`cap_expected_wh`, with the PV
factor of the automatic buffer) in the first hour; closing adds the measured
surplus above the cap from the 5 minute means (`cap_above_wh`), the data for
sizing the buffer from experience.

`history_report.async_close_days` closes finished days at :40 once their
statistics exist (up to 9 days back, the reach of the 5 minute statistics):

- recorded import / export per hour and their costs with the current tariff
  (as `measured_saving`),
- the plant without batteries per 5 minutes (house − PV, priced with the
  hour's prices; the hourly means as a fallback, which net import and export
  within the hour and make it too cheap): `no_battery_cost_eur` and, with a
  power price, `no_battery_peaks_kw`,
- `play_usual` per hour from the measured state of charge at midnight: the
  *usual plant* (batteries take every surplus and cover every deficit, as
  `price_backtest.play(prices=None)`). Its costs minus the recorded ones, with
  the energy it has left at the import price, is `model_diff_eur`: on a day
  without action the error of the model. `acted`: no price run, less than a
  minute in the other `INTERVENING` strategies and less than `ACTED_WH`
  (300 Wh) moved by peak shaving (charged and delivered, from peak_history)
  and the feed-in cap (absorbed, fed in to make room). Those two hold their
  strategy for most of a day, so counted by time no day of a plant with peak
  shaving was without action (production, December 2026),
- `play_usual` per 5 minutes, continuing where it ended the day before (the
  measured state of charge would hand it the energy SLEMS charged for peaks):
  full or not, energy curtailed above the feed-in cap, and with a power price
  its highest intervals (`usual_peaks_kw`) next to the recorded ones,
- `hold_cost_eur`: the energy charged for peaks (`peak_history`) times the
  round trip losses at the day's mean import price plus the wear. The report
  leaves out what was charged during an evaluated price run
  (`PriceRun.peak_charged_wh`, kept per day as `peak_charged_in_runs_wh`): the
  measured costs of the run already hold it,
- `pv_displaced_wh` / `_eur` (`pv_displaced_wh`): the export while all
  batteries were full (`export_full_wh`), at most what SLEMS held more at the
  start of the day than the usual plant (`start_wh` against `usual_start_wh`),
  only with peak shaving on and a start measured within the first 10 minutes;
  priced import × efficiency − credit. It adds to the holding costs and from
  `PEAK_DISPLACED_WH` (300 Wh) makes the day *held too much*. Measured, not
  modelled: the day stays without action for the inaccuracy,
- `cap_saving_eur`: (curtailed by the usual plant − `cap_excess_wh`) at the
  day's mean credit, less `cap_export_cost_eur`: the energy fed in to make
  room needs 1/eff² of it from the kept PV to be refilled, the difference at
  the credit, plus the wear of the energy fed in.

`control_history.report` judges the days (thresholds as constants in the
module, first values to be checked against some weeks of records). The saving
in energy costs is the sum of the parts (price runs + energy kept from
curtailment at the feed-in credit − holding costs), never model minus
measurement of whole days: the hourly model with an ideal battery would add
its error on every ordinary day. `uncertainty_eur` is the mean `model_diff_eur`
per hour of the days without action times the hours of the price runs. The
power price compares `PowerPrice.billed_kw` of the highest intervals of the
closed days of the month of the plants (without batteries only when every one
of those days has it). `battery_eur` is the plant without batteries against
the usual plant: what the batteries save on their own. Peak shaving earns
only in the power price; its days carry the holding costs in the energy
saving. So that a day and any period show both, `power_shares` shares out what
a month saved so far to its days, in proportion to how far their uncontrolled
intervals lie above the lowest interval billed with SLEMS, less what the
measured ones do (`_by_prevented`; the batteries likewise, the plant without
them against the uncontrolled one). Days of the month that were not closed,
mostly those before the record started, count for every plant with their
measured peaks from the recorded quarter hours (`measured_peaks`): they are
billed in any case, and left out they made the saving too large. The shares add up to the month's saving; they change when a later day
raises the billed power of either plant. A month SLEMS made dearer counts on
the days of its own peaks above the uncontrolled billed power. Rejected: the
growth of the month's saving by each day (a provisional saving taken back by a
later, higher peak showed as a loss), the whole saving on the day of the
uncontrolled peak (hides other days that would have raised the bill, too) and
equal parts for the calendar days (equal bars that say nothing, and only a part
of the saving shown). `total_eur` per day and for the period is energy plus
that share; the headline of the tab shows it together with what the batteries
saved, and below it the part of each.
With peak shaving, the price plans do not discharge below its threshold
(`floor_pct`). What that holds back from them cannot be measured without a
second plan, so the record only keeps a hint: the import during a run while
the batteries stand within `FLOOR_MARGIN_PCT` of the threshold
(`price_floor_import_wh`, in the details of the price aware control).
Protection charges (`SlemsCoordinator.protect_charging`) are counted per
battery and day (starts and the energy charged from the grid, from the
measured AC power of the battery, the DC one where it gives none; the
batteries charging at the last
observation are stored, so a restart does not count a running one again).
*Held too much* leaves out the cushion of the day (`peak_cushion_wh`, the
largest of its cycles; for older days the current one): it is held for a
surprise on purpose. A closed day carries `CLOSE_VERSION`; a day closed with
an older one is closed again while its 5 minute statistics exist, so new
values reach the recent days.

### Costs for the energy dashboard

Four sensors of the system device, disabled by default
(`sensor.KwhPriceSensor`, `sensor.GridCostSensor`), with the current
contract (the current tariffs together):

- `import_price` / `export_price` (currency per kWh, as the energy dashboard
  expects a price): `coordinator.kwh_price_now`, the `price_chart.slot_price`
  of the running quarter hour (incl. VAT, without yearly items and the power
  price); unknown without per kWh items of the side or without the market
  price.
- `import_cost` / `export_compensation` (monetary, state class `total`, as
  the feed-in total can fall): a `grid_costs.CostCounter` per side, kept in
  the coordinator store (`grid_costs`).

`coordinator._update_grid_costs` runs every update and looks the two cost
sensors up in the entity registry: only an enabled one is counted, a
disabled one pauses its counter (the total stays, the starting points are
forgotten). A counter adds:

- the energy of the configured energy counter
  (`grid_import_energy_entity` / `grid_export_energy_entity`): the rise
  between two reported values (`State.last_reported`), spread evenly over
  that time and priced per quarter hour. A step back below 90 % of the last
  value is a reset (new starting point), a smaller one waits until it is
  made up. Without a price (missing market price) the energy waits up to
  `MAX_WAIT_S` (2 days), then it is left out (`unpriced_kwh`).
- the fixed costs by the time passed (`grid_costs.fixed_per_day`, per local
  day): the yearly items (`tariff.yearly_per_day`, as `compute_bill` does,
  with percent items and VAT) and, for the import, the power price of the
  minimum power (`PowerPrice.minimum_cost`) in equal parts over the days of
  its month.
- the power price above the minimum (import only): the difference between
  `PeakState.extra_cost` and what was already added in the month, so every
  rise of the billed peak in full once its interval is over (the cycle after
  its end, so the amount is in the statistics hour that follows a full
  hour). The last interval of a month ends when the next month starts: at
  the change `grid_costs.ended_month_extra` gives the amount of the whole
  month that ended (`power_peak.month_extra_cost`), and what is missing is
  added before the new month starts at 0.

All times of a counter are unix times. Quarter hours are the unix ones
(market prices and `GridQuarters` use the same); the price of one is that of
its local time (`price_chart.slot_price`), so the hour repeated in autumn
has two runs with their own market prices. Days and months are local: a day
of 23 or 25 hours gets the same fixed costs as any other.

The stored counter holds the total together with its starting points
(counter value and time, time of the fixed costs, power price added in the
month). After a restart the counter therefore goes on from a consistent
state, even from a store written 10 minutes earlier: nothing is added twice
or left out.

An enabled cost sensor without its energy counter is unavailable and has a
repair issue (`import_cost_no_counter`, `export_compensation_no_counter`).

### Price chart

`price_chart.py` (websocket `slems/price_chart`, `day` today / tomorrow): per
quarter hour of the local day (iterated in UTC, so clock changes give 92 / 100
slots) `tariff.kwh_price` of the first current tariff for import and export
(incl. VAT, without yearly items) and the stored market price; with
`import_tariff` / `export_tariff` (the simulation tab) the tariff of
`chosen_tariff`. The panel draws
it below the day chart with the margins of the day chart
(`_chartGeometry`), so the hours line up.

### Night discharge

`night_discharge.py`, optional (switch, off by default). Without it the
batteries only cover the house consumption at night.

- **Until**: start of the first hour in which the PV forecast exceeds the
  consumption forecast (batteries would start charging again).
- **Target**: *reserve* = % of tomorrow's forecast daily consumption, on top
  of the energy below the minimum SoC of the batteries (not usable), with
  peak shaving below its threshold (the control feeds in only above it, below
  it the batteries cover peaks only; the SoC projection plans the same). If
  tomorrow's PV surplus (from the crossover until the end of the day, minus the
  safety buffer, times the charge efficiency) cannot refill the batteries from
  there up to their maximum SoC, the target is raised to the level from which
  it can.
- **Power**: (stored energy − target) × discharge efficiency / hours until the
  crossover, recomputed every cycle. The batteries deliver at least this power;
  the discharge grid target is ignored, the maximum grid export while
  discharging still applies. Larger house loads are still covered.
- Not active during a surplus and while import peak shaving is active.
- Needs the consumption forecast (`SystemSnapshot.consumption_forecast`,
  hourly Wh of the whole house); without it no plan is made.

### Real-time controller

`controller.py`, only in operating mode *active*; the only component that
sends commands.

- **Trigger**: every grid meter state change and every coordinator update,
  at most every *control interval* (default 1 s). It plans with the current HA
  states (`SlemsCoordinator.fast_snapshot`), without waiting for the battery
  polling, and publishes the result to the entities without rescheduling the
  polling. In active mode only the controller plans; the coordinator shows
  its latest result.
- **Control structure** (see [Control structure](#control-structure)):
  feedforward from the energy balance, dead time compensation with the
  learned battery response time, proportional correction with an adaptive
  gain.
- **Learned timing** (`response.py`; meter cadence a moving average, response
  times the median of the last 9 measurements, stored with them; a learner
  with a single stored value is dropped when loading, `drop_single_values`:
  a value of a version before the measurements were kept stayed as one
  measurement while a battery measured nothing, e.g. 15 s for a paused Venus;
  the diagnostics show the kept measurements, `battery_response_samples_s`):
  meter cadence from every report of the grid meter (also unchanged values,
  `EVENT_STATE_REPORTED`); battery response time from commands with ≥ 300 W
  change until the meter moved 60 % of it beyond the commands still on their
  way (same direction, issued within 1.5 × the learned time; smaller
  corrections the same way keep the measurement, one the other way ends it;
  stored with the gain), per battery also apart for steps that reverse its
  direction and for steps out of standby (from 0 W, only after a stop of at
  least 10 s, `START_MIN_IDLE_S`); starts and reversals do not count as
  steps. A battery measurement is dropped when the meter moved by half the
  step (or half the other way) before the earliest response
  (`earliest_response_s`: the dead time of the battery's probe step, see
  Probe step, else the driver value, Venus 0.45 s, else half the learned
  step; a start or reversal 0.75 × the driver's extra time later) or by more
  than 1.5 × the expected change when it arrived (`JUMP_RATIO`, a foreign load
  switched along); dropped measurements are logged at debug level with the
  reason. Replayed against debug logs of a stove and a coffee machine
  (2026-10-13/30): the step time of a Venus came out 0.9–1.1 s (measured by
  hand 0.8–1.05 s) instead of 0.4–0.6 s; consumer response times
  (`DirectionalResponse`) from commands with ≥ 100 W change until the
  consumer's own power sensor moved 60 % (at the meter ≥ 300 W), switching on
  and off learned apart, each measured up to 5 min (`CONSUMER_MAX_RESPONSE_S`):
  switching on includes the start delay of a device (compressor), switching
  off is mostly the reporting delay; a command the other way drops a pending
  measurement. `seen_consumer_power` uses the times of the command's
  direction; until the meter time is learned, the consumer's own time (the
  start delay is seen by the meter too), then the battery response. Shown as
  attributes of *Planned power* (`response_on_s`, `response_off_s`,
  `grid_response_on_s`, `grid_response_off_s`).
- **Batteries**: new set point only when it changes by ≥ 25 W or changes
  direction; every 60 s a complete write as keep-alive (also re-enables RS485
  control). Keep-alives of several batteries are spread over the interval
  (one waits while another's was less than interval / number of batteries
  ago, at most 1.5 intervals after its last), so no cycle writes all
  batteries completely; each command counts from the write of its own
  battery. The Venus driver skips registers whose value did not change, so a
  power change is usually a single write (150 ms).
  Batteries that reduce their power are written first, so the short gap
  between the writes causes a little import instead of feeding battery energy
  into the grid. Set points are logged at debug level, as is every control
  cycle (grid power raw and filtered, battery power the meter already shows,
  commanded total before and after, gain), every measurement of a battery
  response time and every change of the automatic gain.
- **Consumers**: switch → `turn_on`/`turn_off`, power → `set_value` (clamped to
  the entity's min/max/step, dead band 50 W); at most one command per consumer
  every 10 s. Blocked consumers are left alone.
- **Saturation**: a consumer drawing < 10 % of its command for longer than
  5 × its response time of switching off, and at least 1.5 × its learned
  start time (30–600 s; own thermostat, or the device did not start), counts
  as saturated for 15 min and is planned like an uncontrolled load; its last
  command stays on the device.
- **Control active** (`ConsumerControlSwitch`, RestoreEntity): the ids of
  switched-off consumers are in `SlemsCoordinator.consumer_control_disabled`
  and `SystemSnapshot.control_disabled`; `is_controllable_now` is false for
  them. Switching off calls `async_release_consumer` (0 W clamped to the
  entity / `turn_off`, only in active mode).
- **Resting** (consumers with `thermostat_cycles`, instead of saturation):
  < 10 % of the command for longer than 2 × response time of switching off
  (10–60 s) →
  `RealTimeController.resting`; the consumer stays in the allocation and keeps
  its command, `plan` adds its unused power (allocated − measured) to the
  battery power (up to the maximum charge power). In the controller cycle a
  resting consumer counts at its command (`consumer_power_seen`), because its
  own sensor shows a restart seconds after the grid meter; the command is
  taken off the battery power again, since it is not in the grid power. Ends
  with the first sample with power. A water heater as block entity blocks in operation mode `off`;
  its temperatures are not used (e.g. my-PV measures at the element and
  cycles).
- **Grid power over Modbus** (`grid_meter.py`, optional): polls a SunSpec
  meter (total power and scale factor in one request) through
  `homeassistant.components.modbus.async_get_unit` and `ha_modbus.request`
  (see [Home Assistant's Modbus backend](#home-assistants-modbus-backend)),
  with a required time-out of 1 s (`READ_TIMEOUT_S`, withdrawn when the
  entry unloads) and each read limited to 4 s (`READ_LIMIT_S`, for another
  integration requiring longer for the same unit id).
  Every value goes the way of an entity change (meter cadence, grid filter,
  response learners, `request()`); while a Modbus value is fresh
  (max(3 × interval, 5 s)) the entity's reports are ignored, otherwise the
  entity is the source (`SlemsCoordinator.grid_power_w`, `grid_age_s`). After
  3 failed reads in a row the polling backs off from 5 to 60 s. The config
  flow walks the SunSpec model chain (`find_meters`) and finds the sign by
  comparing with the entity (`detect_inversion`), both over
  `async_get_temporary_unit`. The response times are stored with the source
  they were learned with and not restored for another one.
- **Bad weather mode** (`bad_weather.py`, switch `bad_weather`): until
  `BadWeatherMode.until` the feed-in limit is off (reason `bad_weather`) and
  no night discharge is planned; the projection gets the same end
  (`ProjectionSettings.bad_weather_until`). The end is the morning (first
  surplus hour, as `pv_takeover`) after the next evening (`evening_of`: end
  of the last surplus hour, else the sunset from `get_astral_event_date`),
  without a surplus hour in the forecast the sunrise after its end. The
  evening is fixed when switching on, the morning recomputed from every
  forecast until it has come; both stored in the control data.
- **Grid meter stale** (no report within max(60 s, 10 × meter interval),
  based on `last_reported`, or of the Modbus value while it is the source): all batteries are handed back to their internal logic until the meter reports
  again (status *grid meter stale*).
- **Maximum export while discharging** is applied as hard limit on the
  current, unfiltered grid power (`limit_discharge_export`).
- Leaving *active* hands the batteries back immediately; consumers keep their
  last state.

### Battery limits and delivery monitoring

`battery_limits.py` (pure): `SocWindow` (block discharge at ≤ min SoC and
charge at ≥ max SoC below 100 %, release 2 % away), `temperature_factor`
(high limit after Omnibattery's `TemperatureChargeLimitManager`, plus a low
limit with a 5 °C ramp), `TopTaper` (after Omnibattery's full charge
voltage taper: 200 W charge from a highest cell ≥ 3.48 V until < 3.44 V, then
half the power it was reached at, whole again 2 points of SoC lower; always on, controllable batteries with cell voltages only) and
`power_limits` (capability → user power limit → temperature → top taper →
SoC window, with the limiting reason). The coordinator updates
the window and `BatteryRuntime.power_limits` with every poll; the limits
replace the capabilities in `BatteryUnit` (distribution) and `BatteryGroup`
(allocation). `BatteryGroup` carries the capacity weighted `min_soc_pct` and
`full_soc_pct`: `energy_to_full_wh` and `is_full` use the maximum SoC, the
night discharge target (`min_wh`) and the SoC projection the minimum.
The group is full only when every battery is (`all_full`, `battery_full`),
and a full battery adds nothing to `max_charge_w`. These are the powers right
now, for the control. The plans ahead (`forecast_plan`: SoC projection, grid
charge plan, price hold, support budget; the night discharge refill, the
simulation and the backtest) get `_battery_group(planning=True)`: the limits
without the SoC window and full batteries included, like the feed-in cap, so
a battery full or blocked right now still charges and discharges in later
hours.
Balancing runs use `power_limits(..., use_soc_window=False)`. Read-only
batteries ignore the SoC window. Settings: per battery `BatteryNumber`
(RestoreNumber; a power limit at the capability is stored as `None`),
temperature in `ControlSettings`.

`delivery_monitor.py` (pure, after Omnibattery's `NonResponsiveTracker` and
`_check_non_delivery`): judged in `_check_delivery` with every poll in
operating mode *active* for participating, controllable batteries that do not
ramp out. The controller provides the latest command and since when it has
its direction (`command_state`, set in `_record_command`). Three failures →
first `force_refresh` (the next write is complete, RS485 control included),
then exclusion for 5 min: `participating`/`plannable` are false, the
controller releases the battery at the start of the next cycle and it is
retried after the cooldown (`tick`). Failed or unconfirmed writes
(`apply_power` returns False) are recorded by the controller without a wake
attempt. The Venus driver has no read back in the control cycle: its
telemetry reads 42000 and 42010 every poll (5 s) and compares them with the
values written before the read; a deviating register is dropped from the
written values, so `needs_write` makes the next cycle write it again (a lost
RS485 control is seen within 5 s, before within the 60 s keep-alive). A
keep-alive skips RS485 and force mode when the telemetry confirmed them
within 30 s (`VERIFIED_MAX_AGE_S`) and writes only the set point of the
active direction (in standby none): mostly one write, in standby none, instead
of 4 writes plus a read back of 1.3 s per battery, which blocked the control
4–5 s a minute with three batteries. Set points that do not take effect show
in the delivery monitor. A battery from a Modbus profile still reads back
after every complete write (`control.confirm`). A BMS stop below 20 % SoC sets
`bms_limit_w` (passed to `power_limits`): first half the command (at least
300 W, judged again after `ENGAGE_GRACE_S`), after a second stop 0; it is
stored with the learned data (`bms_stop`) and taken over by a start within
`BMS_STOP_KEEP_S` (1 h). While limited, a battery is judged
`BMS_RETRY_GRACE_S` (5 s) after a command, refused polls need not be
consecutive and only `FAIL_THRESHOLD` delivering polls in a row reset them;
the distribution gives it only what the others cannot deliver
(`BatteryUnit.bms_stopped`). At the
top (highest cell ≥ `BMS_END_CELL_V` 3.45 V, without cell voltages SoC ≥
`BMS_END_SOC_PCT` 98 %) three refused charging polls set `bms_full_soc`
(`Action.BMS_FULL`; `power_limits(bms_full=True)` blocks charging with reason
`bms`, `_battery_group` counts the battery as full); one charging poll does
not reset the count, three in a row do (a v3 whose BMS cuts at ~3.58 V
without resetting the SoC flaps Charge ↔ Standby every few seconds).
`update_full` ends it after a discharge ≥ 100 W or below `TOP_EXIT_CELL_V`
(3.40 V; without cell voltages 2 % below the SoC at the stop). Not stored
(like the discharge stop); attributes `bms_full_soc` and `bms_empty_soc`
(the SoC at the discharge stop once `bms_limit_w` is 0) of *Not responding*.
The panel shows an idle battery as *Full*/*Empty* when its allowed charge or
discharge power is 0 with reason `soc` or `bms` (full also from 99 % SoC).

`problems.py`: `ProblemReporter.update` runs after every poll and keeps the
repair issues (`issue_registry`, not fixable, warning) in line with the state:
`battery_not_responding_<subentry>`, `battery_unreadable_<subentry>`
(`BatteryRuntime.unreadable_since` ≥ 5 min) and `grid_meter_stale` (active
mode and `ControlStatus.GRID_STALE`). It creates or deletes only on changes;
the first update after a start deletes stored issues that no longer apply.
`async_remove_entry` deletes all SLEMS issues. The end of a balancing run
(not `cancelled`) creates a `persistent_notification` (one id per battery);
its texts come from the `exceptions` translations
(`async_get_translations`) in the server language, with the initial delta
stored in the balancer at the start. The feed-in cap problems
(`CapPlan.problems` and the export above the limit) are notifications too,
one id per problem, created when a problem appears and dismissed when it is
gone; they come from the forecast and are not repairs the user can make.
Issues with their ids are deleted on the first update.

Simulator: while `SIM_FAULT_FILE` (default `/tmp/venus_fault`) exists in the
container, the simulated Venus accepts commands but delivers 0 W
(`docker compose exec venus-sim-2 touch /tmp/venus_fault`).

### Communication pause (firmware update)

`BatteryRuntime.paused_until` (wall clock, stored) and `pause_reason`
(`manual` / `firmware_update`). `async_pause_communication` releases the
battery first for a manual pause (not for a detected update: no more traffic),
closes the driver connection and sets the time from
`communication_pause_min`. The poll skips paused batteries (no read, no
`unreadable_since`) and resumes them when the time is over;
`participating`/`plannable` are false meanwhile and a balancing run pauses. The
automatic pause triggers when the telemetry reports `inverter_state`
`ota_upgrade` (register 35100 = 5). Only drivers with `has_connection` get the
switch. Simulator: `SIM_OTA_FILE` (default `/tmp/venus_ota`) makes it report
the update. Device information (`read_device_info`) is read after connecting
and every 6 h and shown in the dashboard's details dialog. A battery with a
trial (Modbus profile) reads it again when a pause ends and is controlled
only after it was compared (`device_info_checked`, reset when a pause
begins: the pause ends by the clock, before the next poll resumes it): a
changed value is a firmware update and begins its observation (see *Battery
profiles*).

Two drivers on one device (a comparison, e.g. the Venus driver against the
Venus profile): the battery flow refuses an address another battery uses
(`address_in_use`), except while the debug log of SLEMS is on, the other
battery is paused and of another model (`_may_share`; `address_shared` is
shown once, the same address again goes on). A device takes only one
connection, so `communicating_twin` (another battery at the same host, port
and unit that is not paused) keeps the other one paused: its pause is
extended when it runs out (`_keep_paused`, logged at info), the switch
refuses to lift it (`communication_address_in_use`), and its power counts 0 W
in the balance (read by the twin). To switch back, pause the one and lift the
pause of the other.

### Self-test

`self_test.py` (steps and evaluation, no HA dependency), `coordinator.py`
(`self_test_blocked`, `start_self_test`, `_update_self_test`, `end_self_test`,
`measurement_holds`), `controller.py` (the set points go the way of a balancing
run, `_async_apply_balancing`; `has_override` / `pop_release_result` for the
release), `switch.py` (`SelfTestSwitch`), `sensor.py` (`SelfTestSensor`, the
last result in its attributes; while it runs `step` of `steps`, the position
of the phase in `SelfTest.plan()`, shown on the battery card with the time
so far, also inside the trial hint), notification in `problems.py`.

- Room in the state of charge (`soc_room`, `SOC_ROOM_PCT` 20/90 % at least 5
  points inside the window): with both directions and the state of charge
  outside at the end of IDLE, the test runs the direction that makes room
  first (discharge above the range) and goes on in it after the full step
  (`CHARGE_TO` / `DISCHARGE_TO` with `room_w`, up to `SOC_ROOM_POWER_W` = 800 W
  within the battery's limits, at least the test power: `commanding` but not `holds_others`, no
  measurement, at most `SOC_ROOM_MAX_S` = 30 min), then REST and the other
  direction; `_reference` is IDLE for the first and REST for the second
  direction. Not reached: REST, release without the other direction, check
  `soc_room` unclear. `_soc` takes the records in the order they ran,
  including the room made.
- The tested battery leaves the planning like a balancing one
  (`self_test_requested` in `participating`/`plannable`), ramping out first.
  From the first rest on (`SelfTest.holds_others`) the controller sends the
  other batteries their latest command again (keep-alive writes go on) and no
  consumer commands, so the meter shows the tested battery alone.
- Sample per poll: meter = grid power minus the grid side power of the other
  batteries, the battery's grid side power, SoC and the extras
  `total_charging_energy` / `total_discharging_energy`. Means over the last
  30 s of a phase; the rests are the references (charge against IDLE,
  discharge against REST). A step also waits until the counter of its
  direction moved (0.01 kWh at 200 W take 3 min), at most 4 min.
- Test power `self_test_power_w`: 25 % of the smaller maximum, 300–800 W;
  per direction limited by the allowed power at the start (below 100 W the
  direction is skipped).
- Outcomes ok / warning / failed / unclear / skipped; the result is the worst,
  skipped not counted. An unclear result (nothing found, not all checkable)
  is shown as a hint, not as a problem. A meter spread in the rest above 30 %
  of the step makes the effect unclear unless the meter change matches the
  battery's reported one within 20 %; such a step does not count for the
  power checks. An unclear step below 300 W gets reason `small` (nearly full
  or empty battery: repeat at a medium state of charge).
- A step aborts the whole test when the meter runs against the command (and
  never ran along it) or beyond `TOO_LARGE_FACTOR` (2×) for `ABORT_S` (10 s),
  confirmed by the battery's own reported power if there is one (so a
  switched on kettle does not end it), and only while the rest before was
  quiet. The effect check of that step fails with `aborted`; the evaluation
  of the full steps also fails above 2× (`too_large`).
- The release happens straight from the last step (`_last_step`): the
  controller releases when `commanding` turns false, the coordinator passes
  the driver's result (`released(ok, wall, now)`, `awaiting_release`), and the
  test keeps sampling in `RELEASE` with the others held (`holds_others`) for up
  to `RELEASE_OBSERVE_S`, deciding on the mean of the last `RELEASE_MEAN_S`
  against the step and its rest (the meter, or the battery's power if the
  rest was noisy). Standby: back by at least half the step (else `held` below
  20 %, `partial` between); auto (`release_state` from the driver): moved by
  at least 20 % of the test power (its own zero export often covers only the
  house), else `same` (unclear). A failed driver release is `readback`, a
  step not seen at the meter `no_step`.
- A battery added with `self_test_on_setup` (subentry data) is tested once as
  soon as `self_test_blocked` allows it; the store keeps
  `self_test_on_setup_done` and `self_test_last`. A running test is not
  stored; after a restart the battery is in normal operation again.
- Trial of a profile (`SelfTest(..., trial=TrialSpec)`, from
  `BatteryDriver.trial_spec`): the same test with more phases and checks,
  reported apart (`trial_checks`, `as_dict()["trial"]`; `result` is the worst
  of both parts). Without a trial nothing changes.
  - QUIET first (nothing sent, the others not held): the write registers are
    read every `REGISTER_READ_S` (10 s) for `QUIET_S` (60 s). A register
    changing by itself (`changing`) or outside its range at rest
    (`outside_rest`) ends the test without any write and without a release;
    unreadable is unclear. Meanwhile the state of charge (every sample) and
    the probe register (`reads_probe`, `BatteryDriver.read_probe`) jumping
    by more than `SOC_JUMP_PCT` (of `TrialSpec.probe_range`) between two
    reads is a warning `trial_quiet_values` (a likely shifted read address;
    only a mark, `judge` still passes).
  - Before each direction a small step (`TrialSpec.small_w`: 100 W or the
    profile's `min_power_w`) until it shows plus `SMALL_HOLD_S` (at most
    `SMALL_MAX_S`), then `SETTLE_S` (15 s) at 0 W, then the test power (its
    response stays comparable with a plain test). Beyond 3× or the wrong way
    for `SMALL_ABORT_S` (5 s) ends the test before the full power; with a
    restless meter only the battery's own power counts for "too large".
  - Late read back: once a full step showed, `wants_refresh` makes the
    controller write it once more completely (with read back), then
    `writes_paused` stops every write, keep-alive included, for
    `TrialSpec.late_s` (90 s, with `keepalive_s` up to 5 s before it: 55 s for
    the Venus) while the registers are read. A register going to a value of a
    release state (`fallback`: the firmware's own time-out is shorter than the
    keep-alive) or changing otherwise (`changed`, e.g. another system) fails;
    a power cut to a lower value is a warning (`clamped`, with `limit_w`).
  - After the release the registers are read at once and after
    `RELEASE_LATE_S` (90 s, phase `RELEASE_LATE`, the others no longer held):
    those the release writes hold its values, the others are in their range
    at rest.
  - The coordinator reads the registers with the telemetry when
    `registers_due` asks (`read_control_registers`) and passes them in the
    sample (`Sample.registers`); `register_reads()` shows them in the
    diagnostics.

### Probe step (response time and phase)

`response_probe.py` (steps, evaluation and the stored record, no HA
dependency), `coordinator.py` (`_update_probes`, `_advance_probe`,
`_probe_report`, `end_probe`, `probe_blocked`, `request_probe`,
`_check_probe_fingerprint`, `measurement_holds`), `controller.py` (the probed
battery's set point, no learning from its commands, `earliest_response_s`),
`response.py` (`add`, `clear`, `early_share`), `button.py`
(`BatteryProbeButton`), the attribute `probes` of the sensor
`battery_response_time` (panel **Details**: dead time) and the diagnostics
(`probe`, `probe_record`, `battery_times_in_use_s.earliest_step`).

- Purpose: the limit "too early" of the response learners (see Real-time
  controller) per battery. Its dead time replaces `driver.earliest_response_s`
  and half the learned step; start and reversal add 0.75 × the driver's
  extra time as before. Only steps of a running battery are probed (no start,
  no reversal: their extra time comes from the driver).
- Flow per attempt (`ResponseProbe`, monotonic time): WAIT until
  `QuietWatch` (house load = grid − `seen_battery_power`, standard deviation
  below 50 W over 10 s), no battery command beyond the deadband for 3 s
  (`last_battery_change`) and no consumer command for 60 s; SETTLE 1 s with
  at least 2 reports (spread above 50 W: `noisy`); STEP held set point +
  offset for 3 s from its write; BACK the held set point, watched 3 s from
  its write; PAUSE 10 s. Three attempts; a write missing for 5 s is
  `not_written`. Given up after 15 min of WAIT/PAUSE (`not_quiet`, or
  `not_running` when no offset was possible). `holds_others` in
  SETTLE/STEP/BACK makes `measurement_holds` true: the controller sends the
  other batteries their latest command and no consumer commands (the
  self-test's hold), the probed battery `probe.target_w`; `probe.written`
  gets the write time (the same `sent_at` the learners use). While a probe
  holds, the controller feeds no learner and the adaptive gain sees nothing.
- Offset (`probe_offset_w`): ±500 W, at least 300 W, more charging with a
  surplus of the house (grid − seen batteries < 0), more discharging with a
  deficit; the allowed power (`power_limits`: SoC, BMS, temperature, power)
  decides first, else the other way; a reduction leaves at least 100 W, the
  direction never changes.
- Measurement (`measure`, every meter report from `_on_grid_change` /
  `_on_modbus_grid`): dead time = time of the last report below 10 % of the
  step (a lower bound; reports come about every 0.48 s), arrival = first
  report at 60 %; `against` (−50 %), `jump` (> 1.5 ×) and `none` (no 60 %)
  are unclear. The step back starts from the mean of the last second of the
  step. Result: median of the dead times of the clear measurements; the
  arrival times go into the step learner (`BatteryResponses.add`).
- Phase: the phase entities count only when each reported within
  max(1 s, 1.5 × meter cadence) at the report (`_fast_grid_phases_w`);
  phases at rest against the last second of a clear step, `classify`; all
  attempts showing one have to agree; `phase_learner.observe` as after a
  self-test.
- `ProbeRecord` per battery (store: battery data `probe`): the last success
  (`at`, `reason`, `dead_time_s`, `measurements`, `phase`), `failed`,
  `requested`, `tried_at` and the `fingerprint`: parts `config` (digest of
  `CONFIG_KEYS` of the subentry, `BatteryRuntime.config_key`), `device`
  (`read_device_info`, all drivers), `meter` (digest of `METER_KEYS`, plus
  `sw_version`/`hw_version` of the grid entity's device and the version of a
  custom integration) and `control` (the same for the first of
  `CONTROL_ENTITY_KEYS` of a battery from entities). Checked after every read
  of the device information (after connecting, then every 6 h); only values
  present on both sides are compared. A changed part sets `requested`
  (`config`, `firmware`, `meter`, `integration`), drops `dead_time_s` and the
  learned response times of the battery (`BatteryResponses.clear`). No stored
  fingerprint (new battery, update to this version) only asks for a probe
  (`new`). Core integrations have no own version, so Home Assistant updates
  do not count.
- Also due: `early_share` > 0.5 over the last 20 measurements of the battery
  (all kinds; outcomes `learned`, `early`, `dropped`; in memory, reset by a
  successful probe), `MAX_AGE_S` (90 days) after the last success, the
  button (`request("manual")`, runs at once, a reason asked for before
  stays). A due probe starts only while the battery runs (a command other
  than 0 W): waiting, it would keep those of the other batteries from
  starting; one asked for by hand starts at once. Unclear or stopped:
  retried after `RETRY_S` (1 h), a probe asked for only by hand not; after
  `not_running` (the battery stopped while it waited) with its next run.
- Blocked (`probe_blocked`): not controllable, `min_command_interval_s` > 1 s,
  not active, not plannable or ramping out, any self-test or balancing run,
  grid stale, BMS full or stopped, feed-in cap active (surplus of the house
  above the limit − `CAP_MARGIN_W`, not checked while holding). A running
  probe that gets blocked stops; one probe at a time.
- Hints (`ProbeHints`, in memory, logged at info, at most once a day each,
  they start no probe): the meter cadence differs by more than 50 % from the
  one at the last probe (`ProbeRecord.meter_interval_s`) for a day; the
  median of the step learner (at least 5 samples) differs by more than 30 %
  from the probe's median time until 60 % (`ProbeRecord.arrived_s`) or its
  interquartile range exceeds half the median; the delivery monitor woke or
  excluded the battery twice within a day (`not_delivered`, from
  `_check_delivery`). Checked with every poll in `_update_probes`.

### Minimum power

`min_power.py` (loss table, thresholds, hysteresis, no HA dependency),
`coordinator.py` (`_apply_min_power`, `_min_power_thresholds`, `_prices_now`,
`MIN_POWER_STRATEGIES`, `BatteryRuntime.low_loss` fed with every poll, store
key `low_loss` of the battery data), `battery_distribution.py`
(`small_power_battery`), `allocation.Strategy.BELOW_MIN_POWER`, the select
`min_power_mode` and the number `min_power` per battery
(`BatteryLimitSettings.min_power_mode` / `min_power_w`) and the diagnostics
(`min_power`).

- `LowLossTable`: loss = AC − DC (+charge) per 50 W bin from 40 W to 300 W,
  charging and discharging apart, steady readings only (5 %); also below the
  fixed loss, where charging discharges (DC < 0). Learned with 3 bins of 20
  samples, one below 100 W. The loss curve of the distribution
  (`LossCurveLearner`, from 100 W in 250 W bins, both directions) stays as it
  was.
- Thresholds (`charge_threshold_w`, `discharge_threshold_w`; searched in 5 W
  steps from 40 W, at most 300 W, loss linear between the learned bins): see
  the module docstring. The typical efficiencies are
  `EfficiencyTracker.one_way` of the battery, the prices those of the current
  quarter hour (`_prices_now`, cached per quarter hour), "charge secured" is
  `Allocation.charge_secured`, "no import" `grid_targets_no_import`.
- `_apply_min_power` runs only in controller cycles, on the unsmoothed
  `allocation.battery_power_w` after `limit_charge_to_surplus`, before the
  gain. The threshold is the one of `small_power_battery` (the battery
  running in the direction, else the one a new direction starts with): small
  totals run on one battery. Not for strategies outside
  `MIN_POWER_STRATEGIES`, while `measurement_holds`, with a full charge
  battery when charging or a forced charge (`min_charge_w`).
- `MinPowerGate`: off = max(threshold − 25 W, charge floor), on =
  max(threshold, off + 25 W); a running direction keeps running for the
  learned start time (`battery_start_response_s`) after a start under the
  gate. `stop` sets the total to 0 W after the smoothing (the control's dead
  band would keep a small power), `start_w` gives a start at least the on
  power; a battery running the other way stops through the smoothing as
  before. A suppressed target sets the strategy `below_min_power`.
- Replay (`diagnose`, 2026-10-30, charging only): band 0 / 25 / 50 W gave
  50 / 42 / 41 simulated starts in 44 min.

### Cell balancing

`cell_balancing.py` (monitor and state machine, no HA dependency),
`coordinator.py` (`_update_cells`, `start_balancing`, `end_balancing`),
`controller.py` (`_async_apply_balancing`). Based on the cell balance monitor
and `blueprints/marstek_active_balance_blueprint.yaml` of Omnibattery.

- **Top measurement** (`CellMonitor`): after the highest cell reached 3.60 V
  or the SoC 99.5 % (BMS cut-off), |power| ≤ 10 W for 60 s → one measurement
  per top (source `rest`); leaving the top window (< 3.49 V) cancels it. As
  in Omnibattery (`async_record_top_balance_measurement`); status limits
  200/230/250 mV and the balancing suggestion from 230 mV follow its code
  (Marstek factory spread about 180 mV at the top; the 50/100/150 mV of its
  documentation are outdated). A balancing
  run records its own measurements (source `balancing`) and pauses the
  monitor meanwhile. Stored with the learned data.
- **Last full charge** (`CellMonitor.observe_full`, every poll, also during a
  balancing run and for batteries without cell voltages): the wall clock time
  the battery reached the top (highest cell ≥ 3.60 V or SoC ≥ 99.5 %, or the
  BMS ended the charge below that: `bms_full` of the delivery monitor; that
  also arms a top delta measurement), without waiting for a
  rest. A new one counts after leaving the top (highest cell < 3.40 V, below
  the BMS end voltage, or SoC < 97 % without cell voltages); after a start while full the
  stored time stays (`_at_top` unknown). Stored under `cell_monitor.last_full`;
  sensor *Last full charge* (timestamp); shown in the battery details only.
- **Regular full charge** (`full_charge.py`, pure): `due_battery` picks one
  due battery (last full charge older than `full_charge_interval_days` or
  unknown; oldest first, then name) among the plannable controllable ones,
  every poll (`_update_full_charge`, `SlemsCoordinator.full_charge_battery`).
  It may exceed its maximum SoC (`power_limits(full_charge=True)`, group
  `full_soc_pct` 100 for it); `BatteryDistributor.distribute(full_charge=…)`
  gives it the charge power first once the others reached their minimum, base
  and target (`charge_targets`, `BatteryUnit.base_pct` / `target_pct`; the
  rest to the others as usual) and leaves it out when discharging while the
  others can deliver the power; batteries held back (`_held_back`: at their
  target with `spare_reserve`, or `BatteryUnit.bms_stopped`) do not count
  for that. When its
  `last_full` changes it rests `REST_S` (90 s, zero limits in
  `_battery_units`) so the monitor measures the top delta. Sensor *Last full
  charge* has `due` and `preferred`; the card shows a chip, the overview a
  note after `FULL_CHARGE_NOTE_DAYS` (14, frontend).
- **Run** (`CellBalancer`, one step per battery poll, 5 s): phases
  `pre_top_charge → charge → wait_measure → discharge → charge … →
  final_discharge → done`. Constants at the top of the module (Omnibattery
  defaults). `charge` detects a BMS refusal (3 samples ≤ 10 W after 10 s
  grace) and retries from 3.49 V, or 10 mV below the refusal voltage
  (≥ 3.40 V); refusals do not lower it further.
- **Membership**: `BatteryRuntime.balancer` is the run; `participating` is
  false while it exists, except during the ramp-out of a discharging battery
  (`controller.disable_battery`, as for disabling). After the ramp-out the
  battery is not released; the run takes over.
- **Energy balance**: the balancing battery's charge stays a load in
  `available_power_w` (the other batteries cover it); its discharge
  (`min(0, power)`) is removed from `available_power_w`, so it is fed in and
  not charged into the other batteries. `pre_top_charge` takes the surplus
  `_balancing_surplus_w` = −grid (filtered) + power of the batteries in normal
  operation + controlled consumers + own power, i.e. before the other
  batteries and consumers; clamped to 95 W … max charge power.
- **Forecast**: `_balancing_charge_wh` (capacity × missing SoC / efficiency
  while `pre_top_charge` or `charge`) is subtracted from the expected surplus
  and added to the energy grid friendly charging must fill.
- **Commands**: `_async_apply_balancing` runs before the normal set points;
  dead band 25 W, keep-alive 60 s. When a run ends (done, cancelled, timeout,
  telemetry), the battery is released (`release_control`, as the Omnibattery
  blueprint releases manual mode) and planned again in the same cycle if it
  can be read.
- **Pause**: outside operating mode *active* and during the ramp-out the
  run gets no steps (phase shown as `waiting`); the timers of the current leg
  (engage grace, measurement rest) start again on resume. Starting requires
  operating mode *active* (`ServiceValidationError`).
- **Persistence**: phase, retry voltage, last delta and start time are
  stored (key `balancer`, saved 5 s after start, phase change and end); a
  restored run continues in its phase with fresh leg timers.
- **Limits**: `MAX_RUN_S` 24 h (wall clock since the start, also across
  restarts); unreadable battery or missing cell voltages end the run at once
  (as in the blueprint).
- **Simulator**: `SIM_CELL_OFFSET_PCT` (SoC lead of the high cell),
  `SIM_BLEED_PCT_PER_MIN` (BMS balancing speed, much faster than reality);
  a small `SIM_CAPACITY_WH` makes a run take minutes.

### PV forecast periods

`pv_forecast.py`: SLEMS keys every forecast period by its start. Forecast.Solar
keys it by its end (API documentation: "the value is always for the period
from last timestamp to the timestamp in the key"; in the data the first energy
of a day comes at the first full hour after sunrise, and the last hour before
sunset ends a few minutes before the sunset timestamp). `keyed_by_start`
re-keys the providers in `PERIOD_END_DOMAINS` when the forecast is read: a
period starts at the previous timestamp if that is at most one hour earlier,
otherwise one hour before its end. Other providers are taken as period starts
(not verified for Solcast). `power_lookup` gives the mean power of the period
a moment falls in (period length = gap to the next timestamp, at most 1 h; the
last one gets the median gap); `mean_power` averages it over any interval
(5 minute samples).

### Grid friendly charging

`grid_friendly.py`, switch *Grid friendly charging* (default on). Every plan
computes the feed-in limit `T` (sensor *Feed-in limit*):

```
surplus_h = corrected PV forecast_h − consumption forecast_h   (remaining hours today, > 0)
needed    = energy to full / charge efficiency + grid friendly buffer
T = max { T : Σ min(max(0, surplus_h − T), max_charge) · hours_h ≥ needed }
```

found by bisection (10 W resolution). `None` if even `T = 0` is not enough
(charge at once, `feed_in_limit_reason` "not_enough_surplus"; also
"disabled" and "no_forecast", attribute `reason` of the sensor, shown as text
in the overview tile); with a full battery `T` is the highest surplus. Without a
consumption forecast the current uncontrolled load is assumed per hour.

In the allocation, only when the charge is secured: the battery charge is
capped at `remaining − T` (strategy *grid_friendly* while the cap limits);
the rest goes to the consumers by priority, then to the grid. Not secured →
battery priority as before, no cap.

PV correction (`grid_friendly.py`): the ratio of today's measured PV energy
to the forecast until now, limited to 0.5–1.2, used once the forecast until
now exceeds 1 kWh. A morning says little about the whole day (fog, a hill
shading the first hours), so the ratio is applied per forecast period with a
weight:

```
ratio   = clamp(produced today / forecast until now, 0.5, 1.2)   # pv_correction
elapsed = forecast until now / forecast of the whole day           # pv_elapsed_share
day     = clamp((elapsed - 0.15) / (0.50 - 0.15), 0, 1)            # rest of the day
near    = 0.8 · max(0, 1 - hours_ahead / 2)                        # current and next hour
weight  = max(day, near)                                           # correction_weight
period  = forecast · (1 + (ratio - 1) · weight)                    # corrected_forecast
```

`hours_ahead` is the time from now to the start of the period (0 for the
current and past periods). Example: fog until 8:00, ratio 0.5, 3 % of the day
passed: the current hour is lowered by 40 %, the next by 20 %, noon keeps the
forecast. The constants are `CORRECTION_START_SHARE`,
`CORRECTION_FULL_SHARE`, `NEAR_WEIGHT` and `NEAR_HOURS`. All users of the
corrected forecast (planning, feed-in limit, feed-in cap, night discharge,
projection, day chart, simulation) go through `SlemsCoordinator._pv_native`;
tomorrow is never corrected. The diagnostic sensor *PV forecast correction*
shows the ratio, its attributes the elapsed share and the weights for now and
the rest of the day. Idea for
later: a higher upper limit (e.g. 1.5); on a morning where the forecast is far
too low the plan and the feed-in limit are otherwise too cautious. The
energy of today is read at startup from the 5 minute statistics of the PV
power sensor (`energy_from_means`; the minutes since the last statistics
period are bridged with the current PV power) and then integrated from the
live values in memory. Without statistics for the PV sensor (no
`state_class`) it is only complete from the next midnight on.

Effect (`tests/test_grid_friendly.py::test_day_simulation_absorbs_the_peak`,
15 min steps, clear day, 8 kWp, 500 W load, 10 kWh battery from 20 %):
charging early leaves the full 6.5 kW peak, grid friendly 5.4 kW; both fill
the battery. The broader the peak and the larger the surplus compared to the
battery, the smaller the cut.

Possible extensions: take the planned consumers into account in the
surplus; use 15 minute forecast periods.

### Feed-in cap

`feed_in_cap.py` (pure), switch *Feed-in cap* (default off), limit =
*PV peak power* × *Feed-in cap limit* at the grid connection point. Every plan
calls `plan_cap` (coordinator `_feed_in_cap`), stored in
`SystemSnapshot.feed_in_cap`.

Steps of 15 min from now until the end of tomorrow. The PV power of a step is
the mean power of the native forecast period it falls in (period length =
gap to the next timestamp, at most 1 h; the last period gets the median gap,
because providers add irregular sunrise/sunset timestamps); today's periods
are multiplied by the PV correction. Consumption is the hourly forecast with
the hot water runs of heat pumps where they are expected (`_with_hot_water`,
see *Daily targets* below).

```
excess     = max(0, PV − consumption − limit)
over       = max(0, excess − early)              early: supporting consumers planned from the block start
absorbed   = min(over, charge power without SoC window)
taken(x)   = what the supporting consumers (power left after early, capacity) and then
             the normal ones take of x in order; on/off consumers only with their full power
curtailed  = (over − absorbed) − taken(over − absorbed)
spare      = taken(over) − taken(over − absorbed)
drained    = min(max(0, consumption − PV), discharge power)
need(t)    = min(usable, max(0, need(t+1) + absorbed·eff·(1+buffer) [+ min buffer at a block end] − drained/eff))
```

Blocks are runs of steps with excess, gaps ≤ 1 h merged. `need` is the free
stored space required at each step; the need without buffers above the
usable space (max − min SoC) is energy that does not fit (see below for
`battery_too_small`); if only the buffered need exceeds it, `buffer_short`
(a note in the overview, no notification). `hold_charging` = free space now − need(now) ≤
50 Wh, or ≤ 50 Wh + band while the last plan of the control held;
band = `hysteresis_wh` = max(100 Wh, 1 % of the capacity).
`export_needed = missing · eff` with missing = max(0, need(now) − free now),
only once missing > band or, while the last plan fed in, missing ≥ 10 Wh
(`EXPORT_END_WH`); otherwise 0 and no export start. The coordinator keeps both
states of the plan of the control (`_cap_holding`, `_cap_exporting`; not a
simulation, not stored). Export capacity
per step before the next block = min(discharge power − deficit, limit − 100 W
− PV surplus); `export_possible` sums it at full power; the latest start
collects 70 % of it backwards from one hour before the block; after the start
the export power is needed / remaining time.

What does not fit into the batteries is planned in two passes. The first
pass has no early consumer power; per block its *shortfall* is the buffered
stored energy clipped at `usable` / eff (AC), for the next block plus the
export that cannot be done in time, `(needed − possible) / eff²`. With
supporting consumers and a shortfall > 100 Wh, `_assign_early` gives each
block's shortfall to them from the block start (step by step up to the
excess, in order of priority, each up to its power and learned capacity,
an on/off consumer only where its full power fits,
`CapConsumer.power_after`; the capacity is available again each day), and
the second pass plans with that. Sized to the shortfall, the early power
leaves the space to make unchanged: the clipped need drops back to `usable`.
The first step's early power is `CapPlan.support_w`, which `CapControl`
passes to the allocation. In the final pass the stored energy still clipped
in a block (/ eff) is covered by that block's `spare` first; the rest is
`battery_too_small` (the buffered overflow likewise decides `buffer_short`);
the late export is covered by the next block's remaining spare, the rest >
100 Wh is `too_late`. The early energy plus the covered energy is
`takeover_wh` (overview note with `takeover_consumers`). Problems: `battery_too_small`,
`too_late`, `charge_power_too_low` (curtailed > 100 Wh); the coordinator tracks `cap_exceeded_since` (export > limit) for
the runtime problem after 5 minutes. These problems are persistent
notifications (see *Battery limits and delivery monitoring*), not repair
issues.

Automatic buffer (`auto_buffer`): the recorded days of `PvAccuracyTracker`
with forecast and production; with ≥ 14 of them the 80 % quantile of
actual/forecast − 1 over the days with actual > forecast is applied as a PV
factor instead of the percentage buffer.

Minimum buffer: fixed `FEED_IN_CAP_MIN_BUFFER_PCT` (5 % of the kWp as energy
of one hour) per block, not a setting; the cap sensor reports it as
`min_buffer_kwh` for the settings note. Settings entities that no longer
exist (`REMOVED_SETTINGS`) are removed from the entity registry at setup.
Learning it would need the forecast vs. real energy above the limit per
peak, which only peaks with an active cap provide.

Integration:

- Allocation (`CapControl`): surplus above `limit − margin` → the planned
  `support_w` to `CapMode.SUPPORT` consumers → batteries (whole charge power,
  also where the price plan keeps room, `charge_cap_w`; their charge counts
  against that room for the surplus below the limit) →
  `SUPPORT` consumers → `NORMAL` consumers; the rest below the limit as usual
  without the `SUPPORT` consumers, batteries without charging while
  `hold_charging`. The export branch discharges max(normal, night, cap
  export), bounded by `max_discharge_export_w` (cap export: limit − margin,
  otherwise min(max export setting, limit − margin)); also used for
  `limit_discharge_export` in the coordinator. Peak shaving active → no export.
- Grid friendly feed-in limit capped at the cap limit.
- Night discharge: `max_target(crossover) = full − need(crossover)`.
- SoC projection: charging below the limit only up to full − need(hour end),
  at least the absorbed energy of the hour; from the export start stored
  energy is reduced to full − need.
- Day plan rows get `cap_line_wh` (consumption + limit), `cap_excess_wh`,
  `cap_curtailed_wh` from the fine steps, and `cap_lost_wh` /
  `cap_lost_reason` from the projection: export above the limit minus the
  consumers taking surplus (`CapPlan.consumers_w`), "full" if the projected
  SoC is at the maximum, otherwise "charge_power". The chart's red part and
  the simulation's *curtailed* key figure use `cap_lost_wh`.
- The projection plans the charging every hour again from the projected SoC
  (like the controller), so charging held back before a peak is made up
  afterwards; a plan made once per day left the batteries short after the
  peak.

Role of each consumer: select *Role with feed-in cap* per controllable
consumer (`ConsumerCapModeSelect`, restored, stored values of earlier versions
mapped by `LEGACY_CAP_MODES`; `coordinator.consumer_cap_modes`, default
`normal`), set in the settings tab under the consumer (block *Feed-in cap*)
while the cap is on.
While the cap is on, `allocate` leaves `support` consumers out of the normal
surplus distribution; `normal` and `never` consumers get the normal surplus as
usual. The planning does not count on consumers to make room: planned
consumer energy is only what does not fit, so an unavailable consumer (a hot
boiler) never costs battery space.

Daily targets (`consumer_targets.py`, pure): `TargetSettings` per consumer
(entities on its card: selects `target_type`, `target_source`, numbers
`target_hours`, `target_energy`, `target_min_temperature`,
`target_max_temperature` (only with temperature sensors), switch
`target_earliest_enabled` and time `target_earliest` (earliest start,
`window_start`: the last one before the deadline; mode *waiting* keeps the
consumer off, the latest start is never before it; a temperature target
always has midnight as its window start, so it waits from the deadline until
midnight, and `_count_target` ignores its temperatures in that time),
select
`target_sensor` (only with two sensors: `TargetSensor` mean / first /
second, `target_temperature`; the latest start uses the energy per kelvin
learned for that sensor, `ThermalLearner.sensor_energy_per_k`, the mean's
until it is learned), switch
`target_priority`, time `target_deadline`; `coordinator.consumer_targets`),
`TargetProgress` per period from deadline to deadline (stored under
`targets`; runtime from ≥ 50 W, enabled time from the device command, energy
from the power, each sample's state until the next, gaps > 120 s skipped;
`min_reached` / `done` for temperatures). `_count_target` runs with every
poll and notifies a missed target once (`problems.async_notify_target_missed`).
`evaluate` in `plan()` (`_target_states`): *done* (met, or the target
temperature reached: off until the next period, `must_stay_off` after the
minimum runtime), *forced* from the latest start (deadline − remaining time
× 1.2 − 10 min; temperature: missing K × Wh/K of `ThermalLearner` / power, or
2 h) if the source allows (batteries: they deliver an on/off consumer's full
power, a power controlled one at least its minimum; it is then limited to
their discharge power, `forced_max_w`), *window* (release consumers with
`window_before_forced`: from latest start − `release_window_min` on, treated
as forced in the allocation, but the binary sensor *Forced run* stays off),
*planned* (release consumers with `surplus_window` "release": inside the
planned surplus window, `_surplus_window`; also treated as forced in the
allocation), *boost* (surplus before the batteries:
below the minimum temperature always; otherwise with `priority` when the
forecast surplus until the deadline, `remaining_surplus_by_hour`, is below
the missing energy plus `energy_to_full_wh`), else *surplus*. In `allocate`
forced consumers get their power up front (the batteries cover the deficit
like any load), boost consumers the surplus before the battery budget.
A forced run that has begun stays forced until the target is reached, its
deadline has passed or no car is plugged in (`_keep_forced`, `_forced_runs`:
the deadline and when it began; not stored, after a restart the latest start
decides again): the latest start is computed in every plan and moves while
the consumer runs.
With peak shaving the latest start of an energy or state of charge target of
a power controlled consumer at the grid meter with the source grid counts
hour by hour with the power left below the import limit
(`_room_below_limit`: the limit of the last plan minus the forecast
consumption with the forced runs of the consumers before it plus the PV,
without the batteries; `start_below_limit`, `TargetState.within_limit`;
`limited` and the attribute `target_limited` if that start is earlier than
at full power). Such a run is planned with that power (`forced_load`) and
commanded with what is left below the limit now, at least its minimum power
(`forced_max_w` in `_request`: the limit of this plan plus the available
power). What does not fit before the deadline even from now on is
`TargetState.short_wh`: the limit still holds, and
`_warn_target_limit` creates a notification once per deadline when more
than `LIMIT_SHORT_SHARE` of the rest is missing beyond what the batteries
hold now (`limit_shortfall_wh`; dismissed when it fits again).
Sensor *Planned power* has the `target_*` attributes for the card. The
target temperature counts as reached for the value it was reached with
(`TargetProgress.done_target_c`): a higher one set later heats on.

Planning: `_target_states` runs in `plan()` before `forecast_plan` and sums
`forced_load` of every consumer with a source beyond the surplus into
`coordinator.target_load` (local hour -> Wh): the rest of the target at the
forced power (batteries only: at most their discharge power) from the
latest start until the deadline, the worst case without further surplus;
heat pumps are left out (their consumption is in the heat pump model;
controllable consumers are subtracted from the base load, so nothing is
counted twice). `_with_target_load` adds it to the hourly consumption for
the SoC projection, the night discharge (real plan and projection) and the
day plan. The feed-in cap plans with `_with_hot_water`: only the expected
hot water runs (`target_hot_water`, the part of `target_load` from
`_add_hot_water_run`) and `target_moved`, not the forced runs of other
targets, whose worst case at noon would hide surplus above the limit.

`energy_to_target` is the energy the target still needs (energy target:
exact; runtime/enabled time: remaining time × full power; temperature: (target
temperature − current) × energy per kelvin, None until learned); attribute
`target_energy_wh` for the card. `surplus_demand` is the part the forced run
does not cover, from now (or the earliest start) until the deadline at the
full power; `coordinator.target_demands` holds them in order of priority
(not for heat pumps, not for supporting consumers while the feed-in cap is
on: the cap plan counts them). `project_soc(..., demands=...)` lets them take,
per hour, the surplus left after the planned charging (`_take_surplus`,
`SocProjection.consumer_w`), which lowers the expected grid export; the SoC
is unchanged, the batteries charge first. Day plan rows: `consumption_wh`
includes both, `consumer_wh` is the planned consumer part (chart series
*Consumers (planned)*). The feed-in cap plan keeps its own consumer model
(`CapConsumer`).

Supporting consumers with temperature sensors (`CONF_TEMPERATURE_ENTITY`,
`CONF_TEMPERATURE_2_ENTITY`, their mean in `ConsumerState.temperature_c`):
`coordinator.cap_consumer` builds the `CapConsumer` from
`ThermalLearner.capacity` × `THERMAL_SAFETY` (0.8) and the learned cycling
power; without learned values only the power limits it.

### Learned values

`learning.py` (pure) with the learners; the coordinator decides per value
whether the learned or the set value applies (switch on and learned value
known):

- `grid_friendly_buffer_wh(settings, pv_remaining_wh, consumption_wh)`:
  `pv_overestimate` share × PV still expected today +
  `consumption_underestimate` share (0 until learned) × consumption from the
  current hour until PV ends today (`_consumption_while_pv_wh`); used for the
  feed-in limit and the projection's charge buffer. `pv_overestimate` is the
  `ERROR_QUANTILE` (85 %) quantile of `max(0, 1 − actual/forecast)` over all
  recorded days weighted by their forecast energy (`weighted_quantile`):
  unweighted over only the days with a shortfall, dull days with small
  forecasts (often 40–60 % too high) set a buffer that kept clear days from
  charging grid friendly until late morning.
- `secured_buffer_wh(settings, pv_wh, consumption_wh)`: PV share × PV +
  `consumption_underestimate` share (from the backtest days of
  `ConsumptionAccuracy`) × consumption; rest of the day for *charge secured*
  (allocation), next 24 h for the night discharge buffer (real plan and
  projection).
- `grid_target_w(settings, charging)`: `GridTargetLearner` samples
  `grid + target` in `plan()` during controller cycles, at most every 5 s per
  direction (active mode, control status active, strategy battery priority,
  shared or self consumption, battery power not near its limit; the discharge
  target capped by the maximum grid export, as the control aims at that), from
  300 of the last 3000 samples (about 4 h of charging or discharging). `grid`
  is the filtered grid power (`grid_power_filtered_w`), what the control
  follows: a load pulse shorter than the hold time of the grid filter is left
  alone on purpose, and a target raised for it would feed in for good what the
  filter keeps. Charging: 90 % quantile of `max(0, grid + target)`,
  20–1000 W. Discharging: median, −100 to 300 W (0 to 300 W with
  `grid_targets_no_import`). Stored (`control.grid_targets`, rounded to W).
- `control_interval_s` / `average_window_s`: `auto_timing` of
  `controller.meter.interval_s`; used by the controller and the grid filter.
- `BatteryRuntime.capacity_wh`: learned capacity if `learn_capacity` and
  three estimates; replaces `capabilities.capacity_wh` in the battery group,
  balancing energy and the stored energy sensors. `CapacityLearner.update`
  runs with every poll on the DC power (legs ≥ 20 % SoC, idle > 10 min or a
  direction change ends a leg, a SoC jump > 3 % or a gap > 60 s discards,
  plausible 50–130 % of the configured capacity). Stored per battery.
- `effective_consumer(consumer)`: learned `nominal_power_w` (on/off
  consumers; power controlled consumers: for planning only via
  `_full_power_w`, never below `min_power_w`, `max_power_w` unchanged) and
  (only these with the consumer's learning switch on) and `thermostat_cycles`
  from two pauses within `PAUSE_MEMORY_S` (always; the former setting
  `thermostat_cycles` of a consumer still counts); used in the
  allocation requests, the feed-in cap and the controller.
  `ConsumerLearner.update` runs with every poll on the command last sent by
  the controller (kept while saturated) and the measured power. The power is
  sampled only at a full command (≥ `FULL_COMMAND_SHARE`, 90 %, of the
  configured full power): the median of throttled set points of a power
  controlled consumer would be meaningless. Its sensor is named *Learned
  maximum power* there (translation key `learned_max_power`, same unique
  id). Stored with the marker `full_command`; powers of a power controlled
  consumer stored without it are dropped on load. A pause counts as a thermostat cycle only from 30 s to 10 min
  (`PAUSE_MAX_S`): a device with its own long control, such as a dehumidifier
  at its target humidity, is better treated as saturated (its surplus goes to
  the other consumers) than as resting. No power right after switching on is
  the start delay, not a pause: only pauses after the consumer ran count (the
  thermal learner takes a pause before the first run only after
  `START_DELAY_MAX_S`, 5 min, as a warm storage).
- Thermal storage (`ThermalLearner`, consumers with temperature sensors,
  always learning, stored under `thermal`): with every poll on the command,
  the measured power and the mean temperature of the sensors. A run lasts
  while the consumer is commanded on (a gap > 120 s ends it). Learned per run:
  Wh per K of the mean temperature (rise ≥ 3 K, ≥ 300 Wh) and of every
  sensor (`sensor_wh_per_k`, same rules; a sensor at the heating element
  rises much faster than one higher up), the mean
  temperature 30 s into the first thermostat pause (power < 50 W while
  commanded), the mean power from that pause to the end of the run (≥ 30 min
  of cycling) and the mean temperature at which a 30 min window of the
  cycling phase stays below 15 % of the learned power (full). Cycling power
  and full detection are skipped when the run was commanded below 90 % of the
  full power (a throttled consumer is not a full storage). Medians of the last
  20; the energy per K from 3 runs, the temperatures from 2 marks. Capacity
  at a temperature: until it cycles (pause temperature − T) · Wh/K, until
  full the same with the full temperature (until it is learned: the energy
  until it cycles). Sensor *Storage capacity left* with the learned values.
  The mean of the sensors needs neither the role nor the position of a
  sensor: with a sensor at the heating element and one higher up, the rise
  per energy and the cycling mark are consistent from run to run.

Night discharge reserve (`night_reserve_pct(settings)`): `MorningGapLearner`.
With every poll (any operating mode, also without night discharge) the
coordinator keeps the planned PV takeover of the coming morning
(`night_discharge.pv_takeover`, the first hour PV exceeds consumption; updated
until it is reached) with the forecast consumption of that day. From the
takeover on it integrates max(0, total consumption − PV) until PV has covered
the consumption for 15 minutes (or 12:00) and stores the gap in % of the
forecast consumption (60 days). The reserve is the `night_reserve_coverage_pct`
quantile of the gaps, above 100 % the largest gap times the coverage; from 14
mornings. Used by the real night discharge plan and the projection.

### Simulation

`simulation.py`, websocket command `slems/simulate` (registered once per HA
run in `async_setup_entry`). The request carries `settings` (fields of
`ControlSettings` listed in `SETTINGS`, the ones that change the plans),
`battery` (total capacity, min/max SoC, charge/discharge power of the group)
`pv_pct` / `consumption_pct` and `import_tariff` / `export_tariff` (subentry
ids of comparison tariffs, empty: the current tariff's side;
`tariff_comparison.chosen_tariff` joins them with `tariff.mixed_tariff`; the
choices per side are in `base.tariffs`). The tariff reaches the price plans
through `forecast_plan(tariff=…)` → `_grid_charge` / `_price_hold` /
`_import_prices` (not cached there; part of the grid charge cache key). It
builds a `ControlSettings` copy, a
modified `BatteryGroup` (the SoC in % stays) and a snapshot copy with scaled
forecasts, and calls `SlemsCoordinator.forecast_plan` – the same method the
real `plan()` uses for the feed-in limit, feed-in cap, peak shaving limit, SoC
projection and day plans. The reply has the day plans, key figures per day
from `grid_w` of the rows (`_metrics`: export/import energy of the projected
part, peaks, energy above the cap limit, last SoC; with a tariff
`import_cost` / `export_credit` from hourly `period_import_prices`, the
simulation with its tariff, the real plan with the current one) for the
simulation and the real plan, and the starting values (`base`). Nothing is stored; the panel
starts from `base` on every visit (`_sim` state, 250 ms debounce). The chart
reuses `_chartRows(plans, compare)` / `_renderDayChart(options)`; the real
plan appears as `socCompare` / `exportCompare` (grey dotted, drawn first).

### Dashboard

`panel.py` registers the sidebar panel (`panel_custom`, URL `/slems`) and
serves `frontend/` under `/slems_static` (registered once per HA run; the
module URL carries the file's modification time to bust the browser cache).
The panel config passes what the frontend cannot find itself: system device
id, batteries and consumers with their device ids, the consumers' power
entities and whether they are shown in the energy flow (`show_in_flow`, a
field of the consumer subentry, default on). The panel is removed on unload and re-registered on every setup.

`frontend/slems-panel.js` is a plain custom element without build step:

- Entities are found via `hass.entities` (platform `slems`, translation key,
  device id), so renamed entity ids do not matter. Values are formatted with
  `hass.formatEntityState` (translated states, units, locale).
- Rendering is split into sections whose markup is only replaced when it
  changed (`_setSection`), so inputs and the chart hover survive the frequent
  `hass` updates. When a section is replaced, the focused control is found
  again by its data attributes (`focusSelector`) and focused, with a value
  being typed kept. Events are delegated on the content element.
- Consumer cards show the current values (`_consumerTargetRows`); their
  settings are in the settings tab (one navigation entry per consumer),
  ⋮ → *Details* holds the rest (`_renderConsumerDetails`). A consumer's flow box opens the same menu
  (`_consumerMenuItems`) in one place of the flow (`.flow-menu`), so a greyed
  out box does not grey its menu too.
- *Heating today* of a heat pump is the forecast of the day minus the hot water
  energy of the current period (done and still needed): an estimate, as the
  forecast knows only all heat pumps together with their hot water.
- The settings tab moves settings without effect to its end, greyed out with
  what they need (`SETTINGS_NEED_*`, `_settingNeeds`); `has_tariff` of the
  sensor `control_status` is live, the controllable batteries come from the
  panel config.
- Keyboard: a ⋮ menu moves the focus to its first item when opened,
  arrows move between the items, Escape closes it and returns to its button.
  Every input, switch and select carries an `aria-label` with its name.
- Entity names come from the integration's translations in the frontend
  language (`hass.loadBackendTranslation("entity", "slems")`,
  `component.slems.entity.<domain>.<key>.name`), not from the friendly name,
  which is in the server language; entities renamed by the user (full registry,
  `config/entity_registry/list`, `name` set) keep their name.
- Energy flow: rounded boxes in a CSS grid (PV on top; grid, hub, house in
  the middle; one box per battery below the hub, consumers stacked below the
  house). The DOM is built once per set of batteries/consumers
  (`_flowSkeleton`), afterwards only texts, the SoC bars and classes are
  updated (`_updateFlowNode`), so the animation runs smoothly. Connectors are
  drawn in an SVG overlay from the measured box positions (`_layoutFlow`,
  again on every resize): orthogonal paths with rounded corners
  (`roundedPath`), each defined in the direction of positive power; negative
  power reverses the dash animation. Speed and line width follow the power
  (speed quantised so the animation does not restart). Battery flow uses the
  AC power when the driver reports it. If the batteries do not fit side by
  side with at least `MIN_FLOW_BOX_W` (130 px) each, `_layoutFlow` stacks them
  (class `stacked`); their connectors then run down a trunk left of the boxes
  (the consumers' trunk is on the right).
- A consumer box shows the temperature of its storage below the power
  (attribute `temperature_c` of *Planned power*: the sensor chosen for the
  daily target, `target_temperature`, the mean by default).
- The crossing of the flow lines shows the SLEMS icon:
  `frontend/slems-icon.svg` is a copy of `assets/icon.svg` (HACS installs only
  `custom_components/slems`); update both together.
- Day chart: data from the attribute `day_plan` of the sensor *Feed-in limit*
  (24 rows: corrected PV forecast, consumption forecast, planned charging
  and discharging, projected total SoC at the end of the hour, plus per half hour the mean PV
  power from the native forecast periods `pv_half_w` and the feed-in cap
  energies; `day_plan_tomorrow` for the *Tomorrow* view with the uncorrected
  PV forecast) plus today's 5 minute means from the recorder
  (`recorder/statistics_during_period`, period `5minute`, for the SLEMS PV,
  house, total SoC, total battery power and grid power sensors, refreshed
  every 5 min), averaged per half hour; the measured charging is the mean of
  the positive battery power, the measured feed-in the mean of the negative
  grid power. The expected feed-in comes from `grid_w` of the day plan (the
  SoC projection: consumption − PV + battery AC power, the battery power from
  the change of the stored energy), limited to the feed-in cap if it is on. 48 half hour slots, all series as mean power (W; hourly
  values fill both halves: consumption forecast and planned charging come
  from the hourly models). Drawn as SVG in real pixels (redrawn on resize):
  mean power on the left axis, the total SoC drawn on top with its own scale
  on the right (0–100 %, labels only, the grid lines belong to the power axis;
  the user's choice over a separate panel); forecast dashed, measured solid,
  planned charging as light bars on the left half of a slot, measured
  charging as solid bars on the right half;
  the SoC forecast starts at the current total SoC (tomorrow: at today's last
  projected value); crosshair tooltip per half hour (touch: `pointerdown` shows and
  keeps it, also across redraws via `_tooltipAt`; a tap elsewhere hides it;
  `touch-action: pan-y` keeps vertical scrolling); table view
  as accessible alternative.
- SoC projection (`soc_projection.py`, run with every plan): hour by hour
  until the end of tomorrow. Surplus hours charge the planned amount
  (`planned_charging`; each day planned at its first surplus hour from the
  projected SoC, today with the controller's feed-in limit, tomorrow with a
  feed-in limit computed for tomorrow if grid friendly charging is on);
  deficit hours discharge like the allocation (peak shaving below the
  threshold only above the import limit; night discharge via
  `plan_night_discharge` per hour, the extra part stops at its target).
  One-way efficiency both ways, max charge/discharge power, 0–100 %.
  Controllable consumers, grid targets and balancing batteries are ignored.
- Colours: roles PV / battery / grid / consumer / house use categorical slots
  validated for colour vision deficiency in both modes (adjacent pairs, see
  the `COLORS` table); dark values when `hass.themes.darkMode`. Everything
  else uses the HA theme variables. Some light-mode colours are below 3:1
  contrast on the card; legend, direct labels and the table view carry the
  identity. Accent text (active tab, active segment, links) uses
  `--slems-accent`: the theme's primary colour in dark mode, mixed with 38 %
  black in light mode (the plain primary colour reaches only about 3:1 on
  light backgrounds); active tabs and segments are also underlined.
- Phones (≤ 600 px): the tab row scrolls sideways instead of wrapping; on a
  tab change only the row scrolls to the active tab. Flow box titles take up
  to two lines. The simulation shows its view switch (*Day plan* / *Recorded
  months*, only the active view is rendered) above its inputs and the view in
  one column (≤ 900 px).
- Forecast accuracy: accuracy and the expected deviation of tomorrow only
  from `MIN_ACCURACY_DAYS` (7) compared days, before that *collecting data*.
- History tab (`_renderHistory`): `slems/history` once per visit and period
  (kept in the browser); the saving by SLEMS and the batteries as a headline (green or
  orange by sign, `--slems-good` / `--slems-bad`, darkened in light mode for
  contrast like `--slems-accent`), totals as tiles, the saving per day as
  stacked bars by control (price runs, feed-in cap, share of the power price,
  holding costs; the legend lists those `enabled` in the period, its entries
  hide a part until the next visit, the one of the batteries is the view
  itself and switches it, so both always agree; colours per part for gain and loss in
  `.part-*`; with **Batteries and SLEMS**,
  kept in the browser, the part of the batteries below: no batteries − usual
  plant + their share of the power price; **Peaks**, `_historyPeaks`: the
  highest counting interval per day, measured and prevented, against the
  billed power of the month), a table
  with a chip per control (`_historyCell`, classes in `HISTORY_CLASSES`) and
  the chosen day in sentences (`_historyDetail`). The judgements come from
  the backend (see History of the controls); the tab only words them.
- Strings: English and German inside the file (`STRINGS`), picked from the HA
  language.
- Switches marked with `data-confirm-off` (battery *Enabled*) are kept on and
  open a native `<dialog>` first; only the confirmation turns them off.

Screenshots for checking the layout can be taken with Playwright against the
dev instance (log in as the dev user, open `/slems`, click the tab buttons in
`slems-panel`); check light, dark, German and a 390 px wide viewport.

### Control structure

The controller is not a textbook PID. Per cycle it computes the battery power
that would bring the grid to its target (feedforward from the energy
balance), then moves only a share of the way there:

```
seen      = battery commands the meter shows already (command_arrivals: issued at
            least the battery response time ago, a reversal its reversal time)
consumers = controllable consumers as the meter shows them (seen_consumer_power)
available = -(grid - seen)_filtered + consumers
target    = allocation(available, ...)            # absolute set point
new       = latest + gain · (target - latest)     # latest = last commanded total
new       = limit_discharge_export(new, ...)      # hard export limit
```

- **Feedforward** gives an absolute target each cycle, so there is no
  steady-state error and no integral part is needed. An I part would also
  wind up against the dead band and the averaging window.
- **Dead time compensation** (Smith predictor principle): the energy balance
  uses the command the meter can already show, so a command is not counted
  again while it is on its way. This removes the main cause of oscillation.
  The controllable consumers are treated the same way
  (`seen_consumer_power`): until a command reached the grid meter (the
  consumer's grid response, learned per consumer like the battery response;
  until then the battery response) the power before it counts, afterwards the
  measured power, or the commanded one while the consumer's own sensor
  (response learned separately) has not caught up. Outside the controller
  cycles (poll, simulation mode) the measured power is used.
- **No D part**: smart meter values are noisy (switching loads); a derivative
  would amplify that noise. Omnibattery uses a PD controller (Kp 0.35,
  Kd 0.3) because it corrects on the error only, without an energy balance.
- **Proportional gain** absorbs what the model does not know (variance of the
  response time, meter jitter, battery ramping).

#### Adaptive gain

`adaptive_gain.py`, active while the switch *Automatic control gain* is on
and no self-test or probe step holds the batteries. It only lowers the set
*Control gain* (the upper limit) and recovers towards it. Inputs:

- every meter report (`observe_grid` → `sample`): the grid power and the
  grid target of the batteries, the charging or discharging grid target
  (export, negative) by the sign of the commanded total; none while nothing
  is commanded.
- every control cycle (`observe`): the correction of the total battery power
  (`new − latest`, 0 when nothing was sent) and, per battery commanded, its
  earliest response (`earliest_response_s` of the kind) and its usual
  response time (step, start or reversal).

| Rule | Condition | Action |
|---|---|---|
| Crossing | the grid moves from one side of target ± 100 W to the other | checked below |
| Caused by the control | the direction of the corrections (≥ 50 W, rising or falling total) reversed before it, at least max(earliest, 0.7 × response) of the fastest battery and at most the loop time earlier: 4 × the longest response + 2 × the median cycle interval | counts; each reversal explains one crossing |
| From outside | a crossing without such a reversal, or any grid jump between two reports larger than 1.5 × the largest correction of the loop time (and 100 W) | the series of counted crossings ends |
| Oscillation | 3 counted crossings in a row within 8 loop times, the largest deviation of each half swing ≥ 70 % of the previous one | gain × 0.8 (not below 0.2) |
| Cooldown | after a reduction | history cleared, no change for 30 s |
| Recovery | 5 minutes without a change | gain + 0.05, up to the set gain |

Why these rules: the target of the controller already contains the learned
response times, so its corrections are a smoothing filter of the commands
(they shrink by 1 − gain per cycle after a step of the target, however the
battery reacts) and alternate whenever the target does, e.g. with a cycling
stove. Only the meter shows whether the loop overshoots. A load from outside
crosses the target first and the commands follow; a load pulse shorter than
the response time (a coffee machine) is followed by an overshoot the control
caused, but each starts with a jump the batteries cannot make, and a single
overshoot after a load change dies out. A swinging loop causes every crossing
itself. The window is generous upwards because a wrongly learned response
time is the usual cause, and a crossing comes up to half a period after the
reversal.

Not seen: swinging around another point than the grid target (feed-in cap,
peak shaving, batteries at their power limit).

The number *Control gain* is the limit: changing it calls
`AdaptiveGain.reset`. With the switch off it is used directly. The current
gain is stored with the battery learning data (`.storage`, key `control`) and
restored at startup; restoring the number entity does not reset it.

Tests: `tests/test_adaptive_gain.py` covers a swinging grid, too few and dying
swings, crossings too early or without a reversal, the series reset, bounds,
cooldown and recovery, and a small control loop (0.5 s cycles): with a
response time learned 1 s too short and gain 0.67 it swings by more than
1 kW without the adaptation and settles with it; a cycling stove, coffee
machine pulses and a load step are no oscillation with gain 0.5, also with a
response time one cycle off. A replay of the three debug logs of 13.10. and
30.10.2026 (coffee machine, stove, microwave) gave no reduction, also with
step times of 0.4–3 s and other grid targets.

Possible extensions: separate gains for charging and discharging; adapting
the averaging window; using the scatter of the learned response time to
limit the maximum gain.

### Configuration model

- One config entry (`single_config_entry`) holds the system settings in `data`;
  the options flow stores the complete settings in `options`, which then fully
  replace `data` (so clearing an optional field works). It opens with a menu:
  `devices` runs the steps of the first setup (devices, then all settings
  suggested from them); `grid`, `pv` and `consumption` show one group of
  `SYSTEM_GROUPS` and save it at once, merged into the stored settings
  (`_merge`). Saving `grid` with Modbus on checks the connection again.
- Entity fields do not offer SLEMS's own entities (`_HidesSlemsEntities`, applied
  to every form of the system, battery and consumer flows): the system settings
  hide those of the SLEMS device, batteries and consumers all of them. A block
  entity may be another device's (e.g. **Battery charge secured**, a consumer's
  **Release**), so there only the consumer's own are hidden.
- Every battery is a **config subentry** of type `battery`. Adding, editing or
  removing a subentry triggers the update listener, which reloads the entry.
  The listener is registered at the very start of `async_setup_entry`, so
  subentries added while a reload is still running are not lost.
- Every consumer is a config subentry of type `consumer`: power and energy
  sensor (required), type, *included in smart meter*, control mode and, for
  controlled consumers, control entity, power range, block entity and priority.
  Its flow: `user` (type, device, meter device) → `consumer` (name, power,
  energy, control mode; *hot water* for a heat pump) → `control` →
  `start_options` / `hot_water_states` → `plugged_states` (a wallbox whose
  *car plugged in* entity is a sensor or select: the states that mean plugged
  in, preselected by `entity_match.plugged_guess`). A wallbox may name the
  car's state of charge, its battery capacity and the plugged in entity
  (suggested for evcc and the go-e car state); unplugged it is not
  controllable now (`SystemSnapshot.is_controllable_now`), its target is
  still evaluated for the card but adds no forced load or surplus demand,
  and the time is counted per period like the blocked time. The device list is ranked by
  `entity_match.consumer_device_fit` (best type; known integrations in
  `CONSUMER_PLATFORMS`, matched roles), the meter list by `meter_device_fit`;
  devices with entities used by the system or another subentry are left out.
  `match_consumer_entities` scores per role and control mode (electrical
  before heat output, total before daily counters, a heat pump's storage only
  by hot water names); `suggest_consumer_control` adds the range of the control
  entity. Suggestions fill what is not stored; with another device than before
  they replace the stored values. `hot_water` and the device ids are stored
  for reconfiguring; a heat pump without `hot_water` is not asked for its
  operating mode, its release is then a plain one.
- Battery entities are registered with `config_subentry_id`, so removing a
  battery also removes its device and entities.
- The PV forecast is configured as a list of config entry ids of solar forecast
  providers (`async_get_solar_forecast` of their `energy` platform, as used by
  the energy dashboard). Any provider works; several entries are summed.
- The system flow (config `user` / options `init`) first asks for the smart
  meter device and the PV devices (`grid_device_fit` / `pv_device_fit`,
  preselected from the devices of the stored sensors, at the first setup from
  the energy dashboard), then `system` with what `_async_suggest_system`
  suggests: grid power and counters (`match_grid_entities`; the dashboard's
  sensors if they belong to the chosen device or to none, with the
  dashboard's sign), PV power per device (`match_pv_power`), the dashboard's
  forecast entries (else all providers), the only weather entity and the
  outdoor sensor of a heat pump consumer. The devices are not stored. The
  form shows the current grid and PV power to check the sign.
- Phases: with `grid_power_l1/l2/l3_entity` (all three, the sign of the grid
  power) `coordinator._observe_phases` feeds every 5 s reading of each
  battery (grid side power, + charge), each consumer behind the meter (total
  power; a wallbox with a phases entity on more than one phase counts as
  spread evenly and is taken off the phases) and the PV power into one
  `PhaseModel`. It averages blocks of 120 s and accumulates the normal
  equations of the block changes (phases = Σ device change × shares, PV one
  more column), fading with a half-life of 3 days. `shares` solves them per
  device with the devices of known phase fixed to their pattern (pseudo
  inverse: batteries moved alike cannot be told apart); a consumer with at
  least 6 changes ≥ 150 W, standard errors ≤ 0.15 and shares whose cosine to
  one pattern (1,0,0)… or (⅓,⅓,⅓) is ≥ 0.85 and 0.2 ahead of the next, with
  at least 0.4 of its power along it (free batteries and late sensors take
  up part, a three phase heat pump showed 0.6), gets that phase (`PhaseLearner.observe`); another pattern later
  sets `changed_to`, the same again clears it. Batteries are never decided
  from the statistics; `SelfTest.grid_phase` gives their phase at the end of
  a self-test (`phase_steps` and `grid_phase` in its result): the change of
  each meter phase against the battery's own reported change (`classify`),
  comparing the charge window with the discharge window directly (twice the
  step; another battery handing over during a rest cancels out, which moved
  two phases by 1.3 kW against the rest in a real test), else each step
  against its rest (e.g. 200 W charging of a full battery is left out). The
  other batteries' reported power must not move by more than 25 % of the
  step between the compared windows. When the statistics are empty (new, other devices, learn
  again) `_load_phase_history` replays the last 2 days of the recorder
  (`get_significant_states`, compressed, an hour per query; batteries from
  SLEMS' own power sensors) through `phases.replay` (evaluated after each
  block like live, so a phase clear at night is not blurred by the days after)
  before live readings count again. The diagnostics show the statistics per
  device (`phases`: shares, standard errors, changes) and the last replay. A relearn that gives the same phase sets `confirm`; `changed_to` and
  `confirm` are fixable repair issues (`problems`, id with the phase, dialog
  in `repairs.PhaseFlow`). Another phase than measured is `manual`. Stored
  under `phases` in the efficiency store (learners and statistics).
- Netting: `coordinator._observe_netting` reads both counters at each
  quarter hour boundary (within 30 s) and compares the quarter hour with
  `grid_quarters` (netted, from every grid value): both counters above it by
  at least 30 Wh and alike within 30 % is counting per phase; 4 such quarter
  hours within 7 days raise `grid_counters_not_netted` (other counters start
  anew).
- `pv_power_entity` is a list (one string in entries from before several PV
  systems were possible; `util.entity_ids` reads both). Their power is summed;
  one that reports nothing counts as 0 (micro inverters at night), the sum is
  unknown only if none reports; today's PV energy is restored from statistics
  only if every PV sensor has them.

### Finding batteries

`discovery.py`: `async_find_batteries` takes the IPv4 networks of the enabled
network adapters of Home Assistant (`network.async_get_adapters`; networks
larger than 1022 hosts are reduced to the /24 around the address), opens TCP
port 502 on every host (0.6 s timeout, 64 in parallel) and reads the SoC
register once where it is open (`MarstekVenusE3Driver.read_soc`, also used by
the connection test). The battery subentry flow runs it as step `search`
before the Venus form (not when reconfiguring); configured batteries are
excluded by host and by the IPv4 addresses their host names resolve to.

Idea for later – automatic discovery. The Venus LAN port gets its address
by DHCP with the host name `CH395` (the WCH CH395 Ethernet chip, seen on three
devices; their MAC prefixes differ, so they are no criterion, and the chip is
used in other devices too, so a device must be checked by reading the SoC).
Subentry flows do not support discovery, and a `dhcp` matcher in the manifest
starts a config flow that Home Assistant aborts at once for a
`single_config_entry` integration with an entry (checked in HA 2026.9;
removing `single_config_entry` would work but is not wanted). The way without
that side effect, after the core integration `mitsubishi_comfort`:

- read the DHCP sightings with the public
  `homeassistant.components.dhcp.async_discovered_service_info(hass)` (IP,
  host name, MAC) at startup and periodically, no manifest matcher;
- for an unknown `ch395*` device that answers the SoC register, create a
  fixable repair issue ("Marstek Venus found at …"); its `RepairsFlow` asks
  for name, capacity and limits and adds the battery with
  `hass.config_entries.async_add_subentry`;
- store the MAC of a battery (device registry connection) and update its host
  when its MAC shows up with another IP;
- use the sightings in the search step first (instant), the port scan as
  fallback.

Drawbacks: the battery appears under *Repairs* instead of *Discovered*, and
only after Home Assistant saw a DHCP request (at the latest with the next
lease renewal after a restart of Home Assistant). A DHCPREQUEST with host name
CH395 can be sent from the simulator container to test it.

### Adding a battery model

1. Implement `BatteryDriver` in `drivers/<model>.py`.
2. Add the model to `BatteryModel` in `const.py` and to `create_driver()`.
3. Add a subentry step `async_step_<model>` in `config_flow.py` plus
   translations (`translations/en.json`, `translations/de.json`,
   selector option in `selector.model`).
4. Report optional values via `BatteryTelemetry.extra` and list their keys in
   `extra_telemetry_keys`; matching sensors in `BATTERY_EXTRA_SENSORS` are then
   created automatically.

### Batteries from Home Assistant entities

`drivers/ha_entities.py`, configured by `EntityBatteryConfig.from_data`
(subentry keys in `const.py`, control type `BatteryControl`):

- **Telemetry**: SoC (required), power (required when controlled, because it
  is part of `available_power_w`), optional temperature, highest/lowest cell
  voltage (mV converted to V) and energy counters (kWh) as `extra` keys of the
  Venus (`internal_temperature`, `max_cell_voltage`, ...), so the temperature
  limit, top taper, cell delta/balancing and the counter efficiency work
  unchanged.
- **Commands**: `setpoint` writes one number (optionally inverted, kW
  converted, `clamp_to_entity`); `split` writes the stopping direction to 0
  first, then the other number, then the mode option; `script` calls
  `script.turn_on` with `variables: {power_w}`. A remote control entity
  (switch or select with on/off options) is switched on before commands.
  Unchanged values are not written again unless `refresh`. Service calls wait
  for the result (`util.async_call_service`, 10 s time-out); a failed call or
  an unavailable entity fails the command (`BatteryDriverError`).
- **Timing**: `BatteryDriver.min_command_interval_s` (the controller keeps
  the previous set point until it passed) and `keepalive_s` (replaces
  `BATTERY_KEEPALIVE_S` for that battery).
- **Release** (`ReleaseState`, also for the Venus): `auto` hands the battery
  to its own logic (Venus: RS485 control off; entities: mode option
  automatic, remote control off or release script), `standby` leaves it at
  0 W (Venus: RS485 control stays on). The config flow only offers `auto`
  when `can_release_to_auto`. Removing a battery reloads the entry;
  `async_shutdown` releases the batteries of the old state in active mode,
  so a removed battery gets its release state too (HA's delete dialog of a
  subentry cannot ask).
- **Config flow**: `ha_device` (optional device, ranked by
  `battery_device_fit`; devices of the system's PV sensors (a hybrid
  inverter) and of the energy dashboard's batteries first and preselected,
  then the model defaults to entities; `_battery_from_dashboard` adds the
  dashboard's state of charge, counters and power with its sign, the power
  only if the device suggests none or the same) → `_suggest_from_device`
  (`entity_match.match_battery_entities`, scores per role on domain,
  device class, unit, EN/DE words; capacity and power limits from the capacity
  sensor and the number min/max) → `ha_entities` → `ha_setpoint` /
  `ha_split` / `ha_script` → `ha_options` (select options, suggested) →
  `ha_limits`. `_entity_battery_data` drops the keys of other control types.
- **Own PV modules** (`own_pv`, `own_pv.py`): telemetry own PV, output and
  optionally input (required; AC power = PV + input − output). The control
  `output` turns the battery power into input or output (`own_pv.ports`),
  writes them in the order that stops first and the mode option (charge:
  input, discharge: output). `needs_write` makes the controller write again
  once the output for the same command differs by `OUTPUT_DEADBAND_W`, so
  the output follows the PV. Before every write the coordinator passes
  `set_own_pv_state`: `at_top` (full, at the top of the charge, charge
  limited by temperature, top taper or BMS) starts the probe for
  curtailed PV (`OutputProbe`) unless `passes_pv_through`; `curtail_w` is
  the share of the feed-in cap curtailment (`CurtailControl`, integrating
  the export above `CapControl.max_export_w` once the allocation reports
  `cap_excess_w`; sensor `own_pv_curtailed`, the driver's state in the
  diagnostics via `own_pv_diagnostics`). `feasible_command_w` cuts the command to what the PV read
  allows before the delivery monitor judges it. Limits: charge ≤ PV without
  an input, discharge ≤ highest output − PV, `min_charge_w` = PV − highest
  output unless full (the distribution gives it first). The plans use
  `_power_limits(plan=True)` (PV of the hour instead of now) and
  `OwnPvBattery` (stored energy apart, charging at most the forecast of the
  battery's `own_pv_forecast_entry`, never from the grid); the night
  discharge (also inside the projection) and the refill of the automatic
  peak shaving limit take per hour at most `own_charge_limit` (the others'
  charge power + the own forecast), the simulation scales
  `own_pv_forecasts` with the PV. The system step
  rejects own PV or output entities as PV systems (`_own_pv_owners`, error
  `pv_is_own_pv`) and does not suggest them. Output and input have a sign
  switch each (`output_inverted`, `input_inverted`); a negative value counts
  as 0. The step `ha_own_pv` shows a negative reading once
  (`output_negative` / `input_negative`, the next OK saves). The driver's
  `_SignCheck`s report a repair (`SIGN_ISSUES`, fixable: `repairs.SignFlow`
  toggles the switch in the subentry, which reloads the entry) when the
  output or input reads below −`SIGN_NEGATIVE_W`, or the battery power
  points against PV + input − output (both ≥ `SIGN_BALANCE_MIN_W`, not
  while a port reads negative), for `SIGN_CHECK_AFTER_S` on end.
- **Dev instance**: `venus-sim-3` is controlled only through Modbus and
  template entities (`dev/config/configuration.yaml`: template numbers for
  charge/discharge power, template select for the force mode, Modbus switch
  for RS485 control), like a Venus behind another integration.

### Other batteries (Omnibattery drivers)

Omnibattery (GPL-3.0 like SLEMS, so its code may be used with attribution)
supports more batteries than SLEMS. Its drivers cannot be copied as they are:
they are built for Omnibattery's coordinator (read groups, register keys,
control helpers), while a SLEMS driver only connects, reads telemetry, sets a
net power, releases control and reads device information. What carries over
is the device knowledge (registers, sign conventions, control sequences,
quirks); the wrapper has to be written for SLEMS, a few hundred lines per
brand. Assessment of the drivers in `Omnibattery/custom_components/omnibattery/drivers/`:

| Battery | Transport | Effort | Notes |
|---|---|---|---|
| Marstek Venus v2 / vA / vD | Modbus TCP | low | register maps in `const/registers_v2/va/vd.py`; the SLEMS Venus driver fits |
| Marstek behind a LilyGo RS485 bridge (`esphome.py`) | HA entities (ESPHome) | low to medium | a Venus v2; close to `drivers/ha_entities.py` |
| Zendure SolarFlow AC models | local HTTP | medium | AC coupled; HEMS must be off in the app, otherwise the device overrides the set points |
| Sessy | local HTTP | low to medium | AC coupled, simple signed power set point |
| Anker Solarbank | Modbus TCP | high | DC coupled |
| Hoymiles | MQTT (HA broker) | high | DC coupled |
| Huawei LUNA2000 | Modbus + `huawei_solar` | high | split transport (telemetry direct, commands via the integration or a direct write sequence), usually behind a Modbus proxy |

Open points before other brands:

- DC coupled batteries (PV on the battery's own DC bus): SLEMS assumes a
  separately measured PV and a battery that charges and discharges on the grid
  side. Planning, delivery monitoring and the feed-in cap would have to take
  PV "inside" the battery into account (Omnibattery: `dc_coupled`,
  `ac_delivered_power`).
- Cell balancing, the communication pause for firmware updates and the
  efficiency from the battery counters are Venus specific and must be switched
  off through the driver capabilities for other brands.
- The dev environment only simulates the Venus; every other brand needs a
  tester with the device.
- Order if it is done: Venus variants first (most benefit, least effort), then
  Zendure and Sessy (AC coupled), DC coupled devices only with a tester and
  after the model is extended.

Until then any battery with SoC and power entities in Home Assistant can be
added through its entities (`ha_entities`), read-only or controlled.

### Home Assistant's Modbus backend

The grid meter and batteries from a profile with **Home Assistant Modbus**
use a unit of Home Assistant's Modbus backend
(`homeassistant.components.modbus.async_get_unit`, library
`modbus-connection` on top of `tmodbus`); the Venus driver and profiles with
the own client use `drivers/modbus_client.py`. The backend's behaviour that
matters (checked in the library source, modbus-connection 4.10 to 4.12):

- No automatic retry and no reconnect after a timeout. A timeout does not
  drop the connection: requests to a silent device all wait for the timeout
  until the device closes the connection. A new connection is opened at the
  next request after the connection was lost or dropped.
- `ha_modbus.request` handles every request: `ModbusExceptionError` is final;
  `ModbusTimeoutError` and `ModbusDesyncError` drop the connection
  (`unit.disconnect()`) and fail; `ModbusConnectionError` is asked again on a
  new connection after 1 s, at most twice; `ClientClosedError` is final. There
  is deliberately no retry after a timeout: the next poll or the next write
  of the controller is the retry, and further timeouts would hold the control
  cycle up (the controller writes about every 0.5 s and excludes a battery
  after about 10 s of failing writes).
- `disconnect()` drops the connection of every integration using the device;
  their running requests fail with `ModbusConnectionError`. It is called only
  after a request without an answer, never as a precaution.
- `unit.require_timeout(s)` (from Home Assistant 2026.10, the minimum
  version) is stored per unit id; the largest requirement of all unit ids of
  the device applies, the default without any is 10 s. Another integration
  using the same unit id replaces SLEMS' requirement and the other way round.
  A raised timeout reconnects at once, a lowered one applies from the next
  connection, so it is set before the first request; it is withdrawn with
  `require_timeout(None)` when the entry unloads.
- The connection opens at the first request: a connection test has to read a
  register (the config flow reads the SunSpec chain or the profile's probe
  register).
- Late answers are logged by `tmodbus` as WARNING "Received unexpected
  response with Transaction ID …". The logger is shared by every integration
  using the backend; the length and content of the answer tell whose request
  it was. After a reconnect the transaction ids start again at 1.
- `MockModbusUnit` does not model reconnects or timeouts; the tests use own
  fakes that raise sequences of errors and count `disconnect()`.

### Battery profiles (Modbus)

`battery_profiles.py` (no HA dependency): the YAML format of Modbus profiles
of batteries, its loader with line numbers (`parse_profile`, `ProfileError`
with code, path and line) and the checks. Shipped profiles are in
`templates/battery_profiles/` (`bundled_profiles()`, reads files: run it in
the executor; `async_setup_entry` loads them before building the drivers);
the Venus profile describes the same registers and steps as the Venus driver,
which stays (a test compares them, another one runs the profile against the
simulator's register model).

- The format has no conditions, loops or free writes: unknown keys are
  refused, only `control.apply` registers are written, `release` only writes
  those. Anything beyond belongs into a Python subclass of the profile
  driver. The transport is not part of a profile.
- Read keys carry their unit (`soc_pct`, `battery_power_w`, `charged_kwh`,
  ...) and map to `BatteryTelemetry` fields or `extra` keys (`READ_KEYS`,
  `STATES`). The powers are named by where they are measured:
  `battery_power_w` (the battery), `ac_power_w` (the device's AC connection
  to the house and the grid, without a backup output) and `pv_power_w` (own
  PV modules). `battery_power_w` and `ac_power_w` have a sign (`positive`:
  `charge|discharge`, `input|output`) or are a pair of registers without
  one (`{charge, discharge}`, `{input, output}`; `ReadValue.sides`); the
  driver turns both into the sign of SLEMS (+charge, +input,
  `NEGATIVE_DIRECTIONS`). A pair is a mapping without `address` (`input`
  is also a key of a register). Every power, and every side of a pair, may
  be a sum of registers (MPPT inputs). A magnitude with a direction
  register (a status bit) is not part of the format. Without own PV
  `battery_power_w` and/or `ac_power_w` are required.
- Own PV (`own_pv` with the traits of `BatteryCapabilities`): `pv_power_w`
  plus `ac_power_w` (battery and PV behind one inverter; a pair without
  `input` only without `ac_charge`); `control.setpoint`
  `battery` (the battery power, e.g. hybrid inverters) or `connection` (the
  AC connection: charge = input, discharge = output, converted like the
  control **Output** of entity batteries).
- `control.type` (`CONTROL_TYPES`): `split` (`{charge_w}` and
  `{discharge_w}`), `signed` (`{power_w}` with `positive`) or `magnitude`
  (`{power_w}` without sign plus a required `{mode}` for the direction,
  e.g. Sungrow's command 0xAA/0xBB/0xCC; `raw_value(magnitude=True)`).
- Values in `apply`/`release` are raw; the power placeholders are W and
  become raw through `scale` (one raw unit = `scale` W, as when reading).
  `at_rest` / `at_rest_values` (raw) and the `type` of every step in
  `control.apply` are required; fixed values, mode values and the highest
  powers must lie inside, which also catches a wrong scale.
  `rest_violations` is the check before writing.
- `persistent` registers (flash) must not hold a power placeholder;
  `PersistentGuard` skips unchanged values (also on keep-alive), warns at a
  change within 60 s and blocks above `max_changes_per_day` in 24 h.
- `confirm: true` on a step reads it back after a complete write or the
  release; a profile without any is unconfirmed.

`drivers/profile.py` (`ProfileDriver`, model `modbus_profile`) carries a
profile out:

- Transport (`CONF_TRANSPORT`, `ModbusTransport`): SLEMS' own client
  (`ModbusTcpLink` with the profile's spacing and timeout; the fix for the
  Venus exception frames touches no other device) or `HaUnitTransport`, a
  unit of Home Assistant's Modbus backend (`async_get_unit`, shared with other
  integrations; `close` drops the shared connection, the next request opens
  it again). Every request goes through `ha_modbus.request` (see
  [Home Assistant's Modbus backend](#home-assistants-modbus-backend)). The
  backend lets every request of a silent device wait for its time-out (a
  switched off Venus cost 31–88 s per read); after a request without an
  answer (the connection dropped) or a connection lost again and again,
  `HaUnitTransport` fails the rest of the read at once and is used again
  only after `RECONNECT_SETTLE_S` (1 s) at the next `connect`. The profile's
  `timeout_s` is required before the first request and withdrawn when the
  entry unloads.
- Reading: registers at most `BLOCK_GAP` (5) apart are read in one frame of
  at most `connection.max_read_registers` registers (`read_blocks`; optional,
  default and highest value 125, the Modbus maximum; a Venus D does not
  answer more than 32; the loader refuses a value or write register longer
  than it; for the Venus profile exactly the blocks of the Venus driver), refused blocks are remembered and read one by one, slow values
  every 60 s. A block whose failure dropped the connection is read one by one
  the next time and, if its registers answer, asked once more; only failing
  again makes it refused: over Home Assistant's backend an exception frame of
  the Venus v3 (MBAP length 4) times out like a silent device instead of
  reporting the refusal.
- Range at rest: checked on every take-over (first write after connecting,
  after a release, after a failed write or read-back) and on every read-back,
  not before every write (that would cost the Venus about 0.45 s per step).
- Keep-alive: every step is written (a heartbeat or time-out register may
  need it), read back only at the first keep-alive after a take-over and then
  at most every `CONFIRM_INTERVAL_S` (5 min): reading back each time held the
  control cycle up for about 2 s every minute with the Venus profile.
  While a register is outside, nothing is written (repair
  `profile_outside_rest`).
- Persistent registers through `PersistentGuard`; frequent changes and the
  block become repairs (`profile_persistent_frequent`, `_blocked`). A
  persistent step whose read-back differs (the device changed it, e.g. a
  Sungrow falling back from External EMS) is forgotten and written again
  with the next command, counting as a change. At a take-over (also after a
  reconnect, when the values in the device are unknown) the check of the
  ranges at rest reads them: one that already holds the value to write is
  not written (`PersistentGuard.known`), so time-outs on a weak link do not
  wear the flash or block the register.
  `BatteryDriver.issues()` hands driver problems to `problems.py`.
- `setpoint: connection` with own PV: `OwnPvPorts` in `own_pv.py` (shared with
  the control **Output** of entity batteries: ports, probe for curtailed PV,
  curtailing for the feed-in cap, dead band of the output). The PV comes
  from the last telemetry.
- Shipped and own profiles load with the same rules; only a shipped profile
  may have the head key `verified` (a list of `{firmware, date}`, one per
  trial passed on a real battery; in an own profile it is `unknown_key`).
  Without it a shipped profile is unverified (`BatteryProfile.unverified`):
  the step `profile` names it with **(unverified)**, and its write preview
  needs the confirmation `checked_unverified` instead of `checked` (a
  verified one needs none). **Edit the profile** is not offered for shipped
  profiles. The AI prompt does not mention `verified`.
- Adding a shipped profile: a YAML file in `templates/battery_profiles/`
  (`test_every_shipped_profile_loads_with_the_rules` loads each one) and a
  test of its steps (the raw values of `apply_values` and `release_values`);
  a test against a simulator is a criterion for verified. Sources: the manufacturer's register list; an
  Omnibattery driver counts as one for every register its code reads or
  writes if the driver is in a release and an issue or discussion shows it
  working on real hardware with a named firmware. The range at rest and
  whether a register is stored in flash still need a second source, else
  the line is marked `# uncertain`. It is shipped without `verified`.
- Candidates: profiles nobody has tested yet are kept in
  `docs/battery-profiles/` (README EN/DE there), outside `templates/`, so the
  dialog does not offer them; users paste one as an own profile. Each names
  its sources, the settings to make before, `# uncertain`/`# question` lines
  and what a tester should check; `test_every_candidate_loads_as_an_own_profile`
  loads each one (file name = id, no id of a shipped profile). After a
  reported passed trial a candidate moves to `templates/battery_profiles/`.
- `verified` gets an entry when a user reports a passed trial on a real
  battery with the section `trial` of the diagnostics: `trial.status`
  `passed` (`confirmed`, accepted by the user in the repair, does not
  count), `trial.profile_key` the key of the shipped profile, the firmware
  from `trial.device_info`, the date from `trial.since`. A profile counts as
  verified (concept: at least one, better two batteries with the firmware
  noted) once it also has its write registers checked against the manual
  and a test in the repository. `verified` does not change the content hash,
  nor does `limits.min_soc_pct` (`DESCRIPTIVE_LIMITS`): the lowest state of
  charge the battery discharges to by itself (`BatteryCapabilities.min_soc_pct`,
  the Marstek Venus E 3.0 driver and its shipped profile: 12 %) is only used by
  the settings assistant (a minimum SoC below it is suggested up to it), so
  adding it does not ask for a passed trial again.
  An entry holds for the content it was reported with: a report counts only
  if its `trial.profile_key` is the current key of the profile, and a change
  that changes the key (content or revision) removes all entries, so the
  profile is unverified again until a trial with the new key is reported.
  Changes of `name`, `manufacturer`, `notes` or comments keep them.
- The model is experimental. The shipped profiles in `DEV_ONLY_PROFILES`
  (the Venus profile, which is there to compare the profile driver with the
  Venus driver) are offered only while the environment variable
  `SLEMS_DEV_PROFILES` is set (dev and end-to-end instances), and always to a
  battery reconfigured that has one. With neither a shipped profile nor a
  copy to choose, the step `profile` goes straight to `profile_yaml`.
- Own profiles are made with the AI prompt `docs/battery-profile-prompt.md`
  (and `.de.md`), linked from the steps `profile` and `profile_yaml`
  (`battery_profile_prompt_url`, placeholder `prompt_url`). Its example is a
  fictional battery: `tests/test_battery_profile_prompt.py` loads it as an
  own profile in both languages (same content hash) and checks that the
  prompt names every key of the format; extend the prompt with the format.
- Setup (`BatterySubentryFlow`, steps `profile*`): `profile` (a shipped
  profile, **Paste an own profile (YAML)** or a copy of another battery's own
  profile) → `profile_yaml` (own profiles; `profile_text` takes the only
  code block of a pasted answer, also one opened at the end of a line of
  text; a `ProfileError` becomes the error
  `profile_<code>` with `where` = path and line; a text that is no YAML and
  has no line `slems_battery_profile:`, e.g. an AI's refusal, is
  `not_profile`, not `syntax`; the id of a shipped profile is refused) → `profile_connection` (address and transport; another battery at
  the same host, port and unit is refused) → `profile_read`, a menu showing
  the probe reading → `profile_limits` → `profile_preview` (own profiles need
  **I compared the write registers with the manual**, unverified shipped
  profiles the confirmation that they are unverified). Config flows have no
  back button: the menu leads back to the profile, its YAML or the
  connection, and offers **Continue** only while nothing blocks.
- Probe reading (`read_profile`, checks and texts in `profile_check.py`, no
  HA dependency): every read and write register and the device information
  once, nothing written. Blocking: the probe register outside its range, the
  state of charge unreadable or outside 0–100 %, a write register unreadable
  or outside its range at rest. Marked only: temperature, cell voltages,
  powers beyond twice the limits, negative counters, PV or sides of a pair
  (a pair shows each side), unknown states, a battery power against the
  state read (`ac_power_w` only without own PV, with it the PV is in it),
  unreadable values. The write preview shows charging and then discharging
  with the self-test power and the release after it, each register with the
  value it holds then.
- A new connection for the setup is tried once more after 1 s with a new
  client (`connect_new`): a Venus refuses connections for about 0.5 s after
  the last one closed, and a client whose connect failed waits its backoff.
  Reconfigured at the same address, the setup reads over the transport of the
  running battery instead (it holds the only connection of a Venus).
- Storage: a shipped profile by its id, an own one as YAML in the battery's
  data (`profile_yaml`). Reconfiguring offers **Change the profile or the
  connection**, **Name and limits** (nothing read, the trial stays) and **Show
  the profile as YAML**. A changed own profile is offered to the other
  batteries with a profile of the same id (`profile_others`; unchanged copies
  preselected); each is read first and left as it is if its write registers
  are not at rest.
- A profile that cannot be loaded (`profile_of` raises, e.g. an own profile a
  newer SLEMS checks more strictly) leaves out only its battery, with the
  repair `profile_unusable`.

Trial (`trial.py`, `TrialState` per battery in the store, `BatteryRuntime.trial`;
only drivers with a `trial_spec`, i.e. profiles): a battery from a profile is
controlled only after its self-test with the checks of the profile (see
*Self-test*) passed.

- Begins for a new battery, when `trial_key` differs from the stored one
  (`id@revision#hash` for shipped and own profiles: the hash of the loaded
  content without `name`, `manufacturer`, `notes` and `verified`, so
  comments and layout do not count, but a change of a shipped profile
  without a higher revision does) and when `trial_device` (host, port and unit) differs
  (reason `new`; the device information is no reference then). A state
  stored without a device adopts it.
- A firmware update (a value of the device information differs from the one
  read before; only keys read both times count) of a battery that had passed
  begins an observation instead (`Observation`, status `observing`): the
  write registers are read at rest first (`quiet_check`, as in the trial,
  nothing written; changing → `failed` at once), then the battery is
  controlled while SLEMS watches it for `OBSERVE_S` (24 h): the first
  commands of a direction are capped to the small step (`Observation.cap` on
  the power limits) until it delivered half of one for `SHOWN_S`; its own
  power beyond 3× (2× once shown) or against the command is a finding; while
  it runs a direction that did not run for `OBSERVE_DIRECTION_S` (1 h) yet,
  the registers are read every 10 s and compared with `written_values()`
  (only reads without a write meanwhile, `write_count`; a difference seen
  twice in a row: `fallback` / `changed`, a power cut is only noted); the next
  release is read at once and after 90 s (dropped if controlled again
  meanwhile); not delivering (`not_responding`) is a finding as well. A
  finding hands the battery back and begins the full trial (notification
  `observation_found`). The observation ends after 24 h with 1 h in each
  direction and a checked release. Detected while SLEMS controls the battery
  (the 6-hourly read), it is handed back before the registers are read at
  rest.
- In its trial (`in_trial`; also while the device information was not
  compared yet) the battery is neither planned with nor controlled
  (`participating`/`plannable`), runs on its own logic and is reported
  missing as `trial`; no cell balancing. Only its test writes: the release
  is written only when the test wrote (`TrialState.wrote`, stored, so a
  restart in the middle releases it).
- The test starts by itself when `self_test_blocked` allows it (`due`).
  `judge` takes the result: a failed check anywhere → `failed` (stays until
  the profile changes or a test started by hand passes; cannot be
  confirmed); an unclear one (except the small steps, which a device with a
  minimum power may ignore) → `unclear`, retried after `RETRY_S` (10 min) and
  confirmable in its repair (`repairs.TrialFlow`, `confirm_trial`); else
  `passed`. A test stopped early (cancelled, not active, …) is started again
  after `RETRY_S`.
- Visible as the sensor `profile_trial` (waiting, running, unclear, failed,
  passed, confirmed, observing; reason, firmware change, the checks and the
  observation as attributes), the repairs `profile_trial_*` (new / profile /
  firmware / observing, unclear with its
  dialog, failed with the problems from the last notification,
  `TrialState.details`), the self-test notification with a second block for
  the checks of the profile, a hint on the dashboard's battery card (in its
  trial: greyed out with "trial"; observed: a second line "observed after
  update" with an eye icon, the card stays active) and in its details dialog,
  and the diagnostics. The step `modbus_profile` has no self-test option.

## Consumption forecast

`forecast/` – horizon today and tomorrow, hourly. The forecast covers the
consumption behind the smart meter that SLEMS does not control: base load plus
heat pumps (controllable consumers are scheduled by the allocation). It is
refitted every hour (minute 5), right after midnight (so "tomorrow" is
covered), after a restart and when the vacation switch changes; fitting runs
in the executor. Days are always derived in local time
(`start_of_local_day(as_local(...))`): `start_of_local_day` takes the date of
the given datetime as is, so a UTC time between 00:00 and 02:00 local time
would give the previous day.

Training data are the hourly means of the recorder long-term statistics
(`statistics_during_period`, up to 365 days):

- **House consumption**, per hour from the first available source: the SLEMS
  sensor *House consumption*, the optional *House consumption history* entity
  (e.g. from Omnibattery, for the time before SLEMS existed), otherwise
  grid + PV − SLEMS battery power.
- **Base load** = house − heat pumps − controllable consumers (behind the meter).
- **Outdoor temperature**: the optional temperature sensor, otherwise the
  SLEMS sensor *Outdoor temperature* that mirrors the weather entity (weather
  entities have no long-term statistics).
- **Forecast temperature**: `weather.get_forecasts` (hourly, else daily);
  measured hours of today override forecast hours; without weather the mean of
  the last 3 days is used.

Sensors *Consumption forecast today/tomorrow* carry the hourly values (total,
base, heat pump) in the attribute `hourly` (not recorded). The allocation
uses the forecast for the expected PV surplus (sum of hourly PV above
consumption) and the night discharge.

Model details (`forecast/models.py`):

The forecast is split into components that react differently to the weather:

| Component | Model |
|---|---|
| Base load (house − measured consumers) | Profile per hour of day and day type (workday / weekend + holiday / vacation), recency weighted |
| Heat pump (space heating + hot water) | Daily energy from outdoor temperature, distributed over the day with the recent hourly shape |
| Heating rod and other controlled consumers | Not forecast as load; the planner schedules them |
| PV | From the configured forecast provider |

Requirements and how the models meet them:

- **React quickly to weather changes** (heating season interrupted by warm days
  in spring/autumn): the heat pump model uses the forecast temperature of the
  day as input, not the season. Daily energy
  `E = a + b · max(0, T_base − T_mean)` (hot water share `a`, heating slope `b`,
  heating limit `T_base`) is fitted by weighted least squares with exponentially
  decaying weights (half-life of a few weeks), so a warm spell immediately
  predicts little heating energy and changed behaviour is learned within weeks.
- **Short-term correction**: the residual of the last days shifts the forecast
  (bias correction), which absorbs effects the model does not know.
- **Improve with more data**: the models use all available history (weighted
  by age). Planned: more features (global radiation, wind, previous day
  temperature) chosen by the error on the most recent weeks.
- **Vacation**: with the vacation switch on, the base load is limited to its
  night level (mean of 01:00–05:00).
- **Without weather entity** the mean temperature of the last days is used as
  persistence forecast.

Hot water in winter is part of the heat pump energy; in summer the heating rod
is used, both may run at the same time. The heat pump model therefore keeps
the hot water share `a` independent of the temperature term.

Parameters: base load half-life 14 days over 8 weeks, correction from the
last 72 h limited to 0.8…1.25; heat pump half-life 21 days over 365 days,
heating limit chosen from 10…20 °C, correction from the last 3 days limited to
±30 %. Only numpy (bundled with Home Assistant) is used.

#### Public holidays

`public_holidays.py`. The day type (`models.day_type`) counts a public holiday
of the home as a weekend day (`day_off`): in the base load profile, in its
training data, in the backtest and for the expected error of tomorrow. The
holidays are those of the country of Home Assistant and the region (state,
canton) stored as `holiday_region` in the system settings, computed by the
`holidays` package (`PublicHolidays`, loaded in the executor for the years of
the heat pump lookback up to next year). Without a region, with `national`
or with a region the country does not have (Home Assistant moved), the
national holidays count; in Switzerland those kept in at least half of the
cantons, as for the price estimates.

The region is suggested in the system step when none is stored: one reverse
lookup per flow at Nominatim (`async_suggest_region`, zoom 5, coordinates
rounded to three decimals, own user agent), the service the Home Assistant
onboarding uses for the country (`src/data/openstreetmap.ts` of the
frontend). Its `ISO3166-2-lvl4` code (`AT-8`, `DE-BY`, `CH-ZH`) ends in the
region code of the `holidays` package; a code of another country is ignored.
The choices and their names come from the package (`subdivisions_aliases`).

### Automatic peak shaving limit

`peak_shaving.py` (pure). `PeakProfile` holds the 5 minute means of the first
house source with data of the last 10 days (built with every forecast
refresh), sorted per local hour with prefix sums, so the mean energy above a
limit per hour is a binary search. `hours_until_refill` collects the hours
without PV surplus from now until the forecast surplus adds up to the AC
energy that charges the batteries from the minimum SoC back to the threshold
(surplus hours themselves are skipped, so a small surplus on a rainy day does
not end the period); during a surplus right now it starts with the following
period without surplus (evening and night); at most 36 h ahead. `auto_limit` bisects the lowest
limit (50 W) whose expected energy above it fits into the usable energy × (1 −
reserve); the usable energy uses min(SoC, threshold), so above the threshold
the limit shows what applies once it is reached. The dashboard shows it read
only in place of the fixed limit. `SlemsCoordinator._peak_shaving` returns the threshold (never below
the capacity weighted minimum SoC) and the limit in effect; both replace the
settings in the allocation and the SoC projection. Sensor
`peak_shaving_limit` (W; attributes for the note on the energy above the
minimum SoC).

### Forecast accuracy

`forecast/accuracy.py` (pure). `backtest_consumption` runs with every forecast
refresh (hourly, executor): for each of the last 14 complete days the base
load profile and the heat pump model are fitted with `now` = that day's
midnight and compared hour by hour with base + heat pump history (days with
≥ 22 hours only). Daily error = |forecast − actual| / actual, bias = signed
mean, hourly error = Σ|error| / Σ actual. The heat pump uses the measured
daily mean temperature (no historical weather forecast). Expected error of
tomorrow = mean |daily error| of the same day type (≥ 2 days, else all) ×
tomorrow's forecast. `PvAccuracyTracker` stores per day the raw PV forecast
of the day (first poll before 06:00) and, at the midnight rollover of the PV
integration, the produced energy if the day was complete; kept 60 days in the
coordinator store (key `pv_accuracy`). Sensors `consumption_forecast_accuracy`
and `pv_forecast_accuracy` (100 % − mean daily error; details as attributes,
the day list is not recorded); dashboard card below the day chart.

`PvForecastLog` (`pv_forecast_log.py`) records, at the first forecast poll of
every local hour, the raw forecast of the rest of today per hour (`"HH"` → Wh,
hours with forecast PV only) and `_pv_today_wh` (the actual value of the PV
correction, None while not known since midnight), under date → `"HH:MM"`; no
record once nothing is forecast for the rest of the day. It is only recorded,
nothing reads it: it is the data to replay `pv_correction` /
`correction_weight` against the produced energy per hour (difference of two
records) and so check `CORRECTION_START_SHARE`, `CORRECTION_FULL_SHARE`,
`NEAR_WEIGHT`, `NEAR_HOURS` and `CORRECTION_LIMITS`, which are estimates. About
2–3 kB per day, kept 400 days in its own store (`slems.<entry>.pv_forecast_log`,
saved 10 minutes after a record and at shutdown) and included in full in the
diagnostics (`pv_forecast_log`).

## Marstek Venus E 3.0

Source: Omnibattery `const/registers_v3.py`, `drivers/marstek.py`,
`infra/modbus_client.py`.

| Register | Key | Type | Scale | Notes |
|---|---|---|---|---|
| 34002 | battery_soc | uint16 | 0.1 % | fallback 37005 (1 %) if it does not answer |
| 30001 | battery_power | int16 | 1 W | + charge / − discharge |
| 30006 | ac_power | int16 | 1 W | + discharge / − charge; the SLEMS sensor *AC power* keeps this sign (convention of the HA energy dashboard for battery power), internally `ac_power_w` is +charge |
| 30100 | battery_voltage | uint16 | 0.01 V | |
| 35000 | internal_temperature | int16 | 0.1 °C | |
| 35100 | inverter_state | uint16 | | 0 sleep, 1 standby, 2 charge, 3 discharge, 4 backup, 5 OTA, 6 bypass |
| 34003 | cycle_count | uint16 | 1 | charge cycles counted by the battery (as in Omnibattery; plausible on the device, the app no longer shows the count) |
| 31000 | device_name | char × 10 | | device information, read after connecting and every 6 h |
| 30200 / 30202 / 30204 | ems / vms / bms_version | uint16 | | |
| 30350 | comm_module_firmware | char × 6 | | |
| 30304 | mac_address | char × 6 | | |
| 33000 | total_charging_energy | uint32 | 0.01 kWh | |
| 33002 | total_discharging_energy | int32 | 0.01 kWh | |
| 37007 | max_cell_voltage | int16 | 0.001 V | |
| 37008 | min_cell_voltage | int16 | 0.001 V | |
| 42000 | rs485_control | uint16 | | write 0x55AA = enable, 0x55BB = disable |
| 42010 | force_mode | uint16 | | 0 none, 1 charge, 2 discharge |
| 42020 | set_charge_power | uint16 | W | max 2500 |
| 42021 | set_discharge_power | uint16 | W | max 2500 |
| 44002 | max_charge_power | uint16 | W | not read; 2500 on the real device |
| 44003 | max_discharge_power | uint16 | W | not read; 2500 on the real device |

Control sequence (`apply_power`): enable RS485 control → discharge set point →
charge set point → force mode (last). `release_control` zeroes the set points,
sets force mode none and disables RS485 control.

Firmware quirks handled in `modbus_client.py`:

- exception responses carry a wrong MBAP length byte (patched via `trace_packet`),
- ≥150 ms between frames,
- a single TCP connection slot that is released slowly → wait 1 s before reconnecting,
  never reconnect per request,
- retries inside pymodbus (same transaction id) so late replies still match,
- some firmware accepts the TCP connection and then ignores every frame → a
  request without an answer drops the connection at once, so the rest of the
  read fails without waiting (a silent battery costs one timeout, about 9 s,
  instead of one per frame); only an answer (an exception response counts)
  proves a connection, until then reconnects wait `BACKOFF_S` (5, 10, 20, 40,
  then every 60 s).

Checked on a real Venus E 3.0 (EMS firmware 148) with `tools/venus_quirks.py`
(2026-10-23):

- Exception responses declare an MBAP length of 4 for 3 bytes (unit,
  function, code), e.g. `00 05 00 00 00 04 01 83 02` for a refused block;
  the connection keeps working afterwards.
- A second connection while one is open is refused at once (connection
  refused), not accepted and left silent.
- A connect right after closing is refused; after 0.5 s it works and the
  first read answers within 10 ms.
- The firmware answers one frame every 150 ms by itself: with shorter gaps
  (0.1 to 0 s) every request was answered after 150 ms minus the gap, without
  time-outs or late replies (20 reads per gap). Shorter gaps gain nothing.
- At rest, also right after switching it off and on with its button: 42000 =
  0x55BB, 42010/42020/42021 = 0. Switched off (dark), its LAN port still
  answers pings and accepts the Modbus TCP connection, but no request is
  answered: the case the client drops the connection and backs off for.

The coordinator reads all batteries in parallel (`asyncio.gather`; each has
its own connection and lock) and evaluates them afterwards in their order, so
a slow or silent battery does not delay the others. Set points are still
written one after another (the order of the writes matters, see the
controller).

Every frame costs 150 ms, whatever its size (a Venus answers 1 or 6
registers in about 10 ms). Adjacent registers are read in one frame
(`TELEMETRY_BLOCKS`: 30001–30006, 34002–34003, 37007–37008, 33000–33003;
42000–42010 is refused because of its unassigned registers). A block that
fails while its registers answer one by one is not asked again until a
restart. Slowly changing values (`SLOW_KEYS`: voltage, temperature,
cycle count, energy counters) are read at most every `SLOW_READ_S` (60 s) and
keep their last value meanwhile; a self-test reads all of them every cycle
(`read_telemetry(complete=True)`), since it watches the counters. The cell
voltages stay in every read (top taper, cell balancing). The duration of the
last read is `telemetry_read_s` in the diagnostics of the battery.

SoC register: Omnibattery's code uses 37005 for v3, its register table
(`site-docs/reference/registers.md`) lists 34002 for `e_v3`. On a real Venus
E 3.0 (2026-09-24, `tools/read_registers.py`) 37005 and 32104 show the state
of charge in whole percent (55), 34002 the same value in 0.1 % (554 = 55.4 %);
34002 followed a change from 54.4 to 55.4 % together with the others. SLEMS
reads 34002 for the finer resolution.

Verified on the same device at rest (2026-09-24): 30100 = 5311 (53.11 V),
35000 = 324 (32.4 °C), 35100 = 1 (standby), 42000 = 21947 (0x55BB, RS485
control disabled), 42010 = 0 (force mode none), 44002/44003 = 2500 W,
33000 = 6148 and 33002 = 4661. The Marstek app showed 12.64 / 6.35 kWh at the
same time, without a common factor (it counts over another period). With
0.01 kWh the counters give a round trip efficiency of 80 %, with 0.1 kWh 76 %,
with 0.001 kWh more than 100 % (ruled out). Delta test: charging from 55 to
65 % (0.51 kWh stored) raised 33000 from 6148 to 6206, i.e. 0.58 kWh with
0.01 kWh (one way efficiency about 88 %); 33002 stayed unchanged. The scale
0.01 kWh is confirmed.

Verified with `tools/set_power.py` (2026-09-26, SoC 55 %): charging with a
set point of 1000 W gave 30006 = −996 W (AC) and 30001 = +940…+971 W (DC),
about 3 % loss; discharging with 800 W gave 30006 = +797 W and 30001 =
−862…−877 W, about 8–9 % loss. The Marstek app showed the AC value (−996 W
charging, 797 W discharging). The set points are delivered within a few watts;
34003 reported 13 charge cycles; the app no longer shows the cycle count
(nor the DC power), so it cannot be compared.

Timing, measured with `tools/step_response.py` (2026-10-12/13, one Venus
E 3.0 at 39–40 % SoC, SLEMS in *Observe only*, SolarEdge meter read over a
Modbus proxy every 0.24 s, three runs each). Times from the first register
write until the grid meter shows 60 % of the step (writes take 0.16 s per
changed register: 1 for a step, 2 for a start or stop, 3 for a reversal);
the data stay in `diagnose/` (not committed):

| Step | 60 % at the meter | Behaviour |
|---|---|---|
| Stop (to 0 W) | 0.3–0.55 s | at once |
| Up / down in the same direction (500 ↔ 1500 W) | 0.8–1.0 s | starts at once, ramps over about 1.2 s (90 % after 1.7 s) |
| Reversal ±1500 → ∓1500 W | 1.75–1.9 s | stops at once, about 1 s at 0 W, then ramps the new direction |
| Start out of standby (0 → 300 or 1500 W) | 2.6–2.8 s | nothing for about 2 s, then ramps within about 1 s |
| Restart after a stop of 0.5 / 1 / 2 / 5 / 10 s | 2.3–2.9 s | like a start: the inverter is cold as soon as it stops |
| Step from 30 or 50 W held for 30 s to 1500 W | 0.8–0.95 s | like a step in the same direction |
| Steps of 50, 100, 200, 300, 600, 1000 W from 1500 W (`--plan overlap`) | 0.7–1.1 s | the same for every size: no ramp in W/s |
| Start whose set point is raised or lowered every 0.5 s meanwhile | 2.5–2.9 s | like a plain start: the delay does not start again |
| Reversal whose set point is raised every 0.5 s meanwhile | 1.6–2.1 s | like a plain reversal |
| Reversal taken back after 0.5 / 1 s | 1.9–4.1 s from taking it back | the battery only stops (AC down to 0 W, never the other direction), then starts the old direction like out of standby |
| Reversal taken back after 2 s | 0.5–1.75 s from taking it back | the new direction had just begun (±300–400 W) |

- The start delay does not depend on the power (300 W like 1500 W), the
  direction or how long the battery was idle (0.5 s to 90 s). `START_DELAY_S`
  (2.7 s) in the driver is this value; the controller uses it until it
  learned a start time.
- Starts and reversals take at least `START_EXTRA_S` (1.6 s) and
  `REVERSAL_EXTRA_S` (0.6 s) longer than a step of the same battery; the
  controller never uses a learned start or reversal time below the learned
  step time plus these (learned in the control loop, a start came out at
  0.6 s). Measured 2026-10-13 with `--plan overlap`, Venus at 41 % SoC, three
  runs; data in `diagnose/batterie-reaktionszeiten/overlap-2026-10-13/`.
- A reversal taken back within about a second costs 2–4 s without power
  (stop, then a cold start), stopping costs 0.5 s.
- A battery holding a small power (30 or 50 W, delivered within 2 W) stays
  warm, but the AC/DC difference is about 24 W at these powers, against about
  13 W the Venus needs in standby. A start costs about 2 s × the power of
  grid exchange (below 1 Wh at 1500 W), so keeping batteries warm all the
  time does not pay off. Whether a short hold after a stop would, shows
  `battery_starts_by_battery` in the diagnostics (`battery_starts.py`): starts
  out of standby per battery and day, and the restarts within 60 s and 300 s
  after a stop.
- The battery's own AC power (30006) lags about 1.3–1.5 s behind the grid
  meter (60 % after 2.2–2.5 s for a normal step), although it changes with
  every read: it is unsuitable for response times.
- Charging 1500 W AC gave 1425 W DC (about 5 % loss), discharging 1500 W AC
  took 1610 W DC (about 7 %).

Note:

- The device holds only one connection: while Omnibattery is running, a Modbus
  battery in SLEMS cannot connect. Use the read-only *HA entities* battery
  during the transition.

## Tools

`tools/read_registers.py` reads holding registers of a Venus repeatedly and
shows whether their raw values are identical (standard library only,
Python ≥ 3.10):

```bash
python3 tools/read_registers.py <battery-ip>                       # 37005 and 34002
python3 tools/read_registers.py <battery-ip> --registers 37005 34002 32104 --samples 20 --interval 5
```

The battery allows one Modbus connection only: disable other integrations
using it (e.g. Omnibattery) while the script runs.

`tools/read_blocks.py` tests whether the Venus answers several adjacent
registers in one frame (each block and its first register alone, with the
response time); the default blocks are the ones the driver reads one by one:

```bash
python3 tools/read_blocks.py <battery-ip>
python3 tools/read_blocks.py <battery-ip> --blocks 30001:6 42000:11 --rounds 5
```

`tools/venus_quirks.py` checks the firmware quirks the Modbus client handles
(only reads, never writes): the control registers at rest (`rest`), the raw
exception responses with their declared MBAP length (`exception`), a second
connection while one is open (`second`), reconnects after 0–5 s
(`reconnect`) and, with `--spacing`, gaps shorter than 150 ms with time-outs
and late replies (it may make the firmware stop answering for a while):

```bash
python3 -B tools/venus_quirks.py <battery-ip>
python3 -B tools/venus_quirks.py <battery-ip> --tests spacing --reads 20
```

`tools/set_power.py` charges or discharges a Venus with a fixed power (same
control registers as the driver: RS485 control, set points, force mode, set
point written again every 30 s) and shows DC/AC power, SoC, inverter state and
the set point registers meanwhile; at the end or on Ctrl+C it hands the
battery back. Pause the battery in SLEMS first (battery menu ⋮).

```bash
python3 tools/set_power.py <battery-ip> --charge 1000 --duration 180
python3 tools/set_power.py <battery-ip> --discharge 800
python3 tools/set_power.py <battery-ip> --release
```

`tools/step_response.py` plays a sequence of set points on a Venus several
times, written like the driver does (only changed registers, set points
before the force mode), and measures when the battery's own AC power and
optionally the grid meter (`--meter`, the SunSpec block SLEMS reads, polled
in a second thread) show 60 % and 90 % of each step, plus the change of the
inverter state. `--plan steps` (default) covers starts out of standby, steps,
reversals and stops; `--plan warm` restarts after short stops and steps from
a small held power; `--plan overlap` sends set points faster than the battery
follows, like the controller does every 0.5 s: starts and reversals whose set
point is raised or lowered while the inverter is still starting, reversals
taken back after 0.5–2 s, and steps of 50–1000 W in the same direction
(whether the battery ramps), with plain starts and reversals for comparison.
Set points sent in quick succession are measured as one step from their first
command; a reversal taken back is measured from its last command, and the
summary shows the battery's AC range meanwhile (how far the reversal got).
The battery's own AC power lags behind the meter, so use `--meter` for
`overlap`. It asks to set SLEMS to *Observe only* and to pause the
battery first (`--yes` skips that), refuses to start outside 30–85 % SoC,
writes every sample to CSV files and prints a summary per kind of step; at the
end or on Ctrl+C it hands the battery back. Results: see the timing table in
[Marstek Venus E 3.0](#marstek-venus-e-30).

```bash
python3 -B tools/step_response.py <battery-ip> --meter <meter-host>:503
python3 -B tools/step_response.py <battery-ip> --meter <meter-host>:503 --plan warm --cycles 2
python3 -B tools/step_response.py <battery-ip> --meter <meter-host>:503 --plan overlap --cycles 2
```

`tools/at_grid_templates.py` writes the Austrian tariff templates for the grid
fees of every grid area (network level 7, for households and interruptible
supply) and the federal levies from a table of the published values (SNE-V,
from 2027 SNE-T-V; Erneuerbaren-Förderbeitrag, Elektrizitätsabgabe). A grid
area that switches to the power price during the year gets a second price
level from that day (`SWITCH_2027`). For a new year add the new values with
their date and run it again; earlier price levels stay.

```bash
python3 tools/at_grid_templates.py
```

`dev/readme_charts.py` creates the charts of the section *Which option when?*
of the control guide (`docs/guide/control.md`) and of price aware control in
the tariff guide (`docs/guide/tariffs.md`; images in
`docs/images/<scenario>_<language>.svg`) from the SLEMS state of charge
projection with example data; after changes to the planning run it again
(two steps: simulate in the tests container, render on the host; see its
docstring).

`dev/hot_water_chart.py` draws the illustrative day of the heat pump hot
water guide (`docs/images/hot_water_day_<language>.svg`, standard library
only, run on the host).

## Continuous integration

`.github/workflows/validate.yml` runs the HACS validation (`hacs/action`,
category integration) and `hassfest` on every push, on pull requests and
daily; `tests.yml` runs the test suite in the same container as locally
(`docker compose --profile tests run --rm tests`) and the end-to-end test of
the setup.

The end-to-end test (`dev/e2e`, a Compose project of its own, so a running
development instance is not touched) starts a fresh Home Assistant with its
configuration in memory, the development `configuration.yaml` and its own
simulators, onboards it and runs the config flows through the REST and
websocket API of the frontend (`run.py`, standard library only): a minimal
setup first (only the smart meter, every suggested field cleared; removed
again), then the setup,
batteries (Modbus simulator, Venus profile, entities; an own profile on
`venus-sim-5`, which only the end-to-end project has: an error shown with its
line, a shifted write register blocking, the trial begun again by a changed
profile), consumers of every control mode,
tariffs (by hand, YAML, Austrian and German templates, EEG), the options with
the smart meter over Modbus, every subentry reconfigured, and the dashboard
commands. A form gets its defaults and suggested values like in the frontend
plus the values of its step; after every entry the integration must be
loaded and the log free of errors. Only made-up data, no secrets, no
internet services (market prices stay off). It takes a few minutes, so it
runs on GitHub after a push, once with the Home Assistant version of the
development instance and once with the minimum version from `hacs.json`;
locally when a change touches the setup (`HA_VERSION` selects the version):

```bash
docker compose -f dev/e2e/docker-compose.yml run --rm e2e
docker compose -f dev/e2e/docker-compose.yml down
HA_VERSION=$(jq -r .homeassistant hacs.json) docker compose -f dev/e2e/docker-compose.yml run --rm e2e
docker compose -f dev/e2e/docker-compose.yml down
```

`hassfest` can be run locally before a push:

```bash
docker run --rm -v "$PWD/custom_components:/github/workspace/custom_components:ro" ghcr.io/home-assistant/hassfest
```

How well the estimated prices hit the real ones, from a stored price history
(variants side by side, see the module docstring):

```bash
docker compose --profile tests run --rm --entrypoint python -e PYTHONPATH=/repo \
    tests tools/price_estimate_backtest.py dev/config/.storage/slems.<entry id>.market_prices
```

The HACS check also looks at the GitHub repository itself: it needs a
description and topics, and a brand icon in the `home-assistant/brands`
repository (otherwise its *brands* check fails).

## Decision log

| Date | Decision |
|---|---|
| 2026-09-23 | Custom integration (not an app/add-on): direct entity access, config flow, works on every HA installation type. |
| 2026-09-23 | Batteries as config subentries; count can change at any time. |
| 2026-09-23 | Planner: rule based first, exchangeable for an LP optimisation later. |
| 2026-09-23 | Power distribution between batteries: efficiency optimum. |
| 2026-09-23 | Configuration via config flow and dashboard; own dashboard panel similar to Omnibattery. |
| 2026-09-23 | Default operating mode *simulation*; nothing is sent unless *active*. |
| 2026-09-23 | License GPL-3.0. |
| 2026-09-23 | Consumers as config subentries; each needs its own power and energy sensor and a flag whether it is included in the smart meter. |
| 2026-09-23 | Heat pump is a consumer type (not a separate system setting), so it shares measurement and optional control with all consumers. |
| 2026-09-23 | Grid friendly target: absorb PV feed-in peaks (usually around noon, but depending on clouds at any time). |
| 2026-09-23 | Import peak shaving at low SoC is optional and off by default. |
| 2026-09-23 | PV forecast via the HA energy platform instead of a sensor, so the provider can be exchanged. |
| 2026-09-23 | Vacation as switch entity (manual or by automation). |
| 2026-09-23 | Weather entity optional. |
| 2026-09-23 | Priority between battery and consumers: battery first until charge is secured (SoC threshold + PV forecast), then configurable split; settings as number entities. |
| 2026-09-23 | Battery efficiency from battery counters, learned or manual (per battery). |
| 2026-09-23 | Grid power averaging window 0–300 s, the less favourable of average and current value is used. |
| 2026-09-23 | Minimum runtime and pause are optional per consumer; power set points only in W. |
| 2026-09-23 | Heating rod has its own thermostat; SLEMS needs no tank temperature. |
| 2026-09-23 | Charge secured uses a safety buffer in kWh instead of a percentage margin. |
| 2026-09-23 | Grid surplus targets for charging (0…5 kW) and discharging (−1…+1 kW) plus a maximum grid export while discharging. |
| 2026-09-23 | Batteries can be disabled temporarily via a switch; they stay measured. |
| 2026-09-23 | Battery rotation ramp by rate (W/s) with maximum duration instead of a fixed duration. |
| 2026-09-23 | Disabling a discharging battery hands over within 5 s. |
| 2026-09-23 | Real-time controller event driven on the grid meter; batteries released when the meter is stale. |
| 2026-09-23 | Damped correction (control gain) plus learned response times instead of a fixed settle time; meter cadence learned from its reports. |
| 2026-09-23 | Dashboard as own sidebar panel (web component without build step), like Omnibattery. |
| 2026-09-23 | Grid friendly charging via a feed-in limit from PV and consumption forecast, recalculated every cycle; only when the charge is secured. |
| 2026-09-23 | No PID: feedforward + dead time compensation + proportional gain; the gain adapts automatically (oscillation → lower, sluggish → higher). |
| 2026-09-23 | Distribution between batteries by minimal conversion losses (learned per battery), rotation by SoC threshold with minimum interval and ramped transition. |
| 2026-09-23 | Consumption forecast from long-term statistics; optional history entity for the house consumption and optional outdoor temperature sensor, otherwise SLEMS records the weather temperature itself. |
| 2026-09-23 | Night discharge: evenly spread until PV exceeds consumption, target = reserve raised to what tomorrow's PV can refill; grid target ignored, maximum export respected. |
| 2026-09-24 | Active cell balancing after the Omnibattery blueprint; the balancing battery takes the PV surplus first (≥ 95 W, other batteries cover the rest), its discharge is fed in, maximum 24 h, starts only in operating mode *active*, ends at once on unreadable telemetry, survives restarts. |
| 2026-09-24 | Venus SoC from register 34002 (0.1 %), fallback 37005 (1 %); both verified identical on a real device. |
| 2026-09-24 | Battery protection after Omnibattery: SoC window per battery (default 12–100 %, 2 % re-entry), power limits per battery (e.g. 800 W), optional temperature charge limit (high derate plus low-temperature stop), detection of non-delivering batteries (3 failures → wake, then 5 min exclusion) and read-back confirmation on complete writes. |
| 2026-09-24 | Grid friendly charging has its own buffer (*Grid friendly charging buffer*), separate from the charge secured buffer (which also sets the night discharge target). |
| 2026-09-24 | The night discharge reserve counts on top of the minimum SoC (the energy below it cannot be used). |
| 2026-09-24 | Ongoing problems as repair issues (they clear themselves), events (end of a balancing run) as persistent notifications. |
| 2026-09-24 | Consumers with a cycling thermostat rest instead of being saturated; water heater entities can block consumers (mode `off`). |
| 2026-09-24 | Consumer control can be switched off per consumer; switching off sets it to 0 W once, then SLEMS only measures it. |
| 2026-09-24 | The *AC power* sensor stays +discharge / −charge so it can be used as battery power in the Home Assistant energy dashboard; the SLEMS dashboard converts it. |
| 2026-09-25 | Top cell delta measured like Omnibattery at 3.60 V / BMS cut-off after 60 s rest; status limits 200/230/250 mV, balancing suggested from 230 mV; balancing target stays 30 mV. |
| 2026-09-25 | Forecast accuracy: consumption by backtest over 14 days (immediately available), PV by recording the forecast of each day (past forecasts are not available). |
| 2026-09-25 | Efficiency source: battery counters recommended for the Venus (accurate at once over the whole operating time), learned for read-only batteries; the distribution between batteries uses the separate AC/DC loss curve, not the efficiency. |
| 2026-09-25 | Peak shaving: threshold stays absolute but not below the minimum SoC; optional automatic import limit from the 5 minute consumption peaks until PV refills, with a safety reserve. Number fields lose the focus on the mouse wheel (it changed and saved values while scrolling). |
| 2026-09-26 | Communication pause per battery for firmware updates (manual, 20 min default, automatic on a reported OTA update); battery card actions in a ⋮ menu with a details dialog (firmware, counters). |
| 2026-09-26 | Feed-in cap at the grid connection point (kWp × %): space for the energy above the limit planned backwards over all peaks until the end of tomorrow with the native PV periods, percentage buffer plus minimum buffer (% of kWp), optional automatic buffer from the recorded PV errors; making room by holding charging, a lower night discharge target and feeding in as late as possible (1 h before, 70 % power, may exceed the maximum export while discharging, never the limit); consumers per option counted / emergency / never; precedence over grid friendly charging, night discharge and battery priority. |
| 2026-09-26 | Feed-in cap warnings as notifications (created on appearance, dismissed when gone) instead of repair issues: they come from the forecast. The part of each consumer in the cap is a select on the consumer card instead of a config flow field. |
| 2026-09-26 | Forecast.Solar periods are re-keyed from their end to their start when read (before, its forecast was used one hour late everywhere). Day chart in half hours with mean power, measured charging from the 5 minute statistics next to the planned one. |
| 2026-09-26 | Batteries can be searched in the network when adding a Venus (port 502 + SoC read). No automatic discovery for now; the way that keeps `single_config_entry` is noted under *Finding batteries*. |
| 2026-09-27 | A Venus draws about 13 W DC at standby: resting is up to 25 W, a refused balancing charge is below 30 W (instead of ±10 W, which kept a run in its charge leg). The top cell delta is measured once per charge (re-armed below 3.49 V, not armed after a start), because a battery standing full relaxes and the value kept falling. Diagnostics download with the internal states. |
| 2026-09-27 | Simulation tab: day plans with other settings, batteries and forecasts, calculated by the backend with the real planning code (`forecast_plan`), compared with the real plan; nothing stored. The SoC projection now also respects the maximum grid export while discharging. |
| 2026-09-27 | Learned values with a switch each (the set value applies when off or without enough data): grid friendly buffer and safety buffer from the forecast errors, grid targets from the grid deviation, control timing from the meter interval, usable capacity per battery, consumer power and thermostat pauses. The night discharge reserve is left for a later decision. |
| 2026-09-27 | Night discharge reserve learnable from the morning gap (planned vs. real PV takeover) in % of the forecast consumption, with a coverage setting (quantile, above 100 % a margin over the worst morning); no price based optimisation, because whether the energy community takes the energy at night is not known live. |
| 2026-09-28 | PV correction weighted: the rest of the day only from 15 % of the day's forecast energy on (fully from 50 %), the current and next hour more strongly; a foggy morning halved the whole day's forecast before. |
| 2026-09-28 | Feed-in cap mode *Instead of curtailing* means only against curtailment: such consumers get no normal surplus while the cap is on (a heating rod ran on normal surplus although the batteries could take the peak). Default mode changed to *Plan with*. |
| 2026-09-28 | Feed-in cap roles *Supporting* / *Normal* (default) / *Never* instead of counted / instead of curtailing / never. Batteries first; supporting consumers get no normal surplus while the cap is on, and for energy that does not fit into the batteries they are planned from the start of the peak, because a consumer with less power than the surplus only takes a fraction of it once the batteries are full. Nothing is counted on to make room (a hot boiler would cost battery space in the peak); problems count the consumers' spare power, a note names them. Optional temperature sensors per consumer: the storage capacity is learned from the mean of the sensors (energy per K, cycling and full temperature, cycling power) without knowing which sensor switches the thermostat, and limits the planned energy (80 %). |
| 2026-09-29 | Feed-in cap minimum buffer fixed at 5 % of the kWp instead of a setting: it covers errors in the timing and height of a peak that the learned buffer (from daily totals) does not show, and its right value depends on the forecasts rather than the house, so a user cannot judge it. The night discharge reserve coverage is only shown while the reserve is automatic. |
| 2026-09-29 | Other batteries from Omnibattery: not ported for now. Its drivers are tied to its coordinator; the device knowledge can be taken over (both GPL-3.0). Order if done: Venus v2/vA/vD, then AC coupled Zendure and Sessy, DC coupled devices only after the model is extended and with a tester. Users who want another battery are asked to open an issue. |
| 2026-09-29 | Regular full charge: one due battery at a time (older than 7 days or unknown; oldest, then name) is charged first and may exceed its maximum SoC once; spared when discharging while all others are above 50 % (fixed, not a setting); rests 90 s when full for a top delta measurement. The split between batteries and consumers is unchanged. |
| 2026-09-29 | Daily targets per consumer (runtime, enabled time, energy, temperature) from deadline to deadline, set on the card; sources staged surplus only (default) / + batteries / + batteries + grid, forced as late as possible; priority over the batteries optional and only when the forecast is short; the minimum temperature always before the batteries, the target temperature ends the day. Forced runs are not yet part of the day chart and the SoC projection. |
| 2026-09-29 | Forced runs of daily targets are an extra load in the day chart, the SoC projection and the night discharge, planned from the latest start as the worst case (shrinks as the surplus fills the target). A target temperature raised later in the period is no longer reached. |
| 2026-09-29 | Gentle charging near the top without a setting (200 W from 3.48 V, released below 3.44 V, as Omnibattery's default): the BMS balances passively before the highest cell ends the charge; it costs only the last one or two percent. |
| 2026-09-29 | Energy per kelvin learned per temperature sensor too, so a temperature target of one sensor estimates its latest start with that sensor's value (the mean's until learned). |
| 2026-09-29 | A full charge also when the BMS ends the charge near the top (commanded ≥ 100 W, nothing taken for 2 min from 98 % / 3.45 V): a battery the BMS stops at 99 % would otherwise stay due for its full charge forever. The top is left only below 3.40 V. |
| 2026-09-29 | The learned power of a power controlled consumer is its highest power, sampled only while commanded at ≥ 90 % of its maximum power (the median of throttled set points said nothing); with learning on it caps the maximum power, so no power is planned that the device does not take. The thermostat pauses are not part of it; the mean power while cycling is the storage's own learned value. |
| 2026-09-29 | A temperature target applies to the calendar day: from midnight to the deadline, then the consumer waits (off, also with surplus) until midnight; temperatures in that time count for no day. Otherwise a storage that reached its target before the deadline heated again right after it, when the next period began. |
| 2026-09-29 | The battery group is full only when every battery is full, and full batteries add no charge power: with the mean SoC one battery at 98.4 % among full ones switched the group between full and not full with each SoC step, and the heating rod between its allocation and a quarter of it. |
| 2026-09-29 | A resting consumer (thermostat pause) counts at its command in the controller cycle: its restart appeared at the grid meter up to 5 s before its own sensor, as new house load, and SLEMS cut it back to almost nothing. |
| 2026-09-30 | Batteries from HA entities can be controlled (experimental): set point, separate charge/discharge power with optional mode select, or a script with `power_w`; entities are suggested from the chosen device and confirmed in the flow. It reaches every battery with an HA integration without a driver per brand; direct drivers stay for batteries where precision matters (Venus). |
| 2026-09-30 | State when released per controllable battery (automatic or standby), also for the Venus; default automatic. It is a setting, because HA's delete dialog of a subentry cannot ask, and it applies to every release (mode off, meter failure, removal). |
| 2026-09-30 | Releases from outside the control cycle (operating mode, *Enabled* switch, manual communication pause, unload) go through `RealTimeController.async_release` and wait for the controller lock: a cycle still running (e.g. a Venus confirming its set point) otherwise sent a set point right after the release. |
| 2026-09-30 | Daily targets in the planning also with their surplus part: after the planned charging each target takes the surplus left in its window, so the expected feed-in no longer contains energy the consumers will take; shown summed as *Consumers (planned)*. Batteries first, because until the charge is secured the allocation gives the surplus to them; with a secured charge the consumers get a share earlier, but the batteries end up full either way. The card shows the energy still needed; for temperature targets only with the learned energy per kelvin. |
| 2026-09-30 | Temperature target: below the minimum a reached target is open again (`TargetProgress.track_temperature`): up to the minimum with priority, then with the surplus up to the target. Only reheating to the minimum would keep the consumer off above it and export the afternoon surplus; the minimum as reset threshold still keeps it from starting at every small loss. The temperature flags belong to the sensor choice (`TargetProgress.temperature_sensor`); another choice starts the target open. A storage that reached its target and then lost the hot water stayed off for the rest of the day. |
| 2026-09-30 | Battery response time: smaller corrections the same way no longer end a pending measurement, and the learned value is stored. The damped control follows every step with a smaller one within a second, so with a smart meter reporting every second the value was hardly ever learned and it was lost with every restart (3 s default meanwhile). |
| 2026-10-01 | SoC projection: the controller's feed-in limit only in the current hour; later hours of today compute it from the projected state of charge (with the feed-in cap as ceiling), as the controller will. The limit from midnight (before the night discharge) planned too little charging, and the chart showed batteries not getting full. Night discharge: the refill counts per hour at most the charge power, and the surplus part of the daily targets must fit besides it (`min(chargeable, surplus − demands)`). |
| 2026-10-01 | Cell balancing ends at a top delta of at most 190 mV (`TARGET_DELTA_V`), when it did not fall by 2 mV for 6 hours (`STALL_S`) or after 24 hours (`end_reason` target / no_progress / max_time); 24 hours is a normal end with the final discharge, an error only if that does not finish within 2 more hours. A refused charge leg gives no measurement. On a real Venus E 3.0 the delta fell from 168 to 164 mV in 16 hours: the BMS bleeds only a few mV per day, the former 30 mV target was unreachable, and refused legs measured at a lower voltage showed dips of about 110 mV. The start dialog says when the last measurement is already in the normal range. |
| 2026-10-01 | Battery response time also per battery (`BatteryResponses`), learned at the grid meter from steps one battery carries for at least 80 % of the moved power; a larger shared step ends all pending measurements. The controller uses a battery's own value for which of its commands the meter already shows, the joint value until learned. The batteries' own power is read only every 5 s, too coarse for response times of about 1 s, and the joint value hides a slow battery as long as the others bring 60 % of a step. |
| 2026-10-01 | Grid power optionally read directly from a SunSpec meter over Modbus (`grid_meter.py`), through the shared connection of the HA Modbus backend (`async_get_unit`) instead of an own one. SolarEdge Modbus Multi updates the entity about once per second, so it misses most of the meter's changes (measured for an hour with a diagnosis integration over a Modbus proxy at 0.2 s: entity 2495 changes missed, direct read 478; mean delay behind the fastest path 547 ms against 150 ms). The HA backend is as fast as an own connection (round trip and median delay equal) and needs no rework once the inverter integration shares its connection; until then it points to the proxy. HA 2026.9 is the minimum version anyway. Each read is limited to 1 s, since the shared connection has a timeout of 10 s. The entity stays required (history, forecasts, fallback). |
| 2026-10-01 | Bad weather mode: grid friendly charging and night discharge off until the evening, the target grid surplus stays (it is the margin of the control, not a planning choice). The evening comes from the forecast (end of the last hour with PV above consumption), not from the measured power: with passing clouds the PV falls below the consumption many times a day. Switched on after the evening it covers the next day, since the user switches it on the evening before a rainy day. The end follows new forecasts only through a surplus hour, so a forecast without the past hours does not stretch it. |
| 2026-10-01 | Cell balancing: a refused charge no longer lowers the retry voltage step by step; the next leg starts again from the top window (3.49 V, or 10 mV below the refusal voltage). On the real Venus the retry voltage had sunk to 3.40 V: every leg then discharged out of the window and charged back with 95 W for hours, so the run measured only a few times a day, while the BMS only bleeds within the window. |
| 2026-10-01 | Battery support per consumer (always / automatic / never, `battery_support.py`): in a deficit the batteries leave the power of unsupported consumers to the grid (`allocate(unsupported=…)`), the house stays covered; peak shaving and the night discharge power are unchanged. The budget of *automatic* is the lowest projected stored energy until the next charge from PV, from a projection without night discharge and without the loads it is for, minus minimum SoC, morning reserve and safety buffer (and the peak shaving threshold). Without night discharge in that projection, energy the night discharge would export may go to the consumers; the night discharge then plans from the lower state of charge. The budget is recomputed every update instead of being counted down. The night discharge reserve was renamed *morning reserve*: it covers mornings with a late PV takeover and now serves both. First step towards a wallbox (an EV charging from the batteries only with what they can spare). |
| 2026-10-01 | Current control (A) for wallboxes and evcc loadpoints, consumer type *wallbox*. Planned in watts (current range × voltage × active phases, from a phases entity if given), sent as whole amperes rounded down. Start/stop through a switch or a select with on/off options, since the maximum current of an evcc loadpoint cannot go below its minimum current (stopping is its charge mode); without one, the lowest current the entity takes, and evcc decides in its PV mode. Checked against evcc 0.316 and ha-evcc 2026.9 (number entities for min/max current, select for mode and phases, sensor for active phases). The minimum pause of a consumer now only counts after SLEMS really switched it off: after every start the first "off" started the pause, so a wallbox (5 min pause) waited five minutes after each restart. |
| 2026-10-01 | evcc guide (`docs/wallbox-evcc.md`, German `.de.md`) with screenshots from the dev instance and a demo charger. evcc reads grid, PV and battery from SLEMS through its Home Assistant meter template; it expects the battery power positive while discharging and cannot invert it, so SLEMS has the sensor *Battery power total (discharge positive)*. ha-evcc exposes the maximum current of a loadpoint as a select with ampere options, so current control also drives selects (highest option not above the planned current). evcc's battery control scripts stay empty: SLEMS controls the batteries. |
| 2026-10-01 | Release and service calls hardened after an external code review. A release is confirmed (Venus: every write checked and the force mode / RS485 register read back; entity batteries: blocking calls) and stays outstanding until it succeeds (`BatteryRuntime.release_pending_since`, retried every update while SLEMS does not control the battery, three attempts at unload, repair issue after 5 minutes). Before, a failed release went unnoticed and was not tried again while the grid meter stayed stale, so a battery could keep its last set point. All service calls to other integrations wait for the result with a 10 s timeout (`util.async_call_service`): before, errors were never seen and with separate charge/discharge entities the stopping direction was not guaranteed to stop first. Scripts are called directly so SLEMS waits for them. The ramp timer is kept and cancelled at shutdown, and no cycle starts after it. `clamp_to_entity` stays within min/max when they are not on the step grid; NaN and infinite states count as unknown. |
| 2026-10-01 | Tariffs as bill lines (`tariff.py`, subentry type `tariff`) instead of a fixed price per kWh: Austrian grid tariffs now have reduced prices in time windows (noon in summer), yearly items are charged per day, and VAT differs between the sides of a bill (e.g. none on feed-in energy). Entered like the bill and checked against it with the recorded hourly energy, so the user does not have to derive effective prices. Values only live in the user's Home Assistant; tests and docs use made-up tariffs. First part of dynamic tariffs (next: market prices with the user's consent, tariff comparison in the simulation, price chart). |
| 2026-10-01 | Day-ahead prices only with the user's consent (switch, off by default): SLEMS must not contact services on the internet on its own. APG for Austria (official, data since 2023), SMARD for Germany (official, CC BY 4.0) and Energy-Charts for both as an alternative; no automatic fallback to another service than the one chosen. Prices are cached for a year, so comparisons and the check need no requests. The feed-in "monthly market price" is approximated by the export-weighted mean (as published market prices of PV feed-in are, but only on websites without an API); published values can be entered per month. |
| 2026-10-01 | Tariff comparison as a passive comparison in the simulation tab: the recorded energy priced with each tariff per month. Simulating what the control would have done with another tariff would need price-aware planning, which does not exist yet; the label says so, so a dynamic tariff is not judged by a comparison that leaves out its main advantage. |
| 2026-10-02 | SLEMS records grid import and export per quarter hour from its own grid values instead of relying on statistics only: the hourly mean of the grid power nets import and export within an hour, the counters' long-term statistics are hourly, while bills with dynamic prices are per quarter hour. With counters the quarters only give the split within the hour and the counter the total, so a less exact sampling of the grid power does not change the billed energy. |
| 2026-10-02 | Price aware control starts with moving the grid import that happens anyway into cheaper hours (price hold): no extra import, no export, no extra cycles, so it needs no wear costs and cannot make things worse than the forecast error. A greedy cover of the most expensive hours is optimal for a fixed amount of energy and linear prices; a full optimisation (dynamic programming) comes with charging from the grid. The minimum gain absorbs forecast errors; any time dependent import price of the tariff counts, with or without market prices. |
| 2026-10-02 | Daily targets with the source "grid" start their forced run in the cheapest window only when the forecast surplus is short for them anyway: otherwise an early grid run could take what the surplus would have covered later for free. One contiguous run instead of single cheap hours, because the forced mode runs the consumer at full power until the target is met (and minimum runtimes apply). |
| 2026-10-02 | Battery wear costs from optional purchase price and rated cycles, otherwise a low estimate (1 ct/kWh) shown as such; a price of 0 means none. Field measurements of home storage systems (RWTH, Nature Energy 2024: 2–3 percentage points capacity per year, mainly loss of lithium inventory, faster at high and low SoC) show calendar aging dominating at a few hundred cycles per year, so an extra cycle costs little; a high assumed value would silently block grid charging, a low one leaves the safeguarding to the minimum gain and the efficiency losses. The relevant cost of grid charging is rather time at high SoC, so charging is planned late, just before the energy is needed. |
| 2026-10-02 | Grid charging planned with dynamic programming instead of pairing cheap and expensive hours: the stored energy, the charge and discharge limits, the SoC limits and holding interact over the night, a greedy pairing gets them wrong. Planned only in a deficit, because the plan does not model charging from PV (that stays with the existing rules). Ties go to the later charge (calendar aging at high SoC). The horizon may end at midnight before the prices of the next day are known, with the remaining energy valued at the lowest price of the plan, so that it also works in winter without a PV refill. |
| 2026-10-02 | The benefit of the price aware control is estimated by replaying the recorded consumption and PV through a battery model with and without it, instead of comparing recorded costs before and after switching it on: months differ in weather and consumption, so a before/after comparison would mostly measure those. The model run is optimistic (perfect forecast) and labelled as an upper bound. |
| 2026-10-02 | Feeding in from the batteries is part of the same plan as grid charging instead of a separate rule: whether a kWh is worth more fed in now or kept for later depends on the same stored energy and prices. Effective only with an hourly market price credit (shown in the dashboard), because with a fixed or monthly credit the time of feeding in does not change the credit. Not below the morning reserve, so the house is not left on the grid in the morning for a small gain. |
| 2026-10-02 | The measured saving compares each run in which the price aware control acted with the same run played as usual by the battery model from the measured start energy, and counts runs without an action as 0: the counterfactual cannot be measured, and a before/after comparison of months would mostly show weather and consumption. Restricting it to runs with an action keeps the model's error from adding up over ordinary days. |
| 2026-10-02 | Fast batteries first: with clearly different learned response times the efficient split is made for a settled total following the total with the slowest response time, the fastest battery takes the difference, bounded so no battery works against the direction of the total. The 3 s minimum gap ignores the learning noise of similar batteries (identical simulators learned 0.7 s and 2.2 s). |
| 2026-10-02 | Battery steps that reverse the direction are learned apart (per battery and for the total), for the diagnostics only: whether a direction change is slower than a power change decides whether giving the batteries fixed roles around 0 W (one takes small surpluses, the other small deficits, never both at once) is worth it. The control keeps using the normal response time. |
| 2026-10-02 | A consumer with a daily target that draws no power for 3 days although switched on (`consumer_targets.NoPowerWatch`) is only shown on its card and in the energy flow, not as a notification or repair issue: a device with its own thermostat may legitimately need nothing for days, and the hint goes away by itself. Days it was switched on for less than 30 minutes (or the target / its window if shorter) do not count either way. |
| 2026-10-02 | A running on/off consumer keeps its power before power controlled consumers of higher priority. Seen in a real installation: a heating rod (priority 5, power controlled, own thermostat pausing) took the surplus back after each thermostat pause and pushed a dehumidifier (priority 6, on/off) off after its 1 minute minimum runtime, so the dehumidifier cycled every few minutes. A power controlled consumer can simply take less; switching costs a cycle. The priority still decides who is switched on first. |
| 2026-10-02 | "Avoid short runs" uses the minimum runtime as the length of a run instead of a separate field: it already is the shortest run the device should make. Starting is gated by the forecast surplus of that run (`consumers.cycling_holds`), dips are bridged for 5 minutes; no block planning in the day chart yet, the gate and the bridge already keep the runs long, and the daily targets' forced runs are contiguous anyway. |
| 2026-10-02 | Several current tariffs form one contract and a comparison tariff takes a side it lacks from the current contract (`tariff.combine_tariffs`, used by `configured_tariffs`): import and feed-in are often separate contracts, and a comparison of a new supply tariff should keep the existing feed-in instead of asking to enter it twice. The bill check stays per tariff. |
| 2026-10-02 | Negative prices: the price plan covers the surplus hours (options absorb all, take part and feed in the rest, absorb and charge from the grid on top) only when a negative import price or credit is within the known prices; otherwise the existing rules (grid friendly charging, feed-in cap) keep handling the surplus unchanged. Energy left at the end of a plan is worth at least 0, a negative price in the plan says nothing about later hours. A separate *highest grid import* setting caps every charging from the grid (main fuse), independent of peak shaving. |
| 2026-10-02 | The planned consumption of consumers uses their measured daily energy of the last 7 days: a temperature target needs at least that per day minus what it already got (the learned energy per degree only covers the way to the target temperature, not water draws and heat losses: a real heating rod showed 0.2 kWh planned against about 8 kWh a day), the following period's target is planned too (so *Tomorrow* shows it), and a controllable consumer without a target is expected to take its daily energy from the surplus (its power is left out of the house forecast, so it was missing from the plan). Heat pumps and wallboxes are left out: the heat pump has its own forecast model, a wallbox charges when a car is there. |
| 2026-10-02 | The price plans (`grid_charge`, `price_hold`, `cheapest_start`) work in quarter hours: market prices change every quarter hour and their hourly means hid cheap or expensive quarters. Consumption is only forecast per hour and is spread evenly over its quarters, PV comes from the forecast's own periods. The SoC projection stays hourly and gets the plan as hourly means; the backtest stays hourly because its recordings are. The quarter hour plan costs about 1.5 times the hourly one, so it is made again only for a new quarter hour, a 1 % step of the stored energy, other settings or after a minute instead of every control cycle. |
| 2026-10-02 | Tariffs as YAML (`tariff_yaml`, format `slems-tariff`) with a format version: older files are migrated step by step (`_MIGRATIONS`), newer ones refused, unknown fields are errors (an AI's typo such as `preis` must not be dropped silently). Import by pasting text, because the answer of an AI is copied anyway and a file upload would need another dependency. Supplier, validity from/to and source are kept with the tariff (`meta`) and exported again, but do not change the prices yet. Templates are planned in parts (energy of a supplier, grid fees of a grid operator, levies of a country), because a supplier's tariff alone fits every customer only in its energy part. |
| 2026-10-03 | Tariff templates in parts (`tariff_templates`): a template covers energy, grid and/or levies and several are combined into one tariff, each bringing the VAT of its parts. Shipped templates live in `templates/tariffs/<country>/` and contain only public list prices from price sheets with their source; a test validates every file. Own templates are read from `slems_tariff_templates` in the HA configuration (private ones, and testing without made-up files in the project). Data of the E-Control tariff calculator is not used: its terms of use forbid changing the data, combining it with other services and passing it on as files. A `percent` item covers levies that are a share of other items (e.g. a municipal levy on energy and grid). |
| 2026-10-03 | Updating tariffs made from templates (`tariff_updates`): a tariff remembers the family and price level of each template; newer levels and successors are offered, the old items end the day before (`valid_to` per item) instead of being replaced, so bill checks and the tariff comparison of past months keep their prices. Templates have a readable fixed `id` (country/provider/tariff, not a UUID: reviewable and derivable from a price sheet) that survives renaming; a successor names its predecessors in `replaces`, because old price levels stay unchanged once published. Several successors are possible, the user chooses (or declines until a newer level comes). Reminders are repair issues for current tariffs only. Own templates may reuse a shipped id on purpose to add a price level before an update of SLEMS. |
| 2026-10-03 | A tariff from templates keeps a snapshot of the template items it took over (per template, current price level). A change of the template at the same price level is a correction (detected by comparison, no revision number to forget): it changes the values in place and keeps the dates, so past bills use the right price, but leaves items the user changed. The snapshot also tells own changes apart exactly and allows resetting to the template values. |
| 2026-10-03 | Energy templates: list prices that apply to all customers are preferred (their price changes are updates for everyone); offers for new contracts (a price fixed from the contract start, new offer every month) are marked `offer: true` and only get corrections, never a newer offer as update. Tariffs following a published index that SLEMS cannot fetch (e.g. the Austrian ÖSPI) are left out; tariffs on the hourly market price are fine. Austrian grid templates are listed by grid area, which everyone knows, before the grid operator. |
| 2026-10-03 | Options of a price sheet (upgrades, bonuses with conditions, the metering fee of the feed-in direction) are optional template items chosen in an extra step and remembered with the tariff, so corrections and newer price levels keep the choice; one template per variant would double the list and a fixed item would be wrong for most customers. Feed-in tariffs are templates of their own (only export items) without the grid and levies step, because they are separate contracts and SLEMS already combines all current tariffs. |
| 2026-10-03 | Official monthly market values (Austria: Referenzmarktwert per § 13 EAG from the E-Control Excel file) are fetched with the market prices under the same consent instead of being written into templates: a new month in a template would be reported as a correction every month and would only arrive with an update of SLEMS. A `market_month` item names the value it follows (`market`); entered month values come first, the official value second, the day-ahead mean weighted by the own feed-in until the month is published. Only the values a configured tariff uses are fetched, at most twice a day. The E-Control tariff calculator terms do not apply; this is the statutory publication, attributed as "E-Control". |
| 2026-10-03 | The currency of the tariffs is the one set in Home Assistant (`hass.config.currency`), not a field of each tariff: one installation has one currency, and tariff prices are plain numbers (hundredths per kWh, whole units per year). Only the shown symbols follow it (`currency.py`, the panel). Market prices come from European exchanges in €/MWh and stay in euro; spot items in another currency would need an exchange rate, not done yet. |
| 2026-10-03 | Tariff files name their currency (`currency`, required for shipped templates and checked against the country): the template selection only offers templates in the currency of Home Assistant and a pasted file in another currency is refused, because prices are plain numbers and no exchange rate is applied. A file without a currency is taken to be in the currency of Home Assistant, the export always names it. |
| 2026-10-03 | Swiss tariffs are fetched from the ElCom open data (LINDAS SPARQL) on the user's action instead of shipped as files: a household cannot choose its supplier, energy, grid and levies depend on the municipality, so files would be more than 2000 per year and a list too long to choose from. Each published year becomes a price level of a template family (`elcom.template_of`), so the September publication of the next year uses the existing update workflow. Values are excluding VAT (dimension "Total exkl. MWST"); the metering tariff in CHF/year is the fixed part of the published total. Category means hide high and low tariff times; the machine-readable tariffs some operators publish (`urltr`) could add them later. |
| 2026-10-03 | A change of tariffs does not reload the integration: tariffs are read with every computation, only the price caches, the wanted reference values and the update check are refreshed (`coordinator.tariffs_changed`). Any other change (options, batteries, consumers) still reloads, decided by comparing the configuration without the tariffs (`_setup_key`). A reload would interrupt the control and the battery communication for a few seconds. |
| 2026-10-03 | German templates start with what is the same everywhere: the federal levies (one template per concession levy class of § 2 KAV, at its maximum, as most municipalities charge it) and the EEG feed-in credit (`tools/de_templates.py`). There is no open data set of the about 900 grid operators' fees like ElCom or the Austrian ordinance, so grid templates follow per operator from their price sheets (`GRID`). Several operators block automated downloads (the E.ON grid companies), their sheets are downloaded by hand. The § 14a EnWG variants are templates of their own (module 1, module 1 + 3) rather than options, because module 3 replaces the working price in windows (items of the same name) and only applies together with module 1; module 2 prices a separate meter of the device only and is left out. Each EEG commissioning period is a family of its own (`id` with the period): its rate is fixed for 20 years, a later period is no update for an existing plant. The no-credit rule at negative prices (§ 51 EEG, Solarspitzengesetz) is an item flag `zero_when_negative` instead of a separate unit, so it works with any unit; a tariff with it counts as dynamic, as it needs the market prices, and a period without a market price is paid. |
| 2026-10-03 | Thermostat cycling of a consumer is observed only, no longer a setting of the consumer: the pauses are learned all the time, and an observed property of the device needs no consent like a learned power that caps the planning. Pauses count for 30 days, so a replaced device or thermostat is relearned. Before two pauses the consumer is treated as saturated, which ends as soon as it draws again, so the difference to the former setting is small. |
| 2026-10-03 | The learned power of a power controlled consumer no longer caps its maximum power (replaces the decision of 2026-09-29): the power of a heating element varies with the water temperature and the grid voltage, the median sat below what it took at times, and the cap kept SLEMS from ever seeing more. It is its nominal power now, used for planning only (`_full_power_w`: forecast, daily target, feed-in cap); what the device does not take, the batteries balance on the grid meter. Samples count once the command is `CONSUMER_SETTLE_S` (15 s) or twice the learned response time old, as some devices take seconds to follow. |
| 2026-10-03 | Prices after the last known day-ahead price are estimated for the price aware control (`market_prices.estimate_prices`): the median of the same local quarter hour over the last 14 days of the same kind (working day or weekend; all days if a kind has fewer than 3), the swing around the mean of that day profile halved. The median resists single spikes, the halving is the safety margin: an estimated spread must be twice as large to move energy as a known one. Holding, charging from the grid, feeding in and the cheapest window of daily targets use them; the plan for negative prices starts only on known negative prices, as estimates are means of past days. Without consent there are no stored prices and so no estimates. |
| 2026-10-03 | Metering in the German grid templates is offered as options at the legal maximum (§ 30, § 32 MsbG: modern meter, smart meter by consumption, control box) rather than per operator: it is billed by the metering operator, who may be a third party, and most charge the maximum. Price sheets published only as preliminary (Stromnetz Berlin, Westfalen Weser Netz) are taken with "vorläufig" in the source; a later final sheet comes as a correction of the template. |
| 2026-10-03 | The setup is tested end to end against a real, fresh Home Assistant through the frontend API (`dev/e2e`) rather than with `pytest-homeassistant-custom-component`, which pins its own Home Assistant version against the one of the image. It found two faults no unit test saw: the battery form failing on the currency symbol, and reconfiguring a Marstek battery with an unchanged address failing its connection test (the running battery holds the only Modbus connection; the test is now skipped then). Too slow for every change, it runs on GitHub after a push. |
| 2026-10-03 | No templates of German suppliers of dynamic tariffs: Tibber, Octopus, Ostrom and Rabot publish their markup and fee only per postcode or not at all (Rabot takes a share of the saving, no item can express it), and the comparison sites contradict each other. Instead a general template per country (energy at the day-ahead price, markup and fee 0, to be entered from the contract) gives the right structure, and the AI prompt warns not to take the mean price of a dynamic bill as a fixed price. |
| 2026-10-03 | No official monthly market value for Germany (MW Solar): the API of netztransparenz.de needs a personal registration (OAuth client credentials), the website loads the values through an internal, undocumented service. A `market_month` item without an official value already uses the day-ahead mean weighted by the own feed-in, which approximates MW Solar (weighted by the German PV generation); published values can be entered by hand (`month_prices`). It concerns few households anyway: small plants get the fixed EEG credit. |
| 2026-10-04 | How often the price plans change their decision for the batteries (normal, hold, limit, charge, export, room) is counted per day for the diagnostics only (`PlanChanges`, `price_plan_changes`): back and forth within a quarter hour, changes at a new quarter hour, quarter hours with a plan. Whether a steadier plan (keep the plan unless the new one is better by a margin) is worth it is decided from these counts. A hysteresis would not change the grid import of a hold (it only moves in time), and would cost at most its margin with charging from the grid. |
| 2026-10-04 | The consumption forecast is raised after a sudden rise (`forecast.recent_excess_w`): the models follow within days (base load correction over 72 h, heat pump over 3 days), in between the night discharge fed in what the house needed (seen when a heat pump started the heating season with only summer data). The last 3 complete hours against what the same models give for them; at least 200 W and 30 % more adds the mean excess to the next 24 hours. Only upwards, as a too low forecast is the risky side; it ends by itself once the models or the consumption catch up, recomputed every hour. Additive rather than a factor, as such rises are mostly a device more running. The charge secured buffer uses a learned part while the other is not learned yet (the larger of it and the set buffer), and the settings show what each learned value still needs (`learning_progress`). |
| 2026-10-04 | Any error raised by an integration SLEMS calls a service of (consumers, batteries from entities) counts as a failed call (`async_call_service`), not only `HomeAssistantError`: otherwise a single faulty integration aborted the control cycle for every device after it, every cycle. Temperatures of consumers, the weather temperature and the active phases go through the same finite number check as the power values (`state_as_float`). |
| 2026-10-04 | Estimated prices measured with `tools/price_estimate_backtest.py` (each day estimated as the evening before, against the real prices; 340 days of SMARD DE-LU): mean deviation 2.81 ct/kWh undamped (3.25 with the shipped halving, a deliberate safety margin), rank correlation per day 0.86, against 3.02 / 0.79 for simply yesterday's prices. Public holidays of the bidding zone count like weekends (`holidays`, the zone's country, not the one of Home Assistant): on the 9 holidays 5.38 → 4.66, over the year unchanged. 7 or 28 instead of 14 days change little. Weather: with the residual load known exactly (upper bound, SMARD actuals) the deviation would drop to 1.89 and the rank correlation rise to 0.91; SMARD publishes its forecast of wind and solar for the next day only with the auction, so a weather based estimate needs the multi-day forecast of Energy-Charts (roadmap). |
| 2026-10-04 | Switzerland: day-ahead prices of the bidding zone CH from Energy-Charts (the only source with an open API; default when Home Assistant is set to CH; in €/MWh like all exchange prices, no conversion). Swiss national holidays leave out Good Friday, Easter and Whit Monday and St Stephen's Day, which are cantonal but kept almost everywhere, so for CH a day counts as a holiday of the zone if at least half of the 26 cantons have it (`ZoneHolidays`); for DE and AT the national holidays stay, a majority rule there would add days such as Reformation Day that most of the population works on. |
| 2026-10-04 | Market prices are always in euro (APG, SMARD, Energy-Charts, E-Control) and are not converted (no exchange rate source without a further service). With another currency in Home Assistant, tariffs whose amounts follow the market price (`Tariff.market_priced`: spot or monthly market price; 0 at negative prices needs only the sign) are left out of the comparison, the backtest and the bill check instead of showing wrong amounts; the control keeps using them, as the order of cheap and expensive times stays right, and the repair issue `market_price_currency` says so for the current tariff. |
| 2026-10-05 | Self-test of a battery against the smart meter instead of trusting its own values: the meter is the only independent measurement in every installation. During the measuring phases the other batteries and the consumers keep their set points (a few minutes, a few Wh from or to the grid) instead of compensating the test power, which would hide it from the meter. Phases end once meter and battery show half of the command plus 45 s (at most 4 min), so slow integrations (e.g. 60 s polling) are measured instead of failing. Coarse energy counters that do not move in the short test are "not checkable", not an error. No automatic active test (it moves energy and interrupts the control): offered when adding a battery and from the battery menu. |
| 2026-10-09 | After a BMS stop near the minimum SLEMS first retries with half the power (at least 300 W) before blocking the discharging: the BMS stops earlier under a high load, as the weakest cell sags more (Venus with a cell delta of 148 mV: 12.4 % at 2.5 kW). Learning the stop SoC per battery for the night discharge and the projection is left out for now: a few 100 Wh, and the learned value would have to expire, e.g. after cell balancing. |
| 2026-10-09 | Refill only on a day whose forecast PV surplus (per hour at most the charge power) fills the batteries from the minimum to the maximum SoC (`next_refill`, for the price plans and the support budget; peak shaving already worked so). A few 100 Wh of surplus on a dull afternoon ended the plan before the expensive evening: no grid charging at a cheap noon, energy left valued at nothing, the budget too generous. The grid charge plan now also runs in a surplus and keeps the PV surplus in its periods instead of setting it to 0 (the dynamic programming modelled it for negative prices already), so the longer horizon does not charge from the grid what PV brings. The night discharge leaves the energy the price plan still needs (level minus the lowest level after it): otherwise it fed in at night what was charged from the grid for the next evening. |
| 2026-10-09 | Recorder size: the control runs every half second and every change of a state or of its attributes is a row in the recorder, also when the changed attributes are unrecorded. Numeric sensor states are rounded to their display precision (`rounded_state`; precision 0 gives an int, so 0 and 0.0 do not alternate, no -0.0), large or noisy attributes (day plans at **Feed-in limit**, the feed-in cap attributes, the Modbus diagnostics of the meter) are computed anew at most every 60 s unless the settings changed (`attributes_interval_s`). Dev instance: 441 → 12 rows per minute. |
| 2026-10-09 | Bad weather mode until the morning after the next evening instead of until the evening: ending in the evening let the night discharge of the following night give away what the mode stored. The morning is the first surplus hour after the evening, where the night discharge ends as well; sunrise and sunset only replace a missing surplus hour (the sunrise lies hours before PV takes over, and the summer sunset long after the surplus ends). Without a surplus hour in the forecast the mode goes on until the sunrise after its end. |
| 2026-10-09 | Venus telemetry: voltage, temperature, cycle count and energy counters only every 60 s, adjacent registers in one frame (tested with `tools/read_blocks.py` on a Venus E 3.0: blocks answer in about 10 ms like single registers, 42000–42010 is refused); 13 → 6 frames of 150 ms in most reads, 8 once a minute. The duration of each read is in the diagnostics. Learned from [Omnibattery #411](https://github.com/ffunes/Omnibattery/issues/411): the 150 ms wait belongs to the Modbus TCP server of the v3 firmware, behind an RS485 gateway (e.g. Elfin EW11) about 30 ms are enough. An option for that waits for a user with a gateway (we cannot test it). |
| 2026-10-09 | The plans ahead use the battery powers without the SoC window and with full batteries (`_battery_group(planning=True)`), the control keeps the limits right now. With the powers right now, as long as a battery was full or blocked by its SoC window, the plans had no charging up to the end of the next day: the night discharge expected no refill (target too high), the projection and the price plans no surplus charging, and the simulation offered 0 W charge power. With several batteries one full battery's power is counted as if it could still take energy; the projection limits the charging by the room left anyway. |
| 2026-10-09 | A BMS that ends the charge at the top below 100 % (one cell full, e.g. 88 % with a large cell delta or firmware that keeps the SoC) counts as full instead of as not delivering: the delivery monitor detects it after three refused polls with a hysteresis against Charge ↔ Standby flapping, and the cell monitor uses that state instead of its own 120 s timer (which one accepted sample reset). Correcting the SoC (recalibration) is left out: the plans ahead still see the room the SoC reports. |
| 2026-10-10 | An unread battery counts in the energy balance with its last measured power for 5 minutes (`UNREAD_BATTERY_HOLD_S`), then the house consumption is unknown until it can be read again; before, it counted as 0, so its power went into the house power, its statistics and the consumption forecast. Measured with `diagnose/venus_force_timeout.py` on a Venus E 3.0 (firmware 148) on 2026-10-04: a forced discharge of 300 W ran the whole 90 s without a new command (only reads), and still after 30 s without any request; the timeout of about 15 s reported for some firmware does not exist there. So a stalled SLEMS leaves the battery at its last set point, which is why the active release matters. The fallback of the house history (grid + PV − batteries) skips hours without the value of a battery within its recorded span; before its first or after its last value the battery did not exist. |
| 2026-10-10 | The forced run of a release consumer is its own binary sensor (`forced`, for a heat pump `hot_water_forced`) instead of the attribute `forced` of the release: the trigger editor of HA offers no values for an attribute of a custom integration, and typed in, `true` is stored as the text `"true"` that never matches the boolean; a binary sensor gets on/off, device triggers and a history of its own. |
| 2026-10-10 | A water heater may be a temperature sensor of a storage (its `current_temperature`, in the unit of the unit system): the hot water temperature of a heat pump is often only there. The thermal learner stores its sensors and starts anew when they change, since energy per kelvin and cycling temperatures of another sensor do not apply (data stored before is kept). A saturated consumer whose daily target is met or waiting is controlled again after its minimum runtime: before, it kept its command for up to 15 minutes at a time, so a release stayed on long after the storage was full (seen on a heat pump: until 25 minutes after the deadline). |
| 2026-10-10 | Release window per release consumer (card, `release_window_min`, `window_before_forced`): an automation that waits for the right moment (a compressor run of a heat pump, to save a start) needs the release open longer than the device runs. The minimum runtime did that before, but it is also the run that *Avoid short runs* asks the forecast surplus for, so a 90 min minimum runtime for a one hour charge kept the release from opening with surplus. The window only holds the release; the optional window before the forced run releases without surplus (mode *window*), forced only from the latest start. `forced_load` still plans from the latest start: the window only moves the same energy earlier when the automation finds its moment. *Avoid short runs* asks a temperature target only for the time to its target temperature (energy to target / power), as it did for runtime and energy targets. |
| 2026-10-10 | The card shows when SLEMS plans the rest of a daily target in its own row **Plan** (window, forced start, duration at full power from `target_run_s`) instead of in the progress row, and the day chart a lane per consumer with a daily target below it (period, window, forced run, deadline), from the `target_*` attributes of *Planned power*; only the forced part has a time of its own: the surplus part is planned as energy per period (`SurplusDemand`), not as a time, so the lane shows its period. |
| 2026-10-10 | An on/off consumer counts as fully commanded whenever it is on: before, a learned power below 90 % of the configured one stopped the learning for good, as SLEMS then commands the learned power (seen on a heat pump: 1.2 kW from the first 2.5 minutes of a hot water charge, configured 2.8 kW, it runs at 2.5–3.5 kW). The consumer learner takes one sample per 30 s of running instead of one per poll: the 120 samples span an hour instead of 10 minutes, so a ramp at the start weighs only its share. |
| 2026-10-10 | Cooling of a storage per local hour of the day (`CoolingLearner`, store key `cooling`, with its sensors and the target's sensor choice; other ones start anew): the drop from the first to the last reading of each hour without heating (power below `RUNNING_W`) and without gaps, median of the last 14 per hour, used once 12 hours have their own value (the others take their mean). A temperature target then plans for the forecast temperature at its deadline instead of the one now: a storage that is warm in the morning but cools below its minimum by the deadline gets its forced run (and window) planned, also while waiting for its earliest start, and a reached target that cools below the minimum keeps its latest start and its forced load. Hours with heating are left out rather than corrected, since the heating energy per kelvin is not known to the hour; the heat losses during a charge are small against it. |
| 2026-10-11 | Planned surplus window per release consumer (`surplus_window`: off / show / release): the release reacted only to the surplus there, so an automation waiting for a compressor run had no planned moment, and nothing showed when it would come. `plan_surplus_window` takes the run (energy to target / learned power) the hourly forecast surplus covers best, `min(surplus, power)` in 15 minute steps, the earliest of equal ones, and centres the release window on it, bounded by the earliest start and the forced run. Before it opens it follows the forecast; once open it is kept until it closes, since a window recomputed every poll from now on would never be entered. "Release" runs it like a forced run (mode *planned*): the user chose to accept battery or grid energy in dips for one start of the device. |
| 2026-10-11 | Public holidays of the price estimates are computed in the executor (`ZoneHolidays.load`: the current and next year when the prices are loaded, others when an estimate needs them): the holidays package imports a country's module on its first use, which Home Assistant reported as a blocking call in the event loop. Until a year is loaded the estimates go without its holidays. |
| 2026-10-11 | Peak shaving keeps the import below its limit at any state of charge: above the threshold the price hold, planned grid charging and consumers without battery support left their load to the grid, so a peak went fully to the grid although peak shaving was on. A general import limit as protection of the main fuse was dropped: SLEMS only knows the sum of the grid power, a fuse trips per phase, and a single phase battery relieves only its own phase (feeding in on it loads that conductor as well). The help of the highest grid import while charging from the grid says so (sum of all phases, no protection of a phase). |
| 2026-10-11 | The controller expects a battery command that reverses the direction to show up after the battery's learned reversal time (the joint one until learned, never shorter than the normal time), and no command before the one issued before it (`command_arrivals`); replaces the diagnostics-only use of 2026-10-02. Measured on three Venus E 3.0 over Modbus: about 0.35–0.6 s for a step, 1.6–1.7 s for a reversal; with the normal time the controller counted a reversal as arrived about 1 s early and corrected the remaining error a second time. Steps out of standby (from 0 W) are learned apart for the diagnostics (`battery_start_responses`): if a start is clearly faster than a reversal, a direction change can hand the power to a battery in standby at once instead of reversing the active one and ramping over. |
| 2026-10-11 | The price plan (`plan_grid_charge`) also runs when the feed-in credit follows the market price, without grid charging or feeding in from the batteries, and then reaches the last known price: before, such a credit only had the price hold, which knows no surplus hours, so the difference between a low credit at noon and a high one in the morning or evening was lost. The plan of the real control is computed in the executor (`_async_grid_charge`), the control keeps the last plan meanwhile and starts a cycle when the new one is ready; the simulation computes it directly. Measured on a Ryzen 7 8845HS for 36 hours in quarter hours: 30–50 ms for this case, up to about 130 ms with grid charging and feeding in from the batteries (a small battery takes longer: finer steps give more options to keep room); a Raspberry Pi 4 is about 8–10 times slower, which blocked the event loop for up to a second about once a minute. |
| 2026-10-11 | Feeding in from the batteries pays the wear costs per kWh fed in (as a cost of the plan, not as money): energy fed in that the batteries would not need until the PV refill is charged again by PV that would otherwise be fed in, an extra cycle the plan counted as free. Energy fed in instead of covering the house later adds no cycle; there the wear is too strict, but that case only pays when the credit is above the later import price with all fees, so it hardly changes a decision. Wear on every kWh stored would be exact, but it would also shift the price hold and the PV absorption, for about 1 ct/kWh. |
| 2026-10-11 | A consumer is set up from its device, like a battery from entities: the first step asks for the type, the device and an optional meter device, the later steps show the entities suggested from them. The device list is a select of its own rather than HA's device selector, which can neither rank nor say why a device fits; it is ranked by the type each device fits best, as the type is chosen in the same form. For the same reason *hot water* of a heat pump is asked in the second step, where the type is known: HA forms cannot show a field depending on another one of the same form. A heat pump integration often reports the heat output next to the electrical power (Hoval: *current power output* and *electrical power input*), so heat output and heat quantities count against a role. |
| 2026-10-11 | The system is set up from the devices of the smart meter and the PV systems and from HA's energy dashboard, which since 2025 also holds the grid and PV power with the sign of the grid power: the dashboard's sign is taken as is; without it the sign is not guessed per integration (the sign of a meter differs between integrations and their versions), the form shows the current grid and PV power instead. Several PV systems are a list summed up everywhere the PV power is read, rather than a template sensor the user would have to create; the SolarEdge integrations of core and HACS put the inverter and its meter on devices of their own, so the meter ranks as the smart meter by its import and export counters. |
| 2026-10-11 | The phase of batteries and consumers is learned passively from their own power steps and the smart meter's phases, not by test steps: it works for consumers SLEMS only measures, and batteries make enough steps in normal operation. It is only shown and warned about for now; control per phase (phase limits, meters that do not net) needs it reliable first. Questions go through fixable repair issues, as a button cannot ask; the answer is taken as given and later votes may report a change again. Counters that do not net are recognised by both counters exceeding the netted quarter hour by about the same amount, the signature of energy flowing in on one phase and out on another; counter readings that are late only move energy between quarter hours and never raise both. |
| 2026-10-11 | The learned phase stays out of the control. A limit of the unbalance per phase (4.6 kVA in Germany, 3.68 kVA in Austria) only matters with several batteries on one phase or a single phase battery above it, and a limit in Home Assistant is no certified symmetry device the grid operator would accept. Protecting a phase or the main fuse could only use the battery on that phase or the consumers on it, for little benefit. Control per phase for counters that do not net mixes up the meter in Home Assistant with the utility meter, which nets the phases in DACH: with it a battery on L1 does pay off import on L2, only the statistics of such a counter are wrong. Each would add new failure modes for little gain. |
| 2026-10-12 | The phase of consumers is learned from all devices together instead of single steps: a recorded day of a house with three batteries showed that the batteries compensate every step of another load within the same 5 s reading, spread over their phases, so a step never shows up alone; sensors that report up to 90 s late (a heat pump) never lined up with the meter either. A least squares fit of the changes of 120 s block means over all devices (batteries, consumers, PV) explains both; the block means take up the sensor delays without estimating them, which tested as good as shifting each sensor by its delay. Battery phases are not taken from it: the batteries follow loads SLEMS does not measure and are moved alike, which biased three single phase batteries towards three phases; their phase comes from the self-test, which holds the other devices anyway. The statistics start from the last 2 days of the recorder (an hour per query to keep the memory small; more days add little and a meter reports about 45 000 values per phase and day), so no waiting for new steps. |
| 2026-10-12 | A self-test that found nothing wrong but could not check everything ends *unclear*, shown as a hint on the battery card instead of the red "conspicuous": the usual cause is a full or empty battery that may only charge or discharge 200 W, which a house changing by a few hundred watts hides, and that is no fault of the battery. A noisy step no longer passes the effect check by chance (the house moving the meter the right way) unless the meter matches the battery's own reported change, and it does not count for the power scale, which averaged a noise-made ratio near 0 with the real 1.0 into a factor of 0.51. |
| 2026-10-13 | The grid filter averages the grid power minus the battery power the meter shows (what house and PV do on their own) instead of the grid power, and a rise counts only after twice the battery response time (at most 2 s): a recorded oscillation was started by the 0.5–1 s heating pulses of a coffee machine; the batteries' reaction arrived after each pulse had ended, and the old filter kept the pulse and the controller's own correction in its average, so the batteries kept reducing while exporting. A replay of the pulses lowered the extra export from 21.6 to 2.4 Wh per 10 min. Controlled consumers stay in the filtered power: their commands are rare and their own power reports late. |
| 2026-10-13 | A running on/off consumer takes what it draws from the energy balance instead of its nominal power: a heat pump kept on (avoid cycling) or forced by its daily target was planned with its learned 2860 W while it drew 2130–3190 W (it modulates); the batteries covered the difference the wrong way, feeding about 550 W into the grid or leaving about 330 W to the grid for minutes. Its allocation stays the nominal power, which means "on" for the control. |
| 2026-10-13 | An on/off consumer found running after a start counts as switched on: after a restart a heat pump in a hot water run counted as off, its power as available; with the charge not secured the batteries took it and charged 1.8 kW from the grid while the heat pump, its release withdrawn, finished its run. |
| 2026-10-13 | The batteries never charge more than the surplus at the meter with the consumers as they draw now (except planned grid charging), instead of trusting that a consumer allotted less stops at once: a released heat pump finishes its run anyway, and battery support *always* did not help because the allocation saw a surplus, not a deficit. One rule for every way into it (restart, release withdrawn, a device not following) instead of single cases. |
| 2026-10-13 | Learned start and reversal times have a floor: the learned step time plus the driver's least extra time (Venus: 1.6 s and 0.6 s, measured with set points changing every 0.5 s as in the control loop). The learned start times of a real installation were 0.6 s against 2.6–2.9 s measured: measurements in the control loop end early when another change of the grid moves the meter. A floor relative to the step time keeps the meter's own delay in. |
| 2026-10-23 | After a firmware update a battery from a profile that had passed is not tested again but observed in normal operation for a day (registers read at rest before the first write, small first commands, registers compared with what was written, the next release read back); only a finding begins the full trial. The profile is proven, only the firmware is new, and the full test would hold the other batteries and the consumers and wait for a moment it is possible; the observation cannot check the effect at the meter, but compares the battery's own power with the commands. |
| 2026-10-23 | A battery from a Modbus profile has a trial: the self-test with extra phases and checks of the profile (registers unchanged at rest before any write, a small first step, nothing written for up to 90 s after a step showed, the registers after the release), one test with its result in two parts instead of a second test logic. It runs again after a profile change (a firmware update is observed instead, see above): the self-test sees the effect at the meter, but not a write that hit a wrong register, a firmware falling back to its own logic or another system writing the same register. Only a trial without a failed check can be taken as passed by the user. |
| 2026-10-30 | Keep-alives without blocking the control: the Venus driver checks RS485 control and force mode with the telemetry (every 5 s) instead of reading back after a complete write, a keep-alive skips what the telemetry confirmed and the set points without effect (standby), and the keep-alives of several batteries are spread over the interval. A debug log showed every minute one cycle of 4–5 s that wrote all three batteries completely (4 writes and a read back of 1.3 s each); meanwhile SLEMS did not react to the grid (a stove switching off gave 5 s of 1.3 kW export). A lost RS485 control is now seen within 5 s instead of 60 s. |
| 2026-10-30 | Battery response times are learned cleaner: the median of the last 9 measurements instead of a moving average, commands still on their way counted in, measurements dropped when the meter moved before the earliest response or by more than 1.5 × the expected change, starts and reversals no longer learned as steps, starts only after a stop of 10 s. The commands of the control answer movements of the grid that often go on or back by themselves, and the damped control follows a step with smaller ones: a debug log with a cycling stove taught a Venus 0.39 s (measured 0.8–1.05 s), and a battery whose reversals counted as steps learned 1.31 s against 0.79 s of an identical one. A replay of three debug logs gave 0.9–1.1 s. |
| 2026-10-30 | The limit "too early" of the response learners is measured per battery with a probe step (±500 W for about 3 s while the others are held, three attempts, every meter report) instead of a fixed driver value or half the learned step: it has to fit every setup (meter cadence, integration, firmware), and a limit too high drops good measurements without anything else lowering it. Only the step of a running battery and the lower bound of the dead time (the last report not moved yet): small, cheap (0.4 Wh per attempt) and safe against dropping good measurements; start and reversal keep the driver's extra time. Due for a new battery, after changes of configuration, firmware, smart meter or controlling integration (learned times dropped), when more than half of the last 20 measurements were too early, after 90 days and by hand; not on Home Assistant updates. The phase comes along only with phase values as fast as the meter. |
| 2026-10-30 | The automatic control gain sees oscillation at the smart meter instead of in the corrections of the commands: a crossing of the grid target (± 100 W) counts when a reversal of the corrections came before it within the loop time (from 0.7 × the response time of the fastest battery to 4 × the longest response time plus 2 cycles), three in a row without a crossing or jump from outside and without dying out lower the gain. The corrections only smooth the commands (they alternate with every cycling load and never with an overshoot alone), so the old rule fired with the target and never with the loop. A first version that counted crossings of the median grid power and only required the reversal before each crossing lowered the gain in replays of coffee machine and stove logs: the median moves with long exports, and a load pulse shorter than the response time is followed by one real overshoot per pulse; a series broken by every load jump from outside and swings that do not die out separate both from a swinging loop. |
| 2026-10-30 | Minimum power per battery (**Automatic, energetic** / **Automatic, economic** (default) / **Manual** / **Off**): no charging below the power that stores anything, economically also not where the stored energy is worth less than its feed-in, from the losses below 300 W learned per direction (50 W bins from 40 W) and the prices now; the automatic modes start once these losses are learned. A start at the threshold, running down to 25 W below (never below the fixed loss) and for the learned start time; the strategy shows it. Charging a Venus below about 40 W discharges it, below about 65 W the stored energy is worth less than its feed-in. Not done: holding small deficits back for larger loads when the energy runs short (about 3 ct per moved kWh, only if the battery would run empty and larger loads come) and waiting a reversal time before a new direction (a replay of three debug logs: about 4 times the grid exchange it saves). |
| 2026-11-01 | Public holidays of the consumption forecast from the `holidays` package (country of Home Assistant plus a region setting), not from a calendar of the Home Assistant integration *Holiday* or the *Workday* sensor: past days are needed for the training data, which a calendar only gives through event queries and a sensor only within the recorder's purge period, and the package needs no setup. The region is suggested from a Nominatim reverse lookup, which returns the ISO 3166-2 code of the state or canton; the vector map of Home Assistant 2026.10 (OSM Shortbread tiles) was checked and cannot give it, as its `boundaries` layer has only lines with `admin_level` and the names are separate label points. Bundled boundary data was not needed then. `ZoneHolidays` of the price estimates became `PublicHolidays` with an optional region. In Austria a region adds no day off (the state patrons are no general holidays), in Germany and Switzerland it matters. |
| 2026-11-01 | Car at the wallbox: optional state of charge sensor, battery capacity and *car plugged in* entity (binary sensor, or a sensor / select with the states that mean plugged in) per wallbox, instead of recognising the car in SLEMS: evcc already knows which car is at a loadpoint, otherwise the car's integration gives its state of charge. Without a car the wallbox is not controllable and adds no forced load or surplus demand (its target is still shown); the unplugged time is counted per period and named when a target is missed. The daily target *state of charge* converts the missing state of charge with the configured capacity and fixed charging losses (`VEHICLE_CHARGE_EFFICIENCY` 0.9) into the energy of an energy target; the capacity is configured, not learned. Once reached, the wallbox stays off until the deadline like a met energy or temperature target. Bidirectional charging is left for later. |
| 2026-11-01 | Power prices of the grid (Austria from 2027, SNE-G-V BGBl. II Nr. 299/2026: highest quarter hour of the month, at least 2 kW on network level 7, the part above 10 kW at its own price, power rounded commercially to two decimals) as tariff unit `kw_month` with the measurement on the line (`peak`: `interval_min`, `count`, `kw_step`; `min_kw`; tier `kw_from` / `kw_to`), not as a live query: grid operators publish them in ordinances and price sheets, not through an interface. Only monthly prices (yearly ones ÷ 12) and no `period` field, as all known tariffs bill per calendar month. The peak comes from the quarter hours SLEMS records (`grid_quarters`, 400 days), no store of its own. |
| 2026-11-01 | Peak shaving with a power price works on the energy of the running interval instead of the momentary import: the import allowed for the rest of the interval is its budget left over the time left, so a short peak a battery at its power limit lets through is made up for, and import may rise above the limit while budget is left. Feed-in does not offset import (the smart meter counts both apart), so the allowed import is never below 0. The limit never lies below what the month's peak already costs, in every mode. Forced consumers give way (power controlled ones to their minimum first, then off outside their minimum runtime) when the batteries cannot cover the import above the limit, as the limit then costs money for the whole month while the daily target can catch up. The modes replace the switch: automatic limit, automatic threshold for a set limit, manual; the economic mode follows. |
| 2026-11-01 | Economic peak shaving (default mode): the limit with the lowest expected cost until the end of the month, power price against the energy held back that is still there at the refill (it takes room from the PV surplus: import price minus feed-in credit per kWh, per remaining day). Limits are tried from the month's floor up, each with its automatic threshold; limits the batteries cannot hold (peak above their discharge power, threshold at the maximum SoC) are left out, the highest expected peak needs no energy, so there is always a result. Without a power price it works as the automatic limit, so the default changes nothing for installations without one. |
| 2026-11-01 | With a power price the expected energy above a limit is the 90 % quantile of the days per hour (the second worst of 10) instead of the mean, as one missed interval costs the whole month; without one the mean stays (the reserve covers it). Summed over the hours the quantile is on the safe side. |
| 2026-11-01 | Charging from the grid for peak shaving (switch, on by default, only with a power price): its own small planner (cheapest quarter hours before the next expected peak, within the room below the limit) instead of a constraint in the price plan's dynamic programming, whose hourly forecasts average the peaks away and which only runs with the price aware control. With it the energy for peaks only has to last until the end of the next block of peaks (two hours without one end it), and the economic mode counts the losses and the wear of charging back. |
| 2026-11-02 | *Charge now* per wallbox (switch, restored): a forced run at full power through the existing forced path of the allocation, so the batteries help by the wallbox's battery support and the grid covers the rest; it overrides a met or waiting daily target and the avoidance of short runs, not the minimum pause. It ends by itself when the car that was plugged in since is unplugged (switched on without a car it waits for one) or at *Charge now up to* (kept in `TargetSettings` with the other settings of the card); the planning counts the energy up to that state of charge from now, nothing while it is not known. |
| 2026-11-04 | The surplus window is scored over all starts in it instead of one run in its middle: the automation can start anywhere in the window, so the part around the run counted too. A run ends with the window unless it goes on: up to the minimum runtime, a hot water charge until it ends (a closed release does not stop it), so the window marks its start, not its end. Most covered energy (the least from the batteries or the grid) rather than the fewest short hours, as that is what a dip costs; of equal ones the most surplus, since `min(surplus, power)` saw no margin against a forecast that is too high. A heat pump's forecast comes from its whole power and so holds its past charges: `without_own_charge` takes the planned charge out in the hourly shape, as the forecast cannot tell heating and charges apart; the same surplus decides *before the batteries when short* and whether a run moves to a cheaper window, where the charge counted twice as well. |
| 2026-11-04 | The option *show* of the surplus window is gone: switching to *release* and back is cheap and can be checked at once, so a third option was not worth its explanation. Instead *release* with the source "surplus only" shows the window without releasing for it, as it must not draw from the batteries or the grid by itself; a stored "show" falls back to *off*, which releases the same way, so nobody draws from them unexpectedly after the update. |
| 2026-11-04 | With the source "surplus only" the release duration keeps a run going but starts none: a release whose consumer does not draw yet closes when the surplus is short and opens again with new surplus. Closing on a dip stops no run and the name promises no draw from the batteries or the grid, while cutting a running compressor would cost more than the dip; the wait of an automation needs a source beyond the surplus. A saturated release kept its release for up to 15 minutes without surplus, so the saturation ends then as well. Without a daily target there is no source to follow: unchanged. |
| 2026-11-04 | The minimum runtime of a release counts from when its device runs (`RuntimeTracker.note_running`), for all sources: the release alone starts nothing, so counted from the opening a late start lost its protection, and a device not started yet held the release open without surplus. Until the start a release stays open for `RELEASE_START_GRACE_S` (10 minutes, at most the minimum runtime): an automation may wait for minutes and the power sensor of a heat pump shows a start up to 2-3 minutes late, so a short cloud must not take it back. Waiting longer is what the release duration is for. |
| 2026-11-07 | Simulation tab in two views, *Day plan* (day chart, price chart, key figures: one day on one time axis) and *Recorded months*, instead of all cards one below the other. The card for other hardware is merged into the tariff comparison as a switch *Hardware: current / simulated*: the recorded values plus the model difference (simulated minus current hardware) instead of two model runs side by side. So the current costs have one number (the recorded one, not a second model value), what the model misses on both sides cancels out, and the table answers which tariff fits the other hardware with the usual differences, chips and sum. |
| 2026-11-15 | Requests over Home Assistant's Modbus backend (grid meter, profiles with **Home Assistant Modbus**) go through `ha_modbus.request`: a lost connection is asked again on a new one after 1 s (at most twice) instead of dropping the shared connection once more and failing the read; a timeout or a late answer drops the connection and fails, without further attempts (they would hold the control cycle up). The grid meter requires a timeout of 1 s instead of cancelling the request after 1 s with the default of 10 s: a silent meter kept its dead connection, and cancelled requests caused late answers. Minimum version Home Assistant 2026.10 (`require_timeout`), which `HaUnitTransport` already used without a check. |
| 2026-11-20 | Implausible values are left out where they would spread. `async_statistic_means` drops means above 100 × the 90th percentile of their statistic (at least 50 kW): one hour with 78 MWh from a faulty sensor reading had made the consumption forecast of a whole day 111 MWh; the percentile is relative so a farm with a 400 kW connection (grid level 6) keeps its hours, the 90th rather than the 99th so a short series with several faults still finds its usual range. A battery reading beyond 10 × its largest configured power (at least 10 kW) counts as a failed read (`implausible_battery_power`), so a register read as 0xFFFF does not enter the house consumption; generous, as the configured powers may be limits below the hardware. A car's state of charge of 0 % is unknown: evcc 0.319.1 clears it to 0 on unplugging, which would have planned a full charge for a daily target by state of charge. Sensors *Battery minimum / maximum state of charge total* (capacity weighted over the batteries of the state of charge total) for evcc's `minSocEntity` / `maxSocEntity` (from 0.317). `grid_target_samples` and `learning_progress` are not recorded: they changed with every sample and made the learned values sensor the largest attributes table of the recorder. Checked against evcc 0.319.1 and ha-evcc 2026.11.2 (no renamed entities; the energy of a loadpoint is now named *Charged (Total)*). |
| 2026-11-22 | The learned grid surplus targets sample the filtered grid power at most every 5 s and are stored. Before, they sampled the raw grid power every control cycle (0.5 s) and started from nothing after a restart: 3000 samples were 25 min of charging, and on two November days of a production log the 90 % quantile of such a window ranged from 28 to 886 W, a single hour with load steps deciding (a learned 700 W had made the user switch it off). Over 4 h of filtered samples it stayed at 76–105 W. The raw power also contained the load pulses the grid filter leaves alone on purpose; a target raised for them fed in for good what the filter keeps. The 90 % quantile itself stays for now (an economic one from prices and efficiency would be lower; to check with measurements on sunny days). |
| 2026-11-22 | The battery priority can follow the coming night instead of being suggested from statistics: a fixed threshold is either too low on long winter nights or keeps surplus from the consumers in summer. Computed once at the morning takeover and held, as a threshold moving with every forecast update would hand the surplus back and forth during the day; held as Wh so the simulation can apply its batteries and consumption change. Runs the batteries do not cover (battery support never or automatic) are left out: the automatic ones only get what the batteries can spare, a threshold charging for them would chase its own budget. Off for existing installations, so an update does not change their behaviour; the settings assistant suggests it as a basic rule, except for the goal battery first (fixed 80 %). |
| 2026-11-24 | Offers for new contracts whose price or discount holds for a limited time get `valid_to`: the end of that time for the latest contract month the price sheet covers (an unchanged sheet of the next month extends it instead of adding a file). A tariff made from it then reports its end, and the file is removed a month after `valid_to` at the earliest. Offers whose price holds without a limit stay, as do running offers with a period from the contract start that do not change monthly. |
| 2026-11-25 | Four findings of a production debug log (24 November). (1) Towards a target of 0 W the damped battery power below the deadband of 25 W becomes 0 W at once (`allocation.damped_battery_power`): a step within the deadband is not written, so after a protection charge the command went 58 → 29 W and then only with each keep-alive (60 s) on to 14, 7, 4, 2, 1 W, over four minutes at a power that stores nothing; the minimum power does not act on a target of 0 W. (2) "Avoid short runs" bridges a dip of the surplus only while the consumer draws power (`cycling_holds(drawing=…)`, as the release window): a release whose heat pump had finished its run was kept for the bridge of 5 min, counted as saturated after 50 s and, with the source surplus only, let go again at once, six times until the bridge ended. (3) A due probe step starts only while its battery runs, and after `not_running` with the next run instead of an hour later: with three batteries of which mostly one runs, the window of 15 min every 75 min seldom met the battery (one probe stayed open for days), and a waiting probe keeps those of the others from starting. (4) The sensors of the batteries' energy counters keep their value while the device reports up to 0.1 kWh less (`sensor.without_small_dip`): a Venus steps its counters back by 0.01–0.04 kWh, and the recorder then asks the user to report a bug; a larger drop passes as a reset. |
| 2026-11-26 | Sensors for the costs in the energy dashboard, disabled by default and computed only while enabled. The price sensors hold the per kWh prices only: spreading a base price or the power price over the kWh would need an assumed consumption, and Home Assistant multiplies the price by the real one. Fixed costs are in the total cost sensors, by the time passed (as on a bill, and days stay comparable; a lump sum at the start of the month would not): the yearly items and the power price of the minimum power, which is due in any case. The power price above the minimum is added in full whenever the billed peak rises, so it shows in the hour that caused it and the month is never below what is owed; spreading a rise over the rest of the month would need a new split at every further rise. The totals price the energy of the configured energy counters instead of counting it themselves, so energy and money in the dashboard come from the same source and a time without Home Assistant is added afterwards. An enabled total without its counter gets a repair issue instead of a second way of counting: the dashboard needs a counter for the costs anyway. |
| 2026-12-01 | Economic peak shaving: the energy held back costs only where it takes room from the PV surplus (`peak_shaving.displaced_wh`): the forecast surplus the batteries can charge in the next 24 hours, compared with batteries at the minimum when it starts. Before, all of it cost the import price minus the feed-in credit per remaining day, so in winter, with no surplus to make room for, a low limit seemed expensive (a production diagnostics: 4.4 kW chosen at an expected 11 € instead of 2.6 kW, of whose 34 € only 7 € were power price) and the batteries were not charged from the grid for the peaks; energy charged once from the grid stays for the next peaks and costs only its losses. The 24 hours stand for one day of PV; a day by day forecast to the end of the month would be more exact but rests on a forecast of a few days only. The plant limit "batteries empty while importing" counts per day only the import that PV left over (fed in while full, the same day or the day before) could have covered: in winter more capacity would have stayed empty. |
| 2026-12-01 | With a power price the peak shaving threshold keeps the energy for the worst of the about 10 days above the limit (`with_quantile(1.0)`), while the energy used each day, whose charge losses the economic limit counts, stays the bad day (second worst): planning the daily costs for the worst day would overstate them, but holding energy for it costs little now that energy held back only counts where it takes room from the PV surplus. On top a cushion for a peak no statistics expect (`peak_shaving.cushion_wh`): one measuring interval at the full discharge power, as more cannot be delivered within an interval. A production diagnostics showed why: at a limit of 4.4 kW the threshold was 0.5 % above the minimum, the safety reserve a share of almost nothing, and all batteries empty, so any unexpected peak would have set the month's peak. The economic limit gives every limit the cushion, including the highest expected peak, so it does not change which limit wins; the automatic limit takes it from the usable energy; the manual mode leaves both to the user. |
| 2026-12-01 | A BMS stop (batteries empty) is kept over a restart within an hour, with its SoC; a battery that charged or whose SoC rose by 2 % in the meantime is released at the first poll, as in operation. Left out at first (October) as rare, and stored state is harder to follow when debugging; but with frequent updates in winter, while the batteries stay empty for weeks, every restart tried discharging each battery again for 1.5–2 minutes, counted as delivered in the fast snapshot (phantom house power). The hour covers an update or restart, not a longer downtime, after which the batteries are judged anew. |
| 2026-12-01 | Charging from the grid for peak shaving stays below this month's peak (`peak_state().limit_w`, the minimum power counting as one) instead of the limit, in the plan and in the allocation (`peak_charge_limit_w`): the economic limit is often above the month's peak (4.4 kW against the minimum of 2 kW at the start of the month), and charging up to it raised the peak for sure, while the house might never reach it. Three parts (`peak_charge.staged_peak_charge`): the cushion at once in the earliest quarter hours, as an unexpected peak can come any time (before, with no expected peak the deadline was the end of the 36 hour horizon, which moves on, so with a fixed price the latest quarter hours were never reached and nothing was charged); the energy for the expected peaks before the first one on the worst day (the day the threshold covers); only what does not fit below the month's peak in time up to the limit, as late as possible, a raise that the expected peak would exceed anyway. The cushion never raises the month's peak: it guards against what the statistics do not expect. |
| 2026-12-01 | With a power price charging at low prices (price aware control) also stays below this month's peak, in the plan (`import_limit`) and in the allocation (`grid_charge_limit_w`), with or without peak shaving: a cheaper kWh saves cents, a higher peak costs the power price for the whole month. The protection charge of batteries well below their minimum keeps only the peak shaving limit and the configured import limit. The charging for peak shaving counts the forced runs of consumers the batteries do not cover (battery support never) against the month's peak: they are import, so the plan does not count on room the control then refuses. |
| 2026-12-01 | While energy for peak shaving is missing, the control charges with all the room below this month's peak (`peak_charge.eager_quarters`) instead of the planned power: the plan spreads the hourly consumption forecast over the quarter hours, and at night the house drew 0.4 kW against 1.4 kW forecast, so it charged 450 W where 1.4 kW were free. What is charged early the plan, made again with every update, leaves out later, also the part above the month's peak. Only where the plan does not charge above the month's peak, and not at a higher price than its planned quarter hours (a dynamic tariff keeps the cheap hours). Charging earlier than needed gives up a little of "as late as possible" (ageing at a high state of charge) for not missing the energy. |
| 2026-12-01 | Charging for peak shaving raises the month's peak only for what the bad day (second worst, the day the economic limit plans with) needs above the limit, before its first peak (`expected_pct` from `_peak_shaving`, `above_wh` in `staged_peak_charge`); the cushion and what only the worst day needs charge below the month's peak only. In a production diagnostics the plan charged 2.3 kW above the month's peak at 07:45 for the worst day's first peak at 08:00: about 6 € of power price for sure, for a day that comes one in ten, while the bad day expected nothing above the limit. The rest of that risk is carried by the cushion, which charges first and covers a quarter hour at full discharge power. The economic limit counts the charge losses of one day: the energy above the limit over the 24 hours of the day, not over the hours until the refill (up to 36 with a long block of peaks, which counted an evening twice). The price plan (`plan_grid_charge`) counts the forced runs the batteries do not cover (`grid_loads`) against the import limit. |
| 2026-12-01 | Findings of a production debug log (1 December, 01:04–08:28) and a diagnostics. (1) Charging from the grid with a power price keeps the budget of the running interval (`allowed_w` of this month's peak) instead of a cap on the power now: the month's peak rose to 2.18 kW because charging went on up to 1.8 kW after a heat pump run of 4 minutes at 3.1 kW in the same quarter hour; with the budget it would have charged about 0.7 kW. (2) A short peak above this month's peak is held by the batteries (`PeakState.hold_w`) when the rest of the interval at the import now needs at most a quarter of the cushion, within the discharge power, and half the cushion stays; also at the minimum power. The economic limit expects the month to reach it anyway, but holding a single quarter hour costs some 75 Wh against the power price of a higher peak for the whole month, which is certain; the share of the cushion bounds the energy over a long heat pump run. Not in a quarter hour the plan charges above the month's peak. (3) Hysteresis: charging for peak shaving starts once max(100 Wh, 1 % of the capacity) is missing and goes on up to the threshold (`charge_hysteresis_wh`): after the threshold was reached a battery swung 227 times in 80 minutes between charging with all the room below the month's peak and covering the house above the threshold, a few Wh each. No band above the threshold: the energy above it would be discharged into the house at once, a cycle for nothing. (4) While the bad day expects a peak in the running quarter hour nothing is charged above the month's peak: a diagnostics showed 3.1 kW planned for 20 missing Wh in the last minute of such a quarter hour, which added to the peak it was meant for. (5) The power peak tile shows "No extra cost up to" only where it differs from the peak (minimum power, rounding up). |
| 2026-12-01 | The charge power goes to the batteries in stages (`charge_targets`): below the minimum, a fixed base of 20 % at the same state of charge, with peak shaving and a power price the energy up to the threshold by the power each battery delivers in a peak, then the full charge. In production the battery due for its full charge took all of the grid charging for peak shaving (12 → 58 %) while the others stayed at 12 %: the cushion, computed for 3 × 2.5 kW, could be delivered with 2.5 kW only. The battery due for its full charge covers its whole discharge power in the peak, the others the rest of the expected peak (highest 5 minute power of the statistics above the limit) by their discharge power; so they run empty about together, and the full charge comes closer on the way; what does not fit into it goes to the others. Each keeps at least its part of the cushion, against a peak at full power from the start. The base is no setting: it only orders the charging (no grid charging for it) and keeps every battery able to deliver its power in the evening and above its minimum on days without surplus (they sank below it by their own consumption in November). How many batteries run still follows the losses; within a stage the one furthest behind its target runs first, a battery in an earlier stage replaces a running one at once. When discharging the battery due for its full charge runs last while the others can deliver the power, instead of only while all others are above 50 %: charged towards its full charge in the night, it was discharged first in the evening, so the full charge never came. |
| 2026-12-01 | Two faults of the peak shaving threshold found in a review with a production diagnostics. (1) The worst day is one real day (`PeakProfile.with_worst_day`, `energy_in`): the day with the most energy above the limit over the hours, instead of each hour's worst value of about 10 days added up, which no day ever had; and the block of peaks the threshold has to last for (`first_block`) ends after two hours without a peak above the limit in question (`hours_for(level, limit)`), not above this month's peak, which with a heat pump never ended, so up to 36 hours were added. Together they gave thresholds of 42 % for a limit of 4.7 kW and a "bad day" need that let the charging above the month's peak start. (2) Without charging from the grid the economic limit leaves out limits whose peaks need more than the batteries have and get from the PV surplus of the next 24 hours (`available_pct`; the cushion is not required for it): since energy held back costs nothing without a PV surplus to make room for, the lowest limit won at a threshold of 98.8 % that PV never reaches in December, a limit the batteries could not hold. As with the automatic limit, the limit then rises by itself when more is used than expected. |
| 2026-12-01 | Charging for peak shaving: what does not fit below the month's peak before the first peak of the worst day goes on charging below it until the first peak of the bad day, before anything charges above the month's peak (`staged_peak_charge`); the time between the two was not used, so the month's peak could rise although free room was left. The power peak tile compares the free power with the peak within 10 W: it is found by a search in steps of 5 W and lay beside the peak (2.40 against 2.39 kW), so "No extra cost up to" still showed. |
| 2026-12-01 | Economic limit, three points of the review. The limit in effect stays while its cost is within 2 % of the lowest (`KEEP_COST_SHARE`, `keep_w`): the costs around the best limit are flat (14.66 against 14.67 for 100 W less), and the limit moved between 4.3 and 4.7 kW with the forecasts within a morning, each time with another threshold and charge plan; a raised floor shifts the candidates, then the best one is taken anew. The daily charge losses count the hours of a day without a forecast PV surplus (`deficit_hours`), not all 24: at noon in summer a peak takes nothing from the batteries. The hysteresis of the charging, the kept limit, the cache and the log lines belong to the plan of the control only (`live`): a simulation without a comparison tariff changed them. The parts of what is missing to the threshold moved into `peak_charge.missing_parts` and `charging_active`, so they are tested apart from the coordinator. |
| 2026-12-01 | Price aware control with peak shaving and a power price, two faults of the same kind as in the charging for peak shaving. (1) The price plans (`_grid_charge`, `_price_hold`) take the peak shaving threshold as the floor of the usable energy (rounded up to whole per cent, so the plan is kept while its inputs stay): below it the control releases energy for peaks only (`_cover_deficit`), so a plan from the minimum SoC charged cheap energy for the evening that was then never used for the house. (2) Where the plan keeps the energy for more expensive hours, the batteries still cover the import above this month's peak, in the plan (`hold_limit_w`: such options are left out) and in the control (`_cover_deficit(hold_import_limit_w)`, the budget of the running interval): a few cents per kWh against the power price of a higher peak for the whole month. A replay of a winter day with real prices (heat pump cycling, small reserve) showed what the hard caps cost: without them the plan saved 0.94 € of energy a day but imported 9.4 kW in a quarter hour (17 € of power price once a month); with them it saved about nothing. Whether charging above the month's peak pays over the rest of the month is an economic choice not made yet. |
| 2026-12-01 | With a power price the import limit of the price plan is chosen instead of capped at this month's peak (`grid_charge.choose_import_limit`, in the executor with the plan): the plan below the peak against plans above it in steps of the batteries' power (`RAISE_SHARES` 15, 30, 50, 75 and 100 % of the larger of their grid charge and discharge power, so the steps fit a plug-in battery and a large storage alike, closer together at the low end where the gain changes most; not above the peak shaving limit or the configured import limit); each plan's expected saving per day × the days left × `RAISE_DAY_SHARE` (0.5), less the higher power price; a higher limit must gain `RAISE_MIN_GAIN` (1 €) more. A replay of six November days with real prices gave per month, after the power price: capped 0.38 €, 4 kW 12.46 €, uncapped 4.00 €; on three of the days the spread was too small for any saving, hence the half. A share learned from the own price history would be better than the constant, left for later. No setting for how careful to be: both sides are money, so a preference could only lose some. One switch instead, `price_raise_peak` (on by default; the settings assistant suggests it on for the goal costs and off for the goal grid), for who wants no higher peak whatever it saves. What the model does not know (an agreed connection power) is the existing import limit while charging; the assistant notes at that setting to enter it while it is 0 and SLEMS charges from the grid with a power price (`import_max_unset`). The chosen limit holds for charging and for keeping the energy, in the plan and in the control (`raised_limit_w`: the budget of the interval; the holding of the month's peak by peak shaving steps back while the plan acts). The power peak sensor has `raised_limit_kw` and `raised_gain`, the tile names them, so the import above the peak does not look like a fault. |
| 2026-12-01 | The share of the days left a day's saving counts for is learned from the prices instead of the constant 0.5 (`grid_charge.raise_day_share`, `SlemsCoordinator._raise_day_share`, once per day and price update): per day of the last 28 the gain of a kWh charged in the cheapest sixth of its hours and used in the most expensive sixth, after losses, wear and minimum gain (`day_value`); the share is their mean against today's, at most 1, the constant with fewer than 14 days. With real prices: 0.19 on the exceptional 10 November, around 0.5 on usual November days (10 of 28 days gained nothing), near 1 in July. Capped at 1: a weak day saves little anyway, and counting on better days to come would raise the peak on a guess. The comparison of the limits runs once per quarter hour (`_raise_choice`: until the month's peak, the prices, the days left or the settings change), in between only the plan with the chosen limit is made again, one plan a minute instead of six; the decision holds for the quarter hour anyway. The diagnostics show the share and the choice. The 5 minute statistics of the house consumption are deliberately not in the diagnostics: too personal for a file attached to issues. |
| 2026-12-01 | The decision of the price plans stays for the running quarter hour (`grid_charge.QuarterDecision`: charge power, discharge limit, export, charge cap and the raised import limit of the first plan of the quarter hour; a new one at once with new prices or changed settings). The plan is made again every minute for what is left of the quarter hour: a replay with real prices showed its charge power rising in steps as the time shrank (2.0 → 2.5 kW, then back) and dropping to "keep the energy" for the last three minutes, and between keeping the energy and covering the house it changed several times within a quarter hour, each a start or stop of the batteries (35 changes within quarter hours on that day, 0 with the decision kept; the energy cost was a little lower, 12.59 against 12.68 €). A decision that waits for the next quarter hour loses at most that quarter hour; the plans after it take up what it left. |
| 2026-12-01 | Last full charge after a restart (`CellMonitor`). A battery at 100 % stayed "full charge due": Home Assistant had been restarted while it charged at 83 %, where its cells showed 3.42 V and never less than `TOP_EXIT_CELL_V` (3.40 V) again before they were full, so it never counted as below the top and the full charge was not recorded. Whether it stands at the top is stored now (`at_top`); without that knowledge a battery that is not full at a start counts as below the top; and a top measurement newer than the stored full charge sets it at the restore (a measurement is taken only when full), which also repairs the missed one. The battery due for its full charge is discharged last since today, so the missed record kept a full battery out of the discharge while the others ran empty. |
| 2026-12-02 | Discharging above the threshold of peak shaving spares the batteries at or below their own target (`BatteryDistributor.distribute(spare_reserve=True)`, `_discharge`). On the evening of 2026-12-01 one battery stood at 58 %, two at 23 % just below their targets (25 %); between 2.2 and 3.5 kW the load was shared equally for the lower loss, so the two fell to 18.5 %, below their base, while the first stayed at 40 % when the common threshold was reached. Sharing gains about 14 W at 2.4 kW (default loss model); a battery near its minimum has no power left for a peak (2 of 49 quarter hours above the limit in 8 days needed more than one battery). Now the batteries above their target deliver first (sharing among themselves as before), the others only what those cannot; the grid is not used for the rest, and a little below the own target is accepted, since charging back is triggered by the common threshold and then goes to exactly that battery. Covering peaks (below the threshold) and plants without peak shaving are unchanged. No switch between availability and efficiency: both sides are small. |
| 2026-12-02 | An hour without PV surplus counts for the peaks with the share of the consumption the PV forecast leaves (`peak_shaving.uncovered_share`, in `hours_until_refill` and `deficit_hours`) instead of whole. On 2026-12-02 the forecast for 9 to 10 h was 2055 Wh of PV against 1909 Wh of consumption; a new consumption forecast at 9:00 turned the sign, the whole hour counted with the peaks of the worst day, the threshold rose from 25 to 30 % with the deadline 10:00 and the batteries charged about 750 Wh from the grid half an hour before the PV filled them; at 9:08 and 9:12 it turned back and again, and with it the economic limit (3.4 and 4.0 kW). PV takes more off the peaks above a limit than off the consumption, so the share is on the safe side. Still a step: whether the period counted starts now or when the running surplus ends (25 to 28 % that morning); it has a late deadline and no charge from the grid follows, left as it is. A plan for charging the peak energy of less than `PEAK_CHARGE_MIN_WH` (10 Wh) in total is none: with next to nothing missing it held 1 W in one quarter hour and came and went every few seconds. |
| 2026-12-02 | A record per day of peak shaving with a power price (`peak_history.PeakHistory`, in the main store, 35 days; `peak_history` in the diagnostics): lowest and highest limit, threshold and state of charge, the energy charged from the grid for peaks and delivered for them, the month's peak at the end of the day; the highest quarter hour of the day is read from `grid_quarters`. Raw values only and no display yet: how a day is judged (held, close, missed, why) and a chart follow once the rules of threshold and limit have settled, drawn up with recorded days. Daily values, no course of a day. |
| 2026-12-03 | Charging from the grid for peak shaving has a minimum power (`min_power.deferrable_charge_threshold_w`, applied by the gate of the minimum power also for `Strategy.PEAK_CHARGE`): the power where the battery reaches its typical charge efficiency, in both automatic modes and whatever the prices (the manual value and off as set). That charge takes what the quarter hour leaves below the month's peak; in the night to 2026-12-03 the house lay at that line, 29 % of the charging ran below 60 W (12 W in the morning) where a Venus loses about 40 W. With less room nothing is charged; the plan charges before the deadline as before. A debug line per quarter hour (`peak_history.QuarterTrace`: import, limit, threshold, state of charge, energy charged and discharged, changes of direction, seconds per strategy) showed it: 1425 Wh charged and 1186 Wh discharged in 30 quarter hours with 100 changes of direction, the state of charge lower than before. The loop itself (holding the month's peak takes energy below the threshold, charging ahead refills it up to the line) is still open. |
| 2026-12-03 | Charging ahead of the plan for peak shaving leaves room for the house (`power_peak.interval_limits(recent_import_w=…)`, `RecentImport`): the charge may take what the interval has left over, less what the house would draw if it went back to the mean import without the batteries of the last full interval, up to the limit of peak shaving. In the night to 2026-12-03 the charge took all the room below the month's peak at once whenever the heat pump paused and was discharged again when it ran on: about 320 Wh of 1425 Wh within the same quarter hour, most of 100 changes of direction. Tried on that night, a room of \"the line less the mean of the last quarter hour\" would have charged in one quarter hour only (159 Wh): it does not see a longer pause (defrosting), in which charging is right. Counting with the budget left over, the charge starts some minutes into such a pause. The planned charge before the deadline is unchanged. Open: holding the month's peak with energy below the threshold feeds the charging over several quarter hours. |
| 2026-12-03 | Keeping this month's peak has its own line (`PeakState.hold_limit_w`: `HOLD_MARGIN_SHARE` 3 % below the peak, between 50 W and half of `BUFFER_W`), the charging keeps `limit_w` (200 W below). Both went by `limit_w`: with a peak of 2.39 kW the house lay between 2.2 and 2.39 kW in 18 quarter hours of a night and every one was held down to 2.2 kW (863 Wh, charged back in the next pause) although none of them would have raised the peak; held from close below the peak about 83 Wh were needed. Between the two lines the batteries do neither, the hysteresis that was missing. The margin: a class B meter about 1 %, a meter with current transformers 1 to 2 % (of their rated current), the clocks some seconds at a load step, together 2 to 3 %; no figures found for the difference in practice. The margin is capped at half the buffer so the band stays, which is less than 3 % above a peak of 3.3 kW: the buffer does not grow with the peak yet. Not yet: whether keeping a peak pays at all (the expected energy above the line per day from the profile; the economic limit already rates a limit at the peak far above the best one), to be decided with recorded days. |
| 2026-12-04 | Peak shaving knows the runs of consumers with a daily target (`SlemsCoordinator._due_runs`: due with a latest start, or running; counted at the grid meter). On 2026-12-04 the hot water charge ran for more than an hour at 4.1 kW with a month's peak of 2.39 kW: the threshold had fallen from 38 to 30 % in the half hour before (the block of peaks of the statistics lay behind) and 600 Wh went into the house; every quarter hour of the run was cheap by itself (about 410 Wh, below a quarter of the cushion), so the peak was kept for three quarter hours (1.6 kWh), the fourth could not be kept and the peak rose to 3.26 kW. Now (1) the threshold does not fall while such a run is due (`power_peak.threshold_with_run`: the highest value since it became due, at most what the run needs above the value of now, `run_reserve_wh`; no charge from the grid is asked for beyond what the statistics asked for); (2) while it runs the batteries keep what lasts for the rest of it (`sustainable_hold_w`: this month's peak if the energy above half the cushion covers the run, else the even level, about 2.6 kW that day), which replaces the judging of the single quarter hour; not keeping at all would have given about 4 kW. (3) `PeakState.allowed_w` counts the time left as it is while on or behind the budget (over `MIN_REST_S` only with budget left over): kept quarter hours ended at 2.21 instead of 2.32 kW. Not done: reserving for the run from the grid (about 0.3 kWh of losses a day against about 2 € a month of power price, no gain), starting the run when PV or the batteries can cover it, and whether keeping a peak in the usual consumption pays (it took 1.4 kWh that morning). |
| 2026-12-04 | Price plan with an import limit: in the cheapest block of periods at one price without a forecast PV surplus the plan charges early instead of late (`grid_charge._charge_positions`: the position for `EARLY_CT` turned round within the block; keeping the energy for the rest of that block costs next to nothing instead of the minimum gain, which alone kept the plan charging late: within the block it is no shift), and the control charges with all the batteries take within the limit (`filled_charge_w`, at most what the plan still charges without a break within one period). Below the limit only the limit less the house fits per period; charged at the end of the block, nothing was left to make up for a quarter hour the house drew more in. Replayed with a night tariff (22 to 6 h) and the consumption of two real houses over 7 days, forecast of the day before, limits of 3 and 4 kW, saving against the batteries working as usual: late 1.52 / 3.72 € and 0.53 / 3.09 €; as built 3.48 / 5.04 € and 2.89 / 5.68 € (plan only: 2.66 / 4.86 € and 1.93 / 5.16 €). A buffer below the limit in the plan fell off (0.22 € at 3 kW with 600 W). With a PV surplus in the block it stays late, so the plan sees what the PV delivered before it charges (charging early there, more PV than forecast is fed in). Without an import limit nothing changes; with dynamic prices the periods differ, the price decides. The replay's control is a simplified copy and has no PV. |
| 2026-12-05 | The threshold of peak shaving with charging from the grid covers the largest block of peaks of the next day (`peak_shaving.largest_block`) instead of the next one, and a computed threshold falls only after `THRESHOLD_HOLD` (6 h) without a higher value (`peak_shaving.ThresholdHold`, `SlemsCoordinator._held_threshold`; not while the energy kept that way takes room from the day's PV surplus, `displaced_wh`). On 2026-12-05 the threshold went 38 → 28 → 38 → 31 → 39 → 27 → 34 % within 15 hours: at night each hourly PV forecast moved the share of the noon block (`uncovered_share`), at noon that block lay behind and the next one counted from the evening. Each fall sent the energy above it into the house, each rise charged it back from the grid: 6.4 kWh charged and 4.8 kWh discharged in 22 hours, 71 Wh of it for a peak, about 0.8 kWh of losses a day at a power price of 10 € a month. From the series of computed thresholds of that day: rises and falls of 31 and 28 points as built, 10 and 3 points with both changes. Only the hold would have left the fall at noon and the rise in the evening. The economic calculation does not count these losses (energy held back costs only the room it takes from the PV surplus), so it could not weigh them; the hold is lost at a restart. |
| 2026-12-06 | Four findings of the first days with a steady threshold. (1) The lowest economic limit (`floor_w`, below what is billed already) wins while its cost is within `KEEP_COST_SHARE` of the lowest (`peak_shaving.economic_limit`), before the limit in effect is kept: from the evening of 2026-12-05 to the next noon the limit was 4.5 kW at a month's peak of 4.30 kW, and the candidates from 4.1 to 4.5 kW cost 13.37 / 13.36 / 13.44, so the forecast noise chose whether a new peak was let through; a new peak is a certain cost, the energy held and cycled an estimate. A limit clearly cheaper (4.96 kW at 12.39 against 14.25 on 2026-12-05) still wins. (2) `KEEP_CUSHION_SHARE` 0.5 → 0.25: keeping this month's peak and the run of a consumer may use the batteries down to a quarter of the cushion. On 2026-12-04 keeping ended with about 1 kWh above the minimum and the peak rose to 4.30 kW where 240 Wh more would have kept 3.34 kW; a quarter of the cushion (470 Wh with 7.5 kW) still covers a quarter hour 1.9 kW above the limit, the highest one measured was 0.8 kW above it. (3) Charging for peak shaving ends once less than `PEAK_CHARGE_MIN_WH` is missing (`peak_charge.charging_active`): it stayed active with 2 Wh missing and no plan, and the next few Wh started it at 1.7 kW for 18 s, followed by a discharge of the overshoot; 25 of 94 starts in four days were for less than 20 Wh. (4) The time left of a running consumer counts with at least its full power (`SlemsCoordinator._due_runs`): starting up, the heat pump drew about 1 kW and 2.6 h were left of a run of 45 minutes, which makes the even hold over the run (`power_peak.sustainable_hold_w`) give way earlier than needed. |
| 2026-12-06 | The planned power sensor of a consumer with a daily target wrote a recorder row with all its attributes in every cycle of the control: 1.5 million rows and 2.3 GB in ten days, the largest entity of a database of 9.4 GB. Its attributes `target_latest_start` and `target_window_opens` carried microseconds and follow the forecast of the storage temperature (15:12:43.181731 → 15:12:46.222308 in five minutes). Planned moments in states and attributes have no seconds (`sensor.whole_minute`, also the latest start sensor; rounded down, so an automation starting on it is not late), and the learned grid response times are rounded to 0.1 s. Not seen in the dev system, where the cooling of the storage is not learned. Home Assistant for dev and tests: 2026.12.0. |
| 2026-12-07 | What the threshold of peak shaving covers can be read: `PeakProfile.block` gives the hours of the day of the block of peaks, the energy above the limit, the highest 5 minute mean and, for the worst day, the day it is from. The debug log has a line when it changes, the diagnostics the same without the day: diagnostics are attached to public issues, and a date with the hour and the power of a household's highest consumption says when someone was at home; the debug log stays with the user until they choose to send it. Before, the size of the block had to be computed back from the threshold. |
| 2026-12-07 | The hot water run of a heat pump with a hot water release stands in the consumption forecast where it is expected (`hot_water_history`, `SlemsCoordinator._move_hot_water`). The heat pump model spreads a day's energy by the hourly profile of the last days, so a run of about an hour at 4 kW at another time every day became a flat bump from 11 to 15 h: the chart of the day showed no load of a forced run SLEMS had planned (2.7 kWh forecast for the hour, 4.8 kW in the quarter hour of the run on 2026-12-06), and the bump stayed after the run. From the history of the mode entity and the 5 minute statistics of the power (10 days, at least 3) comes the hot water energy per hour of the day; in the hours up to the deadline it is taken out (never more than the heat pump's forecast), and a run with the energy of a mean day (or what the storage misses now, if more) is put in at the opening of the release, from now on while released without a run, at the latest at the forced start; a run under way counts with what is left of it. The energy moves, the day's total stays. Adding the forced run as for a heating rod would count it twice, which is why heat pumps were left out before. The start is where the runs of three days began (twice within minutes of the release, once only when forced; the middle of the window would be the rarest case). Not reached with nothing planned (surplus only, no window) and after the deadline the forecast is left as it is. The forecast with the moved run is the one the control plans with (projection, price plan, the PV share of an hour in peak shaving). Not changed: the profile of peak shaving still contains the hot water runs. Taking them out would leave a run covered by the cushion only, as the reserve of a due run counts with the energy missing now (a few Wh while the target is reached), and adding the planned run to the other load of the worst day gives about what the profile holds now. |
| 2026-12-07 | The day chart shows the discharging of the batteries as bars below the zero line, planned (light, `SocProjection.planned_discharge_w`: the AC power the projection lets the batteries deliver, `planned_discharge_w` in `day_plan`) and measured (the negative part of the 5 minute means of the battery power, so charging and discharging in one half hour do not cancel out), side by side like the charging above the line. Peak shaving delivers a few hundred Wh in a quarter hour, which the state of charge line shows as about one percentage point; the lower half already shows where the energy comes from that the PV does not cover (grid import), the batteries belong next to it. Whether planned discharging through a summer night is too much in the chart is to be judged with real data. |
| 2026-12-07 | Four energy sensors per battery for the per direction battery of the energy dashboard (Home Assistant 2026.12): charged from the grid / from the PV, discharged into the home / into the grid (`battery_flows`, disabled by default). Computed from the powers of each cycle (charging takes the import first, discharging the export first; equal to "PV serves the house first" without needing the house power) and added up by SLEMS itself, not derived from the counters of the battery: the dashboard takes a battery either in total or per direction, so the two never stand next to each other, the steps back and jumps of the device counters stay out, and batteries without counters work the same way. Splitting the device counter by the computed ratio stays possible as a correction should the sums drift apart by more than a few percent. A transfer between batteries is in none of the four. |
| 2026-12-08 | The hot water run of a heat pump is in the forecast of the day after as well, and the chart of the day shows it per half hour. The run was only placed for the current daily target: in the morning tomorrow still had the flat bump of the hourly profile, in the evening (target done, the current one is tomorrow's) the run. The target of the day after does not exist yet, so its run is a mean one (energy of the profile) ending at the same deadline, expected at the opening of the release (`_move_next_hot_water`; not with the source surplus only or a replacement target, and only as far as the forecast reaches). Chart: consumption forecast and planned load are hourly values drawn at the middle of the hour, so a run from 12:17 rose from 11:30 and fell until 13:30; `target_load_half` holds the run per half hour, `_day_plan` gives `consumption_half_w` / `consumer_half_w` for its hours and the ones next to them. The projection (grid import, state of charge) stays hourly. |
| 2026-12-08 | Day chart: the levels of peak shaving and of grid friendly charging have their value at the right end of the line (below the line of peak shaving, where the import never is; the PV limit of the feed-in cap changes over the day and has none), and the tooltip marks each value with the stroke of its line as the legend does (dashed forecast, solid measured, filled field for bars) instead of a filled field for all. |
| 2026-12-08 | The projection computes an hour with a run whose start is known to the minute in two half hours (`project_soc(fine_load=…)`, `SocProjection.halves`; `_fine_load` from `target_load_half`), each with its own consumption and the same rules; the values of the hour are those of its parts together, all other hours are computed as before. The chart showed the run per half hour in the consumption but the grid import, charging and discharging as hourly means: a run of 40 minutes at 4 kW took 274 W from the batteries in the hourly mean and 1.2 kW in its half hour. Deriving the halves in the dashboard from the hourly values was rejected: with surplus it would have to guess whether the charging or the feed-in gives way (grid friendly charging: the charging; charging everything: the feed-in), the projection knows. The charging of an hour is planned once for both parts (entries per half hour in the surplus list), so two equal halves give the hour (test in six modes). `_day_plan`: `grid_half_w`, `planned_charge_half_w`, `planned_grid_charge_half_w`, `planned_discharge_half_w`, `soc_half_pct`; next to the run the hour's value twice. The PV stays hourly in the projection. |
| 2026-12-08 | The forced run of a power controlled consumer with an energy or state of charge target from the grid is planned below the import limit of peak shaving (`consumer_targets.start_below_limit`, `SlemsCoordinator._room_below_limit`). The latest start counted with the full power: a wallbox with 11 kW at a limit of a few kW was started two hours before the deadline, gave way to the limit (first the batteries covered its full power until they were down, then it was throttled or switched off below its minimum current) and missed the target, which was only said at the deadline. Now the latest start counts hour by hour with the power left below the limit, the run takes only that (`forced_max_w`), and a target that does not fit even from now on is notified at once. Decided against stretching every forced run over the time available: it would charge from the grid before a later surplus or a cheaper window could, and a car charges with more losses at a low current; only the limit is a reason to start earlier. The limit stays the stronger one, as its cost is known and the value of a full car is not; **Charge now** is the way round it. The room is counted without the batteries (they may be empty by then), the warning with their energy of now, so both err on the safe side. Not for on/off consumers (their run above the limit is what the threshold keeps energy for, see 2026-12-04), runtime targets (a throttled run counts the same time) and temperature targets. |
| 2026-12-08 | A forced run of a daily target that has begun stays forced until the target is reached, the deadline has passed or no car is plugged in (`SlemsCoordinator._keep_forced`). The latest start is computed again in every plan with what is still missing and the margin `TIME_FACTOR` (1.2): while the consumer runs it moves later 1.2 times as fast as the clock, so a run that began at the latest start was no longer forced in the next plan, stopped after its minimum runtime and began again after its minimum pause (read from the code; in the dev system a new hour of the forecast moved the latest start of a running run from now to 14 minutes later on 2026-12-08, which ended it the same way). The margin stays for the decision when to begin; a smaller margin would only have made the pauses rarer and left less time before the deadline. The run is done about a sixth earlier than needed, without the starts and stops of wallbox, contactor and car. Not stored: after a restart the latest start decides again. |
| 2026-12-09 | The threshold of peak shaving with charging from the grid counts the running hour with its part of tomorrow as well (`within_a_day`, `hours_until_refill(horizon=…)` of one day). The hours until the refill began with what is left of the running hour, and the same hour of the next day was cut off as a repetition: the energy above the limit of that hour shrank to nothing while it passed and was back in full with the next hour. On 2026-12-09 the energy to keep fell from 1950 to 750 Wh between 12:02 and 12:36, the hour of the worst day's peak, and the computed threshold by 10 points; only the hold of 6 hours (`ThresholdHold`) kept the batteries from discharging that into the house every noon. Both parts of the hour count together now, the second with the PV forecast of tomorrow. |
| 2026-12-09 | The projection stops discharging at the threshold of peak shaving within the hour (`soc_projection._discharge`). It decided by the state of charge at the start of each part: above the threshold the whole deficit of the hour came out of the batteries, down to the minimum. On 2026-12-09 at 19:00, at 34 % with a threshold of 32.4 %, the forecast fell to 22.5 % within the hour and stayed there for the next day, while the control stopped at 32.4 %. Now the batteries cover the whole deficit down to the threshold and for the rest of the time only what lies above the import limit. |
| 2026-12-11 | The cushion of the peak shaving threshold is two thirds of a measuring interval at the full discharge power (`CUSHION_SHARE`), before a whole one. Checked against 17 days of the house consumption of one house (2026-11-24 to 2026-12-10) for limits of 3.5 to 6 kW: what the threshold kept from the worst of the 10 days before was enough on every day even without a cushion; from the worst of only 5 days one day (2026-11-29) needed up to 0.93 kWh more, where the cushion of a quarter hour at 7.5 kW was 1.9 kWh (13 points of the threshold) and is 1.25 kWh now. A cushion from the days before themselves (their largest quarter hour above the limit, or their highest 5 minute mean for a quarter hour) would not have been enough on that day. 17 days do not carry a size, so the record per day (`PeakHistory.judge`, `PeakProfile.day_energies`) now holds for each day that is over the energy above the limit and the most on one of the days before it in the statistics, at the same limit: the surprise the cushion is for, to derive its size from some weeks of them. |
| 2026-12-11 | History tab: a record per day of how every control worked (`control_history`) and what SLEMS saved against the *usual plant*, the same batteries in plain self-consumption. Without batteries was rejected as the comparison (it would credit SLEMS with what any battery does) and is only shown next to it. The saving in energy costs is the sum of the measured parts (price runs, energy kept from curtailment, minus the costs of holding for peaks), not the model of whole days minus the measurement: the hourly model with an ideal battery is off on every day, and that error would add up to more than the controls save. The days without action give its size, shown as the inaccuracy. The usual plant for the power price and the feed-in cap runs per 5 minutes and carries its own state of charge from day to day; started from the measured one it would own the energy SLEMS charged from the grid for peaks. Daily values in a store of their own, read over the websocket: no entity, so nothing is written to the recorder. The thresholds of the judgements are first values. |
| 2026-12-11 | A number close to the value of a goal counts as set as suggested in the settings assistant (`assistant.goal_tolerance`, `Suggestion.tolerance`; the panel compares with it and says "close to the suggestion" in the tooltip of the check mark): within 5 percentage points, other values within a tenth, the minimum state of charge of battery care not below the device's minimum. The values of a goal are a direction, and a value set a little differently on purpose brought a suggestion to correct it. What a rule derives from the plant or an observation (the device's minimum state of charge, a feed-in limit, the PV peak power, a buffer that was too small) keeps no tolerance: there a small difference matters. |
| 2026-12-11 | The battery due for its full charge is spared when discharging only against batteries that may give their energy (`battery_distribution._held_back`), and a battery its BMS stopped gets only what the others cannot deliver. On 2026-12-11 the due battery stood at 48 %, the two others at their targets of 24 % (peak shaving, expected peak 2.65 kW above the limit, more than one battery delivers): the due battery was taken out before the targets were looked at, the two others were then all "at their target" and shared the house as usual, down to 13 %. Empty, both were limited to half the power after their first BMS stop and still counted as able to deliver 1.9 kW: for 17 minutes they got the power, reported it for a second or two without anything reaching the grid meter, and the due battery jumped in with 2.5 kW for two seconds whenever the total rose above 1.9 kW (100 starts). The second stop never came: it needed three polls in a row 30 s after a command, with commands of 2 to 6 s and the reported power counting as delivered. A limited battery is now judged 5 s after a command, its refused polls add up and only three delivering polls in a row reset them. Judging the delivery at the grid meter instead of the battery's own value was rejected: the meter also shows every consumer switching, and a wrong block takes a healthy battery out of peak shaving. Blocking at once at a known stop SoC was rejected too: the BMS stops later under a lower load, the first stage gets that energy out. |
| 2026-12-11 | **Highest state of charge from the grid** is 100 % by default (before 90 %) and the goal "save costs" of the settings assistant suggests 100 %; an installation keeps the value it has (the number restores it). No automatic value and no switch for it: the price plan already charges only what pays (energy left at the refill is worth nothing), so the setting is a cap on top that can only cost. Replayed hour by hour against one house (2026-11-25 to 2026-12-11, forecasts as they were, a dynamic tariff): the saving against the batteries as usual was 13.78 / 16.49 / 17.46 / 18.51 € with a cap of 70 / 80 / 90 / 100 %; with the PV scaled so that it refills the batteries the cap made a few cents either way; the backtest of April to October gave the same saving to the cent for every cap. The forecast errors cost far more than the cap (18.51 instead of 22.90 € with a perfect forecast), and a lower cap got none of that back, so a room derived from the forecast error was dropped as well. What a lower cap does buy is less time at a high state of charge (25 instead of 72 hours at 95 % or more in those 17 days): the goal "battery care" keeps 80 %. |
| 2026-12-11 | With the price aware control the night discharge gives only what the price plan does not need any more at that moment (`plan_night_discharge`, `keep(now)`), before only at the takeover of PV. The plan does not know the night discharge: in the hours it leaves to the batteries the night discharge fed in evenly, also energy the plan counted on for an expensive morning, and the plan charged it from the grid again later in the night (fed in at the credit, bought back at the import price). Read from the code, not seen in operation. The night discharge still does not look at the credit of the hour; with a credit that follows the market price and the price aware control the settings assistant suggests turning it off (`export_market_night`, a tariff rule, so it goes before the goal "grid friendly"). A general warning for the two together was rejected: with a fixed credit and no charging from the grid they fit, one makes room for noon, the other moves the import. |
| 2026-12-12 | Surplus above the feed-in cap goes to the batteries with their whole charge power also where the price plan keeps room for cheaper hours (`charge_cap_w`); their charge counts against that room, the rest of it stays for the surplus below the limit. The allocation lowered the charge power to the room before the feed-in cap took its part, so with negative prices ahead or a credit that follows the market price the surplus above the limit was curtailed although the batteries had space (the SoC projection already counted it as stored). Curtailed energy is worth nothing; the price plan, which values the surplus it does not charge at the credit, does not know the limit. Found by reading the code, not seen in operation. |
| 2026-12-12 | The feed-in cap has a hysteresis like the charging for peak shaving: the export before a peak starts once more than max(100 Wh, 1 % of the capacity) is missing and goes on until less than 10 Wh is missing; a hold of the charging below the limit ends once the spare space is that band above the 50 Wh. The need moves with every forecast and the PV correction of each plan; with 50 Wh between hold and export and an export for any missing Wh (at full power in the last hour before a block), a drift of the need or a state of charge in steps of 1 % (100 Wh on 10 kWh) let the batteries change between charging with the surplus and feeding in. The states are kept for the plan of the control only. Not taken over from peak shaving: keeping the highest need for hours (the need falls during a block by design). Found by reading the code, not measured. |
| 2026-12-12 | The saving of the feed-in cap in the history is net of the battery energy fed in to make room (its losses at the credit and its wear, as holding for peaks), the energy taken counts only from above the limit, and what went over it counts once per cycle (the export above the limit or the surplus nothing takes, the same energy where nothing curtails). Each day keeps the energy above the limit the plan expected in its first hour and the measured one, so the buffer can be sized from some weeks of them as the cushion of peak shaving (827ba6b); only recorded, nothing derived from it yet. Not done: valuing the state of charge at the end of the day against the usual plant on days of the cap, since price runs, grid friendly charging and the night discharge change it as well and the share of the cap cannot be told; the usual plant replays the measured PV, which on a day the cap failed was already curtailed, so the saving can be too low then. |
| 2026-12-12 | With peak shaving the night discharge plans down to its threshold (the morning reserve on top), in the control and in the SoC projection. The control stopped feeding in at the threshold anyway (peak shaving takes over below it), but the plan spread the energy down to the minimum SoC: the power was too high and the threshold was reached before the morning, and the projection fell below the threshold within the hour (at 90 % with a threshold of 60 % to 58 %) and stayed there. Found by reading the code, not seen in operation (the night discharge is rarely used with peak shaving). |
| 2026-12-12 | The feed-in cap plans with the hot water runs of heat pumps where they are expected (`_with_hot_water`), as the other plans; not with the forced runs of other targets (`target_load`), whose worst case from the latest start would put a load at noon that the surplus mostly covers before, hiding surplus above the limit. A local replay of April to August (3 batteries of 5.1 kWh, limit 60 % of 10 kWp, a daily hot water run of 4 kW from 11 to 12 that the hourly profile spread as 1 kW from 11 to 15) curtailed 94.4 kWh with the spread profile, 4.6 kWh with the run where it is (perfect PV forecast; with the forecast of the time and the automatic buffer 20.0 against 18.0 kWh). An upper bound: a run at the same time every day is already in the profile. In the same replay two other differences of plan and control changed nothing (the export before a peak on top of a deficit) or made it worse (planning against the limit less the 100 W margin), so they stay. |
| 2026-12-13 | The settings assistant suggests the automatic grid surplus targets like the other automatic values (`AUTO_SWITCHES`). They were left out while the learned charging target ran far too high with quickly changing loads; since the targets are learned from the filtered grid power that no longer happens. On a sunny day in production with a washing machine running (2026-12-12) the charging target went from 45 to 71 W, the share of control cycles with import while charging fell from 30 % to 1 % within five hours, and the batteries fed in 60 to 100 W on average meanwhile. |
| 2026-12-13 | No `strings.json` in the integration, only the finished files in `translations/` (Marketplace guide for custom integrations; hassfest accepts it, checked with its image of the day). `en.json` was identical to it, so nothing was lost. A test guards that it stays away and that `de.json` holds the same keys as `en.json`; the tests take the English texts from `en.json`. |
| 2026-12-15 | The battery due for its full charge keeps the charge power until another battery is more than 1 point below its base or target (`FULL_CHARGE_HOLD_PCT`), at once only below its minimum state of charge. Its turn ended as soon as one of the others was below its target, and while charging from PV the others stay right at theirs: on 2026-12-15 the whole charge power moved to them and back for 20 to 80 seconds at a time, up to 35 changes of the running batteries in a quarter hour, with the grid off by up to 1.8 kW for seconds each time. The others can be up to 1 point short of their part for peaks meanwhile. |
| 2026-12-15 | The part of the cushion each battery keeps (`charge_targets`) comes from `peak_shaving.cushion_wh` as the threshold does: it still counted a whole measuring interval after the cushion went down to two thirds of one (`CUSHION_SHARE`). The energy of all batteries together was right, only its split differed while a battery is due for its full charge. |
| 2026-12-16 | What a run still due needs above the month's peak (`run_reserve_wh`) is computed with the smoothed load of the house (`power_peak.SmoothedLoad`: mean over 15 minutes, its highest value for another 15), not with that of the moment. On 2026-12-16 at 08:15 a defrosting heat pump raised the threshold from 21.1 to 22.5 %, the batteries charged from the grid for it, the load went, the threshold fell and what was charged went into the house: nine times in 25 minutes, with 22 changes of direction. The cushion and the worst day cover what the mean follows too late. |
| 2026-12-16 | Near the top of the charge a battery released from the 200 W charges with half the power it had reached 3.48 V at (`TopTaper.limit_w`), halved again each time, and with the whole power only 2 points of SoC below the highest one. Released to the whole power it was back at 3.48 V within seconds: ten jumps between 200 and 2500 W in 8 minutes at 98 %, the rest going to another battery and back. Holding the 200 W until then was the simpler way, but batteries with a larger cell delta reach the voltage at 88 to 91 %: more than three hours to full, too long for a winter day. |
| 2026-12-19 | The repair issues for corrected or newer prices and successors of a tariff's templates are fixable: their dialog (`repairs.TariffFlow`) asks per template what to take over and shows the changes before it stores them, with the same choices and texts as *Update to the new prices* when reconfiguring the tariff (`config_flow.update_options`, `describe_changes`), which stays. The way through the settings took five clicks and had to be described in the issue. The issue of a tariff past its end stays without a dialog: its prices are entered by hand. A tariff taken over before a field was added to the tariff items is compared with the missing fields at their defaults (`_all_fields`), so the default of a new field must mean what the items meant without it. |
| 2026-12-19 | Price plan: what keeping energy costs (the minimum gain per kWh the batteries could have delivered in a period) decides in that period only and is left out of the cost to go (`plan_grid_charge`: the stage keeps the cost of the chosen option without it). As a cost of the plan it added up over every period the energy was kept in: the house draws far more from the grid meanwhile than the batteries hold, so 0.8 kWh charged at night for the evening counted the minimum gain for about 20 kWh, and the plan charged only at large price differences (a winter day with 29 ct at night and 38 ct in the evening: nothing at 1 ct minimum gain, although 37.5 ct covers losses, wear and minimum gain). Each period still asks for the minimum gain against what the energy is worth later, and charging counts it once per kWh charged. Replayed quarter by quarter with the real market prices and a dynamic tariff, 15 kWh of batteries, perfect forecast, saving against the batteries working as usual, old → new: 28 winter days 15.45 → 17.87 € at 1 ct and 12.68 → 16.90 € at 2 ct (98 → 127 and 58 → 113 kWh charged from the grid), 21 autumn days 5.02 → 5.19 and 3.33 → 4.92 €, 14 summer days 7.55 → 7.77 and 6.13 → 6.35 €; the decision changes about twice as often in winter (6 → 12 a day at 1 ct), about a tenth to a half more often otherwise. |
| 2026-12-19 | The day projection gets what the price plans let the batteries deliver per hour as a limit of its own (`project_soc(discharge_limits=…)`), in each part of the hour. Passed only as grid load of the hour (its mean), an hour projected in two halves around a run left what the heavier half draws above that mean to the batteries: the energy charged at night for the dearest quarter hours of the afternoon was shown delivered to a run at midday, and the key figures of the simulation counted it at the price of that hour. The grid load of those hours stays for the budget of the battery support. |
| 2026-12-19 | The day projection shows a charge from the grid where the price plan has it: the plan keeps its charging per half hour for the hours it differs within (`GridChargePlan.half_charge_w`, `half_hour_means`), `project_soc(grid_charge_half=…)` projects those hours in two parts like the hours around a run, and the day plan has their halves. As the hour's mean two quarter hours at 5.4 kW were shown as 1.35 kW over two hours, with a state of charge rising slowly and a highest import of 2.84 instead of about 7 kW. Hours the charging for peak shaving falls in keep the mean of both (`_charge_halves`). The highest import of the key figures (`simulation._highest_import_w`, also the planned power with a power price) counts the halves of an hour and `grid_peak_w` of the day plan (`_charge_peak_w`): the import of the quarter hour the plan charges in, the projected mean with the projected charging at the power of that quarter hour, as a power price is billed by the quarter hour. Under the key figures a line says when the simulation ends the day with more or less energy stored than the current settings: the costs of a day do not show what that energy is worth. Its value is not counted into the costs: it is an estimate, and the next day would have to count it the other way round. |
| 2026-12-19 | In active mode the update that reads the batteries takes over what the controller's plan set in the snapshot; the price plans (`price_hold`, `grid_charge`) and `peak_charge_limit_w` were left out of that list. Every 6 s they were empty until the next control cycle: the line of the price plan under the strategy came and went, and the attributes of the strategy sensor changed twice each time. A test compares the list with what `SlemsCoordinator.plan` sets. |
| 2026-12-20 | The price estimate keeps the whole swing of the day profile and continues from the last known prices (`market_prices.estimate_prices`: `ESTIMATE_SHARE` 1, the profile moved by what the last `ESTIMATE_JOIN_SLOTS` = 8 known quarter hours lie above or below it). This replaces the halved swing of 2026-10-03, meant as a safety margin: it raised the estimated night towards the day's mean, and the level came from the last 14 days whatever the prices did since. On 2026-12-20 the known Sunday ended at 30 ct and the estimated Monday began at 40 ct, and the price plan charged the batteries full for it (the Monday before: night estimated 44.4 ct, real 30.6 ct). Over the stored year (AT, import price of a dynamic tariff) the last hour of a day and the first of the next differ by 0.7 ct in the median and by more than 5 ct in 0.8 % of the nights; the estimate had 2.2 ct and 12 %. tools/price_estimate_backtest.py, 350 days, error in ct/kWh of the market price: 3.53 before, 3.08 with the whole swing, 2.67 joined to the last 2 h (1 h 2.64, 4 h 2.84, a day 2.79); the shape error 2.64 → 2.18. Replayed with the price plan over 112 days of five periods (joined to 4 h): 44.39 instead of 43.95 € saved after wear, 4 % less charged from the grid. Charging from the grid only for known prices was tried before and dropped (same saving, the plan computed twice). |
| 2026-12-20 | Overview and simulation, switching between today and tomorrow: the price chart keeps what it shows until the prices of the other day are loaded. It was emptied meanwhile and an empty card is hidden: the page got shorter by its height, and a view scrolled far down jumped. |
| 2026-12-22 | Austrian grid templates 2027 from the final SNE-T-V 2027 (BGBl. II Nr. 381/2026): a household keeps the flat fee with its own working prices (690 ct/month, the metering fee included) until its grid area switches to the monthly power price (SNE-G-V § 6 Abs. 3a as amended by BGBl. II Nr. 372/2026: Carinthia and Klagenfurt 2027-07-01, Salzburg 2027-10-01, the others not in 2027). The switch is a price level of its own starting that day rather than dated items in one level, so the user is told of the new structure; the power price is two `kw_month` items (up to 10 kW, above), at least 2 kW. Customers who already have power metering (single power price in § 5 Abs. 1 lit. aa) get no template, as before. The WiNAP item starts on 2027-10-01; the Salzburg Gebrauchsabgabe keeps its 2026 value, named so in the source, until Salzburg Netz publishes 2027. |
| 2026-12-23 | Charge target per release consumer with temperature sensors (`charge_target`, for a heat pump `hot_water_charge_target`; `consumer_targets.charge_target_c`): the temperature the user's automation heats the storage to, unknown while the release is closed. An automation that set one fixed offset charged a forced run to the target temperature with grid energy, also under the safety net at night; telling the modes apart from attributes (`target_mode`, `target_net_since`) is SLEMS logic copied into each automation. From the surplus the target temperature; for the minimum (*forced*, *window*) the minimum plus the cooling learned from now to the deadline (1 K while not learned), up by 0.5 K and at most the target temperature, since the minimum has to hold at the deadline (`_keep_forced` ends with `missing` ≤ 0 at the deadline) and a storage that stopped right at it would cool below it while a heat pump declines a start for a few kelvin within its hysteresis; under the safety net exactly the minimum, as the net ends once it is reached. The reserve follows the time to the deadline, so the state changes only when it crosses a step of 0.5 K. No switch for the reserve: a few kelvin, bounded by the target temperature. The automation of the hot water guide uses it, keeps the offset while forced (the heat pump decides on its start), starts anyway after 90 minutes of release without a good moment, and handles a restart (goes on forced, otherwise resets an offset left over after a running charge). |
| 2026-12-25 | Switching differential of a release consumer with temperature sensors (`switch_diff_k` in its subentry, `ConsumerConfig.switch_diff_k`; `consumer_targets.charge_starts`, `SlemsCoordinator._await_start`): a heat pump whose automation set the charge target of 40 °C did not start at 34.5 °C, its own control charges only about 6 K below the set temperature. From the surplus SLEMS releases only once the storage is that far below the charge target (`TargetState.awaits_start` with the mode *surplus*: kept off in the allocation, no surplus demand, no surplus window); the automation gets the release edge when a charge can follow, where an early release ran through its triggers in vain and used up the release duration. An open release stays open. Optional per target (`compensate_switch_diff`, switch, off by default): the charge target of a forced run, the release before it and the safety net is at least the lowest temperature since the release opened (`_release_lowest_c`, so it does not climb with a charge under way) plus the differential, at most the target temperature. Off, the consumer's control decides: the forced release stays open, but the forced run is not planned (`forced_load`, `_move_hot_water`) and counts as declined (no notification of a missed target or safety net) while the charge would not start. The attribute `target_start_below_c` of *Planned power* names the temperature on the card. Not learned: it could only be learned from charges that start. |
| 2026-12-25 | Forced run up to the target temperature (`TargetSettings.force_to_target`, switch per consumer with temperature sensors; `TargetState.to_target`): without surplus only the minimum was kept, so in weeks without sun the storage never got a full charge. With the option the missing kelvin of a temperature target count up to the target temperature (from the forecast at the deadline) until it was reached once in the period, with a source beyond the surplus; latest start, release before it, cheaper window, forced load and the charge target (the target temperature) follow from that. Whether the target is met stays with the minimum, so a storage that does not reach the target temperature is not notified; the safety net still heats to the minimum only. With a switching differential the full charge starts from that far below the target temperature, without raising the charge target. |
| 2026-12-26 | The replacement target of *Minimum again within* ends once the period of the daily target begins and its deadline is not later (`TargetProgress.track_net`): a storage that fell below the minimum at 09:50 before an earliest start of 10:30 got "minimum by 21:50" for the whole day, which replaced the daily target with its deadline 15:30 and its forced run up to the target temperature; the charge target stayed at the minimum and the heat pump, 3 K below it, did not start. The check "the deadline of the period comes first" applied only at the moment the replacement target began. Hot water guide: the automation waits for the end of a charge through a defrost and the restart delay after it; with 10 minutes out of hot water mode a defrost of 10:41 minutes reset the offset and ended the charge at 35 °C. |
| 2026-12-27 | No replacement target of *Minimum again within* while the deadline of the daily target lies within the hours set, also before the earliest start (`TargetProgress.track_net`; replaces the end at the beginning of the period of 2026-12-26). A storage that fell below the minimum at 09:36, 54 minutes before the earliest start, got "minimum by 21:35", and the price aware control forced it at once as the cheapest time of those 12 hours: a charge to the minimum, followed by the full charge of the daily target two hours later. The daily target brings the minimum back by its deadline, earlier than the replacement target would have to; until its earliest start the storage stays below the minimum, at most for the hours set. |
| 2026-12-29 | A planned surplus window stays until another one covers clearly more of a run (`plan_surplus_cover(keep=…)`: `SURPLUS_WINDOW_KEEP` 5 % and at least `SURPLUS_WINDOW_KEEP_WH` 100 Wh, as a share alone is a few Wh on a day with little surplus): before it opens it was planned anew every cycle and the best start won by any margin. The PV forecast is corrected with the production of the day each cycle (`pv_correction`), so two starts covered about equally took turns within seconds; the expected hot water run moved with the window, and the peak shaving threshold with it. A window that is no longer possible (bounds, another period) is planned anew. The values are estimates: the debug line of a target names what the window covers of a run and what the best one would, to check them. The cheaper window of a forced run has the same pattern and is held the same way (`_price_window`, `_price_starts`): a chosen start moves only to one cheaper by more than `START_KEEP_CT` 0.5 ct/kWh (absolute, as prices can be near zero) and stays while its gain misses the minimum by less; it also stays while the surplus is nearly enough again (the same 5 % / 100 Wh on the bare threshold "surplus short"). The debug line is also written when a cheaper start changes. The simulation plans with other settings and must not leave its window as the kept one: `simulated_targets` restores `surplus_windows`, and keeps no cheaper start (`real`). |
