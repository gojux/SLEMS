# Dashboard

[Back to the README](../../README.md#dashboard) · [Deutsch](dashboard.de.md)

<!-- toc -->

- [Overview](#overview)
- [Batteries tab](#batteries-tab)
- [Consumers tab](#consumers-tab)
- [History tab](#history-tab)
- [Simulation](#simulation)
- [Settings tab](#settings-tab)
  - [Assistant](#assistant)
- [Using the dashboard](#using-the-dashboard)

<!-- /toc -->

SLEMS adds the entry **SLEMS** to the Home Assistant sidebar.

## Overview

![Forecast chart on a winter day: grid import below the zero line, planned load of the consumers at midday, peak shaving limit](../images/dashboard_forecast_chart_en.png)

- **Energy flow** between grid, PV, house, every battery (with its state of
  charge) and the consumers; the animated dots run in the direction of the
  flow, faster and on a thicker line the higher the power. The SLEMS logo in
  the middle opens a menu: the [bad weather mode](control.md#bad-weather-mode) and the
  **control details** (status, control gain, control interval and averaging
  window, source and update interval of the smart meter, with Modbus its
  round trip, errors and the time on the entity today, and the battery
  response times).
  With a battery that has its own PV (hybrid inverter, balcony solar with a
  battery) you can choose **Summed** or **By device** at the top right; the
  browser remembers the choice. **Summed** shows all PV in one box and the
  battery with the power its inverter takes including its PV. **By device**
  shows every PV system on its own and such a battery the way the energy
  flows: its inverter with the power at its connection (**Output** into the
  house or **Input** from the house), below it its PV and the battery with
  its power on the DC side. What is missing between them are the losses of
  the inverter.
- **Key figures**: status (problems first – smart meter without values,
  battery unreadable or not responding – otherwise the operating mode),
  strategy (a change shows once it lasted 30 seconds; the control switches
  at once), state of charge, feed-in limit, stored energy and capacity,
  forecasts, and the **expected export today**: the export measured since
  midnight plus the export the plan still expects (the blue line of the chart).
- **Forecast chart** (mean power per half hour in kW):
  - **Today** shows PV and consumption forecast (dashed), the measured values so
    far (solid), the expected and the measured feed-in into the grid (blue;
    the expected one from the plan, including night discharge, at most the
    feed-in cap), the expected and the measured grid import (blue, below the
    zero line; only where there is any), the planned battery charging (light
    bars) and the measured
    charging (solid bars), below the zero line the same for the discharging
    (what the batteries deliver next to the grid import), the planned load of the consumers' daily targets
    (pink, dashed; part of the consumption forecast; the forecasts are hourly
    values drawn at the middle of the hour; around the hot water run of a heat
    pump the consumption, this load and what the plan expects from the grid
    and the batteries are per half hour), plus the projected total
    state of charge (dashed) and the measured one (solid) with their scale in %
    on the right.
  - **Limit lines**, each in the colour of the series it limits, greyed and
    with its own dash: the **PV limit of the feed-in cap** (orange grey), the
    **Limit of grid friendly charging** (green grey, today from now on while
    PV is forecast: the batteries charge above it) and the **Peak shaving
    limit** (blue grey, below the zero line); the two levels have their value
    at the right end of the line. While more than one of them is
    active they are all hidden until switched on in the legend; a single one
    is shown. The browser keeps the choice made in the legend. The simulation
    draws the limits with its own settings.
  - Charging from the grid is blue: in the planned charging the part from the
    grid on top of the part from PV. The measured charging is green when it
    came almost only from PV, blue when it came almost only from the grid
    (charged while importing), and striped green and blue when both charged
    at once. The grid part is estimated from 5 minute means and overstated
    while the power fluctuates; below 20 % or below 50 Wh per half hour the
    charging therefore counts as PV.
  - **Tomorrow** shows the forecasts, planned charging and state of charge of
    the next day, continued from today's projection.
  - The projection follows the planning: charging only with the planned
    surplus, deficits covered by the batteries, import peak shaving and night
    discharge if enabled.
  - Hovering (on a phone: tapping, a tap elsewhere closes it) shows the values
    of a half hour, each with the stroke of its line as in the legend (dashed:
    forecast, solid: measured, a filled field: bars); selecting an entry of the legend hides or shows that
    series (the scale follows the series shown; the browser keeps the choice;
    **PV above the limit** of the feed-in cap is hidden until switched on);
    **Show table** switches to a table.
- **Price chart** (only with a [tariff](tariffs.md) whose prices change
  over the day, with market prices or with price aware control), below the
  forecast chart on the same time axis: per quarter hour the price of an
  imported kWh with the current tariff and the feed-in credit (ct/kWh incl.
  VAT, with time windows and dynamic prices, without fixed fees) and the
  market price if market prices are fetched, with its source.

## Batteries tab

![Batteries tab: one card per battery with state of charge, power, set point and cell delta](../images/dashboard_batteries_en.png)

State of charge, stored energy and capacity (kWh), power on the grid side (AC)
with its direction (an idle battery is **Full** or **Empty** when SLEMS
charges or discharges it no further because of its state of charge or its
BMS, otherwise **Idle**), the SLEMS set point, efficiency, state and the **Enabled**
switch of every battery (disabling asks for confirmation), the cell delta with
its balance status, a recommendation for active cell balancing and the phase
of a running one.

## Consumers tab

![Consumers tab: heat pump with its hot water control, heating rod, two wallboxes](../images/dashboard_consumers_en.png)

One card per consumer with the important values: current power, temperature,
**Release planned** (the planned window; otherwise **Time window** with the set time), **Energy needed**
(what is still missing, with a reached target that of the coming period), state
of the daily target and the release; for a wallbox the car. A heat pump shows
its **Status** and today's forecast at the top (with controlled hot water
**Heating today**: without the hot water energy, only with a single heat pump)
and the values of the hot water in the section **Hot water control**. The
settings of the consumers are in the **Settings** tab under **Consumers**; the
card keeps only **Up to** while **Charge now** runs.

The menu (⋮) next to the name, which a consumer's box in the energy flow opens
as well, switches the control, starts or stops **Charge now**, learns the phase
again and opens the **History** and the device page. Its **Details** show the
planned power, the phase, the learned response times for switching on and off
(own sensor and at the meter; switching on includes a start delay of the device,
e.g. a compressor), the whole state and plan of the daily target and the battery
support.

## History tab

How the controls fitted on the last days and what they saved. The comparison
is the *uncontrolled plant*: the same plant with the same batteries, which take
every surplus and cover every import, without price aware control, peak
shaving, feed-in cap, grid friendly charging and morning reserve. Choose the
period at the top: 7, 14 or 30 days or the current month.

**Costs and saving** starts with what SLEMS and the batteries saved together in
the period against a plant without batteries, energy and power price, in large
type: green with a plus, orange with a minus if it cost more. Below it the two
parts: **SLEMS**, the uncontrolled plant against SLEMS, and **Batteries**, what
they save on their own, the uncontrolled plant against the plant without
batteries. If the costs without batteries are not known for every day, it shows
the saving by SLEMS alone. Then the energy costs of the finished days in three
steps: **without batteries**, **uncontrolled** and **with SLEMS**, and the
saving by SLEMS in detail:

- **Saving energy by SLEMS**: the uncontrolled plant against SLEMS,
- **Saving power price** with the month: what peak shaving saved in the power
  price of the month so far, with the month's peak with and without SLEMS (see
  below); where the period holds only a part of it, that part too.

With a protection charge (a battery fell below its minimum state of charge and
was charged back from the grid), a line says how often it happened per battery
and how much energy it took from the grid; the table names it on its day, the
details of the day per battery.

The energy saving by SLEMS is the sum of what the controls did:

- **Price aware control**: the measured saving of every run in which it acted
  (energy held, charged from the grid, fed in from the batteries), with the
  wear and the energy left at its end; it can take up to a day to appear,
- **Feed-in cap**: the energy the uncontrolled plant would have lost above the
  limit, at the feed-in credit, less the losses and the wear of the battery
  energy fed in before a peak to make room for it,
- **Holding for peaks**: the losses and the wear of the energy charged from the
  grid for peak shaving, as costs (charged during a run of the price aware
  control, they are in its saving), and the PV surplus the held energy left no
  room for: exported with full batteries, up to what the batteries held more at
  the start of the day than in the uncontrolled plant, at the import price it
  would have saved less the feed-in credit it earned.

**Model inaccuracy** says how far the runs of the price aware control can be
off: on days without any action the battery model should give the recorded
costs; its mean deviation on those days, for the hours of the runs. Peak
shaving and the feed-in cap hold their strategy for most of a day, so a day
counts as without action as long as they moved less than 0.3 kWh. Without
runs of the price aware control nothing comes from the model, and the tile
says so. With a power price, the highest intervals of
the finished days of the plants are compared month by month. The power price
is billed for the highest import of the month, so only the part of a day's
peak counts that would have been above the month's peak with SLEMS. By that
part the saving of the month is shared out to its days: the further a
prevented peak would have been above it, the more the day gets. The days of a
month add up to its saving. Earlier days can still change, when a later day
brings a higher peak. Days of the month before this record started count with
their measured peak, for all plants alike. In the energy alone,
peak shaving only shows its costs (the energy charged for it from the grid).
The plant without batteries is reckoned per 5 minutes, so import and export
within an hour do not cancel out.

**Saving per day** shows the days as stacked bars by control: above the line
what it saved, below what it cost. The legend lists the controls with an amount
in money that were switched on in the period, also those that saved nothing;
its symbol shows the colour of a gain (plus) and of a loss (minus). Select an entry to hide
it: the numbers above the bars then only hold the visible parts, the rest of
the tab stays as it is, and the next visit shows everything again. **Batteries**
in the legend is the same as switching between **By SLEMS** and **Batteries and
SLEMS**; with all parts of SLEMS hidden you see the batteries alone. The
**Saving** column of the table names energy and power price. **Batteries and SLEMS**
above the chart shows the bars against the plant without batteries instead:
below what the batteries save on their own, above what SLEMS adds. The part
of the batteries moves between days: what is stored today and used tomorrow
saves tomorrow. **Peaks** (with a power price) shows the highest import of
each day: measured, and on top what SLEMS prevented. Hatched green would have
raised the month's peak, dashed had no effect on the bill; the lines are the
month's peak with and without SLEMS.

![History tab, view Peaks: the highest import of each day and what SLEMS prevented, with the month's peak with and without SLEMS](../images/dashboard_history_peaks_en.png)

**Controls per day** has a line per day with a judgement per control; a dash
means the control was off or had nothing to do:

| Column | Judgement |
|---|---|
| **Peak shaving** | *held*: the highest quarter hour stayed below the limit; *tight*: the batteries nearly at their minimum or nearly all of the held energy needed; *held too much*: far more energy held than needed, beyond the cushion that is held for a surprise on purpose, and also far more than the days before let expect (a day that needed little of what was expected is *held* with *quiet day*), or at least 0.3 kWh of PV displaced; *above the limit* / *peak rose*: the limit was exceeded, with the month's peak rising |
| **Price aware control** | the measured saving of the runs that ended on that day; a loss in orange (mostly a forecast that was off). With peak shaving the details name the energy imported during the runs while the batteries stood at its threshold: the plans do not count on the energy below it. They also name PV surplus that was exported with full batteries because energy charged from the grid took its room; this is part of the saving of the runs and does not count as displaced by peak shaving |
| **Feed-in cap** | the saving, with the energy the batteries took above the limit; *above the limit* if energy still went over it |
| **Grid friendly charging** | *full* with the time, or *not full* with the missing energy; grey if the uncontrolled plant would not have got full either |
| **Morning reserve** | *fitted*, *too small* (import until the PV took over) or *too large* (energy left in the batteries) |
| **Daily targets** | reached targets of the consumers SLEMS controlled the whole time (not with their control switched off), with the share of their energy that did not come from the grid |
| **PV forecast** | the day's production against the forecast of the morning |

Select a day to read its details below the table: times, energies and the runs
of the price aware control; for the feed-in cap also the energy above the limit
forecast in the night and measured, which shows over some weeks whether the
buffer fits. A day with an interruption (e.g. a restart of Home
Assistant) says how many hours were observed.

The values of a day appear in the night after it. The record starts with the
version that brought the tab; earlier days only show peak shaving. It holds
daily values only and is kept by SLEMS itself: it adds no entity and nothing to
the recorder database of Home Assistant.

## Simulation

![Simulation: the rest of today with a doubled PV forecast compared with the current settings](../images/dashboard_simulation_en.png)

Try other settings without changing anything. Two views at the top:
**Day plan** (day chart, price chart and key figures of today or tomorrow)
and **Recorded months** (the tariff comparison, with the simulated hardware
if it differs); the settings next to them count for both.

- **What can be changed**: next to the day chart (today from now on or
  tomorrow) grid friendly charging, night discharge, import peak shaving and
  the feed-in cap can be switched on and off; their values appear below each
  switch as in the settings. The batteries (capacity, minimum/maximum state of
  charge, charge and discharge power; the default is the power of the
  batteries without the momentary limits of their state of charge), the
  battery priority (automatic or a fixed state of charge; below it the
  threshold in effect today and tomorrow), the night discharge buffer, the maximum
  grid export while discharging and the PV and consumption forecasts (±%) can
  be changed too. With comparison [tariffs](tariffs.md) the group
  **Tariff** at the top chooses another **Tariff for import** and **Tariff
  for feed-in** (e.g. a dynamic tariff, one with a reduced grid price at noon
  or one with a power price). Everything that uses prices plans with it: the
  price aware control, the runs of the daily targets in the cheapest window
  and import peak shaving with a power price; the price chart then shows
  their prices.
- **Result**: SLEMS calculates the day plans like the real ones, from the
  current state of charge and the current forecasts; the plan with the current
  settings is shown grey dotted for comparison, key figures (feed-in, grid
  import, highest import and feed-in, curtailed energy, state of charge at
  midnight; with a tariff also the import costs, the feed-in credit and both
  together, from the per kWh prices incl. VAT without yearly fees; with a
  power price the highest planned hour and an estimate of the billed power
  and the power price of the month, as the plan works in hours) side by side
  below.
- **Nothing is saved** or used for the control; every visit starts with the
  current settings.
- **Today** is simulated from now on (the values before are measured); in the
  afternoon a note suggests **Tomorrow** for a whole simulated day.
- The daily targets of the consumers are planned anew with the simulated
  settings and tariff (e.g. a run in the cheaper window of another tariff);
  otherwise consumers controlled by SLEMS are not simulated.
- **Automatic battery priority**: today the night consumption computed when PV
  took over this morning applies, changed by the consumption forecast (±%) and
  with the simulated batteries; tomorrow the value the forecasts give now.

**Tariff comparison**: with [tariffs](tariffs.md)
**Recorded months** shows per month of the last year (and the current month
to date) the recorded grid import and feed-in and, per tariff including VAT,
the costs of the import and the credit for the feed-in (less its fees; a
switch shows both summed), below each comparison tariff its difference to the
current one (green better, red worse). The comparison tariffs can be shown or
hidden by selecting their names (remembered in the browser). It is a passive
comparison: the recorded energy priced differently, not what SLEMS would have
done with another tariff (e.g. charging the batteries in cheap hours).
Dynamic tariffs use the stored market prices; energy without a market price
is marked. With batteries a line below the costs of a tariff adds an estimate
of what the [price aware control](tariffs.md) would have
saved: the recorded hourly house consumption and PV are played through a
simple battery model, once as usual and once planned like the price aware
control (with charging from the grid and feeding in from the batteries if
they are switched on). The plan knows consumption and PV exactly, so the
estimate is an upper bound. Tariffs where the control saves nothing (a fixed
price) have no such line.

**Simulated hardware**: when PV, consumption or a battery value (capacity,
minimum/maximum state of charge, charge or discharge power) in the
simulation differs from today, **Hardware** next to the title of the tariff
comparison switches between **Simulated** (chosen then) and **Current**.
With **Simulated** every value of the table is the recorded one plus the
change a battery model calculates for the simulated hardware; the change
stands below it as **hardware …** (green cheaper, red more expensive), for
grid import and feed-in as a number. The differences between the tariffs, the
total and the hidden tariffs work as usual, so the table shows which tariff
fits the other hardware. The line **price control saves …** then comes from
the simulated hardware and price settings (only with **Price aware control**
switched on in the simulation); peak shaving is not estimated for it. Months
without recorded house consumption and PV stay unchanged and are named below
the table. Of the simulation only PV, consumption, the battery values and the
price aware control with its settings count here; all other settings only
change the day plan. While a change of them is calculated (a few seconds), a
turning symbol stands next to **Hardware** and the table shows the last
result dimmed.

![Tariff comparison with simulated hardware: 20 kWh instead of 15.36 kWh of usable capacity and 30 % more PV](../images/dashboard_hardware_en.png)

The recorded hourly house consumption and PV run through the same simple
battery model as the estimate of the price aware control, once with the
current batteries and once with the simulated values; PV and consumption are
scaled by their change in the simulation. Only the difference of both runs
is added to the recorded values, so what the model misses on both sides alike
cancels out. With **Price aware control** switched on in the simulation, both
are also planned like the price aware control with each tariff's hourly
prices and the simulated price settings (charging from the grid, feeding in
from the batteries); its saving is the difference to the usual run of the
simulated hardware. It is an estimate with limits:

- **Hourly values**: peaks within an hour are averaged, so more charge or
  discharge power tends to bring a little more than shown, a larger battery
  a little less.
- **Without grid friendly charging and the feed-in cap**: the batteries take
  every surplus first (as below the battery priority) and the model feeds in
  the rest, so with more PV the feed-in credit comes out too high where a
  feed-in cap would curtail.
- **Price aware control**: its plan knows consumption and PV exactly, so its
  saving is an upper bound; switched off in the simulation it is not included,
  and with a dynamic tariff a larger battery can then bring more than shown.
- **The PV change scales the recorded PV curve**: additional modules facing
  east or west would make the curve wider, not only higher; hours already
  curtailed are scaled too.
- Consumers switched by surplus (e.g. heating rod, wallbox) keep their
  recorded energy; purchase costs and wear of the hardware are not included.

## Settings tab

![Settings tab: search, assistant, navigation of the sections with one entry per battery and consumer, section Operation with the main functions](../images/dashboard_settings_en.png)

All settings, editable directly. The navigation on the left lists the
sections (**Operation**, **Charging from PV**, **Grid connection**,
**Discharging**, **Prices**, **Batteries**, **Consumers**, **Control**); below
**Batteries** each battery has an entry of its own with its settings, while
**Batteries** itself holds what applies to all of them. Below **Consumers**
each consumer with settings has an entry (control, release, daily target,
battery support, role in the feed-in cap, learning); **Consumers** opens the
first one. On phones the sections are shown as buttons above the section; the
batteries or consumers appear in a second row once **Batteries** or
**Consumers** is open. **Operation** also shows the **Main functions** as tiles:
**Grid friendly charging**, **Feed-in cap**, **Night discharge**, **Import
peak shaving** and, with market prices in the tariff, **Price control**, each
on or off with its state now (e.g. the feed-in limit). Selecting a tile opens
its settings.

**Search settings** above the navigation finds settings by their name, their
block or a word of their explanation (e.g. "buffer"): the hits are shown
instead of the section, editable right there and each with the way to its
section. Selecting a section or **Clear search** (or Esc) ends the search.

Below a setting is the value in effect; while a value is learned (switch
**… automatic**), the learned value is shown instead. The info icon beside a
name opens its explanation. **Measured values** in **Control** shows the smart
meter update interval and the battery response time. Settings that have no
effect right now (no tariff, no controllable battery, fewer than two for the
change of batteries) follow at the end under **Currently not usable**: greyed
out, locked and with what they need.

### Assistant

Above the settings, **Assistant** suggests values: **Balanced** from basic
rules, the tariff and what was observed in the recorded months, or with a goal
(**Self-consumption**, **Save costs**, **Grid friendly**, **Battery first**,
**Battery care**) that sets its own values on top. Each suggestion names its
source (basic rule, tariff, goal, observation). A check mark beside a setting
means it matches the suggestion; a number close to the value of a goal counts
as well (within 5 percentage points, other values within a tenth), so a value
you set a little differently on purpose brings no suggestion. Otherwise **Apply** sets the value and **Show
in the simulation** tries it without changing anything; **Show all suggestions
in the simulation** tries them together. Notes name what no setting changes, e.g.
batteries too small for the PV surplus (**Limits of the plant**, with the
simulation of other batteries), or why a goal leaves out a value. The
navigation counts the open suggestions and notes per section. The choice is
kept by the browser; **Off** hides the assistant.

## Using the dashboard

Selecting a value (tile, box in the energy flow except a consumer's, which opens
its menu, row of a card) opens the
Home Assistant dialog of its entity with history and settings.

The dashboard follows the language and the light/dark theme of Home Assistant
and works on phones (with little space the batteries in the energy flow are
shown one below the other).
