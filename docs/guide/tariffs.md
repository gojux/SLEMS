# Tariffs and prices

[Back to the README](../../README.md#tariffs-and-prices) · [Deutsch](tariffs.de.md)

<!-- toc -->

- [Entering a tariff](#entering-a-tariff)
- [Import and export as YAML](#import-and-export-as-yaml)
- [Templates](#templates)
  - [Own templates](#own-templates)
  - [Switzerland](#switzerland)
  - [Austria](#austria)
  - [Dynamic tariff (Austria and Germany)](#dynamic-tariff-austria-and-germany)
  - [Germany](#germany)
- [Where the energy comes from](#where-the-energy-comes-from)
- [Power price](#power-price)
- [Dynamic tariffs and market prices](#dynamic-tariffs-and-market-prices)
- [Price aware control](#price-aware-control)
  - [Estimated prices](#estimated-prices)
  - [Charge batteries from the grid](#charge-batteries-from-the-grid)
  - [Surplus hours and negative prices](#surplus-hours-and-negative-prices)
  - [Feed in from the batteries](#feed-in-from-the-batteries)
  - [Measured saving](#measured-saving)
- [Costs in the energy dashboard](#costs-in-the-energy-dashboard)
  - [Keeping the cost history](#keeping-the-cost-history)

<!-- /toc -->

## Entering a tariff

With **Add tariff** on the SLEMS integration page you enter your electricity
tariff the way your bill shows it; the values stay in your Home Assistant.
Prices are in the currency set in Home Assistant under **Settings → System →
General** (hundredths per kWh, e.g. ct or Rp., and whole amounts per year);
market prices come in euro.

1. Name, role (**Current tariff** or **Comparison tariff**) and VAT: for the
   consumption bill, for the feed-in energy (often 0 % for private PV) and for
   the other feed-in items. Separate contracts for import and feed-in: add
   both as **Current tariff**, they count together as one. A comparison tariff
   with items for only one side (e.g. a dynamic supply tariff) takes the other
   side from the current tariffs, so the comparison always shows total costs.
2. The lines of the bill one by one: name, side (**Consumption** or
   **Feed-in**), group (**Energy**, **Grid**, **Levies**) and the net price (without
   VAT; SLEMS adds the VAT of step 1) in ct/kWh or €/year (charged per day; a
   discount is negative). If the bill only shows gross prices, enter those and
   set the VAT to 0 %. Optionally only in some
   months, on some weekdays or in a time window of the day, e.g. a cheaper
   grid price at noon in summer: a line with a window replaces the line of the
   same name in its window. A price change is the same line again with
   **Valid from**. On the feed-in side the energy price is your credit.
3. **Check against a bill**: enter its period and amounts; SLEMS computes the
   period with the tariff and your recorded grid import and export and shows
   both amounts and the deviation, per side and group.

## Import and export as YAML

Instead of entering the lines, **Add tariff →
Paste YAML** takes a tariff file (format `slems-tariff` with a version
number; prices net, plus optional supplier, validity from/to and source).
**Export as YAML** in the menu of the lines shows a tariff as such a file, e.g.
to save it or to use it in another SLEMS. An AI can turn a bill into such a
file: [prompt and instructions](../tariff-prompt.md). A file of a newer
format version is refused with a hint to update SLEMS; older versions are
converted.

## Templates

**Add tariff → From templates** offers tariffs with public list
prices, per country and part of the bill: the energy of a supplier, the grid
fees of a grid area, the levies. First choose the energy tariff; the grid
tariff usually combined with it (households) and the levies of the country
are then preselected, each with the prices in effect today, and SLEMS
combines them into one tariff (then compare it with a bill). The result is
an ordinary tariff you can edit; later changes of a template do not touch
it. Options of a price sheet (e.g. an upgrade to certified green electricity,
a bonus for an online bill, the metering of the feed-in direction) are chosen
in an extra step. A feed-in tariff of its own is a template of its own, added
as a separate current tariff (SLEMS counts all current tariffs as one
contract).

A tariff from templates remembers its templates: when an update of SLEMS (or an own
template) brings newer prices or a successor tariff, a repair issue tells
you, as it does when a current tariff is past its end. Selecting the issue or
**Update to the new prices** in the menu of the lines takes them over after an
overview of the changes (with several successors you
choose one, or none): the current lines end the day before, the new ones
apply from then on, the old prices stay for the past and own lines stay as
they are. A corrected template (e.g. a misplaced decimal point, same dates)
is offered the same way: the values are corrected in place, also for the
past, lines you changed yourself stay. **Reset to the template values** undoes
your own changes of the template lines.

### Own templates

YAML files in the folder `slems_tariff_templates` of your Home
Assistant configuration. Suggest a template for everyone as an
[issue](https://github.com/gojux/SLEMS/issues/new?template=tariff_template.yml) with the source of the prices.

### Switzerland

**Add tariff → From ElCom** queries the open data of
ElCom (ld.admin.ch) for the tariff of your municipality and consumption
category (energy, grid and levies, excluding VAT, as the mean of the
category; high and low tariff times are averaged); the next year, published
in September, is offered as new prices, in the background only with
**Fetch market prices** switched on.

### Austria

23 supply tariffs and 2 PV feed-in tariffs of 11 suppliers (Burgenland
Energie, Energie AG Oberösterreich, Energie Steiermark, EVN, IKB, illwerke
vkw, Kelag, LINZ AG, Salzburg AG, TIWAG, Wien Energie).

The grid fees of every grid area (network level 7, from the grid fee
ordinance, with the reduced price from April to September 10–16 h and,
from October 2027, from October to March 23–5 h) and the federal levies.
In 2026 the metering fee is entered at its legal maximum (your grid operator
may charge less); from 2027 it is part of the grid fee. In 2027 a household
pays a flat fee per month, in Carinthia and Klagenfurt from July and in
Salzburg from October the power price in two tiers instead (up to 10 kW and
above, at least 2 kW). Municipal levies (e.g. the Gebrauchsabgabe in Vienna)
are not included.

### Dynamic tariff (Austria and Germany)

A general template **Dynamic tariff** (energy at the day-ahead price per quarter hour);
enter the markup and the monthly fee of your contract afterwards in its
lines, as suppliers of dynamic tariffs mostly publish them only per postcode.

### Germany

The federal levies
(electricity tax, surcharges and the concession levy by the size of the
municipality, at its legal maximum), the grid fees of the largest grid
operators (Westnetz, Bayernwerk, E.DIS, Avacon, Netze BW, Schleswig-Holstein
Netz, Stromnetz Berlin, Hamburger Energienetze, EWE NETZ, N-ERGIE Netz, SWM
Infrastruktur, RheinNetz, enercity Netz, Thüringer Energienetze, Netze ODR,
LEW Verteilnetz, Westfalen Weser Netz, Syna, Mainnetz; also with § 14a module 1 and
module 1 + 3 with time variable prices for controllable devices; metering as
an option at its legal maximum by meter type and consumption) and
the EEG feed-in credit of PV plants up
to 10 kWp per commissioning period; for plants commissioned since 25 February
2025 the credit is 0 while the day-ahead price is negative (**Fetch market
prices** needed). A line can have **Zero at negative market prices** for this.

A line may also be a **percent of the group** (e.g. a municipal levy of 7 % on
the energy).

## Where the energy comes from

SLEMS records grid import and feed-in per
quarter hour itself from every grid value (kept for 400 days), so import and
feed-in within an hour do not cancel out and dynamic prices apply per quarter
hour. For exact totals choose the energy counters of your smart meter
(**Grid import energy (counter)** / **Grid export energy (counter)**) in the SLEMS
options: the recorded quarter hours are then scaled to the counter of each
hour. Hours before the recording use the counters, without counters the
hourly mean of the grid power (less exact).

## Power price

A line with **€ per kW and month (peak power)**
charges the peak import of each calendar month, as the Austrian grid tariffs
do once their grid area has switched (in 2027 Carinthia, Klagenfurt and
Salzburg): the mean power of the highest quarter hour (or hour) of the
month, or the mean of several highest ones, at least **Power billed at
least** (e.g. 2 kW) and rounded up to **Rounded up to** if the tariff does
so. **Charged from** / **Charged up to** split it into tiers with their own
price, e.g. a second line with the higher price above 10 kW. The peak comes
from the recorded quarter hours; hours before the recording only have their
hourly mean, which is lower than their highest quarter hour, so the
comparison marks months in which such an hour could hide a quarter hour
above the billed power (its mean × 4 is above it). How SLEMS keeps the peak low: see
[Import peak shaving and power price](control.md#import-peak-shaving-and-power-price).

## Dynamic tariffs and market prices

A line can also follow the day-ahead
market: **Spot price (quarter-hourly)** or **Monthly market price**, each as market price
+ share in % of its amount + price in ct/kWh, e.g. "spot + 5 % + 1.2 ct" or
"monthly market price − 0.5 ct" for the feed-in; a markup in % stays a markup
at negative market prices. **Market price at most** caps the market price
before the markups (e.g. 60 ct/kWh net at Salzburg AG FlexSpot). Published monthly market
prices can be entered per month (e.g. "2026-08: 7.1"); months without a value
use the mean of the spot prices weighted by your feed-in. If the price
follows an official monthly value, choose it as the line's **Monthly value**
(Austria: the reference market value for PV, wind or hydro published by
E-Control according to § 13 EAG); SLEMS then fetches it with the market
prices, the weighted mean stands in until it is published.

SLEMS only fetches market prices from the internet once you switch on
**Fetch market prices** (off by default). **Price source** selects where from:
APG (Austria), SMARD of the Bundesnetzagentur (Germany/Luxembourg) or
Energy-Charts of Fraunhofer ISE (Austria, Germany/Luxembourg and Switzerland);
the default follows the country set in Home Assistant. SLEMS then loads the
last 12 months once, stores them locally and fetches the next day after the
day-ahead auction (from 13:00). The sensor **Market price** shows the price of
the current quarter hour in ct/kWh without fees and VAT, with the source as
attribution.

Swiss prices are in euro like all exchange prices. At the moment SLEMS only
supports market prices in euro: with another currency set in Home Assistant,
the tariff comparison and **Check against a bill** leave out tariffs that
follow the market price, and a repair issue says so if the current tariff is
one of them.

## Price aware control

![Price aware control](../images/price_control_en.svg)

In the example the house has a small PV system (2 kWp) and a large battery
(20 kWh), a dynamic tariff and a feed-in credit that follows the day-ahead
price; **Charge batteries from the grid** and **Feed in from the batteries**
are on. Without price aware control the battery only covers the house's
consumption and the grid stays at zero. With it, it supplies the house at
night as usual, feeds in at the morning price peak, charges from the grid at
midday when electricity is cheapest and then with the sun. In the evening it
supplies the house and feeds in a little at the price peak; afterwards it is
still about half full for the next morning.

**Price aware control** (switch, off by default; needs a tariff): if the
stored energy does not last for every hour until PV refills the batteries
(a day whose forecast PV surplus fills them from the minimum to the maximum
state of charge; a little surplus on a dull day does not count), they cover the hours with the highest import price of the current tariff and
keep their energy in hours that are cheaper by at least the **minimum gain**
(default 2 ct/kWh); there the house draws from the grid. The grid import
stays the same, it only moves to cheaper hours – no charging from the grid
and no feed-in from the batteries. Any time dependent price counts: market
prices or time windows of a fixed tariff. Import peak shaving still applies.
The strategy shows **Price hold** with the hours concerned, the day chart and
the simulation include it. The price plans work in quarter hours (market
prices change every quarter hour): the hourly consumption forecast is spread
evenly over its quarters, PV comes from the forecast; the day chart shows
their hourly means. Daily targets with the source **Surplus + batteries + grid**: if the
forecast surplus is short for them anyway, the forced run starts in the
window with the lowest cost before the deadline (cheaper by at least the
minimum gain per kWh than at the latest start); the consumer card shows
**from … in the cheapest window**. The cost per quarter hour: what the
forecast surplus covers counts at the feed-in credit, the rest at the import
price. For an on/off consumer whose power clearly depends on the outdoor
temperature (e.g. the hot water charge of an air source heat pump) its
learned power at the forecast temperature of the hour counts: a warm
afternoon can so beat a cold morning with cheaper electricity.

### Estimated prices

The day-ahead prices of the next day are published
around 13:00. For the quarter hours after the last known price the price aware
control plans with estimates: per time of day the median of the last 14 days
of the same kind (working day, or weekend and public holiday of the bidding
zone; in Switzerland the days off in at least half of the cantons), moved as
a whole so that it continues from the last two known hours: the level of the
prices changes from week to week, a step at midnight is rare. So the night and a cloudy next day are planned
before the real prices are known; a new plan follows as soon as they are.
Only known negative prices start the plan for negative prices. The price
chart shows the estimates faint.

### Charge batteries from the grid

**Charge batteries from the grid** (switch, off by default; only with price
aware control): SLEMS plans until PV refills the batteries (as above; at most
until the last known price, after it with the estimated ones) which hours the
batteries cover, which they hold and in which they charge from the grid. A
smaller PV surplus before is part of the plan: the batteries take it, and
only what is still missing for the expensive hours is charged from the grid
(e.g. at a cheap noon before an expensive evening after a dull day). A charge must pay after the
charge and discharge losses, the [wear costs](batteries.md#battery-wear-costs) and the
minimum gain; of equal plans the later charge wins, as home storage ages
mostly with time at a high state of charge. Limits: **Highest state of charge
from the grid** (default 100 %; lower to keep the batteries at a high state
of charge less often, at the cost of some saving on days without much PV), the charge power of the batteries, **Highest
grid import while charging from the grid**, the import limit of peak shaving and the space the
feed-in cap needs when PV takes over. Your own PV surplus is taken first. The plan includes the price hold; the strategy shows **Grid charging** with the energy, the
start and the expected saving, the day chart the planned charging.

### Surplus hours and negative prices

With price aware control and a
feed-in credit that follows the market price per hour, or a negative import
price or credit within the known prices, the plan also covers the surplus
hours, without any further switch: the batteries keep room for the PV surplus
of the hours with a lower or negative credit (they take only part of the
surplus before and feed in the rest at the higher credit; strategy **Room for
cheaper hours**; a surplus above the **Feed-in cap** they take in any case).
With **Charge batteries from the grid** they also charge
from the grid when the import price including all fees is negative. Your own
PV surplus is taken first. **Highest grid import while charging from the
grid** (sum of all phases, 0 = no limit, e.g. for the agreed connection power;
it does not protect a single phase or the main fuse) and the import limit of
peak shaving cap the import. With a power price SLEMS chooses how far the
import may go: below this month's peak it costs no power price, above it the
cheap energy saves money every day but the higher peak costs the power price
of the month once. With **Raise the month's peak for cheap energy** (on by
default, shown only with a power price; off: never above this month's peak)
SLEMS compares the plan below this month's peak with five plans above it, in
steps of what the batteries can add to the import (15, 30, 50, 75 and 100 %
of their power, so they fit small and large plants): the expected saving per
day counts for a share of the days left in the month, less the higher power
price. The share is learned from the import prices of the last 28 days: what
a day gains on average against what today gains, at most all of the days, so
an unusually good day counts for little (half of the days while fewer than 14
days of prices are there). A higher limit must gain at least 1 €
more. Once the import went up to it, that is the month's peak, and importing
up to it costs nothing more. Towards the end of the month it pays less and
less. The tile **Peak power this month** names the limit and the expected
gain. An agreed connection power is not in the tariff: enter it as **Highest
grid import while charging from the grid**, the limit never goes above it
(the settings assistant reminds you while it is 0). The same limit holds where the batteries keep their energy for more
expensive hours: they still cover what the house draws above it. With an import
limit (a power price or **Highest grid import while charging from the
grid**) the plan charges early instead of late in a cheapest block at one
price without PV surplus, e.g. the low tariff of the night, and while
charging the batteries take what fits below the limit: below it only the
limit less the house fits per quarter hour, and at the end of the block
nothing could be made up for. With a PV surplus in the block it stays late.
With **Import peak
shaving** the plans only count on the energy above its state of charge
threshold: below it the batteries cover peaks only. The plan then reaches the last known price (at
most 36 hours) and is computed in the background; until it is ready, the
previous one applies. What the plan decides for the batteries (charge, keep
the energy, feed in) stays for the running quarter hour, so they do not start
and stop while the plan is made again every minute; new prices or changed
settings count at once.

### Feed in from the batteries

**Feed in from the batteries** (switch, off by default; only with price
aware control): the same plan may feed in from the batteries beyond the
house's need when the credit of the hour is higher than what the energy is
worth later plus the minimum gain and the wear costs of the batteries (the
energy is mostly charged again later, an extra cycle) – accepting grid import
later. Not below
the morning reserve, at most the maximum grid export while discharging and
the feed-in cap. This only pays with a feed-in credit that follows the market
price per hour; with a fixed or monthly credit the strategy says the option
has no effect. Check your contract and any subsidy first: some do not allow
feeding in energy that was charged from the grid. With the switch on, the
estimate in the [tariff comparison](dashboard.md#simulation) feeds in too:
at the hourly credit of each tariff, at most the maximum grid export while
discharging and the feed-in cap, without the morning reserve (the estimate
knows the morning exactly).

### Measured saving

The sensor **Saving price control** adds up per month what
the price aware control saved: after every night (or other run until PV takes
over) in which it held, charged or fed in, SLEMS compares the recorded costs
with the same hours played *as usual* through the battery model, starting from
the measured state of charge. Both include the wear of the batteries. If more
or less energy is left in them at the end than as usual, SLEMS follows what it
is worth over the next hours, so the value can take up to a day to appear.
Nights without such an action count nothing.
The tariff comparison shows the value next to the estimate.

## Costs in the energy dashboard

SLEMS offers four sensors for the costs in the energy dashboard of Home
Assistant, computed with your current tariff. They are disabled by default,
and SLEMS only computes them once you enable them. In the energy dashboard
you choose one of two ways per energy counter:

- **Import price** and **Feed-in price** for **Use an entity with current
  price** (feed-in: **Use an entity with current rate**): what a kWh costs or
  earns in the current quarter hour, including VAT. Home Assistant multiplies
  the price by the energy itself. Yearly items such as a base price and the
  [power price](#power-price) are not part of it.
- **Import costs** and **Feed-in compensation** for **Use an entity tracking
  the total costs** (feed-in: **Use an entity tracking the total amount of
  money received**): running totals of the whole tariff. The energy is priced
  per quarter hour. Fixed costs are added by the time passed: yearly items,
  and the power price of the minimum power spread over the month. The power
  price above the minimum is added in full as soon as the billed peak of the
  month rises. The feed-in compensation is the credit minus the costs of the
  feed-in.

For the two totals:

- They price the energy of the counters chosen in the SLEMS options (**Grid
  import energy (counter)** / **Grid export energy (counter)**). Choose the
  counters the energy dashboard uses, so energy and money come from the same
  source. Without a counter the sensor stays unavailable and a repair issue
  says so.
- They count from the moment you enable them, not backwards, and add nothing
  while they are disabled: enabled in the middle of a month, they hold the
  fixed costs of the rest of the month only, and of the power price only what
  the peak rises by from then on. Energy and fixed costs of a time Home
  Assistant did not run are added afterwards.
- SLEMS measures the peak power itself, so it can differ a little from the
  meter of your grid operator.
- A monthly market price that is not known yet counts with the mean of the
  month so far. Energy without a market price waits for it for up to two
  days; after that it is left out and shown in the attribute `unpriced_kwh`.

### Keeping the cost history

If the energy dashboard computed the costs itself so far (with a fixed price
or a price entity), Home Assistant kept them in statistics of its own:
`sensor.<import counter>_cost` and `sensor.<export counter>_compensation`. The
totals of SLEMS start at zero, so after the switch the dashboard would show no
costs for the time before. [HA Merge Sensor
History](https://github.com/mayerwin/HA-Merge-Sensor-History) carries that
history over to the SLEMS sensors:

1. Enable **Import costs** and **Feed-in compensation** and choose them in the
   energy dashboard (**Use an entity tracking the total costs** / **Use an
   entity tracking the total amount of money received**).
2. Wait for the next full hour, so each sensor has its first value in the
   long-term statistics.
3. Make a full backup of Home Assistant; the tool writes directly into the
   database.
4. Merge `sensor.<import counter>_cost` into **Import costs** and
   `sensor.<export counter>_compensation` into **Feed-in compensation**, with
   the default options. Look at the preview before you start. If an old
   entity is not offered, choose **Show deleted/disabled entities**.
5. Check the result with a statistics graph card of the SLEMS sensor (`stat_types:
   change`, `period: day`): the days before the switch show the old daily
   costs, the days after it those of SLEMS, with no jump in between.

The statistics, which the energy dashboard uses, fit together at the switch.
Only the state history of the SLEMS sensor looks unusual for the days carried
over: it shows the resets to zero of the old sensor and a small step at the
switch.
