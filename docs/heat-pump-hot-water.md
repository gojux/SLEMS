# Charging the hot water of a heat pump from PV surplus

[Deutsch](heat-pump-hot-water.de.md)

This guide shows how a heat pump charges its hot water storage (boiler) from
PV surplus: SLEMS says **when** the charge may start and when it must start at
the latest, an automation of your own picks the moment that suits the heat
pump and starts the charge. The example comes from a real installation (an
air-to-water heat pump with a buffer tank and a hot water offset); entities
and states are named differently on every heat pump, so the guide explains
what matters and you adapt the automation to yours.

## Benefits

- **Hot water from PV instead of the grid.** On its own the heat pump charges
  when the boiler has cooled down or its timer says so, often in the morning
  after the showers. With SLEMS it charges when there is surplus.
- **A better coefficient of performance.** When the sun shines, the air is
  usually warmer as well: an air-source heat pump needs clearly less power
  for the same heat at noon at 12 °C than in the morning at 2 °C.
- **Reliably warm.** If the surplus falls short, SLEMS releases the charge in
  time for the boiler to reach its minimum by the deadline.
- **Fewer starts on the side.** In the transition season the heat pump heats
  in short cycles. If the automation appends the hot water charge to a
  heating cycle, this sometimes saves a start of the compressor, in the
  example installation about one every second day. That is little, but it
  costs nothing.

![Hot water on a day in the transition season](images/hot_water_day_en.svg)

## Release and forced run

With the control **Release** SLEMS does not switch the heat pump itself. It
provides two binary sensors your automation reacts to:

| | **Hot water release** | **Hot water forced run** |
|---|---|---|
| Meaning | The charge **may** start now. | The charge **must** start now. |
| On when | there is enough surplus or SLEMS keeps it open without surplus | the latest start of the daily target is reached |
| The automation | waits for a good moment | starts at once |

Why does the automation wait on a release? A heat pump is not a heating rod:
whether a start suits it right now depends on its state, which SLEMS does not
know. If the compressor is running anyway and the house is warm enough, it
can switch to hot water without a start of its own; if it has just come out
of defrosting or a lockout time, it had better wait. So that the automation
can wait, the **Release duration** keeps the release open for a while, also while the
surplus dips. If no good moment comes up until the latest start, SLEMS turns
on **Hot water forced run** and the automation starts the charge anyway.

## Step 1: the heat pump in SLEMS

**Settings** → **Devices & services** → **SLEMS** → **Add consumer** (or
reconfigure the existing consumer of the heat pump):

- **Type**: **Heat pump**, **Heats a hot water storage**: on.
- **Control**: **Release**.
- **Operating mode**: the sensor that shows what the heat pump is doing
  (often **Status** or **Operating mode**) and, in the next step, the states
  that mean hot water (e.g. `hot_water`, `dhw`). Only in these states its
  power counts as controlled; the heating stays an uncontrolled load.
- **Temperature sensor of the storage**: the boiler's sensor, plus a
  **Second temperature sensor** if the boiler has one at the top and one at
  the bottom.
- **Power when on**: a starting value, e.g. 3,000 W. With **Use learned
  values** SLEMS learns the power in hot water mode.
- **Switching differential** (optional): how far the boiler has to be below
  the set temperature before the heat pump starts a charge, e.g. 6 K. SLEMS
  then releases from the surplus only once it would start. You find the value
  in the heat pump's menu, or measure it: set the offset of step 3 by hand
  and watch from which distance to the boiler it switches to hot water mode.
  See [Switching differential](guide/consumers.md#release-for-an-automation-of-your-own).

See [Consumers](guide/consumers.md) for all settings.

## Step 2: daily target and release

In the SLEMS dashboard in the **Settings** tab under **Consumers** › name of the
heat pump:

![SLEMS: Settings tab, consumer Heat pump with hot water release and hot water daily target](images/heat_pump_hot_water_card_en.png)

**Hot water daily target**

- **Kind**: **Temperature**, e.g. **Minimum temperature** 40 °C, **Target
  temperature** 48 °C.
- **Earliest start**: e.g. 10:30. Before it SLEMS does not charge, not even
  with surplus: in the morning the air is cold and the surplus small.
- **Until**: e.g. 15:30, the deadline for the minimum temperature.
- **Source**: **Surplus + batteries** or **Surplus + batteries + grid**. Only
  with these there is a forced run; with **Surplus only** the boiler stays
  cold on dull days until the heat pump charges by itself.

**What SLEMS learns:** from the boiler temperature and the measured power
in hot water mode SLEMS learns how much electrical energy the heat pump
needs per degree (from 3 charges with a rise of at least 3 K; until then the
card shows "energy still being learned"). As this is measured electrically,
it already includes the coefficient of performance. From it SLEMS works out
how many kWh are missing up to the target temperature. As water draws and
heat losses are not included, it counts at least the mean daily energy of
the last days. With the learned power this gives the duration of the charge:
by it SLEMS places the surplus window, works out the latest start and plans
the charge into the forecast of consumption and batteries.

SLEMS also learns how fast the boiler cools down and plans the forced run
also when it would only fall below the minimum by the deadline. The line **Hot
water plan** shows this, e.g. "without heating at 15:30 approx. 30 °C ·
surplus window 10:30–13:00 · release 12:25–14:55 · forced from 14:55".

**Hot water release**

- **Release duration**: e.g. 150 minutes. The release stays open at least this long, so
  the automation can wait for a good moment.
- **Surplus window**: **By forecast**. From the PV and consumption forecast SLEMS
  places the window in the time the surplus covers the charge best, and
  releases during that time, also while the surplus dips. With **By surplus** SLEMS
  releases as soon as there is enough surplus and keeps the release open for the
  **Release duration**; no window is planned.
- **Before the forced run**: on. The release then also opens by the
  **Release duration** before the latest start: if the automation has not found a good moment by then, it gets
  another chance before the forced run.

**Battery support** sets whether the batteries cover dips of the surplus
during the charge (**Always**), only with what they have to spare
(**Automatic**), or never. See [Battery support](guide/consumers.md#battery-support).

Under **Daily targets** the day chart shows the surplus window (outlined in
orange), the release before the forced run (light) and the forced run
(strong); hover over it for the times:

![SLEMS: day chart with the hot water window](images/heat_pump_hot_water_chart_en.png)

## Step 3: hot water offset instead of the set temperature

The automation does not start the charge through the hot water set
temperature but through an **offset** that many heat pumps have for SG Ready
or their PV function: it raises the set temperature for a while, the heat
pump charges up to it and stops by itself.

Why not the set temperature itself? Some heat pumps store it permanently in
an EEPROM, which takes only a limited number of writes. An automation that
changes it several times a day can wear it out over the years. The offset is
meant to be changed often. Check the manual of your heat pump or integration
whether this applies to yours.

- Set the normal **set temperature** so low that the heat pump charges by
  itself only when SLEMS or Home Assistant fail: it is the fallback. A
  legionella programme of the heat pump is not affected.
- The automation computes the **offset** from the sensor **Hot water charge
  target**: charge target − set temperature. From the surplus the charge
  target is the **Target temperature** (e.g. 48 °C − 15 °C = 33 K), for a
  forced run the **Minimum temperature** plus a reserve (see below). If the
  heat pump measures at another spot than the sensor in SLEMS, allow some
  margin.
- Some heat pumps accept the offset only in a certain operating mode (e.g.
  SG Ready), which may be lost after a power cut. Then the automation had
  better set that mode again each time before the offset.

## Step 4: the automation

With the release on, the automation waits for a moment when the compressor
is running anyway, and on a forced run it starts at once. If no good moment
comes while the release is open, it starts anyway after 90 minutes, so the
surplus is not lost.

```yaml
alias: Charge hot water with the SLEMS release
mode: restart
max_exceeded: silent
triggers:
  # Heating demand met: the buffer is warmer than the flow should be, the
  # compressor would stop soon.
  - trigger: numeric_state
    entity_id: sensor.heat_pump_buffer_temperature
    above: sensor.heat_pump_flow_set_temperature
    for:
      minutes: 1
    id: heating_done
  # The compressor heats steadily again after a pause (e.g. defrosting).
  - trigger: state
    entity_id: sensor.heat_pump_status
    to: heating
    for:
      minutes: 30
    id: heating_stable
  - trigger: state
    entity_id: binary_sensor.heat_pump_hot_water_release
    from: "off"
    to: "on"
    for:
      minutes: 5
    id: release
  # With the release open: the compressor now heats or stands still for long enough.
  - trigger: state
    entity_id: sensor.heat_pump_status
    to: heating
    for:
      hours: 2
    id: heating_long
  - trigger: state
    entity_id: sensor.heat_pump_status
    to: standby
    for:
      hours: 4
    id: standby_long
  # Last chance from the surplus: the release has been open for 90 minutes,
  # no good moment came.
  - trigger: state
    entity_id: binary_sensor.heat_pump_hot_water_release
    to: "on"
    for:
      minutes: 90
    id: release_long
  - trigger: state
    entity_id: binary_sensor.heat_pump_hot_water_forced_run
    to: "on"
    for:
      minutes: 1
    id: forced
  # A restart stops a run; the offset would stay set.
  - trigger: homeassistant
    event: start
    id: restart
conditions:
  - or:
      - condition: trigger
        id: restart
      - and:
          - condition: state
            entity_id: binary_sensor.heat_pump_hot_water_release
            state: "on"
          # Only a forced run interrupts a run under way.
          - or:
              - condition: template
                value_template: "{{ this.attributes.current | default(0) == 0 }}"
              - condition: state
                entity_id: binary_sensor.heat_pump_hot_water_forced_run
                state: "on"
          - or:
              - condition: trigger
                id:
                  - forced
                  - release_long
              - and:
                  - condition: trigger
                    id:
                      - heating_done
                      - heating_stable
                  - condition: state
                    entity_id: sensor.heat_pump_status
                    state: heating
              - and:
                  - condition: trigger
                    id:
                      - release
                      - heating_long
                      - standby_long
                  # A release that is on only briefly does not count.
                  - condition: state
                    entity_id: binary_sensor.heat_pump_hot_water_release
                    state: "on"
                    for:
                      minutes: 5
                  - or:
                      # The compressor has been heating for long, the house is warm.
                      - condition: state
                        entity_id: sensor.heat_pump_status
                        state: heating
                        for:
                          hours: 2
                      # No heating for hours (summer): a start is needed anyway.
                      - condition: state
                        entity_id: sensor.heat_pump_status
                        state: standby
                        for:
                          hours: 4
actions:
  # After a restart wait until the integration of the heat pump has its values.
  - if:
      - condition: trigger
        id: restart
    then:
      - delay:
          minutes: 2
  - variables:
      offset_entity: number.heat_pump_hot_water_offset
      # Set temperature of the heat pump without the offset (the fallback).
      base_c: 15
      # While SLEMS forces, every run is a forced one; after a restart
      # without a forced run only clean up.
      kind: >-
        {%- if is_state('binary_sensor.heat_pump_hot_water_forced_run', 'on') -%}forced
        {%- elif trigger.id != 'restart' -%}{{ trigger.id }}
        {%- else -%}cleanup{%- endif -%}
  - if:
      - condition: template
        value_template: "{{ kind == 'cleanup' }}"
    then:
      - condition: template
        value_template: "{{ states(offset_entity) | float(0) > 0 }}"
      # If the heat pump is charging, let the charge finish.
      - if:
          - condition: state
            entity_id: sensor.heat_pump_status
            state: hot_water
        then:
          - wait_for_trigger:
              - trigger: template
                value_template: "{{ states('sensor.heat_pump_status') not in ['hot_water', 'defrost', 'restart_delay'] }}"
                for:
                  minutes: 10
            timeout: "02:00:00"
      - action: number.set_value
        target:
          entity_id: "{{ offset_entity }}"
        data:
          value: 0
      - stop: Offset reset after the restart
  - variables:
      # Charge target − set temperature, rounded up to the step of the offset,
      # at most its maximum. Charge target unknown: 0, the automation ends.
      offset: >
        {% set step = state_attr(offset_entity, 'step') | float(1) %}
        {% set charge_c = states('sensor.heat_pump_hot_water_charge_target') | float(0) %}
        {% set o = ((charge_c - base_c) / step) | round(0, 'ceil') * step %}
        {{ [o, state_attr(offset_entity, 'max') | float(o)] | min }}
  - condition: template
    value_template: "{{ offset > 0 }}"
  - action: number.set_value
    target:
      entity_id: "{{ offset_entity }}"
    data:
      value: "{{ offset }}"
  - if:
      - condition: template
        value_template: "{{ kind == 'forced' }}"
    then:
      # Keep the offset while SLEMS forces: the heat pump starts as soon as
      # its switching differential allows.
      - wait_template: "{{ is_state('binary_sensor.heat_pump_hot_water_forced_run', 'off') }}"
        timeout: "06:00:00"
    else:
      # If the charge does not start (e.g. the boiler is warm enough), reset at once.
      - wait_template: "{{ is_state('sensor.heat_pump_status', 'hot_water') }}"
        timeout: "00:15:00"
  # While a charge runs: wait for its end, 10 minutes neither in hot water
  # mode nor defrosting or in the delay after it (the heat pump goes on
  # charging after a defrost), at most 2 hours.
  - if:
      - condition: state
        entity_id: sensor.heat_pump_status
        state: hot_water
    then:
      - wait_for_trigger:
          - trigger: template
            value_template: "{{ states('sensor.heat_pump_status') not in ['hot_water', 'defrost', 'restart_delay'] }}"
            for:
              minutes: 10
        timeout: "02:00:00"
  - action: number.set_value
    target:
      entity_id: "{{ offset_entity }}"
    data:
      value: 0
```

**The triggers one by one**

- **heating_done** (buffer above the flow set temperature): the most important
  moment in the transition season. The heating cycle is done, the compressor
  would stop and later start again for the hot water. Instead it goes on
  charging right away. Without a buffer tank, e.g. the return temperature can
  show that the heating cycle ends.
- **heating_stable** (heating for 30 minutes after a pause): the compressor
  runs steadily again, e.g. after defrosting.
- **release** (release on for 5 minutes): if the heat pump has been heating
  for long, the house is warm and switching costs no start. If it has been
  idle for hours (summer, no heating), a start is needed anyway, so the
  charge starts at once. Between two heating cycles of the transition season
  it is idle for a shorter time; there the automation waits for the end of
  the next heating cycle. The 5 minutes bridge a release that is on only
  briefly.
- **heating_long** and **standby_long** (2 hours of heating, 4 hours idle):
  the same two cases when the time is reached only while the release is open,
  e.g. the heat pump has been heating for 1:59 hours when the release opens.
  Without them the charge then waited for the end of the heating cycle or for
  the forced run.
- **release_long** (release on for 90 minutes): none of the moments above
  came, e.g. in the transition season without a heating cycle. So the
  surplus is not lost, the charge starts now anyway. With a release duration
  of 150 minutes an hour is left for the charge.
- **forced** (forced charge): at once, without further conditions. The offset
  stays set while SLEMS forces: if the boiler is less than its switching
  differential below the charge target, the heat pump starts only once it has
  cooled further. It decides itself whether a start is worth a few degrees
  (with **Compensate hot water switching differential** SLEMS raises the
  charge target for that). If another run is waiting, the forced one stops it
  (`mode: restart`), and while SLEMS forces, every run is a forced one. Other
  triggers do not interrupt a run under way: it resets the offset at its end.
- **restart** (Home Assistant starts): a restart stops a run, the offset
  would stay set. If SLEMS is forcing, the automation goes on with the run;
  otherwise it sets an offset left over to 0, with a charge running only
  after its end. Triggers with a duration (`for`) count anew after the
  restart.

**The charge target**: from the surplus the automation charges up to the
**Target temperature**, on a forced run and with the release **Before the
forced run** up to the **Minimum temperature** plus a reserve. The minimum
has to hold **at the deadline**, not only at some point before it; the
reserve is the learned cooling until then. Example: minimum 40 °C, deadline
15:30, the boiler cools by 0.5 K per hour. If the release before the forced
run opens at 12:45, the charge target is 41.5 °C; so the boiler is still at
40 °C at 15:30. Without the reserve it would stop at 40 °C, be below it at
the deadline, and SLEMS would have to force again for one degree. See
[Charge target](guide/consumers.md#release-for-an-automation-of-your-own).

**Adapting it to your heat pump**

- **States**: `heating`, `hot_water` and `standby` are named differently on
  your heat pump. Look up in **Developer tools** → **States** which values
  your status sensor takes, and watch it for a few days: many heat pumps have
  intermediate states such as a lockout time after hot water or defrosting
  before they may heat again. A moment in which the compressor enforces a
  pause is not a good start.
- **Set temperature** (`base_c`): the hot water set temperature of your heat
  pump without the offset. If your integration shows it as an entity, the
  automation can also read it there; some show set temperature + offset
  there, then subtract the current offset.
- **Buffer and flow set temperature**: the names of the sensors depend on the
  integration; some heat pumps also show directly whether the compressor is
  running.
- **Further conditions**: e.g. that the hot water is switched on at the heat
  pump, so the automation does not start in holiday mode.
- **Without heating in summer**, e.g. when a heating rod takes over the
  boiler then: leave out the `standby` condition and the trigger
  `standby_long`. If your heat pump heats less often than every 4 hours in
  the transition season, raise the duration.
- **release_long**: 90 minutes fit a release duration of 150 minutes and a
  charge of about an hour. With another release duration: release duration
  minus the duration of the charge.

## What SLEMS does

- While the release is on but the heat pump does not charge yet, it draws
  nothing: SLEMS gives the surplus to the batteries meanwhile. With **Surplus
  only** the release closes as soon as the surplus no longer suffices; so waiting
  without interruption needs a source beyond the surplus.
- The power of the heat pump counts as controlled only in hot water mode;
  during that time SLEMS learns its power, so it follows the coefficient of
  performance.
- Once the boiler reaches the target temperature, the release closes for the
  rest of the day. If it falls below the minimum (e.g. after the showers),
  the target is open again.
- If the release closes while the heat pump is still charging, the
  automation does not need to stop the charge: SLEMS sees that the heat pump
  runs on by itself and plans it as a load until the charge ends.

## Troubleshooting

- **The release is on, but the charge does not start**: do the states in the
  conditions match your status sensor? The trace of the automation
  (**Settings** → **Automations & scenes** → automation → **Traces**) shows
  which condition stopped it.
- **The offset is set, but the heat pump does not charge**: is the boiler
  already warmer than set temperature + offset, or less than its switching
  differential below it? Enter the **Switching differential** in the
  consumer's configuration, then SLEMS releases only once it would start;
  with **Compensate hot water switching differential** a forced run starts
  reliably too. Does the offset need a certain operating mode that was lost
  after a power cut?
- **The automation sets no offset**: is **Hot water charge target** unknown?
  The charge target exists only with a daily target **Temperature** and while
  the release is open.
- **The charge is forced almost every day**: the release duration is too short for your
  conditions, or the earliest start is too late. A longer **Release duration** or
  **Surplus window** **By forecast** gives the automation more time.
- **Right after the end a second charge starts**: the offset is still set; it
  has to go back to 0 after the charge.
