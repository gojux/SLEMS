/*
 * SLEMS sidebar panel.
 *
 * Plain custom element without build step. Home Assistant sets `hass`,
 * `panel` (with `panel.config` from panel.py), `narrow` and `route`.
 * Entities are found through the entity registry (`hass.entities`) by
 * platform "slems", their translation key and device, so renaming entities
 * does not break the panel.
 *
 * DOM sections are only replaced when their markup changed, so hover state
 * and inputs survive the frequent `hass` updates.
 */

const DOMAIN = "slems";
const STATS_REFRESH_MS = 5 * 60 * 1000;

// Categorical slots, validated for adjacent CVD separation in both modes.
const COLORS = {
  light: {
    pv: "#eda100",
    battery: "#1baf7a",
    grid: "#2a78d6",
    consumer: "#e87ba4",
    house: "#4a3aa7",
    grid_line: "#e1e0d9",
    axis: "#c3c2b7",
    muted: "#898781",
  },
  dark: {
    pv: "#c98500",
    battery: "#199e70",
    grid: "#3987e5",
    consumer: "#d55181",
    house: "#9085e9",
    grid_line: "#2c2c2a",
    axis: "#383835",
    muted: "#898781",
  },
};

// Days of a forecast comparison before its accuracy is shown.
const MIN_ACCURACY_DAYS = 7;
// States of the sensor profile_trial in which SLEMS does not control the battery yet.
const TRIAL_STATES = ["waiting", "running", "unclear", "failed"];

const STRINGS = {
  en: {
    // Name of the history tab ("history" is the link to Home Assistant's history of a consumer).
    historyTab: "History",
    hist: {
      intro:
        "How the controls fitted on the last days and what they saved against the uncontrolled plant: the same plant whose batteries take every surplus and cover every import, without the other controls of SLEMS.",
      periods: { 7: "7 days", 14: "14 days", 30: "30 days", month: "This month" },
      savingTitle: "Costs and saving",
      daysNote: "Finished days: {days}, from {first}",
      noBatteryCost: "Energy costs without batteries",
      usualCost: "Energy costs uncontrolled",
      cost: "Energy costs with SLEMS",
      saving: "Saving energy by SLEMS",
      heroLabel: "Saving by SLEMS {period}",
      heroPeriods: { 7: "in the last 7 days", 14: "in the last 14 days", 30: "in the last 30 days", month: "this month" },
      heroBoth: "Saving by SLEMS and the batteries {period}",
      heroAgainst: "Against a plant without batteries",
      legendPower: "Power price",
      legendPowerPeak: "Peak shaving (power price)",
      hiddenNote: "Hidden: {names}. The numbers only hold the visible parts.",
      legendBattery: "Batteries",
      views: { slems: "By SLEMS", all: "Batteries and SLEMS", peaks: "Peaks" },
      peaksTitle: "Prevented peaks",
      peaksLabel: "Bar chart of the highest import per day, measured and without SLEMS",
      legendPeak: "Measured peak",
      legendPrevented: "Prevented, would have raised the month's peak",
      legendHarmless: "Prevented, without effect on the bill",
      legendMonthActual: "Month's peak with SLEMS: {kw} kW",
      legendMonthUsual: "without SLEMS: {kw} kW",
      peaksHint:
        "The highest import of each day. Only what lies above the month's peak with SLEMS would have cost more (below the date); by that the saving of the month is shared out to the days.",
      chartHintAll:
        "What batteries and SLEMS together save against a plant without batteries (above the line) or cost (below it). What the batteries store today and you use tomorrow counts tomorrow.",
      chartHintBattery:
        "What the batteries save on their own against a plant without batteries (above the line) or cost (below it). What they store today and you use tomorrow counts tomorrow.",
      protectTitle: "Protection charges",
      protectLine: "Protection charges of the batteries from the grid: {count}, {kwh} kWh",
      protectItem: "{name}: {starts}× started, {kwh} kWh from the grid",
      protectNote: "Protection charges: {count}",
      totalSub: "Energy {energy}, power price {power}",
      uncertainty: "Model inaccuracy ± {amount}",
      uncertaintyUnknown: "Model inaccuracy not known yet",
      uncertaintyNone: "Without runs of the price aware control nothing comes from the model",
      powerPrice: "Saving power price",
      powerPriceMonth: "Saving power price, {month}",
      powerPriceSub: "Month's peak {actual} kW instead of {usual} kW without SLEMS",
      powerPricePeriod: "in this period {amount}",
      peakUsual: ", uncontrolled {kw} kW",
      tipPeak: "peak {kw} kW",
      tipPeakUsual: "uncontrolled {kw} kW",
      tipPeakNoBattery: "without batteries {kw} kW",
      detailPowerShare: "Share of what the month saved in the power price: {amount}.",
      partPrice: "Price aware control",
      partCap: "Feed-in cap",
      partHold: "Holding for peaks",
      chartTitle: "Saving per day",
      chartHint: "What SLEMS saves against the uncontrolled plant (above the line) or costs (below it). The uncontrolled plant has the same batteries, but none of the controls.",
      chartLabel: "Bar chart of the saving per day",
      tableTitle: "Controls per day",
      tableHint: "Select a day to see its details.",
      cols: {
        day: "Day",
        saving: "Saving",
        peak: "Peak shaving",
        price: "Price aware control",
        cap: "Feed-in cap",
        grid_friendly: "Grid friendly charging",
        morning: "Morning reserve",
        targets: "Daily targets",
        forecast: "PV forecast",
      },
      running: "running",
      observed: "{hours} h observed",
      verdicts: {
        peak: { good: "held", tight: "tight", much: "held too much", raised: "peak rose", over: "above the limit" },
        cap: { good: "absorbed", over: "above the limit" },
        grid_friendly: { good: "full {time}", open: "open", same: "not full", missed: "not full" },
        morning: { good: "fitted", small: "too small", large: "too large" },
      },
      ofTotal: "{met} of {total}",
      peakSub: "{highest} of {limit} kW",
      peakQuiet: "Quiet day: {needed} of {expected} kWh expected",
      runsSub: "Runs: {count}",
      kwhAbsorbed: "{kwh} kWh absorbed",
      kwhOver: "{kwh} kWh above the limit",
      kwhMissing: "{kwh} kWh missing",
      sameSub: "uncontrolled neither",
      kwhImport: "{kwh} kWh import",
      kwhLeft: "{kwh} kWh left",
      surplus: "{pct} % from surplus",
      total: "Total",
      detailTitle: "{day} in detail",
      detailPeak: "Limit {limit} kW. Highest quarter hour {highest} kW at {at}; lowest state of charge {soc} %.",
      detailPeakHeld:
        "Held {held} kWh (of it the cushion for a surprise {cushion} kWh), needed {needed} kWh; the days before let expect {expected} kWh.",
      detailPeakCharged: "Charged from the grid for peaks: {charged} kWh, costs {cost}.",
      detailPeakDisplaced:
        "The held energy left no room for {kwh} kWh of PV surplus, exported instead with full batteries (costs {cost}).",
      peakDisplaced: "PV displaced: {kwh} kWh",
      detailRun: "{start} – {end}: {acts}, {saving}",
      detailPriceFloor:
        "During the runs {kwh} kWh came from the grid while the batteries stood at the peak shaving threshold: the energy below it is held for peaks.",
      detailPriceDisplaced:
        "The energy charged from the grid left no room for {kwh} kWh of PV surplus, exported instead with full batteries. This is part of the saving of the runs.",
      acts: { price_hold: "energy held", grid_charge: "charged from the grid", battery_export: "fed in from the batteries" },
      detailCap:
        "{absorbed} kWh above the limit went into the batteries, {over} kWh went over it. The uncontrolled plant would have lost {usual} kWh.",
      detailCapForecast: "Forecast in the night: {expected} kWh above the limit; measured: {above} kWh.",
      detailCapExport: "Fed in from the batteries before the peak to make room: {export} kWh, losses and wear {cost}.",
      detailFull: "Batteries full at {time}.",
      detailNotFull: "Batteries not full, {missing} kWh missing; the uncontrolled plant would have got full.",
      detailNotFullSame: "Batteries not full, {missing} kWh missing; the uncontrolled plant would not have got full either.",
      detailOpen: "Not judged yet.",
      detailMorning:
        "PV takeover planned for {planned}, measured until {until}: {import} kWh from the grid, {left} kWh left in the batteries.",
      targetMet: "target reached",
      targetMissed: "target missed",
      targetUncontrolled: "not controlled by SLEMS all the time",
      detailTarget: "{name}: {result}, {kwh} kWh",
      detailPv: "PV {actual} kWh instead of {forecast} kWh forecast.",
      detailLoad: "Consumption {actual} kWh instead of {forecast} kWh forecast.",
      detailCosts: "Energy costs {cost}; uncontrolled {usual}; without batteries {noBattery}.",
      detailObserved: "{hours} of 24 hours observed, interruptions (e.g. a restart): {pauses}.",
      notes: "Notes",
      costs: "Costs",
      empty: "No days recorded yet. The record starts with this version; a day is evaluated in the night after it.",
      noTariff: "Costs and savings need a tariff: add yours with **Add tariff** on the page of the SLEMS integration.",
      explain: [
        "The saving is the sum of what the controls did: the measured saving of every run of the price aware control, the energy the feed-in cap kept from being curtailed, minus the losses of the energy held for peaks. Days without any action show how far the battery model is off; that is the inaccuracy.",
        "Power price: from the highest intervals of the finished days of the plants; days before this record count with their measured peak for all of them. What a month saved so far is shared out to its days by how far their peaks without SLEMS would have been above the month's peak with SLEMS (see **Peaks**), so earlier days can still change. In the energy alone, peak shaving shows only its costs.",
        "The values of a day appear in the night after it. Days before this record started only show peak shaving.",
      ],
    },
    overview: "Overview",
    batteries: "Batteries",
    consumers: "Consumers",
    settings: "Settings",
    grid: "Grid",
    pv: "PV",
    house: "House",
    battery: "Battery",
    import: "Import",
    export: "Export",
    charging: "Charging",
    discharging: "Discharging",
    idle: "Idle",
    batteryFull: "Full",
    batteryEmpty: "Empty",
    energyFlow: "Energy flow",
    flowView: "View of the energy flow",
    flowSum: "Summed",
    flowDevices: "By device",
    capacityNotLearned: "Not learned yet; the configured capacity applies.",
    nightBuffer: "Keeps {value} safety buffer for the next day, set in",
    mainFunctions: "Main functions",
    settingsSearch: "Search settings",
    settingsSearchClear: "Clear search",
    settingsSearchHits: "Results: {n}",
    settingsSearchNone: "No setting found",
    batteriesAll: "All batteries",
    featureOn: "On",
    featureOff: "Off",
    featureFeedInLimit: "Feed-in limit: {value}",
    featureLimit: "Limit: {value}",
    featureNight: "Tonight {power}, down to {soc}",
    featureNightTarget: "Discharges down to {soc}",
    capacityLearnedUnused: "Learned: {value}, not used",
    minPowerInEffect: "In effect: charging from {charge}, discharging from {discharge}",
    minPowerNone: "any power",
    minPowerNotLearned: "The losses at small power are not learned yet; until then no threshold applies.",
    assistantSuggest: "Suggestion: {value}",
    assistantOn: "on",
    assistantOff: "off",
    assistantApply: "Apply",
    assistantSimulate: "Show in the simulation",
    assistantSimulateAll: "Show all suggestions in the simulation ({n})",
    assistantOpen: "{n} suggestions or notes in this section",
    assistantMatches: "Matches the suggestion",
    assistantNear: "Close to the suggestion ({value})",
    assistantMonth: "last month",
    assistantMonths: "last {n} months",
    assistantLimits: "Limits of the plant",
    assistantLimitsIntro: "No setting changes these; the simulation shows what other batteries would have changed in the recorded months.",
    assistantHardware: "Show in the simulation",
    assistantNotes: {
      capacity_pv: "Batteries full on {days} of {of} days and still on average {kwh} fed in: more capacity would store it.",
      capacity_night: "Batteries empty on {days} of {of} days with on average {kwh} imported meanwhile: more capacity would cover it.",
      charge_power: "Charging at full power and still feeding in for {hours} h: up to {kw} charge power would have taken it.",
      discharge_power: "Discharging at full power and still importing for {hours} h: up to {kw} discharge power would have covered it.",
      price_spread: "Not due to the setting: the price differences of the tariff hardly cover losses and wear (backtest {months}: about {saving}/month).",
      goal_no_export: "Not suggested for the goal: **Maximum grid export while discharging** is 0 W, nothing would be fed in from the batteries.",
      import_max_unset: "With a power price SLEMS charges from the grid up to the limit that pays. If you have an agreed connection power, enter it here: the tariff does not know it.",
    },
    assistantLabel: "Assistant",
    assistantLoading: "Calculating suggestions …",
    assistantModeOff: "Off",
    assistantModeBalanced: "Balanced",
    assistantOffHint: "The assistant suggests values for the settings, from the tariff, the plant and what was observed.",
    assistantBalancedHint: "Basic rules, tariff and observations, without a particular focus.",
    assistantGoals: {
      self_consumption: "Self-consumption",
      costs: "Save costs",
      grid: "Grid friendly",
      battery_first: "Battery first",
      battery_care: "Battery care",
    },
    assistantGoalHints: {
      self_consumption: "As much of your own PV energy used in the house as possible, no trading with the grid.",
      costs: "Energy costs as low as possible; uses what the tariff allows.",
      grid: "Relieves the grid: noon peaks into the batteries, feed-in at night, import peaks capped.",
      battery_first: "The batteries charge first and are full early, with a reserve e.g. for backup power or uncertain forecasts.",
      battery_care: "Fewer cycles, less time at a high state of charge and at high temperatures.",
    },
    assistantSources: {
      goal: "Goal: {goal}",
      auto: "Basic rule",
      full_charge: "Basic rule",
      learned_capacity: "Basic rule: capacity learned",
      device_min_soc: "Device: discharges only down to {pct}",
      export_cap: "Observed: feed-in capped at {kw} on {days} of {of} days",
      pv_peak: "Observed: PV up to {kw} (hourly mean)",
      hot: "Observed: {name} {hours} h at {temp} or more",
      friendly_short: "Observed: not full on {days} of {of} days although energy was fed in (on average {kwh} missing)",
      not_full: "Observed: {name} not full for {days} days",
      never_full: "Observed: {name} never full since recorded",
      dynamic: "Tariff: dynamic",
      country: "Country: {country}",
      import_fixed: "Tariff: fixed import price",
      export_fixed: "Tariff: feed-in credit not by market price",
      export_market_night:
        "Tariff: feed-in credit by market price, which the night discharge does not look at; the price aware control picks the hours",
      power_price: "Tariff: power price",
      negative_zero: "Tariff: no credit at negative prices",
      price_backtest: "Observed ({months}): saves about {saving}/month",
      peak_backtest: "Observed ({months}): saves about {saving}/month, limit {limit}",
    },
    inEffect: "In effect: {value} ({how})",
    deviceOutput: "Output",
    deviceInput: "Input",
    today: "Today",
    dayChart: "Today: forecast and plan",
    dayChartTomorrow: "Tomorrow: forecast and plan",
    tomorrow: "Tomorrow",
    dayChartHint: "Mean power per half hour (left), total state of charge (right)",
    pvForecast: "PV forecast",
    pvActual: "PV measured",
    consumptionForecast: "Consumption forecast",
    consumerForecast: "Consumers (planned)",
    consumptionActual: "Consumption measured",
    plannedCharge: "Planned charging",
    plannedGridCharge: "Planned charging from the grid",
    actualCharge: "Charging from PV",
    actualGridCharge: "Charging from the grid",
    actualMixedCharge: "Charging from PV and grid",
    actualChargeTotal: "Charging measured",
    plannedDischarge: "Planned discharging",
    actualDischarge: "Discharging measured",
    exportForecast: "Feed-in forecast",
    exportActual: "Feed-in measured",
    importForecast: "Grid import forecast",
    importActual: "Grid import measured",
    gridFriendlyLine: "Limit of grid friendly charging",
    peakLine: "Peak shaving limit",
    socForecast: "State of charge forecast",
    socActual: "State of charge measured",
    showTable: "Show table",
    showChart: "Show chart",
    hour: "Time",
    now: "now",
    noData: "No forecast available yet",
    soc: "State of charge",
    planned: "Planned",
    currentDetail: (amps, phases) => `${amps} A, ${phases} ${phases === 1 ? "phase" : "phases"}`,
    storedEnergy: "Stored energy",
    menu: "Menu",
    enableBattery: "Enable",
    disableBattery: "Disable",
    pauseCommunication: "Pause communication (firmware update)",
    resumeCommunication: "Resume communication",
    resume: "Resume",
    paused: "communication paused",
    extendPause: "Extend pause (+{min} min)",
    pausedManual: "Communication paused until {time} (e.g. for a firmware update).",
    pausedFirmware: "Firmware update detected: communication paused until {time}.",
    pauseTitle: "Pause communication with {name}?",
    pauseText: "SLEMS hands the battery back to its own logic and does not read or send anything for {min} minutes, e.g. during a firmware update. Afterwards it reconnects by itself; you can also resume earlier.",
    pauseConfirm: "Pause",
    details: "Details",
    phase: "Phase",
    phaseNotLearned: "not learned yet",
    phaseChosen: "chosen by you",
    phaseMeasuredNow: "lately measured on {phase}",
    threePhases: "three phases",
    relearnPhase: "Learn again",
    relearnPhaseTitle: "Learn the phase of {name} again?",
    relearnPhaseText: "SLEMS forgets the phase and learns it again from the history of the last two days and the following values; until then it shows \"not learned yet\". The phase of a battery comes from its self-test: run one afterwards. If the same phase comes out again, Settings → Repairs asks whether it is right.",
    deviceView: "Open device in Home Assistant",
    close: "Close",
    noDetails: "No details available.",
    model: "Model",
    deviceName: "Device name",
    emsVersion: "EMS firmware",
    vmsVersion: "VMS firmware",
    bmsVersion: "BMS firmware",
    commFirmware: "Communication module",
    macAddress: "MAC address",
    capacity: "Capacity",
    totalCharged: "Charged in total",
    totalDischarged: "Discharged in total",
    lastFullCharge: "Last full charge",
    fullChargeDue: "full charge due",
    fullChargeDueHint: "Not full for longer than the interval: charged first until it is full once (see settings, regular full charge).",
    fullChargeOverdue: "Not fully charged for a long time",
    fullChargeOverdueText: "{name} was last full {days} days ago. Without enough PV SLEMS charges it first at the next opportunity.",
    topDeltaMeasured: "Cell delta last measured",
    responseTime: "Response time",
    responseNotLearned: "not learned yet (all batteries: {value})",
    deadTime: "Dead time",
    deadTimeValue: "{value} (measured {when})",
    deadTimeNotMeasured: "not measured yet",
    deadTimeRunning: "measuring …",
    deadTimeFailed: { unclear: "last measurement unclear (grid restless)", not_quiet: "last measurement not possible (grid not quiet)", not_running: "last measurement not possible (battery not running)", other: "last measurement stopped" },
    probeResponse: "Measure response time and phase",
    automatic: "automatic",
    learned: "learned",
    learnedWaiting: "Not enough data to learn yet; this value applies.",
    batteryPriorityWaiting: "Computed when PV takes over next; until then this value applies.",
    simBatteryPriority: "In effect: today {today}, tomorrow {tomorrow}",
    learnedProgress: "Not enough data to learn yet ({missing}); this value applies.",
    learnedPartial: "One part is learned ({value}); until the rest is ({missing}), the larger of it and this value applies.",
    learnedBasis: {
      pv: "PV forecast {have} of {need} days",
      consumption: "consumption forecast {have} of {need} days",
      morning: "{have} of {need} days measured",
      grid_target_charge: "{have} of {need} samples while charging",
      grid_target_discharge: "{have} of {need} samples while discharging",
    },
    cycles: "Charge cycles",
    forecastAccuracy: "Forecast accuracy",
    forecastAccuracyHint: "Consumption: recalculated for the last 14 days; PV: recorded forecasts compared with the production",
    consumptionForecastTitle: "Consumption",
    pvForecastTitle: "PV",
    accuracy: "Accuracy",
    lastDays: "last {n} days",
    collectingData: "collecting data ({n}/{min} days)",
    tendency: "Tendency",
    tooHigh: "too high",
    tooLow: "too low",
    balanced: "balanced",
    hourlyCourse: "Course of the day",
    hourlyDeviation: "{pct} deviation per hour",
    dataBasis: "Data basis",
    consumptionBasis: "{days} days of consumption",
    heatPumpBasis: ", {days} days heat pump with temperature",
    pvBasis: "{days} days recorded",
    tomorrowExpected: "Tomorrow (expected)",
    nowcast: "Raised",
    nowcastText: "+{w} W for the next 24 hours: the last hours took clearly more than forecast",
    storedOf: "{stored} of {capacity} kWh",
    powerGridSide: "Power (grid side)",
    setPoint: "SLEMS set point",
    efficiency: "Round trip efficiency",
    state: "State",
    temperature: "Temperature",
    storageTemperature: "Storage temperature",
    vehicleSoc: "State of charge of the car",
    plugged: "plugged in",
    unplugged: "not plugged in",
    enabled: "Enabled",
    currentPower: "Current power",
    heatPumpState: { heating: "Heating", hotWater: "Hot water", running: "Running", standby: "Standby" },
    heatingToday: "Heating today",
    forecastToday: "Forecast today",
    aboutEnergy: "about {energy}",
    timeWindow: "Time window",
    releasePlanned: "Release planned",
    energyNeed: "Energy needed",
    targetEnergyToday: "today about {energy}",
    enableControl: "Turn control on",
    disableControl: "Turn control off",
    chargeNowStart: "Start charge now",
    chargeNowStop: "Stop charge now",
    chargeNowTitle: "Charge {name} now?",
    chargeNowText: "Charges at full power regardless of the surplus and the daily target. The batteries help according to the battery support, the grid covers the rest. Ends by itself when the car is unplugged or reaches this state of charge.",
    chargeNowNeedsControl: "Needs the control of this wallbox to be on.",
    relearnPhaseMenu: "Learn phase again",
    history: "History",
    selfTestShow: "Show test results",
    selfTestHide: "Hide test results",
    unavailableSettings: "Currently not usable",
    settingNeeds: {
      tariff: "Needs a tariff. You can add one on the SLEMS integration page.",
      battery: "Needs a controllable battery.",
      anyBattery: "Needs a battery.",
      batteries: "Needs at least two controllable batteries.",
      pv: "Needs PV: a PV power (gear of the integration, PV & forecast) or a battery with its own PV modules.",
    },
    release: "Release",
    hotWaterRelease: "Hot water release",
    releaseOn: "on",
    releaseOff: "off",
    releaseForced: "on (forced)",
    releaseLatest: "latest start {time}",
    releaseSection: "Release",
    hotWaterReleaseSection: "Hot water release",
    releaseWindow: "Release duration",
    windowBeforeForced: "Before the forced run",
    surplusWindow: "Surplus window",
    blocked: "blocked",
    saturated: "saturated",
    heldCommand: "held, draws too little",
    resting: "thermostat pause",
    runningOnItsOwn: "runs on its own",
    controlOff: "control off",
    plannedControlOff: "– (control off)",
    onlyWithControl: "Applies only while the control is active.",
    capSection: "Feed-in cap",
    capRole: "Role",
    targetSection: "Daily target",
    hotWaterTargetSection: "Hot water daily target",
    batterySupport: "Battery support",
    consumerControl: "Control",
    consumerLearning: "Learning",
    supportBudget: "budget {kwh}",
    supportFromGrid: "the batteries do not cover it",
    supportFromBattery: "the batteries cover it",
    gridBadge: "grid",
    targetNoFit: "The hours do not fit into the time from the earliest start to the deadline – the target cannot be reached like this.",
    targetNoFitEnergy: "Even at full power the energy does not fit into the time from the earliest start to the deadline – the target cannot be reached like this.",
    noPowerBadge: "no power",
    noPowerText: "Has drawn no power for {days} days although SLEMS switches it on – switched off, fuse or broken?",
    targetKind: "Kind",
    targetHours: "Hours",
    targetEnergy: "Energy",
    targetSoc: "Target state of charge",
    targetSensor: "Sensor",
    targetEarliestOn: "Earliest start",
    targetEarliest: "From",
    targetWaiting: "waits until {time}",
    targetMin: "Minimum temperature",
    targetMax: "Target temperature",
    targetMinAgain: "Minimum again within",
    targetNetUntil: "minimum by {time}",
    targetNetChip: "reheat to minimum",
    laneNet: "reheat to minimum by {until}",
    targetDeadline: "Until",
    targetSource: "Source",
    targetPriority: "Before the batteries when short",
    targetProgress: "Today",
    targetProgressTomorrow: "Tomorrow",
    hotWaterTargetProgress: "Hot water today",
    hotWaterTargetProgressTomorrow: "Hot water tomorrow",
    targetUntil: "until {time}",
    wearCost: "Wear costs",
    wearEstimated: "estimated",
    wearHint: "Wear costs estimated: the purchase price and the rated cycles can be added in the battery configuration (Settings → SLEMS → edit battery).",
    targetLatest: "forced from {time}",
    targetWindow: "release open",
    targetPlanned: "surplus window open",
    planSurplus: "surplus window {from}–{until}",
    laneSurplus: "surplus window {from}–{until}",
    targetPlan: "Plan",
    hotWaterTargetPlan: "Hot water plan",
    planWindow: "release {from}–{until}",
    planRun: "takes about {duration}",
    planForecast: "about {temperature} at {time} without heating",
    lanesTitle: "Daily targets",
    lanePeriod: "period {from}–{until}",
    laneWindow: "release {from}–{until}",
    laneForced: "forced {from}–{until}",
    laneRunning: "running, until about {until}",
    laneDone: "reached",
    laneLegend: { period: "Period", net: "Reheat to minimum", release: "Release", surplus: "Surplus window", forced: "Forced", running: "Running", deadline: "Deadline" },
    targetLatestPrice: "from {time} in the cheapest window",
    targetForcedPrice: "running in the cheapest window",
    targetLatestLimit: "forced from {time}, earlier because of the import limit",
    targetForcedLimit: "running forced, earlier because of the import limit",
    targetDone: "reached",
    targetEnergyLeft: "about {energy} to go",
    targetEnergyLearning: "energy still being learned",
    targetEnergyEstimated: "about {energy} more (estimated from the last days)",
    targetEnergyTomorrow: "tomorrow about {energy}",
    targetEnergyTomorrowEstimated: "tomorrow about {energy} (estimated from the last days)",
    targetForced: "running forced",
    targetForcedAwaits: "forced, starts only below {temperature}",
    targetStartBelow: "starts only below {temperature}",
    compensateSwitchDiff: "Compensate switching differential",
    forceToTarget: "Force up to the target temperature",
    targetBoost: "before the batteries",
    targetMinShort: "min.",
    targetGoalTemp: "target",
    targetBoostChip: "priority",
    batteryExportText: "Feed-in from batteries: {energy} from {time}",
    batteryExportNoEffect: "Feeding in from the batteries has no effect with your feed-in tariff (no hourly credit at the market price)",
    priceRoomText: "Charges only partly until {time} and feeds in: room for the surplus of cheaper (negative) times",
    gridChargeText: "Grid charging: {energy} from {time} (saves about {saving})",
    priceHoldText: "Batteries cover the times from {price}; grid for {duration} at cheaper times until {until}",
    priorityConsumers: "Before the batteries: {names}",
    targetForcedChip: "forced",
    chargeNow: "Charge now",
    chargeNowUntil: "Up to",
    chargeNowChip: "charging now",
    vehicle: "Car",
    storageCapacity: "Storage left",
    storageLearning: "learning ({runs}/3 heating runs, {marks}/2 thermostat cycles)",
    storageUntilCycling: "{energy} until it cycles",
    storageUntilFull: "{cycling} until it cycles, {full} until full",
    hotWaterControl: "Hot water control",
    consumerResponseTime: "Response time on/off (own sensor)",
    gridResponseTime: "Response time on/off at the meter",
    notControlled: "measured only",
    noBatteries: "No batteries configured.",
    noConsumers: "No consumers configured.",
    disabled: "disabled",
    notResponding: "not responding",
    unreadable: "cannot be read",
    unreadableText: "SLEMS cannot read the battery; it is neither planned with nor controlled.",
    trial: "trial",
    observedAfterUpdate: "observed after update",
    trialText: {
      waiting: "Trial of the profile: SLEMS controls the battery once its self-test with the checks of the profile has passed. It starts by itself as soon as it is possible.",
      running: "Trial of the profile: the self-test with the checks of the profile is running.",
      unclear: "Trial of the profile partly unclear: SLEMS repeats the self-test; you can take it as passed under Settings → Repairs.",
      failed: "Trial of the profile failed: SLEMS does not control the battery. The repair under Settings → Repairs lists the errors.",
      observing: "Observed after a firmware update: SLEMS controls the battery, limits the first commands of each direction to 100 W and compares its registers with what it wrote, for a day.",
    },
    gridStale: "Smart meter does not report",
    gridStaleText: "The batteries follow their own logic until the smart meter reports again.",
    notRespondingText: "does not deliver the commanded power ({reason}); handed back to its own logic, retried at {time}",
    bmsFullText: "The BMS ended the charge at {soc} % because one cell is full; no charging until the battery has discharged.",
    bmsEmptyText: "The BMS ended the discharge at {soc} %.",
    notRespondingReasons: {
      charge_not_delivered: "no charging",
      discharge_not_delivered: "no discharging",
      write_failed: "command not confirmed",
    },
    feedInLimitReasons: {
      disabled: "off",
      no_forecast: "no forecast",
      not_enough_surplus: "none – charge at once",
      bad_weather: "off (bad weather mode)",
    },
    controlMenu: "Control",
    badWeather: "Bad weather mode",
    badWeatherUntil: "Bad weather mode until {time}",
    badWeatherOff: "End bad weather mode (until {time})",
    badWeatherTitle: "Switch on bad weather mode?",
    badWeatherText:
      "Until the morning after the next evening the batteries store every surplus at once instead of charging grid friendly, and the night discharge is off: switched on during the day until the next morning, at night until the morning after next. The morning is the first hour in which the PV forecast is above the consumption again; without one in the forecast the mode goes on. The target grid surplus, the feed-in cap and the battery limits stay. It ends by itself.",
    badWeatherConfirm: "Switch on",
    controlDetails: "Control details",
    sectionControl: "Control",
    sectionMeter: "Smart meter",
    sectionBatteries: "Battery response time",
    controlStatus: "Status",
    gainCurrent: "Current control gain",
    gainSetting: "Control gain (setting)",
    controlInterval: "Control interval",
    averageWindow: "Surplus averaging window",
    fixed: "fixed",
    meterSource: "Source",
    meterInterval: "Update interval",
    meterAge: "Age of the last value",
    roundTrip: "Round trip (median / p95 / max)",
    meterErrors: "Errors",
    meterFallback: "Entity used today",
    allBatteries: "All batteries",
    notLearned: "not learned yet",
    exportBelowTarget:
      "The maximum grid export while discharging ({limit}) is below the grid surplus target while discharging ({target}): the batteries control to {limit}.",
    feedInCap: "Feed-in cap",
    capAbsorb: "absorb {absorb}",
    capExport: "feed in {export} before (until {time})",
    capNoPeak: "no peak above {limit}",
    capProblems: {
      battery_too_small: "Feed-in cap: batteries too small",
      too_late: "Feed-in cap: not enough time to make room",
      charge_power_too_low: "Feed-in cap: charge power too low",
      limit_exceeded: "Feed-in above the limit",
    },
    capProblemTexts: {
      battery_too_small: "The batteries cannot hold the forecast energy above the limit ({space} needed); the rest is curtailed.",
      too_late: "Not enough time or power left to feed in {export} before the peak; part of the surplus will be curtailed.",
      charge_power_too_low: "The batteries cannot charge fast enough; about {curtailed} would be curtailed. A consumer with the role \"Supporting\" or \"Normal\" for the feed-in cap can take it.",
      limit_exceeded: "The grid export has been above the limit for more than 5 minutes.",
    },
    capNote: "Limit {limit}. Buffer in use: {buffer}{source}, at least {min} per peak.",
    capBufferShort: "Feed-in cap: forecast within the buffer zone",
    capBufferShortText:
      "The forecast is within the buffer zone: the expected energy above the limit fits into the batteries, only the full safety buffer does not.",
    capMissing: "Not part of the planning right now: {batteries}.",
    capTakeover: "Feed-in cap: consumers take the rest",
    capTakeoverText: "{energy} do not fit into the batteries and are expected to go to these consumers instead of being curtailed: {consumers}.",
    batteryMissing: {
      balancing: "cell balancing",
      paused: "communication paused",
      disabled: "disabled",
      not_responding: "not responding",
      unreadable: "cannot be read",
      trial: "trial of its profile",
    },
    capBufferAuto: " (learned from {days} days)",
    capBufferWaiting: " (fixed; automatic from 14 recorded days, {days} so far)",
    capLine: "PV limit of the feed-in cap",
    capExcess: "PV above the limit",
    capCurtailed: "Curtailed",
    capLostReasons: { full: "batteries full", charge_power: "charge power too low" },
    simulation: "Simulation",
    simIntro:
      "Try other settings: in **Day plan** the chart and the key figures show how today and tomorrow would look, calculated from the current state of charge and the current forecasts; grey dotted: the plan with the current settings. The daily targets of the consumers are planned as in the real plan; otherwise consumers controlled by SLEMS are not simulated. **Recorded months** compares the tariffs over the recorded months, with the simulated PV, consumption and batteries if they differ. Nothing here is saved or used by SLEMS.",
    simToday: "Simulation: today",
    simTomorrow: "Simulation: tomorrow (expected)",
    simReset: "Reset to the current settings",
    simAfternoon:
      "It is past noon: the simulation only changes the rest of today from now on; the values before are measured and not simulated. Choose tomorrow for a whole simulated day.",
    simShowTomorrow: "Show tomorrow",
    simForecast: "Forecast",
    simPv: "PV forecast change",
    simConsumption: "Consumption forecast change",
    simBatteries: "Batteries (all together)",
    simCapacity: "Usable capacity",
    simMinSoc: "Minimum state of charge",
    simMaxSoc: "Maximum state of charge",
    simChargePower: "Charge power",
    simDischargePower: "Discharge power",
    simImportTariff: "Tariff for import",
    simTariff: "Tariff",
    mPowerPlanned: "Highest planned hour (today and tomorrow)",
    mPowerBilled: "Billed power this month (estimate)",
    mPowerCost: "Power price this month (estimate)",
    simExportTariff: "Tariff for feed-in",
    simCurrentTariff: "current tariff",
    simMetricsToday: "Key figures today (from now on)",
    simMetricsTomorrow: "Key figures tomorrow",
    simCurrent: "Current settings",
    simSimulated: "Simulation",
    tariffTitle: "Tariff comparison",
    tariffHint:
      "What your recorded grid import and feed-in would have cost with each tariff, including VAT; feed-in credits are deducted. A passive comparison: it does not include what SLEMS would have done differently with another tariff (e.g. charging the batteries in cheap hours).",
    tariffMonth: "Month",
    tariffImport: "Import",
    tariffExport: "Feed-in",
    tariffSum: "Total",
    tariffToDate: "to date",
    priceTitle: "Electricity prices",
    priceHint: "{minor}/kWh incl. VAT, without fixed fees; the market price (in ct) without fees and taxes.",
    priceImport: "Import ({tariff})",
    priceExport: "Feed-in credit ({tariff})",
    priceSpot: "Market price",
    priceEstimatedShort: "estimated",
    priceEstimated:
      "Faint: estimated from the same times of the last days (prices of the next day are published around 13:00); the price aware control plans with them until the real prices are known.",
    priceTime: "Time",
    tariffCurrent: "current",
    tariffMeasured: "Measured this month: the price aware control saved {amount} in {runs} nights (recorded costs against the same nights as usual).",
    tariffSavingShort: "price control saves {amount}",
    tariffImportCost: "Import",
    tariffExportCredit: "Credit",
    tariffSumSides: "Sum import and feed-in",
    tariffSidesHint: "Per tariff the costs of the import and the credit for the feed-in (less its fees).",
    tariffSigns: "Costs: import minus feed-in credit; positive you pay, negative you get money.",
    tariffDiffHint: "Below each comparison tariff the difference to the current one: green better, red worse. Select a tariff to show or hide it.",
    tariffSavingHint:
      "Saving price control: estimate of what {actions} would have saved, from the recorded consumption and PV with a simple battery model and a perfect forecast (an upper bound).",
    tariffSavingHold: "keeping the battery energy for the expensive hours",
    tariffSavingCharge: "charging from the grid",
    tariffSavingExport: "feeding in from the batteries",
    tariffSavingAnd: " and ",
    tariffSource: "Market prices: {source}",
    tariffUnpriced: "* Part of the energy has no market price yet and is not included.",
    tariffPeakSaving: "peak shaving ≈ −{amount} ({kw} kW)",
    tariffPeakSavingHint:
      "Peak shaving: an estimate from the recorded quarter hours of what peak shaving would have saved of the power price, at the lowest limit the batteries could have held (their discharge power for every quarter hour, each day's energy above it within their usable energy), minus the losses and the wear of that energy. Optimistic for the batteries: at a recorded peak they may have been at their limit or empty.",
    tariffPeakFromHours: "† In the marked months an hour without recorded quarter hours could hide a quarter hour above the billed power (only its mean is known), so the actual power price may be higher.",
    tariffNoPrices: "Dynamic tariffs need market prices: switch on “Fetch market prices” on the SLEMS device.",
    tariffForeignCurrency: "At the moment SLEMS only supports market prices in euro. Tariffs that follow the market price are therefore not computed: {names}.",
    tariffGridPower: "Hours before SLEMS recorded import and feed-in per quarter hour come from the hourly mean of the grid power (less exact) without energy counters; they can be chosen in the SLEMS options.",
    tariffEmpty: "No recorded energy yet.",
    simViewDay: "Day plan",
    simViewMonths: "Recorded months",
    tariffNone: "No tariff yet: add yours with **Add tariff** on the SLEMS integration page to compare tariffs and simulated hardware here.",
    hwHint:
      "With the simulated hardware: the recorded values plus the change a simple battery model calculates for it; “hardware …” below a value is this change. Your recorded hourly consumption and PV run through the model once with your current batteries and once with the simulated values (PV and consumption scaled by their change). Of the simulation only PV, consumption, the battery values and the price aware control with its settings count here.",
    hwUnchanged:
      "Change PV, consumption or the battery values in the simulation to see here what they would have changed. The price aware control and its settings count too; all other settings only change the day plan.",
    hwUnavailable: "The simulated hardware needs batteries and recorded house consumption.",
    hwLoading: "Calculating the simulated hardware …",
    hwReloading: "Calculating the simulated hardware anew … Until then the table shows the last result, dimmed.",
    hwChanges: "Simulated: {changes}",
    hwChangesOff: "Simulated: {changes}; select **Simulated** to include the change.",
    hwView: "Hardware",
    hwViewCurrent: "Current",
    hwViewSimulated: "Simulated",
    hwDeltaShort: "hardware {amount}",
    hwNoPeak: "Peak shaving is not estimated with the simulated hardware.",
    hwMissing: "Unchanged without recorded house consumption and PV: {months}.",
    hwPv: "PV",
    hwConsumption: "Consumption",
    hwLimits:
      "An estimate with limits: hourly values (peaks within an hour are averaged); grid friendly charging and the feed-in cap are not included (with more PV the feed-in credit comes out too high); the PV change scales the recorded PV curve and does not know the orientation of additional modules; consumers switched by surplus (e.g. heating rod, wallbox) keep their recorded energy; purchase costs are not included.",
    hwPriceNote:
      "Saving price control: estimate of what {actions} would have saved with the simulated hardware and the simulated price settings, with a simple battery model and a perfect forecast (an upper bound).",
    hwNoPrice:
      "The price aware control is switched off in the simulation and not included; with a dynamic tariff larger batteries can bring more than shown.",
    mExport: "Feed-in",
    mImport: "Grid import",
    mMaxImport: "Highest import",
    mMaxExport: "Highest feed-in",
    mCurtailed: "Curtailed",
    mSocEnd: "State of charge at midnight",
    mImportCost: "Import costs",
    mExportCredit: "Feed-in credit",
    mNetCost: "Costs less credit",
    simCostNote: "Costs: the planned grid energy with the per kWh prices incl. VAT (without yearly fees), the simulation with its tariffs, the current settings with the current tariff.",
    simStoredMore: "At midnight the simulation has more energy stored than the current settings ({sim} instead of {real}). Charging it is part of this day's costs, its benefit comes later.",
    simStoredLess: "At midnight the simulation has less energy stored than the current settings ({sim} instead of {real}). That energy is missing later, which this day's costs do not show.",
    exportCompare: "Feed-in (current settings)",
    socCompare: "State of charge (current settings)",
    status: "Status",
    expectedExport: "Expected export today",
    exportDetail: "{so_far} so far · {rest} kWh to come",
    tileHints: {
      power_peak:
        "Only with a power price in the current tariff: the power billed for this month if it ended now (the highest quarter hour or hour as the tariff measures it, at least the minimum power), the extra cost of the peaks above the minimum power and the running interval. Up to \"No extra cost up to\" a quarter hour adds nothing this month; peak shaving keeps the import below its limit on average over the interval.",
      feed_in_limit:
        "With grid friendly charging the batteries only charge with the surplus above this grid export. SLEMS recalculates it continuously from the PV and consumption forecasts so that the batteries are still full by the evening (buffer included): they absorb the midday peak instead of being full in the morning. The tile is hidden while grid friendly charging is switched off. \"none – charge at once\": the expected surplus is not enough, the batteries charge at once.",
    },
    peakShavingNote:
      "Below the threshold only {usable} above the minimum state of charge ({min}) are left for peaks, about {kwh} kWh.",
    peakRaisedNote:
      "This month at least {limit} applies: the peak of the month is already that high (power price), a lower import saves nothing until the month ends.",
    peakThresholdFullNote:
      "The automatic threshold reached the highest state of charge: the batteries probably cannot hold the limit until PV refills them. A higher limit needs less energy.",
    peakEconomicUnavailable: "Needs a power price (€ per kW and month) in the current tariff.",
    peakEconomicFallback: {
      no_power_price: "Economic needs a power price (€ per kW and month) in the current tariff; until then peak shaving works as with the automatic limit.",
    },
    peakMinimum: "Minimum power, not exceeded yet",
    peakHighest: "Peak {kw} kW on {time}",
    peakFree: "No extra cost up to {kw} kW",
    peakCost: "Extra this month: {extra} (power price {cost})",
    peakQuarter: "Running quarter hour: ⌀ {mean} kW",
    peakHour: "Running hour: ⌀ {mean} kW",
    peakNotCounted: "Now outside the time window of the power price: does not count",
    peakRaised: "Price aware control imports up to {kw} kW now: expected to save {gain} this month after the higher power price",
    peakRaisedPlanned:
      "Price aware control plans to import up to {kw} kW from {time}: expected to save {gain} this month after the higher power price",
    settingHints: {
      operating_mode:
        "**Off**: SLEMS plans and controls nothing. **Observe only**: forecasts and plans are calculated and shown, but nothing is sent to batteries or consumers, e.g. to try SLEMS next to an existing battery integration. **Active**: SLEMS controls batteries and consumers according to the plan. When switching away from **Active**, the batteries follow their own logic again.",
      vacation:
        "For absences, by hand or by an automation (e.g. with the presence). While it is on, the consumption forecast assumes at most the consumption at night. Days on which it was on are left out of the learned consumption, so the forecast is not too low after the return.",
      auto_gain:
        "The set **Control gain** is the upper limit; SLEMS only lowers it: if the grid power swings back and forth, it drops at once (down to 0.2), after 5 minutes without swinging it rises again step by step up to the set value. Normal load changes (kettle, cloud) do not count as swinging. Off: the set control gain applies.",
      control_gain:
        "Share of the remaining deviation SLEMS corrects per control cycle: 0.5 = half of it. Higher reacts faster, too high makes the grid power swing back and forth. With **Automatic control gain** the upper limit.",
      control_interval:
        "Minimum time between two control cycles: SLEMS controls at every report of the smart meter, but at most this often. Best just below the report interval of the smart meter; **Automatic control timing** sets it by itself (0.8 × report interval).",
      surplus_average_window:
        "Period over which SLEMS averages the grid power. The less favourable of the average and the current value counts: if PV drops suddenly, the control follows at once; if it rises, only after the window. This prevents overshooting with changing clouds. 0 s: no averaging. **Automatic control timing** sets it to 3 × the report interval of the smart meter.",
      battery_priority_auto:
        "Sets **Battery priority below state of charge** every day when PV takes over in the morning: the minimum state of charge plus what the house needs from the end of today's PV surplus until PV takes over tomorrow (consumption forecast and the planned runs of the daily targets, without consumers on battery support **Never** or **Automatic**, and without the heat pumps while none has **Always**), at least 10 % above the minimum state of charge and at most 90 %. The value then stays for the day. Off: the set value applies.",
      battery_priority_soc:
        "Below this state of charge (of all batteries together) the batteries get the whole surplus, regardless of the forecast; grid friendly charging and the battery share only apply above it. Above it the charge counts as secured as soon as the PV surplus expected for the rest of the day covers filling the batteries plus the **Charge secured safety buffer**. A daily target short on time and the feed-in cap take precedence. With **Automatic battery priority** the value from the coming night applies.",
      charge_secured_buffer:
        "Reserve against too optimistic forecasts, in three places: the charge only counts as secured when the expected PV surplus covers filling the batteries plus this buffer; the night discharge only goes down so far that the next day's PV surplus minus this buffer fills the batteries again; and the battery support **Automatic** of the consumers keeps it back. Larger: the batteries get full more reliably, but less is left for consumers and the night discharge.",
      grid_friendly_charging:
        "Instead of filling the batteries in the morning, they charge in the PV peak: from the PV and consumption forecast SLEMS calculates a feed-in limit at which the surplus above it still fills the batteries by the end of the day. The batteries only charge with the surplus above it, the consumers get the surplus below it. The limit is recalculated continuously and drops by itself when charging falls behind. Only applies once the charge is secured; the bad weather mode and the feed-in cap take precedence. Switch it off if the batteries should be full as early as possible, e.g. for backup power.",
      grid_friendly_buffer:
        "Energy grid friendly charging plans in addition to filling the batteries, against a too optimistic PV or consumption forecast. Larger lowers the feed-in limit: the batteries charge earlier and get full more reliably, but absorb less of the peak.",
      night_discharge:
        "Feeds in energy that would still be in the batteries in the morning, evenly over night until PV exceeds the consumption again, so the batteries have room for PV during the day. What stays is the **Morning reserve** and as much as the next day's PV surplus minus the **Charge secured safety buffer** can fill up again. The grid surplus target while discharging does not apply, the **Maximum grid export while discharging** does. Not in bad weather mode.",
      market_prices:
        "Only then SLEMS fetches day-ahead market prices from the internet: once the last 12 months, then every day after the auction (from about 13:00) the next day; they are stored locally. Needed for tariffs with market prices (price aware control, price chart), the tariff comparison and monthly values such as the reference market value. After the last known price SLEMS plans with estimates from the past days.",
      price_source:
        "Where the market prices come from; preset by the country in Home Assistant. APG (Austria) and SMARD (Germany/Luxembourg) are the official platforms, Energy-Charts of Fraunhofer ISE offers both bidding zones and Switzerland. For the same bidding zone the prices are the same, only the source differs.",
      peak_shaving:
        "Keeps energy in the batteries for consumption peaks, e.g. with a tariff with a demand charge or a weak grid connection: from the **Peak shaving state of charge threshold** down, the batteries only cover the grid import above the **Peak shaving grid import limit**, the house draws the rest from the grid. Above the threshold they cover the import above the limit also when they would not discharge otherwise (the price plan keeps energy, grid charging runs, a consumer without battery support runs). Grid charging stays below the limit.",
      peak_shaving_soc_threshold:
        "From this state of charge (of all batteries together) down, the batteries only cover peaks above the import limit; the energy between the minimum state of charge and the threshold is reserved for peaks. Not below the minimum state of charge of the batteries. The battery support **Automatic** of the consumers does not discharge below it either.",
      peak_shaving_reserve:
        "Only with an automatic limit or threshold: share of the energy for peaks that the calculation keeps in reserve, against more consumption than in the last days. Larger: with the automatic limit a higher limit, with the automatic threshold a higher threshold; the batteries last more reliably until PV refills them.",
      temperature_limit:
        "Limits the charge power of every battery by its reported temperature: gradually less when hot, none at all when cold. Spares the cells; the BMS keeps its own protection. The Venus reports its internal temperature, not the cell temperature. Batteries without a temperature are not limited, discharging never.",
      temperature_high:
        "Above this temperature the charge power drops linearly over the **Charge derating range** down to the **Charge power at high temperature**.",
      temperature_band:
        "Temperature range above the **Charge derating temperature** over which the charge power drops from full to the **Charge power at high temperature**. Example: 40 °C, 10 °C range and 40 % → 70 % at 45 °C, 40 % from 50 °C. 0 °C: straight to the lower limit.",
      temperature_floor:
        "Charge power at the upper end of the range and above, in % of the possible charge power. 0 %: no charging above it.",
      temperature_low:
        "At or below this temperature the batteries do not charge; within 5 °C above it the charge power rises linearly back to full. Protects against charging in the cold, which harms LFP cells.",
      rotation_soc_threshold:
        "At low power only as many batteries run as cause the least losses: when discharging the ones with the highest state of charge, when charging the ones with the lowest. If an inactive battery is better by more than this threshold, it takes over. Smaller: the states of charge stay closer together, batteries change more often.",
      rotation_min_interval:
        "At most one change within this time, even if the threshold is exceeded earlier. 0: change as soon as the threshold is exceeded.",
      rotation_ramp_rate:
        "How fast the power moves from one battery to another, in W per second: at a change and when batteries are added or dropped. Small powers are moved quickly; the sum always stays the same.",
      rotation_ramp_max:
        "A transition never takes longer, even with a large power and a small ramp rate. 0: at once, without a transition.",
      min_soc:
        "At or below this state of charge SLEMS no longer discharges the battery, only 2 % above it again, because the state of charge rises a little after a load. The morning reserve and the peak shaving state of charge threshold come on top of it. Cell balancing ignores the limit.",
      max_soc:
        "At or above this state of charge SLEMS no longer charges the battery, only 2 % below it again. It counts as \"full\" for grid friendly charging, the secured charge and the forecast. 100 %: the BMS ends the charge. The regular full charge and cell balancing may charge above it.",
      max_charge_limit:
        "Highest AC charge power SLEMS commands to the battery, e.g. to spare it or because of a weak supply line; never above what the battery can do.",
      max_discharge_limit:
        "Highest AC discharge power SLEMS commands to the battery, e.g. 800 W for a plug-in solar system; never above what the battery can do.",
      min_power_mode:
        "No charging or discharging with so little power that it does not pay off. **Automatic, energetic**: charging only where it stores anything (below the fixed loss of the inverter charging even discharges the battery). **Automatic, economic**: in addition only where the stored energy is worth more than its feed-in, from the learned losses and the prices. Both automatic modes start once the losses below 300 W are learned. **Manual**: the value below for both directions. With **No negative grid surplus target** there is no discharge threshold. The strategy shows **Below minimum power** while it holds the batteries back.",
      min_power: "Minimum power with **Manual**, for charging and discharging. 0: none.",
      communication_pause:
        "How long **Pause communication (firmware update)** in the menu of a battery card disconnects, and how much **Extend pause** adds. Afterwards SLEMS reconnects by itself. Applies to all batteries.",
      price_control:
        "Needs a tariff. If the stored energy does not last for every hour until PV refills the batteries, they cover the hours with the highest import price and keep their energy in the cheaper ones (the house draws from the grid there). The grid import stays the same, it only moves to cheaper hours.",
      price_raise_peak:
        "Only with a power price in the tariff and price aware control. Importing below this month's peak costs no power price; above it cheap energy saves money every day, but the higher peak costs the power price of the month once. On: SLEMS imports above this month's peak when the expected saving until the end of the month is higher than that, and names the limit and the gain in the tile **Peak power this month**. Off: never above this month's peak. Set **Highest grid import while charging from the grid** if you have an agreed connection power.",
      grid_charge:
        "Only with price aware control. Charges the batteries from the grid in cheap hours when the energy replaces more expensive import later, after the charge and discharge losses, the wear costs and the minimum gain; as late as possible before it is needed. Not when PV fills the batteries anyway.",
      grid_charge_max_soc:
        "Grid charging charges the batteries up to this state of charge at most. How much pays, SLEMS plans anyway from prices and forecasts, so 100 % limits nothing. A lower value keeps the batteries at a high state of charge less often, and costs some saving on days without much PV. With the feed-in cap the room it needs for the next peak stays free in any case.",
      grid_import_max:
        "Charging from the grid never takes the grid import above this (house plus charging, sum of all phases), e.g. for the agreed connection power; 0 = no limit. Does not protect a single phase or the main fuse. Import peak shaving limits it as well.",
      battery_export:
        "Only with price aware control. Feeds in from the batteries when the credit of the hour is higher than what the energy is worth later (plus the minimum gain and the wear costs), accepting grid import later; not below the morning reserve, at most the maximum grid export while discharging and the feed-in cap. Only pays with a feed-in credit that follows the market price per hour. Check your contract and any subsidy: some do not allow feeding in energy that was charged from the grid.",
      price_min_gain:
        "Keep the energy only in hours that are cheaper by at least this much than the hours it is kept for (forecasts are uncertain).",
      night_reserve_auto:
        "Learns the reserve needed in the morning: every day SLEMS measures how much energy the house needed from battery or grid between the moment PV should have taken over (end of the night discharge as planned) and the moment it really did (PV covering the consumption for 15 minutes), in % of the day's forecast consumption. Needs 14 measured days; the measurement also runs while the night discharge is off.",
      night_reserve_coverage:
        "Share of the mornings the learned reserve covers: 90 % = enough on 9 of 10 mornings. Above 100 % the largest measured gap times this value, e.g. 110 % = 10 % more than the worst morning so far. Lower values feed in more at night.",
      grid_friendly_buffer_auto:
        "Learns the buffer from the recorded PV forecasts: the share by which the forecast was too high, not exceeded for 85 % of the forecast energy of all days (each day weighted by its forecast, so dull days do not set the buffer of a clear day), applied to the PV still expected today; plus the consumption forecast being too low as for the **Charge secured safety buffer**, applied to the consumption while PV is still produced. Needs 14 recorded days.",
      charge_secured_buffer_auto:
        "Learns the safety buffer (charge secured and night discharge target) from the PV forecast being too high and the consumption forecast being too low, the PV as for the grid friendly charging buffer, the consumption the error not exceeded on 85 % of the days with a too low forecast, applied to the forecasts of the rest of the day or the next 24 hours.",
      grid_targets_auto:
        "Learns both grid surplus targets from how far the grid power swings towards import while the batteries control it: while charging the target keeps the grid on the export side 90 % of the time (20–1000 W), while discharging the grid swings around it, half of the time each side (−100 to 300 W): a short import costs little there, a permanent export gives battery energy away. Needs some controlling in operating mode active first.",
      grid_targets_no_import:
        "The learned grid surplus target while discharging stays at 0 W or above: the batteries aim at no grid import instead of a slight one, at the cost of feeding in a little more battery energy.",
      timing_auto:
        "Derives the control interval (0.8 × the report interval of the smart meter) and the averaging window (3 × the report interval) from the learned smart meter interval.",
      regular_full_charge:
        "A battery not full for longer than the interval (or never full since SLEMS records it) is charged first until it was full once, one battery at a time; it may exceed its maximum SoC for that. When discharging it is spared while the other batteries have more than 50 %. Once full it rests 90 s so the cell delta at the top is measured. LFP batteries recalibrate their state of charge only when full.",
      full_charge_interval:
        "Days after the last full charge from which a battery is charged first.",
      learn_capacity:
        "SLEMS always learns the usable capacity from charge and discharge legs of at least 20 % state of charge (DC energy / change of the state of charge; legs with a jump of the state of charge are discarded). On: the learned capacity is used for planning once three legs were measured. Off: the configured capacity applies.",
      consumer_learning:
        "SLEMS always learns along in operating mode active: the power while on (power controlled consumers: the typical power at full load, measured while commanded at 90 % of the maximum power or more, once the device has followed the command) and whether the own thermostat switches the consumer off while it is commanded. On: it plans with the measured power (on/off consumers) or with the learned full load power (power controlled consumers: forecast, daily target, feed-in cap; they are still commanded up to their maximum power, as their power varies, e.g. with the water temperature). Off: the configured values apply. A thermostat that cycles by itself (two pauses within 30 days) is used either way: SLEMS keeps controlling the consumer during its pauses instead of treating it as saturated.",
      feed_in_cap:
        "Keeps the export at the grid connection point below PV peak power × limit. From the PV and consumption forecasts SLEMS plans how much energy above the limit the batteries must absorb, keeps that space free (night discharge, otherwise feeding in battery energy before the peak, as late as possible and never above the limit) and warns if it does not work out. Takes precedence over grid friendly charging, night discharge and battery priority.",
      pv_peak_power: "Peak power of the PV system the limit refers to.",
      feed_in_cap_limit: "Share of the PV peak power that may be fed in at most, e.g. 60 %.",
      feed_in_cap_buffer:
        "Extra space on top of the forecast energy above the limit, in % of it, against a too low PV forecast. Negative values plan with less.",
      target_hours:
        "Hours the daily target needs per period (from one deadline to the next), in half hours. Runtime counts the time the consumer draws power (from 50 W; for a heat pump with hot water release only in hot water mode). Enabled time counts the time SLEMS has it switched on or released, also while it draws nothing (e.g. because its own thermostat or your automation has not started it yet).",
      target_type:
        "Runtime: time the consumer draws power. Enabled time: time SLEMS has it switched on, for devices with their own control (a dehumidifier with a hygrostat). Energy: kWh. Temperature: minimum and target temperature of its storage (temperature sensors). State of charge: the car's at a wallbox (its sensor and battery capacity); once reached the wallbox stays off until the deadline. Counted from one deadline to the next; met from the surplus first. A temperature target applies from midnight (or the earliest start) to the deadline: after the deadline the consumer stays off until then, also with surplus (unless **Minimum again within** is set and the temperature falls below the minimum).",
      release_window:
        "Once opened, the release stays open at least this long, also without surplus, until the daily target is met or its deadline has passed (e.g. so your automation can wait for a compressor run of the heat pump). If it starts during this time, a part may come from the batteries or the grid. With the source **Surplus only** this applies only while the consumer runs: until then the release closes without surplus and opens again with new surplus. SLEMS plans only the energy the consumer really takes; unlike the minimum runtime the release duration does not count for **Avoid short runs**. 0: off.",
      surplus_window:
        "From the PV and consumption forecasts SLEMS finds the window in which a start at any time needs as little energy as possible from the batteries or the grid. It lies between the earliest start and the forced run and sets the start: a hot water charge or a minimum runtime can go beyond it.\n**By surplus**: SLEMS releases as soon as there is enough surplus. The release then stays open for the **Release duration**, afterwards while the surplus lasts. No window is planned.\n**By forecast**: The window appears on the card and in the day chart, and SLEMS also releases for the whole window, also while the surplus dips. A part may then come from the batteries or the grid. With the source **Surplus only** the window is only shown.",
      window_before_forced:
        "The release also opens by the **Release duration** before the latest start, also without surplus, but not forced. It is forced only from the latest start, if your automation has not started the consumer by then. Only with a source beyond the surplus; such a run uses the batteries or the grid like the forced one, just earlier.",
      compensate_switch_diff:
        "For a consumer with a **Switching differential** (in its configuration): its own control starts a charge only that far below the set temperature.\n**On**: For a forced run, the release before it and **Minimum again within**, the **Charge target** is at least the temperature of the storage plus the switching differential, at most the target temperature. The charge starts and the minimum holds; in return such a run always heats by at least the switching differential, also from the batteries or the grid.\n**Off**: The charge target stays at the minimum (plus the reserve until the deadline). The device decides itself: it starts only once the storage is the switching differential below that, so the storage may fall that far below the minimum. SLEMS plans no forced run until then and sends no notification about the missed target.\nFrom the surplus nothing changes: the charge target is the target temperature, and SLEMS releases once a charge would start.",
      force_to_target:
        "With a source beyond the surplus: the forced run and the release before it heat up to the **Target temperature** instead of the minimum, until it was reached once in the period. So the storage gets a full charge every day, also without surplus; with the price aware control in the cheapest time before the deadline. The **Charge target** is the target temperature then. In return more energy comes from the batteries or the grid on dull days.\n**Off**: Only the surplus heats up to the target temperature; without it SLEMS keeps the minimum.\n**Minimum again within** still heats to the minimum only.",
      target_earliest_enabled:
        "Not switched on before the earliest start, also with surplus (e.g. a dehumidifier only from 10:00). Counted until the deadline; the latest start is never before it.",
      target_min_again:
        "Safety net: if the temperature falls below the minimum while the deadline is further away than this (e.g. after showering in the evening), SLEMS sets a replacement target: the minimum again by then. First from the surplus, with the price aware control in the cheapest window, at the end forced, following the **Source** (with **Surplus only** without a forced run). It ends once the minimum is reached; if it is not reached in time, a notification says so. 0: off, after the deadline the consumer waits for the next period as before.",
      target_sensor:
        "Which temperature the minimum and target temperature apply to: the mean of both sensors, or one of them (e.g. the upper sensor for the hot water at the tap). Sensor 1 is the temperature sensor of the storage, sensor 2 the second one in the consumer's configuration. The latest start is estimated with the energy per degree learned for the chosen sensor (the mean's until it is learned).",
      battery_support:
        "Whether the batteries may supply the consumer while it runs without PV surplus (switched on by hand, minimum runtime, a forced run of its daily target).\n**Always**: like any other load.\n**Automatic**: only with the energy the batteries can spare until PV charges them again.\n**Never**: from the grid.\nThe source of the daily target decides something else: whether SLEMS switches the consumer on without surplus to meet its target; with the source surplus + battery such a run uses the batteries regardless of this setting.",
      target_source:
        "What may cover the rest if the surplus is not enough by the deadline. With the batteries (and the grid) the consumer runs from the latest start on regardless of the surplus. Only surplus: the target may be missed (notification).",
      target_priority:
        "The consumer gets the surplus before the batteries if the forecast surplus until the deadline is short for the rest of its target plus filling the batteries.",
      target_deadline: "End of the daily period, e.g. 22:00; also across midnight (06:00 = until the next morning).",
      cap_mode:
        "**Supporting**: gets no other surplus while the feed-in cap is on, only the surplus above the limit the batteries cannot absorb. If the forecast shows that a peak does not fit into the batteries, it runs from the start of the peak so its power is used for the whole peak.\n**Normal**: surplus as without the feed-in cap; above the limit it takes what the batteries and the supporting consumers cannot, before it is curtailed.\n**Never**: surplus as without the feed-in cap, never the surplus above the limit.",
      feed_in_cap_auto_buffer:
        "Uses the recorded PV forecast errors instead of the fixed buffer: of the days with more PV than forecast, the underestimation not exceeded on 80 % of them raises the PV forecast. Needs 14 recorded days; until then the fixed buffer applies.",
      peak_shaving_grid_limit:
        "Below the state of charge threshold, consumption up to this power comes from the grid; the batteries only cover what exceeds it. With a power price in the tariff the limit holds on average over the quarter hour (or hour) as the tariff measures it: a short peak, e.g. while the batteries are at their power limit, is made up for in the rest of the quarter hour, and forced consumers (daily target) give way when the batteries cannot cover the import above it. It never lies below what this month's peak already costs.",
      peak_grid_charge:
        "Only with a power price in the tariff: below the threshold the batteries are topped up from the grid before the next expected peak, in the cheapest quarter hours (with a fixed price as late as possible) and only as far as the import stays below the limit, so the charging costs no power price. The energy for peaks then only has to last until the end of the next block of peaks; the economic mode counts the losses of the charge.",
      peak_shaving_mode:
        "**Economic** (default, needs a power price in the tariff): the limit with the lowest expected cost until the end of the month and its threshold. A lower limit saves power price, but needs more energy held back; what of it is still there when PV refills the batteries takes room from the PV surplus (import price minus feed-in credit per kWh). Limits the batteries cannot hold are left out. Without a power price as with the automatic limit.\n**Automatic limit**: the limit is calculated so that the energy between the minimum state of charge and the set threshold (minus the reserve) lasts until PV refills the batteries.\n**Automatic threshold**: you set the limit (e.g. the power that costs nothing more with a power price), the threshold is calculated so that the energy for the peaks above it (plus the reserve) is kept until PV refills the batteries.\n**Manual**: limit and threshold as set.\nBoth calculations use the consumption peaks of the last days.",
      battery_share_when_secured:
        "Until the charge is secured the batteries get the whole surplus. Secured: the state of charge is at least **Battery priority below state of charge** and the PV surplus expected for the rest of the day covers filling the batteries plus the **Charge secured safety buffer**. From then on the batteries get this share of the surplus, the consumers the rest in the order of their priority; what one side cannot take goes to the other. 100 %: the consumers only get what the batteries cannot take; 0 %: the consumers first. Applies only without grid friendly charging (with it, its feed-in limit decides the split); a daily target short on time and the feed-in cap take precedence.",
      charge_grid_target:
        "Grid power aimed at while the batteries charge: this much is fed in, so that a sudden rise of the consumption is covered before it is drawn from the grid. 0 to 5000 W; 0 W charges with the whole surplus. Learned: 20 to 1000 W.",
      discharge_grid_target:
        "Grid power aimed at while the batteries cover the consumption. Positive: this much battery energy is fed in as a buffer against sudden consumption. Negative: a slight import is allowed, e.g. −50 W leaves 50 W to the grid. −1000 to 1000 W. Learned: −100 to 300 W.",
      discharge_max_grid_export:
        "Hard limit of the grid export while batteries discharge. 0 W: never feed battery energy into the grid. To switch the limit off, set it to the maximum.",
      night_reserve:
        "Energy that should remain in the batteries above their minimum state of charge in the morning, when PV production exceeds the consumption: for mornings when PV takes over later than forecast. In % of the forecast consumption of the coming day, not of the state of charge. Example: 14 kWh forecast, 25 % → 3.5 kWh stay. The night discharge does not go below it (more stays if the PV forecast cannot refill the batteries from there), and consumers on battery support \"automatic\" do not use it.",
    },
    cellDelta: "Cell delta",
    cellDeltaHint: "live, meaningful only near full charge",
    topCellDelta: "Cell delta at top of charge",
    noTopMeasurement: "no measurement yet",
    statusGreen: "good",
    statusYellow: "minor imbalance",
    statusOrange: "moderate imbalance",
    statusRed: "high imbalance",
    balancingSuggested: "Cell balancing recommended",
    balancingSuggestedText:
      "The cells differed by {delta} mV at the top of the charge. Active cell balancing keeps the battery near full charge so the BMS can equalise the cells. It usually takes many hours.",
    startBalancing: "Start cell balancing",
    cancelBalancing: "Cancel cell balancing",
    balancing: "cell balancing",
    startBalancingTitle: "Start cell balancing for {name}?",
    startBalancingText:
      "The battery leaves the normal control: it charges into the top voltage range (from the PV surplus, at least 95 W; without surplus the other batteries cover it), stands by for a measurement, discharges a little and repeats until the cell delta is in the normal range (below 190 mV) or has not fallen for 6 hours, at most 24 h. The BMS equalises only a few mV per day. Its discharge is fed into the grid unless the other batteries charge anyway.",
    balancingNotNeeded: "The last measurement ({delta} mV) is in the normal range; cell balancing is hardly needed.",
    startBalancingConfirm: "Start",
    balancingNeedsActive: "Cell balancing can only be started in operating mode active.",
    balancingNeedsEnabled: "Cell balancing needs an enabled battery.",
    balancingNeedsCommunication: "Cell balancing cannot be started while the communication is paused.",
    balancingNeedsNoSelfTest: "Not during a self-test.",
    selfTestStart: "Run self-test",
    selfTestCancel: "Cancel self-test",
    selfTestTitle: "Self-test of {name}",
    selfTestText:
      "For a few minutes SLEMS rests the battery, charges it with {power}, rests it again and discharges it with {power}. Meanwhile the other batteries and the consumers keep their set points, so a little energy may come from the grid or go into it. SLEMS compares the effect at the smart meter with the values of the battery: sign, units, energy counters, state of charge, response time. If the battery runs the wrong way or far too strongly, the test ends at once. Afterwards SLEMS releases the battery and checks at the smart meter that it really leaves the test power. Best at a quiet time (no large consumers switching, little change of PV).",
    selfTestConfirm: "Start",
    selfTestNeedsActive: "The self-test can only be started in operating mode active.",
    selfTestNeedsEnabled: "The self-test needs an enabled battery.",
    selfTestNeedsCommunication: "The self-test cannot be started while the communication is paused.",
    selfTestNeedsNoBalancing: "Not during a cell balancing run.",
    selfTestOtherRunning: "The self-test of another battery is running.",
    selfTestRunningChip: "Self-test",
    selfTestPendingChip: "Self-test scheduled",
    selfTestRunning: "Self-test running. The other batteries and the consumers keep their set points meanwhile.",
    selfTestProgress: "{phase} (step {step} of {steps}), for {minutes} min, usually {typical} min",
    selfTestPhases: {
      prepare: "taking over", quiet: "reading the registers at rest", idle: "resting", small_charge: "small charge step",
      settle: "waiting", charge: "charging", rest: "resting", small_discharge: "small discharge step",
      discharge: "discharging", release: "handing back", release_late: "reading again",
      charge_to: "charging to {soc}", discharge_to: "discharging to {soc}",
    },
    selfTestProblem: { warning: "Self-test conspicuous", failed: "Self-test found errors" },
    selfTestUnclear: "Self-test partly unclear",
    selfTestUnclearText: "nothing wrong found, but not everything checkable; repeat it with a battery neither full nor empty",
    selfTestProblemText: "see ⋮ → Details",
    selfTestSection: "Self-test",
    selfTestLast: "Last self-test",
    selfTestResults: { ok: "OK", unclear: "partly unclear", warning: "conspicuous", failed: "errors found", cancelled: "cancelled", not_active: "stopped (not active)", paused: "stopped (communication paused)", grid_stale: "stopped (smart meter not reporting)", unreadable: "stopped (battery not readable)" },
    selfTestOutcomes: { ok: "OK", warning: "conspicuous", failed: "error", unclear: "unclear", skipped: "not checked" },
    selfTestChecks: {
      effect_charge: "Charging shows at the smart meter",
      effect_discharge: "Discharging shows at the smart meter",
      power_sign: "Sign of the battery power",
      power_scale: "Size of the battery power",
      response: "Response time",
      counters: "Energy counters",
      soc: "State of charge",
      soc_room: "Room for both directions",
      release: "Hand-back to its own logic",
    },
    selfTestExplain: {
      effect_ok: "Smart meter {meter} at a command of {expected}.",
      effect_none: "The smart meter did not move ({meter} at a command of {expected}): the command does not arrive. Wrong entity or register, remote control not enabled, or the battery is not behind the smart meter.",
      effect_reversed: "The smart meter moved the other way ({meter} at a command of {expected}): the set point is inverted (setting “Invert set point sign”) or charge and discharge are swapped.",
      effect_partial: "Only part of it arrived ({meter} at a command of {expected}): the battery limits itself (state of charge, temperature, own limits) or the set point has a wrong factor.",
      effect_too_large: "The smart meter moved by more than twice the command ({meter} at a command of {expected}): the set point has a wrong factor (e.g. W instead of 0.1 kW).",
      effect_aborted: "SLEMS ended the test at once and released the battery.",
      effect_unclear: "The house consumption changed too much (±{spread}); repeat the test at a quieter time.",
      effect_unclear_charge_small: "The battery was nearly full and could only charge {expected}, too little against the changing house consumption (±{spread}). Not a fault; repeat the test when the battery is not full.",
      effect_unclear_discharge_small: "The battery was nearly empty and could only discharge {expected}, too little against the changing house consumption (±{spread}). Not a fault; repeat the test when the battery is not empty.",
      power_sign_ok: "The battery reports its power with the right sign.",
      power_sign_failed: "The battery reports its power with the opposite sign: switch the setting “Invert power sign”.",
      power_scale_ok: "The reported power matches the smart meter (factor {factor}).",
      power_scale_warning: "The reported power differs from the smart meter by the factor {factor}, e.g. DC instead of AC power or large losses; prefer the AC power sensor if there is one.",
      power_scale_failed: "The reported power differs from the smart meter by the factor {factor}: wrong unit (e.g. kW instead of W) or a wrong factor.",
      power_unclear: "Not checkable: the smart meter did not show the command clearly.",
      power_skipped: "No power sensor configured.",
      response_ok: "Until the smart meter shows it: charging {charge}, discharging {discharge}.",
      response_warning: "Slow: charging {charge}, discharging {discharge} until the smart meter shows it. SLEMS controls this battery more slowly; check the polling interval of its integration.",
      response_unclear: "The smart meter did not show the command clearly.",
      counters_ok: "The charge counter rose while charging, the discharge counter while discharging.",
      counters_swapped: "Charge and discharge counter are swapped.",
      counters_falling: "A counter fell instead of rising.",
      counters_unit: "A counter rose by a multiple of the energy moved: wrong unit (e.g. Wh instead of kWh).",
      counters_both: "Both counters rose at the same time.",
      counters_resolution: "Not checkable: the counters did not move in the short test (too coarse); no error.",
      counters_skipped: "No energy counters configured.",
      soc_ok: "Between {min} and {max}, without jumps.",
      soc_range: "The state of charge was outside 0–100 % ({min}–{max}): wrong register or factor.",
      soc_jump: "The state of charge jumped by {jump} percentage points.",
      soc_against: "The state of charge moved against the direction of the power.",
      soc_room_ok_charge: "The battery was nearly empty ({from}): SLEMS charged it to {target} first, so it can discharge in the test.",
      soc_room_ok_discharge: "The battery was nearly full ({from}): SLEMS discharged it to {target} first, so it can charge in the test.",
      soc_room_not_reached_charge: "The battery did not reach {target} within 30 minutes (only {to}); discharging was not tested. Repeat the test once it has more charge.",
      soc_room_not_reached_discharge: "The battery did not get down to {target} within 30 minutes (only {to}); charging was not tested. Repeat the test once it is less full.",
      release_ok: "Released: the smart meter shows that the battery left the test power ({change}).",
      release_readback: "The battery could not be handed back to its own logic; SLEMS keeps trying.",
      release_held: "Released to “Standby”, the battery stayed at the test power ({change}) although it confirmed the release: it is still remote controlled. Check how the battery is released (e.g. its remote control entity or the release script).",
      release_partial: "Released to “Standby”, the battery went back only partly ({change} after a step of {step}).",
      release_same: "After the release the battery kept about the test power ({change}); its own logic may want just that. Not checkable; repeat the test at another time.",
      release_noisy: "Not checkable: neither the smart meter nor the battery's power showed the release clearly.",
      release_no_step: "Not checkable: the last step did not show at the smart meter.",
    },
    lastBalancing: "Last cell balancing",
    balancingResults: {
      done: "completed",
      cancelled: "cancelled",
      timeout: "stopped: final discharge not finished",
      telemetry: "stopped: battery could not be read",
    },
    cancel: "Cancel",
    disableBatteryTitle: "Disable {name}?",
    disableBatteryText:
      "The battery is then no longer planned with or controlled by SLEMS and hands over to its own logic. If it is discharging right now, the other batteries take over within 5 seconds.",
    disableBatteryConfirm: "Disable",
    groups: {
      mode: "Operation",
      priority: "Battery priority and grid targets",
      temperature: "Temperature charge limit",
      feedInCap: "Feed-in cap",
      gridFriendly: "Grid friendly charging",
      night: "Night discharge",
      peak: "Import peak shaving",
      rotation: "Several batteries",
      fullCharge: "Regular full charge",
      price: "Prices",
      pvPriority: "Battery priority and secured charge",
      dischargeExport: "Export while discharging",
      nightReserve: "Night discharge and morning reserve",
      priceControl: "Price control",
      gridCharge: "Charging from the grid",
      batteryExport: "Discharging into the grid",
      communication: "Communication",
      gain: "Gain",
      timing: "Interval and averaging",
      gridTargets: "Grid targets",
      measured: "Measured values",
    },
    clusters: {
      operation: "Operation",
      pvCharging: "Charging from PV",
      gridConnection: "Grid connection",
      discharging: "Discharging",
      prices: "Prices",
      batteries: "Batteries",
      control: "Control",
    },
  },
  de: {
    historyTab: "Historie",
    hist: {
      intro:
        "Wie die Regelungen an den letzten Tagen gepasst haben und was sie gegenüber der ungeregelten Anlage gespart haben: dieselbe Anlage, deren Batterien jeden Überschuss laden und jeden Bezug decken, ohne die übrigen Regelungen von SLEMS.",
      periods: { 7: "7 Tage", 14: "14 Tage", 30: "30 Tage", month: "Dieser Monat" },
      savingTitle: "Kosten und Ersparnis",
      daysNote: "Abgeschlossene Tage: {days}, seit {first}",
      noBatteryCost: "Energiekosten ohne Batterien",
      usualCost: "Energiekosten ungeregelt",
      cost: "Energiekosten mit SLEMS",
      saving: "Ersparnis Energie durch SLEMS",
      heroLabel: "Ersparnis durch SLEMS {period}",
      heroPeriods: { 7: "in den letzten 7 Tagen", 14: "in den letzten 14 Tagen", 30: "in den letzten 30 Tagen", month: "in diesem Monat" },
      heroBoth: "Ersparnis durch SLEMS und die Batterien {period}",
      heroAgainst: "Gegenüber einer Anlage ohne Batterien",
      legendPower: "Leistungspreis",
      legendPowerPeak: "Spitzenabfang (Leistungspreis)",
      hiddenNote: "Ausgeblendet: {names}. Die Zahlen zeigen nur die sichtbaren Teile.",
      legendBattery: "Batterien",
      views: { slems: "Durch SLEMS", all: "Batterien und SLEMS", peaks: "Spitzen" },
      peaksTitle: "Verhinderte Spitzen",
      peaksLabel: "Balkendiagramm des höchsten Bezugs je Tag, gemessen und ohne SLEMS",
      legendPeak: "Gemessene Spitze",
      legendPrevented: "Verhindert, hätte die Monatsspitze erhöht",
      legendHarmless: "Verhindert, ohne Einfluss auf die Abrechnung",
      legendMonthActual: "Monatsspitze mit SLEMS: {kw} kW",
      legendMonthUsual: "ohne SLEMS: {kw} kW",
      peaksHint:
        "Der höchste Bezug jedes Tages. Nur was über der Monatsspitze mit SLEMS liegt, hätte mehr gekostet (steht unter dem Datum); danach wird die Ersparnis des Monats auf die Tage verteilt.",
      chartHintAll:
        "Was Batterien und SLEMS zusammen gegenüber einer Anlage ohne Batterien sparen (über der Linie) oder kosten (darunter). Was die Batterien heute speichern und du erst morgen verbrauchst, zählt morgen.",
      chartHintBattery:
        "Was die Batterien allein gegenüber einer Anlage ohne Batterien sparen (über der Linie) oder kosten (darunter). Was sie heute speichern und du erst morgen verbrauchst, zählt morgen.",
      protectTitle: "Schutzladungen",
      protectLine: "Schutzladungen der Batterien aus dem Netz: {count}, {kwh} kWh",
      protectItem: "{name}: {starts}× gestartet, {kwh} kWh aus dem Netz",
      protectNote: "Schutzladungen: {count}",
      totalSub: "Energie {energy}, Leistungspreis {power}",
      uncertainty: "Unschärfe des Modells ± {amount}",
      uncertaintyUnknown: "Unschärfe des Modells noch nicht bekannt",
      uncertaintyNone: "Ohne Läufe der preisbewussten Steuerung stammt nichts aus dem Modell",
      powerPrice: "Ersparnis Leistungspreis",
      powerPriceMonth: "Ersparnis Leistungspreis, {month}",
      powerPriceSub: "Monatsspitze {actual} kW statt {usual} kW ohne SLEMS",
      powerPricePeriod: "in diesem Zeitraum {amount}",
      peakUsual: ", ungeregelt {kw} kW",
      tipPeak: "Spitze {kw} kW",
      tipPeakUsual: "ungeregelt {kw} kW",
      tipPeakNoBattery: "ohne Batterien {kw} kW",
      detailPowerShare: "Anteil an der Ersparnis des Monats beim Leistungspreis: {amount}.",
      partPrice: "Preisbewusste Steuerung",
      partCap: "Einspeisebegrenzung",
      partHold: "Vorhalten für Spitzen",
      chartTitle: "Ersparnis je Tag",
      chartHint: "Was SLEMS gegenüber der ungeregelten Anlage spart (über der Linie) oder kostet (darunter). Die ungeregelte Anlage hat dieselben Batterien, aber keine der Regelungen.",
      chartLabel: "Balkendiagramm der Ersparnis je Tag",
      tableTitle: "Regelungen je Tag",
      tableHint: "Wähle einen Tag aus, um die Einzelheiten zu sehen.",
      cols: {
        day: "Tag",
        saving: "Ersparnis",
        peak: "Spitzenabfang",
        price: "Preisbewusste Steuerung",
        cap: "Einspeisebegrenzung",
        grid_friendly: "Netzdienliches Laden",
        morning: "Morgenreserve",
        targets: "Tagesziele",
        forecast: "Prognose PV",
      },
      running: "läuft",
      observed: "{hours} h beobachtet",
      verdicts: {
        peak: { good: "gehalten", tight: "knapp", much: "zu viel vorgehalten", raised: "Spitze gestiegen", over: "über der Grenze" },
        cap: { good: "aufgenommen", over: "über der Grenze" },
        grid_friendly: { good: "voll {time}", open: "offen", same: "nicht voll", missed: "nicht voll" },
        morning: { good: "gepasst", small: "zu klein", large: "zu groß" },
      },
      ofTotal: "{met} von {total}",
      peakSub: "{highest} von {limit} kW",
      peakQuiet: "Ruhiger Tag: {needed} von {expected} kWh erwartet",
      runsSub: "Läufe: {count}",
      kwhAbsorbed: "{kwh} kWh aufgenommen",
      kwhOver: "{kwh} kWh über der Grenze",
      kwhMissing: "{kwh} kWh fehlen",
      sameSub: "ungeregelt auch nicht",
      kwhImport: "{kwh} kWh Bezug",
      kwhLeft: "{kwh} kWh übrig",
      surplus: "{pct} % aus Überschuss",
      total: "Summe",
      detailTitle: "{day} im Einzelnen",
      detailPeak: "Grenze {limit} kW. Höchste Viertelstunde {highest} kW um {at}; niedrigster Ladezustand {soc} %.",
      detailPeakHeld:
        "Vorgehalten {held} kWh (davon Polster für Überraschungen {cushion} kWh), gebraucht {needed} kWh; die Tage davor ließen {expected} kWh erwarten.",
      detailPeakCharged: "Für Spitzen aus dem Netz geladen: {charged} kWh, Kosten {cost}.",
      detailPeakDisplaced:
        "Die vorgehaltene Energie ließ keinen Platz für {kwh} kWh PV-Überschuss, der stattdessen bei vollen Batterien eingespeist wurde (Kosten {cost}).",
      peakDisplaced: "PV verdrängt: {kwh} kWh",
      detailRun: "{start} – {end}: {acts}, {saving}",
      detailPriceFloor:
        "Während der Läufe kamen {kwh} kWh aus dem Netz, während die Batterien an der Schwelle des Spitzenabfangs standen: Die Energie darunter ist für Spitzen vorgehalten.",
      detailPriceDisplaced:
        "Die aus dem Netz geladene Energie ließ keinen Platz für {kwh} kWh PV-Überschuss, der stattdessen bei vollen Batterien eingespeist wurde. Das ist in der Ersparnis der Läufe enthalten.",
      acts: { price_hold: "Energie gehalten", grid_charge: "aus dem Netz geladen", battery_export: "aus den Batterien eingespeist" },
      detailCap:
        "{absorbed} kWh über der Grenze gingen in die Batterien, {over} kWh darüber hinaus. Die ungeregelte Anlage hätte {usual} kWh verloren.",
      detailCapForecast: "Prognose in der Nacht: {expected} kWh über der Grenze; gemessen: {above} kWh.",
      detailCapExport: "Vor der Spitze aus den Batterien eingespeist, um Platz zu schaffen: {export} kWh, Verluste und Verschleiß {cost}.",
      detailFull: "Batterien voll um {time}.",
      detailNotFull: "Batterien nicht voll, {missing} kWh fehlen; die ungeregelte Anlage wäre voll geworden.",
      detailNotFullSame: "Batterien nicht voll, {missing} kWh fehlen; die ungeregelte Anlage wäre auch nicht voll geworden.",
      detailOpen: "Noch nicht beurteilt.",
      detailMorning:
        "Übernahme durch die PV für {planned} geplant, gemessen bis {until}: {import} kWh aus dem Netz, {left} kWh in den Batterien übrig.",
      targetMet: "Ziel erreicht",
      targetMissed: "Ziel verfehlt",
      targetUncontrolled: "nicht durchgehend von SLEMS gesteuert",
      detailTarget: "{name}: {result}, {kwh} kWh",
      detailPv: "PV {actual} kWh statt {forecast} kWh vorhergesagt.",
      detailLoad: "Verbrauch {actual} kWh statt {forecast} kWh vorhergesagt.",
      detailCosts: "Energiekosten {cost}; ungeregelt {usual}; ohne Batterien {noBattery}.",
      detailObserved: "{hours} von 24 Stunden beobachtet, Unterbrechungen (z. B. ein Neustart): {pauses}.",
      notes: "Hinweise",
      costs: "Kosten",
      empty: "Noch keine Tage aufgezeichnet. Die Aufzeichnung beginnt mit dieser Version; ein Tag wird in der Nacht danach ausgewertet.",
      noTariff: "Kosten und Ersparnis brauchen einen Tarif: Lege deinen mit **Tarif hinzufügen** auf der Seite der SLEMS-Integration an.",
      explain: [
        "Die Ersparnis ist die Summe dessen, was die Regelungen getan haben: die gemessene Ersparnis jedes Laufs der preisbewussten Steuerung, die Energie, die die Einspeisebegrenzung vor dem Abregeln bewahrt hat, abzüglich der Verluste der für Spitzen vorgehaltenen Energie. Tage ohne Eingriff zeigen, wie weit das Batteriemodell danebenliegt; das ist die Unschärfe.",
        "Leistungspreis: aus den höchsten Intervallen der abgeschlossenen Tage der Anlagen; Tage vor dieser Aufzeichnung zählen mit ihrer gemessenen Spitze für alle gleich. Die bisherige Ersparnis eines Monats wird danach auf seine Tage verteilt, wie weit ihre Spitzen ohne SLEMS über der Monatsspitze mit SLEMS gelegen wären (siehe **Spitzen**); frühere Tage können sich deshalb noch ändern. In der Energie allein zeigt der Spitzenabfang nur seine Kosten.",
        "Die Werte eines Tages erscheinen in der Nacht danach. Tage vor Beginn dieser Aufzeichnung zeigen nur den Spitzenabfang.",
      ],
    },
    overview: "Übersicht",
    batteries: "Batterien",
    consumers: "Verbraucher",
    settings: "Einstellungen",
    grid: "Netz",
    pv: "PV",
    house: "Haus",
    battery: "Batterie",
    import: "Bezug",
    export: "Einspeisung",
    charging: "Laden",
    discharging: "Entladen",
    idle: "Standby",
    batteryFull: "Voll",
    batteryEmpty: "Leer",
    energyFlow: "Energiefluss",
    flowView: "Ansicht des Energieflusses",
    flowSum: "Summiert",
    flowDevices: "Nach Geräten",
    capacityNotLearned: "Noch nicht gelernt; es gilt die eingestellte Kapazität.",
    nightBuffer: "Behält {value} Sicherheitspuffer für den nächsten Tag zurück, einstellbar in",
    mainFunctions: "Wichtige Funktionen",
    settingsSearch: "Einstellungen durchsuchen",
    settingsSearchClear: "Suche leeren",
    settingsSearchHits: "Treffer: {n}",
    settingsSearchNone: "Keine Einstellung gefunden",
    batteriesAll: "Alle Batterien",
    featureOn: "An",
    featureOff: "Aus",
    featureFeedInLimit: "Einspeisegrenze: {value}",
    featureLimit: "Grenze: {value}",
    featureNight: "Heute Nacht {power}, bis {soc}",
    featureNightTarget: "Entlädt bis {soc}",
    capacityLearnedUnused: "Gelernt: {value}, nicht verwendet",
    minPowerInEffect: "Wirksam: Laden ab {charge}, Entladen ab {discharge}",
    minPowerNone: "jeder Leistung",
    minPowerNotLearned: "Die Verluste bei kleiner Leistung sind noch nicht gelernt; bis dahin gilt keine Schwelle.",
    assistantSuggest: "Vorschlag: {value}",
    assistantOn: "an",
    assistantOff: "aus",
    assistantApply: "Übernehmen",
    assistantSimulate: "Im Simulator zeigen",
    assistantSimulateAll: "Alle Vorschläge im Simulator zeigen ({n})",
    assistantOpen: "{n} Vorschläge oder Hinweise in diesem Bereich",
    assistantMatches: "Passt zum Vorschlag",
    assistantNear: "Nahe am Vorschlag ({value})",
    assistantMonth: "letzter Monat",
    assistantMonths: "letzte {n} Monate",
    assistantLimits: "Grenzen der Anlage",
    assistantLimitsIntro: "Daran ändert keine Einstellung etwas; die Simulation zeigt, was andere Batterien in den aufgezeichneten Monaten geändert hätten.",
    assistantHardware: "Im Simulator zeigen",
    assistantNotes: {
      capacity_pv: "Batterien an {days} von {of} Tagen voll und trotzdem im Schnitt {kwh} eingespeist: Mehr Kapazität würde das speichern.",
      capacity_night: "Batterien an {days} von {of} Tagen leer, währenddessen im Schnitt {kwh} Netzbezug: Mehr Kapazität würde das decken.",
      charge_power: "{hours} h mit voller Leistung geladen und trotzdem eingespeist: Bis zu {kw} Ladeleistung hätten es aufgenommen.",
      discharge_power: "{hours} h mit voller Leistung entladen und trotzdem Netzbezug: Bis zu {kw} Entladeleistung hätten es gedeckt.",
      price_spread: "Liegt nicht an der Einstellung: Die Preisunterschiede des Tarifs decken Verluste und Verschleiß kaum (Backtest {months}: ca. {saving}/Monat).",
      goal_no_export: "Für das Ziel nicht vorgeschlagen: **Maximale Einspeisung beim Entladen** ist 0 W, aus den Batterien würde nichts eingespeist.",
      import_max_unset: "Mit Leistungspreis lädt SLEMS bis zu der Grenze aus dem Netz, die sich rechnet. Hast du eine vereinbarte Anschlussleistung, trage sie hier ein: Der Tarif kennt sie nicht.",
    },
    assistantLabel: "Assistent",
    assistantLoading: "Vorschläge werden berechnet …",
    assistantModeOff: "Aus",
    assistantModeBalanced: "Ausgewogen",
    assistantOffHint: "Der Assistent schlägt Werte für die Einstellungen vor, aus Tarif, Anlage und Beobachtungen.",
    assistantBalancedHint: "Grundregeln, Tarif und Beobachtungen, ohne besonderen Schwerpunkt.",
    assistantGoals: {
      self_consumption: "Eigenverbrauch",
      costs: "Kosten sparen",
      grid: "Netzdienlich",
      battery_first: "Batterie zuerst",
      battery_care: "Batterie schonen",
    },
    assistantGoalHints: {
      self_consumption: "Möglichst viel eigener PV-Strom im Haus, kein Handel mit dem Netz.",
      costs: "Möglichst niedrige Stromkosten; nutzt, was der Tarif erlaubt.",
      grid: "Entlastet das Netz: Mittagsspitzen in die Batterien, nachts einspeisen, Bezugsspitzen abfangen.",
      battery_first: "Die Batterien laden zuerst und sind früh voll, mit Reserve z. B. für Notstrom oder unsichere Prognosen.",
      battery_care: "Weniger Zyklen, weniger Zeit bei hohem Ladezustand und hoher Temperatur.",
    },
    assistantSources: {
      goal: "Ziel: {goal}",
      auto: "Grundregel",
      full_charge: "Grundregel",
      learned_capacity: "Grundregel: Kapazität gelernt",
      device_min_soc: "Gerät: entlädt nur bis {pct}",
      export_cap: "Beobachtung: Einspeisung an {days} von {of} Tagen bei {kw} gedeckelt",
      pv_peak: "Beobachtung: PV bis {kw} gemessen (Stundenmittel)",
      hot: "Beobachtung: {name} {hours} h bei {temp} oder mehr",
      friendly_short: "Beobachtung: an {days} von {of} Tagen nicht voll, obwohl eingespeist wurde (fehlten im Schnitt {kwh})",
      not_full: "Beobachtung: {name} seit {days} Tagen nicht voll",
      never_full: "Beobachtung: {name} seit der Aufzeichnung nie voll",
      dynamic: "Tarif: dynamisch",
      country: "Land: {country}",
      import_fixed: "Tarif: fester Bezugspreis",
      export_fixed: "Tarif: Einspeisung nicht nach Börsenpreis",
      export_market_night:
        "Tarif: Einspeisung nach Börsenpreis, den die Nachtentladung nicht beachtet; die preisbewusste Steuerung wählt die Stunden",
      power_price: "Tarif: Leistungspreis",
      negative_zero: "Tarif: keine Vergütung bei negativen Preisen",
      price_backtest: "Beobachtung ({months}): spart ca. {saving}/Monat",
      peak_backtest: "Beobachtung ({months}): spart ca. {saving}/Monat, Grenze {limit}",
    },
    inEffect: "Wirksam: {value} ({how})",
    deviceOutput: "Abgabe",
    deviceInput: "Aufnahme",
    today: "Heute",
    dayChart: "Heute: Prognose und Plan",
    dayChartTomorrow: "Morgen: Prognose und Plan",
    tomorrow: "Morgen",
    dayChartHint: "Mittlere Leistung je halbe Stunde (links), Gesamt-Ladezustand (rechts)",
    pvForecast: "PV-Prognose",
    pvActual: "PV gemessen",
    consumptionForecast: "Verbrauchsprognose",
    consumerForecast: "Verbraucher (geplant)",
    consumptionActual: "Verbrauch gemessen",
    plannedCharge: "Geplantes Laden",
    plannedGridCharge: "Geplantes Laden aus dem Netz",
    actualCharge: "Laden aus PV",
    actualGridCharge: "Laden aus dem Netz",
    actualMixedCharge: "Laden aus PV und Netz",
    actualChargeTotal: "Laden gemessen",
    plannedDischarge: "Geplantes Entladen",
    actualDischarge: "Entladen gemessen",
    exportForecast: "Einspeisung (Prognose)",
    exportActual: "Einspeisung gemessen",
    importForecast: "Netzbezug (Prognose)",
    importActual: "Netzbezug gemessen",
    gridFriendlyLine: "Grenze netzdienliches Laden",
    peakLine: "Grenze Bezugsspitzen",
    socForecast: "Ladezustand-Prognose",
    socActual: "Ladezustand gemessen",
    showTable: "Tabelle anzeigen",
    showChart: "Diagramm anzeigen",
    hour: "Stunde",
    now: "jetzt",
    noData: "Noch keine Prognose verfügbar",
    soc: "Ladezustand",
    planned: "Geplant",
    currentDetail: (amps, phases) => `${amps} A, ${phases} ${phases === 1 ? "Phase" : "Phasen"}`,
    storedEnergy: "Gespeichert",
    menu: "Menü",
    enableBattery: "Aktivieren",
    disableBattery: "Deaktivieren",
    pauseCommunication: "Kommunikation pausieren (Firmware-Update)",
    resumeCommunication: "Kommunikation fortsetzen",
    resume: "Fortsetzen",
    paused: "Kommunikation pausiert",
    extendPause: "Pause verlängern (+{min} min)",
    pausedManual: "Kommunikation pausiert bis {time} (z. B. für ein Firmware-Update).",
    pausedFirmware: "Firmware-Update erkannt: Kommunikation pausiert bis {time}.",
    pauseTitle: "Kommunikation mit {name} pausieren?",
    pauseText: "SLEMS gibt die Batterie an ihre eigene Logik zurück und liest und sendet {min} Minuten lang nichts, z. B. während eines Firmware-Updates. Danach verbindet es sich von selbst wieder; du kannst auch früher fortsetzen.",
    pauseConfirm: "Pausieren",
    details: "Details",
    phase: "Phase",
    phaseNotLearned: "noch nicht gelernt",
    phaseChosen: "von dir gewählt",
    phaseMeasuredNow: "zuletzt an {phase} gemessen",
    threePhases: "dreiphasig",
    relearnPhase: "Neu lernen",
    relearnPhaseTitle: "Phase von {name} neu lernen?",
    relearnPhaseText: "SLEMS verwirft die Phase und lernt sie aus dem Verlauf der letzten zwei Tage und den folgenden Werten neu; bis dahin steht dort „noch nicht gelernt“. Die Phase einer Batterie kommt aus ihrem Selbsttest: Mach danach einen. Kommt wieder dieselbe Phase heraus, fragt Einstellungen → Reparaturen, ob sie stimmt.",
    deviceView: "Gerät in Home Assistant öffnen",
    close: "Schließen",
    noDetails: "Keine Details verfügbar.",
    model: "Modell",
    deviceName: "Gerätename",
    emsVersion: "EMS-Firmware",
    vmsVersion: "VMS-Firmware",
    bmsVersion: "BMS-Firmware",
    commFirmware: "Kommunikationsmodul",
    macAddress: "MAC-Adresse",
    capacity: "Kapazität",
    totalCharged: "Gesamt geladen",
    totalDischarged: "Gesamt entladen",
    lastFullCharge: "Letzte Vollladung",
    fullChargeDue: "Vollladung fällig",
    fullChargeDueHint: "Länger als das eingestellte Intervall nicht voll: wird zuerst geladen, bis sie einmal voll war (siehe Einstellungen, regelmäßige Vollladung).",
    fullChargeOverdue: "Lange nicht voll geladen",
    fullChargeOverdueText: "{name} war zuletzt vor {days} Tagen voll. Fehlt die PV, lädt SLEMS sie bei der nächsten Gelegenheit zuerst.",
    topDeltaMeasured: "Zell-Delta zuletzt gemessen",
    responseTime: "Reaktionszeit",
    responseNotLearned: "noch nicht gelernt (alle Batterien: {value})",
    deadTime: "Totzeit",
    deadTimeValue: "{value} (gemessen {when})",
    deadTimeNotMeasured: "noch nicht gemessen",
    deadTimeRunning: "Messung läuft …",
    deadTimeFailed: { unclear: "letzte Messung unklar (Netz unruhig)", not_quiet: "letzte Messung nicht möglich (Netz nicht ruhig)", not_running: "letzte Messung nicht möglich (Batterie lief nicht)", other: "letzte Messung abgebrochen" },
    probeResponse: "Reaktionszeit und Phase messen",
    automatic: "automatisch",
    learned: "gelernt",
    learnedWaiting: "Noch zu wenig Daten zum Lernen; dieser Wert gilt.",
    batteryPriorityWaiting: "Wird berechnet, wenn die PV das nächste Mal übernimmt; bis dahin gilt dieser Wert.",
    simBatteryPriority: "Wirksam: heute {today}, morgen {tomorrow}",
    learnedProgress: "Noch zu wenig Daten zum Lernen ({missing}); dieser Wert gilt.",
    learnedPartial: "Ein Teil ist gelernt ({value}); bis auch der Rest gelernt ist ({missing}), gilt der größere Wert aus diesem und dem eingestellten.",
    learnedBasis: {
      pv: "PV-Prognose {have} von {need} Tagen",
      consumption: "Verbrauchsprognose {have} von {need} Tagen",
      morning: "{have} von {need} Tagen gemessen",
      grid_target_charge: "{have} von {need} Messwerten beim Laden",
      grid_target_discharge: "{have} von {need} Messwerten beim Entladen",
    },
    cycles: "Ladezyklen",
    forecastAccuracy: "Prognosegüte",
    forecastAccuracyHint: "Verbrauch: für die letzten 14 Tage nachgerechnet; PV: gespeicherte Prognosen mit der Erzeugung verglichen",
    consumptionForecastTitle: "Verbrauch",
    pvForecastTitle: "PV",
    accuracy: "Treffsicherheit",
    lastDays: "letzte {n} Tage",
    collectingData: "sammelt noch Daten ({n}/{min} Tage)",
    tendency: "Tendenz",
    tooHigh: "zu hoch",
    tooLow: "zu niedrig",
    balanced: "ausgeglichen",
    hourlyCourse: "Tagesverlauf",
    hourlyDeviation: "{pct} Abweichung pro Stunde",
    dataBasis: "Datenbasis",
    consumptionBasis: "{days} Tage Verbrauch",
    heatPumpBasis: ", {days} Tage Wärmepumpe mit Temperatur",
    pvBasis: "{days} Tage aufgezeichnet",
    tomorrowExpected: "Morgen (erwartet)",
    nowcast: "Angehoben",
    nowcastText: "+{w} W für die nächsten 24 Stunden: die letzten Stunden lagen deutlich über der Prognose",
    storedOf: "{stored} von {capacity} kWh",
    powerGridSide: "Leistung (netzseitig)",
    setPoint: "Vorgabe SLEMS",
    efficiency: "Gesamtwirkungsgrad",
    state: "Status",
    temperature: "Temperatur",
    storageTemperature: "Speichertemperatur",
    vehicleSoc: "Ladestand des Fahrzeugs",
    plugged: "angesteckt",
    unplugged: "nicht angesteckt",
    enabled: "Aktiviert",
    currentPower: "Aktuelle Leistung",
    heatPumpState: { heating: "Heizen", hotWater: "Warmwasser", running: "Läuft", standby: "Standby" },
    heatingToday: "Heizen heute",
    forecastToday: "Prognose heute",
    aboutEnergy: "ca. {energy}",
    timeWindow: "Zeitfenster",
    releasePlanned: "Freigabe geplant",
    energyNeed: "Energiebedarf",
    targetEnergyToday: "heute ca. {energy}",
    enableControl: "Steuerung einschalten",
    disableControl: "Steuerung ausschalten",
    chargeNowStart: "Sofort laden starten",
    chargeNowStop: "Sofort laden beenden",
    chargeNowTitle: "{name} sofort laden?",
    chargeNowText: "Lädt mit voller Leistung, unabhängig vom Überschuss und vom Tagesziel. Die Batterien helfen gemäß der Batterie-Unterstützung, den Rest liefert das Netz. Endet von selbst, wenn das Auto abgesteckt wird oder diesen Ladestand erreicht.",
    chargeNowNeedsControl: "Dafür muss die Steuerung dieser Wallbox eingeschaltet sein.",
    relearnPhaseMenu: "Phase neu lernen",
    history: "Verlauf",
    selfTestShow: "Prüfergebnisse anzeigen",
    selfTestHide: "Prüfergebnisse ausblenden",
    unavailableSettings: "Aktuell nicht nutzbar",
    settingNeeds: {
      tariff: "Braucht einen Tarif. Du kannst ihn auf der Integrationsseite von SLEMS hinzufügen.",
      battery: "Braucht eine steuerbare Batterie.",
      anyBattery: "Braucht eine Batterie.",
      batteries: "Braucht mindestens zwei steuerbare Batterien.",
      pv: "Braucht PV: eine PV-Leistung (Zahnrad der Integration, PV & Prognose) oder eine Batterie mit eigenen PV-Modulen.",
    },
    release: "Freigabe",
    hotWaterRelease: "Warmwasser-Freigabe",
    releaseOn: "an",
    releaseOff: "aus",
    releaseForced: "an (erzwungen)",
    releaseLatest: "spätester Start {time}",
    releaseSection: "Freigabe",
    hotWaterReleaseSection: "Warmwasser-Freigabe",
    releaseWindow: "Freigabedauer",
    windowBeforeForced: "Vor dem erzwungenen Start",
    surplusWindow: "Überschuss-Fenster",
    blocked: "gesperrt",
    saturated: "gesättigt",
    heldCommand: "gehalten, zieht zu wenig",
    resting: "Thermostat-Pause",
    runningOnItsOwn: "läuft eigenständig",
    controlOff: "Steuerung aus",
    plannedControlOff: "– (Steuerung aus)",
    onlyWithControl: "Wirkt nur bei aktiver Steuerung.",
    capSection: "Einspeisebegrenzung",
    capRole: "Einsatz",
    targetSection: "Tagesziel",
    hotWaterTargetSection: "Warmwasser-Tagesziel",
    batterySupport: "Batterie-Unterstützung",
    consumerControl: "Steuerung",
    consumerLearning: "Lernen",
    supportBudget: "Spielraum {kwh}",
    supportFromGrid: "Batterie deckt ihn nicht",
    supportFromBattery: "Batterie deckt ihn",
    gridBadge: "Netz",
    targetNoFit: "Die Stunden passen nicht in die Zeit vom frühesten Beginn bis zur Frist – das Ziel ist so nicht erreichbar.",
    targetNoFitEnergy: "Die Energie passt auch bei voller Leistung nicht in die Zeit vom frühesten Beginn bis zur Frist – das Ziel ist so nicht erreichbar.",
    noPowerBadge: "keine Leistung",
    noPowerText: "Nimmt seit {days} Tagen keine Leistung auf, obwohl SLEMS ihn einschaltet – ausgeschaltet, Sicherung oder defekt?",
    targetKind: "Art",
    targetHours: "Stunden",
    targetEnergy: "Energie",
    targetSoc: "Ziel-Ladestand",
    targetSensor: "Fühler",
    targetEarliestOn: "Frühester Beginn",
    targetEarliest: "Ab",
    targetWaiting: "wartet bis {time}",
    targetMin: "Mindesttemperatur",
    targetMax: "Zieltemperatur",
    targetMinAgain: "Minimum spätestens wieder nach",
    targetNetUntil: "Minimum bis {time}",
    targetNetChip: "Minimum nachladen",
    laneNet: "Minimum nachladen bis {until}",
    targetDeadline: "Bis",
    targetSource: "Quelle",
    targetPriority: "Vor der Batterie, wenn knapp",
    targetProgress: "Heute",
    targetProgressTomorrow: "Morgen",
    hotWaterTargetProgress: "Warmwasser heute",
    hotWaterTargetProgressTomorrow: "Warmwasser morgen",
    targetUntil: "bis {time}",
    wearCost: "Verschleißkosten",
    wearEstimated: "geschätzt",
    wearHint: "Verschleißkosten geschätzt: Anschaffungspreis und Zyklen laut Hersteller lassen sich in der Batterie-Konfiguration nachtragen (Einstellungen → SLEMS → Batterie bearbeiten).",
    targetLatest: "erzwungen ab {time}",
    targetWindow: "Freigabe offen",
    targetPlanned: "Überschuss-Fenster offen",
    planSurplus: "Überschuss-Fenster {from}–{until}",
    laneSurplus: "Überschuss-Fenster {from}–{until}",
    targetPlan: "Plan",
    hotWaterTargetPlan: "Warmwasser-Plan",
    planWindow: "Freigabe {from}–{until}",
    planRun: "dauert ca. {duration}",
    planForecast: "ohne Heizen um {time} ca. {temperature}",
    lanesTitle: "Tagesziele",
    lanePeriod: "Zeitraum {from}–{until}",
    laneWindow: "Freigabe {from}–{until}",
    laneForced: "erzwungen {from}–{until}",
    laneRunning: "läuft, bis ca. {until}",
    laneDone: "erreicht",
    laneLegend: { period: "Zeitraum", net: "Minimum nachladen", release: "Freigabe", surplus: "Überschuss-Fenster", forced: "Erzwungen", running: "Läuft", deadline: "Frist" },
    targetLatestPrice: "ab {time} im günstigsten Fenster",
    targetForcedPrice: "läuft im günstigsten Fenster",
    targetLatestLimit: "erzwungen ab {time}, früher wegen der Bezugsgrenze",
    targetForcedLimit: "läuft erzwungen, früher wegen der Bezugsgrenze",
    targetDone: "erreicht",
    targetEnergyLeft: "noch ca. {energy}",
    targetEnergyLearning: "Energie wird noch gelernt",
    targetEnergyEstimated: "noch ca. {energy} (geschätzt aus den letzten Tagen)",
    targetEnergyTomorrow: "morgen ca. {energy}",
    targetEnergyTomorrowEstimated: "morgen ca. {energy} (geschätzt aus den letzten Tagen)",
    targetForced: "läuft erzwungen",
    targetForcedAwaits: "erzwungen, Start erst unter {temperature}",
    targetStartBelow: "Start erst unter {temperature}",
    compensateSwitchDiff: "Schaltdifferenz ausgleichen",
    forceToTarget: "Erzwingen bis Zieltemperatur",
    targetBoost: "vor der Batterie",
    targetMinShort: "min.",
    targetGoalTemp: "Ziel",
    targetBoostChip: "Vorrang",
    batteryExportText: "Einspeisen aus den Batterien: {energy} ab {time}",
    batteryExportNoEffect: "Batterien ins Netz entladen ohne Wirkung mit deinem Einspeisetarif (keine stündliche Vergütung nach Börsenpreis)",
    priceRoomText: "Lädt bis {time} nur begrenzt und speist ein: Platz für den Überschuss günstigerer (negativer) Zeiten",
    gridChargeText: "Netzladen: {energy} ab {time} (spart etwa {saving})",
    priceHoldText: "Batterien decken die Zeiten ab {price}; Netz für {duration} zu günstigeren Zeiten bis {until}",
    priorityConsumers: "Vorrang vor den Batterien: {names}",
    targetForcedChip: "erzwungen",
    chargeNow: "Sofort laden",
    chargeNowUntil: "Bis",
    chargeNowChip: "lädt sofort",
    vehicle: "Auto",
    storageCapacity: "Speicherreserve",
    storageLearning: "lernt noch ({runs}/3 Heizläufe, {marks}/2 Taktbeginne)",
    storageUntilCycling: "{energy} bis zum Takten",
    storageUntilFull: "{cycling} bis zum Takten, {full} bis voll",
    hotWaterControl: "Warmwasser-Steuerung",
    consumerResponseTime: "Reaktionszeit an/aus (eigener Sensor)",
    gridResponseTime: "Reaktionszeit an/aus am Zähler",
    notControlled: "nur gemessen",
    noBatteries: "Keine Batterien konfiguriert.",
    noConsumers: "Keine Verbraucher konfiguriert.",
    disabled: "deaktiviert",
    notResponding: "reagiert nicht",
    unreadable: "nicht lesbar",
    unreadableText: "SLEMS kann die Batterie nicht lesen; sie wird weder eingeplant noch gesteuert.",
    trial: "Probebetrieb",
    observedAfterUpdate: "nach Update beobachtet",
    trialText: {
      waiting: "Probebetrieb des Profils: SLEMS steuert die Batterie, sobald ihr Selbsttest mit den Prüfungen des Profils bestanden ist. Er startet von selbst, sobald er möglich ist.",
      running: "Probebetrieb des Profils: Der Selbsttest mit den Prüfungen des Profils läuft.",
      unclear: "Probebetrieb des Profils teilweise unklar: SLEMS wiederholt den Selbsttest; unter Einstellungen → Reparaturen kannst du ihn als bestanden übernehmen.",
      failed: "Probebetrieb des Profils nicht bestanden: SLEMS steuert die Batterie nicht. Die Reparatur unter Einstellungen → Reparaturen nennt die Fehler.",
      observing: "Nach einem Firmware-Update beobachtet: SLEMS steuert die Batterie, begrenzt die ersten Vorgaben je Richtung auf 100 W und vergleicht einen Tag lang ihre Register mit dem Geschriebenen.",
    },
    gridStale: "Smart Meter meldet nicht",
    gridStaleText: "Die Batterien folgen ihrer eigenen Logik, bis der Smart Meter wieder meldet.",
    notRespondingText: "liefert die vorgegebene Leistung nicht ({reason}); an die eigene Logik übergeben, neuer Versuch um {time}",
    bmsFullText: "Das BMS hat die Ladung bei {soc} % beendet, weil eine Zelle voll ist; geladen wird erst wieder, nachdem die Batterie entladen hat.",
    bmsEmptyText: "Das BMS hat das Entladen bei {soc} % beendet.",
    notRespondingReasons: {
      charge_not_delivered: "lädt nicht",
      discharge_not_delivered: "entlädt nicht",
      write_failed: "Befehl nicht bestätigt",
    },
    feedInLimitReasons: {
      disabled: "aus",
      no_forecast: "keine Prognose",
      not_enough_surplus: "keine – sofort laden",
      bad_weather: "aus (Schlechtwetter-Modus)",
    },
    controlMenu: "Regelung",
    badWeather: "Schlechtwetter-Modus",
    badWeatherUntil: "Schlechtwetter-Modus bis {time}",
    badWeatherOff: "Schlechtwetter-Modus beenden (bis {time})",
    badWeatherTitle: "Schlechtwetter-Modus einschalten?",
    badWeatherText:
      "Bis zum Morgen nach dem nächsten Abend speichern die Batterien jeden Überschuss sofort, statt netzdienlich zu laden, und die Nachtentladung ist aus: tagsüber eingeschaltet bis zum nächsten Morgen, nachts bis zum übernächsten Morgen. Der Morgen ist die erste Stunde, in der die PV-Prognose wieder über dem Verbrauch liegt; ohne eine solche Stunde in der Prognose läuft der Modus weiter. Ziel-Netzüberschuss, Einspeisebegrenzung und die Grenzen der Batterien bleiben. Er endet von selbst.",
    badWeatherConfirm: "Einschalten",
    controlDetails: "Details der Regelung",
    sectionControl: "Regelung",
    sectionMeter: "Smart Meter",
    sectionBatteries: "Reaktionszeit Batterien",
    controlStatus: "Status",
    gainCurrent: "Aktuelle Regelverstärkung",
    gainSetting: "Regelverstärkung (Einstellung)",
    controlInterval: "Regelintervall",
    averageWindow: "Mittelungsfenster Überschuss",
    fixed: "fest",
    meterSource: "Quelle",
    meterInterval: "Aktualisierungsintervall",
    meterAge: "Alter des letzten Werts",
    roundTrip: "Antwortzeit (Median / p95 / max)",
    meterErrors: "Fehler",
    meterFallback: "Heute über die Entität",
    allBatteries: "Alle Batterien",
    notLearned: "noch nicht gelernt",
    exportBelowTarget:
      "Die maximale Einspeisung beim Entladen ({limit}) liegt unter dem Ziel-Netzüberschuss beim Entladen ({target}): Die Batterien regeln auf {limit}.",
    feedInCap: "Einspeisebegrenzung",
    capAbsorb: "{absorb} aufnehmen",
    capExport: "davor {export} einspeisen (bis {time})",
    capNoPeak: "keine Spitze über {limit}",
    capProblems: {
      battery_too_small: "Einspeisebegrenzung: Batterien zu klein",
      too_late: "Einspeisebegrenzung: zu wenig Zeit für Platz",
      charge_power_too_low: "Einspeisebegrenzung: Ladeleistung zu gering",
      limit_exceeded: "Einspeisung über der Grenze",
    },
    capProblemTexts: {
      battery_too_small: "Die Batterien können die prognostizierte Energie über der Grenze nicht aufnehmen ({space} nötig); der Rest wird abgeregelt.",
      too_late: "Es bleibt nicht genug Zeit oder Leistung, um vor der Spitze {export} einzuspeisen; ein Teil des Überschusses wird abgeregelt.",
      charge_power_too_low: "Die Batterien können nicht schnell genug laden; etwa {curtailed} würden abgeregelt. Ein Verbraucher mit dem Einsatz „Unterstützend“ oder „Normal“ bei der Einspeisebegrenzung kann ihn aufnehmen.",
      limit_exceeded: "Die Einspeisung liegt seit mehr als 5 Minuten über der Grenze.",
    },
    capNote: "Grenze {limit}. Puffer in Verwendung: {buffer}{source}, mindestens {min} je Spitze.",
    capBufferShort: "Einspeisebegrenzung: Prognose im Pufferbereich",
    capBufferShortText:
      "Die Prognose bewegt sich innerhalb der Pufferzone: Die erwartete Energie über der Grenze passt in die Batterien, nur der volle Sicherheitspuffer nicht.",
    capMissing: "Derzeit nicht in der Planung: {batteries}.",
    capTakeover: "Einspeisebegrenzung: Verbraucher übernehmen den Rest",
    capTakeoverText: "{energy} passen nicht in die Batterien und gehen voraussichtlich statt Abregeln an: {consumers}.",
    batteryMissing: {
      balancing: "Zellausgleich",
      paused: "Kommunikation pausiert",
      disabled: "deaktiviert",
      not_responding: "reagiert nicht",
      unreadable: "nicht lesbar",
      trial: "Probebetrieb seines Profils",
    },
    capBufferAuto: " (gelernt aus {days} Tagen)",
    capBufferWaiting: " (fest; automatisch ab 14 aufgezeichneten Tagen, bisher {days})",
    capLine: "PV-Grenze der Einspeisebegrenzung",
    capExcess: "PV über der Grenze",
    capCurtailed: "Abgeregelt",
    capLostReasons: { full: "Batterien voll", charge_power: "Ladeleistung zu gering" },
    simulation: "Simulation",
    simIntro:
      "Probiere andere Einstellungen aus: Unter **Tagesplan** zeigen Diagramm und Kennzahlen, wie heute und morgen aussehen würden, gerechnet ab dem aktuellen Ladezustand mit den aktuellen Prognosen; grau gepunktet: der Plan mit den aktuellen Einstellungen. Die Tagesziele der Verbraucher gehen wie in der echten Planung ein; sonst werden von SLEMS gesteuerte Verbraucher nicht simuliert. **Aufgezeichnete Monate** vergleicht die Tarife über die aufgezeichneten Monate, mit simulierter PV, simuliertem Verbrauch und simulierten Batterien, wenn sie abweichen. Nichts davon wird gespeichert oder von SLEMS verwendet.",
    simToday: "Simulation: heute",
    simTomorrow: "Simulation: morgen (erwartet)",
    simReset: "Auf aktuelle Einstellungen zurücksetzen",
    simAfternoon:
      "Es ist nach 12 Uhr: Die Simulation ändert nur noch den Rest des Tages ab jetzt; die Werte davor sind gemessen und nicht simuliert. Für einen ganzen simulierten Tag „Morgen“ wählen.",
    simShowTomorrow: "Morgen anzeigen",
    simForecast: "Prognose",
    simPv: "PV-Prognose ändern",
    simConsumption: "Verbrauchsprognose ändern",
    simBatteries: "Batterien (alle zusammen)",
    simCapacity: "Nutzbare Kapazität",
    simMinSoc: "Minimaler Ladezustand",
    simMaxSoc: "Maximaler Ladezustand",
    simImportTariff: "Tarif für Bezug",
    simTariff: "Tarif",
    mPowerPlanned: "Höchste geplante Stunde (heute und morgen)",
    mPowerBilled: "Verrechnete Leistung diesen Monat (Schätzung)",
    mPowerCost: "Leistungspreis diesen Monat (Schätzung)",
    simExportTariff: "Tarif für Einspeisung",
    simCurrentTariff: "aktueller Tarif",
    simChargePower: "Ladeleistung",
    simDischargePower: "Entladeleistung",
    simMetricsToday: "Kennzahlen heute (ab jetzt)",
    simMetricsTomorrow: "Kennzahlen morgen",
    simCurrent: "Aktuelle Einstellungen",
    simSimulated: "Simulation",
    tariffTitle: "Tarifvergleich",
    tariffHint:
      "Was dein aufgezeichneter Netzbezug und deine Einspeisung mit jedem Tarif gekostet hätten, inklusive Umsatzsteuer; die Einspeisevergütung ist abgezogen. Ein passiver Vergleich: Er berücksichtigt nicht, was SLEMS mit einem anderen Tarif anders gemacht hätte (z. B. die Batterien in günstigen Stunden laden).",
    tariffMonth: "Monat",
    tariffImport: "Bezug",
    tariffExport: "Einspeisung",
    tariffSum: "Summe",
    tariffToDate: "bis heute",
    priceTitle: "Strompreise",
    priceHint: "{minor}/kWh inkl. USt., ohne Grundgebühren; der Börsenpreis (in ct) ohne Gebühren und Steuern.",
    priceImport: "Bezug ({tariff})",
    priceExport: "Einspeisevergütung ({tariff})",
    priceSpot: "Börsenpreis",
    priceEstimatedShort: "geschätzt",
    priceEstimated:
      "Blass: geschätzt aus denselben Uhrzeiten der letzten Tage (die Preise des Folgetags erscheinen gegen 13 Uhr); die preisbewusste Steuerung plant damit, bis die echten Preise bekannt sind.",
    priceTime: "Zeit",
    tariffCurrent: "aktuell",
    tariffMeasured: "Gemessen in diesem Monat: Die preisbewusste Steuerung hat in {runs} Nächten {amount} gespart (aufgezeichnete Kosten gegen dieselben Nächte wie üblich).",
    tariffSavingShort: "Preissteuerung spart {amount}",
    tariffImportCost: "Bezug",
    tariffExportCredit: "Vergütung",
    tariffSumSides: "Bezug und Einspeisung summieren",
    tariffSidesHint: "Je Tarif die Kosten des Bezugs und die Vergütung der Einspeisung (abzüglich ihrer Gebühren).",
    tariffSigns: "Kosten: Bezug minus Einspeisevergütung; positiv zahlst du, negativ bekommst du Geld.",
    tariffDiffHint: "Unter jedem Vergleichstarif der Unterschied zum aktuellen: grün besser, rot schlechter. Wähle einen Tarif aus, um ihn ein- oder auszublenden.",
    tariffSavingHint:
      "Ersparnis Preissteuerung: Schätzung der Ersparnis durch {actions}, aus aufgezeichnetem Verbrauch und PV mit einem einfachen Batteriemodell und perfekter Prognose (eine Obergrenze).",
    tariffSavingHold: "das Zurückhalten der Batterieenergie für die teuren Stunden",
    tariffSavingCharge: "das Laden aus dem Netz",
    tariffSavingExport: "das Einspeisen aus den Batterien",
    tariffSavingAnd: " und ",
    tariffSource: "Börsenpreise: {source}",
    tariffUnpriced: "* Für einen Teil der Energie gibt es noch keinen Börsenpreis; er ist nicht enthalten.",
    tariffPeakSaving: "Spitzenabfang ≈ −{amount} ({kw} kW)",
    tariffPeakSavingHint:
      "Spitzenabfang: eine Schätzung aus den aufgezeichneten Viertelstunden, was Spitzenabfang am Leistungspreis gespart hätte, bei der niedrigsten Grenze, die die Batterien hätten halten können (ihre Entladeleistung für jede Viertelstunde, die Energie darüber je Tag innerhalb ihrer nutzbaren Energie), abzüglich Verlusten und Verschleiß dieser Energie. Für die Batterien optimistisch: Bei einer aufgezeichneten Spitze können sie an ihrer Grenze oder leer gewesen sein.",
    tariffPeakFromHours: "† In den markierten Monaten könnte eine Stunde ohne aufgezeichnete Viertelstunden eine Viertelstunde über der verrechneten Leistung verbergen (bekannt ist nur ihr Mittel), der tatsächliche Leistungspreis kann also höher sein.",
    tariffNoPrices: "Dynamische Tarife brauchen Börsenpreise: Am SLEMS-Gerät „Börsenpreise abrufen“ einschalten.",
    tariffForeignCurrency: "SLEMS unterstützt zum aktuellen Zeitpunkt nur Börsenpreise in Euro. Tarife, die vom Börsenpreis abhängen, werden deshalb nicht berechnet: {names}.",
    tariffGridPower: "Stunden, bevor SLEMS Bezug und Einspeisung je Viertelstunde aufgezeichnet hat, stammen ohne Energiezähler aus dem Stundenmittel der Netzleistung (ungenauer); die Zähler lassen sich in den SLEMS-Optionen wählen.",
    tariffEmpty: "Noch keine aufgezeichnete Energie.",
    simViewDay: "Tagesplan",
    simViewMonths: "Aufgezeichnete Monate",
    tariffNone: "Noch kein Tarif: Lege deinen mit **Tarif hinzufügen** auf der Seite der SLEMS-Integration an, um hier Tarife und simulierte Hardware zu vergleichen.",
    hwHint:
      "Mit simulierter Hardware: die aufgezeichneten Werte plus die Änderung, die ein einfaches Batteriemodell dafür berechnet; „Hardware …“ unter einem Wert ist diese Änderung. Dein aufgezeichneter stündlicher Verbrauch und deine PV laufen einmal mit deinen heutigen Batterien und einmal mit den simulierten Werten durch das Modell (PV und Verbrauch um ihre Änderung skaliert). Von der Simulation wirken hier nur PV, Verbrauch, die Batteriewerte und die Preissteuerung mit ihren Einstellungen.",
    hwUnchanged:
      "Ändere in der Simulation PV, Verbrauch oder die Batteriewerte, um hier zu sehen, was sie geändert hätten. Die Preissteuerung und ihre Einstellungen wirken dann mit; alle anderen Einstellungen ändern nur den Tagesplan.",
    hwUnavailable: "Die simulierte Hardware braucht Batterien und aufgezeichneten Hausverbrauch.",
    hwLoading: "Simulierte Hardware wird berechnet …",
    hwReloading: "Simulierte Hardware wird neu berechnet … Bis dahin zeigt die Tabelle abgeblendet den letzten Stand.",
    hwChanges: "Simuliert: {changes}",
    hwChangesOff: "Simuliert: {changes}; wähle **Simuliert** aus, um die Änderung einzurechnen.",
    hwView: "Hardware",
    hwViewCurrent: "Heute",
    hwViewSimulated: "Simuliert",
    hwDeltaShort: "Hardware {amount}",
    hwNoPeak: "Den Spitzenabfang schätzt der Vergleich mit simulierter Hardware nicht.",
    hwMissing: "Ohne aufgezeichneten Hausverbrauch und PV unverändert: {months}.",
    hwPv: "PV",
    hwConsumption: "Verbrauch",
    hwLimits:
      "Eine Schätzung mit Grenzen: Stundenwerte (Spitzen innerhalb einer Stunde werden gemittelt); netzdienliches Laden und Einspeisebegrenzung sind nicht enthalten (mit mehr PV fällt die Einspeisevergütung zu hoch aus); die PV-Änderung skaliert die aufgezeichnete PV-Kurve und kennt die Ausrichtung zusätzlicher Module nicht; Verbraucher, die nach Überschuss schalten (z. B. Heizstab, Wallbox), behalten ihre aufgezeichnete Energie; Anschaffungskosten sind nicht eingerechnet.",
    hwPriceNote:
      "Ersparnis Preissteuerung: Schätzung der Ersparnis durch {actions} mit der simulierten Hardware und den simulierten Preis-Einstellungen, mit einem einfachen Batteriemodell und perfekter Prognose (eine Obergrenze).",
    hwNoPrice:
      "Die Preissteuerung ist in der Simulation ausgeschaltet und nicht enthalten; mit einem dynamischen Tarif können größere Batterien mehr bringen als angezeigt.",
    mExport: "Einspeisung",
    mImport: "Netzbezug",
    mMaxImport: "Höchster Bezug",
    mMaxExport: "Höchste Einspeisung",
    mCurtailed: "Abgeregelt",
    mSocEnd: "Ladezustand um Mitternacht",
    mImportCost: "Bezugskosten",
    mExportCredit: "Einspeisevergütung",
    mNetCost: "Kosten abzüglich Vergütung",
    simCostNote: "Kosten: die geplante Netzenergie mit den Preisen je kWh inkl. USt. (ohne Jahresgebühren), die Simulation mit ihren Tarifen, die aktuellen Einstellungen mit dem aktuellen Tarif.",
    simStoredMore: "Um Mitternacht hat die Simulation mehr Energie gespeichert als mit den aktuellen Einstellungen ({sim} statt {real}). Das Laden dafür steht in den Kosten dieses Tages, der Nutzen fällt später an.",
    simStoredLess: "Um Mitternacht hat die Simulation weniger Energie gespeichert als mit den aktuellen Einstellungen ({sim} statt {real}). Diese Energie fehlt später, das zeigen die Kosten dieses Tages nicht.",
    exportCompare: "Einspeisung (aktuelle Einstellungen)",
    socCompare: "Ladezustand (aktuelle Einstellungen)",
    status: "Status",
    expectedExport: "Erwartete Einspeisung heute",
    exportDetail: "bisher {so_far} · noch {rest} kWh",
    tileHints: {
      power_peak:
        "Nur mit Leistungspreis im aktuellen Tarif: die Leistung, die für diesen Monat verrechnet würde, wenn er jetzt endete (die höchste Viertelstunde oder Stunde, wie der Tarif misst, mindestens die Mindestleistung), die Mehrkosten der Spitzen über der Mindestleistung und das laufende Intervall. Bis „Ohne Mehrkosten bis“ kostet eine Viertelstunde diesen Monat nichts mehr; Spitzenabfang hält den Bezug im Mittel über das Intervall unter seiner Grenze.",
      feed_in_limit:
        "Beim netzdienlichen Laden laden die Batterien nur mit dem Überschuss oberhalb dieser Einspeisung. SLEMS berechnet sie laufend aus PV- und Verbrauchsprognose so, dass die Batterien bis zum Abend trotzdem voll werden (Puffer eingerechnet): Sie fangen die Mittagsspitze ab, statt schon am Vormittag voll zu sein. Bei ausgeschaltetem netzdienlichem Laden ist die Kachel ausgeblendet. „keine – sofort laden“: Der erwartete Überschuss reicht nicht, die Batterien laden sofort.",
    },
    peakShavingNote:
      "Unter der Schwelle bleiben nur {usable} über dem minimalen Ladezustand ({min}) für Spitzen, etwa {kwh} kWh.",
    peakRaisedNote:
      "Diesen Monat gilt mindestens {limit}: Die Monatsspitze ist schon so hoch (Leistungspreis), weniger Bezug spart bis Monatsende nichts.",
    peakThresholdFullNote:
      "Die automatische Schwelle hat den höchsten Ladezustand erreicht: Die Batterien halten die Grenze voraussichtlich nicht, bis PV sie wieder füllt. Eine höhere Grenze braucht weniger Energie.",
    peakEconomicUnavailable: "Braucht einen Leistungspreis (€ pro kW und Monat) im aktuellen Tarif.",
    peakEconomicFallback: {
      no_power_price: "Wirtschaftlich braucht einen Leistungspreis (€ pro kW und Monat) im aktuellen Tarif; bis dahin arbeitet Spitzenabfang wie mit automatischer Grenze.",
    },
    peakMinimum: "Mindestleistung, noch nicht überschritten",
    peakHighest: "Spitze {kw} kW am {time}",
    peakFree: "Ohne Mehrkosten bis {kw} kW",
    peakCost: "Mehrkosten diesen Monat: {extra} (Leistungspreis {cost})",
    peakQuarter: "Laufende Viertelstunde: ⌀ {mean} kW",
    peakHour: "Laufende Stunde: ⌀ {mean} kW",
    peakNotCounted: "Jetzt außerhalb des Zeitfensters des Leistungspreises: zählt nicht",
    peakRaised: "Preisbewusste Steuerung bezieht jetzt bis {kw} kW: spart diesen Monat voraussichtlich {gain} nach dem höheren Leistungspreis",
    peakRaisedPlanned:
      "Preisbewusste Steuerung plant ab {time} bis {kw} kW Bezug: spart diesen Monat voraussichtlich {gain} nach dem höheren Leistungspreis",
    settingHints: {
      operating_mode:
        "**Aus**: SLEMS plant und steuert nichts. **Nur beobachten**: Prognosen und Pläne werden berechnet und angezeigt, aber nichts wird an Batterien oder Verbraucher gesendet, z. B. zum Ausprobieren neben einer bestehenden Batterie-Integration. **Aktiv**: SLEMS steuert Batterien und Verbraucher nach dem Plan. Beim Wechsel weg von **Aktiv** folgen die Batterien wieder ihrer eigenen Logik.",
      vacation:
        "Für Abwesenheiten, von Hand oder per Automation (z. B. mit der Anwesenheit). Solange er an ist, rechnet die Verbrauchsprognose höchstens mit dem Verbrauch in der Nacht. Tage, an denen er an war, lässt SLEMS aus dem gelernten Verbrauch heraus, damit die Prognose nach der Rückkehr nicht zu tief liegt.",
      auto_gain:
        "Die eingestellte **Regelverstärkung** ist die Obergrenze; SLEMS senkt sie nur: Schwingt die Netzleistung hin und her, sinkt sie sofort (bis 0,2), nach 5 Minuten ohne Schwingen steigt sie schrittweise wieder bis zum eingestellten Wert. Normale Laständerungen (Wasserkocher, Wolke) zählen nicht als Schwingen. Aus: Es gilt die eingestellte Regelverstärkung.",
      control_gain:
        "Anteil der verbleibenden Abweichung, den SLEMS pro Regelzyklus korrigiert: 0,5 = die Hälfte. Höher reagiert schneller, zu hoch lässt die Netzleistung hin und her schwingen. Mit **Automatische Regelverstärkung** die Obergrenze.",
      control_interval:
        "Mindestabstand zwischen zwei Regelzyklen: SLEMS regelt bei jeder Meldung des Smart Meters, aber höchstens so oft. Sinnvoll knapp unter dem Meldeintervall des Smart Meters; das stellt **Regelzeiten automatisch** selbst ein (0,8 × Meldeintervall).",
      surplus_average_window:
        "Zeitraum, über den SLEMS die Netzleistung mittelt. Es zählt der ungünstigere Wert aus Mittel und aktuellem: Sinkt die PV plötzlich, folgt die Regelung sofort, steigt sie, erst nach dem Fenster. Das verhindert Überschwingen bei wechselnder Bewölkung. 0 s: keine Mittelung. **Regelzeiten automatisch** stellt es auf 3 × Meldeintervall des Smart Meters.",
      battery_priority_auto:
        "Stellt **Batterievorrang unter Ladezustand** jeden Tag ein, wenn morgens die PV übernimmt: minimaler Ladezustand plus das, was das Haus vom Ende des PV-Überschusses heute bis zur Übernahme durch die PV morgen braucht (Verbrauchsprognose und geplante Läufe der Tagesziele, ohne Verbraucher mit Batterie-Unterstützung **Nie** oder **Automatisch** und ohne die Wärmepumpen, solange keine **Immer** hat), mindestens 10 % über dem minimalen Ladezustand und höchstens 90 %. Der Wert bleibt dann den Tag über. Aus: Der eingestellte Wert gilt.",
      battery_priority_soc:
        "Unter diesem Ladezustand (aller Batterien zusammen) bekommen die Batterien den gesamten Überschuss, unabhängig von der Prognose; netzdienliches Laden und der Batterieanteil gelten erst darüber. Darüber gilt die Ladung als gesichert, sobald der erwartete PV-Überschuss des restlichen Tages das Füllen der Batterien plus den **Sicherheitspuffer gesicherte Ladung** deckt. Ein knappes Tagesziel und die Einspeisebegrenzung haben Vorrang. Mit **Batterievorrang automatisch** gilt der Wert aus der kommenden Nacht.",
      charge_secured_buffer:
        "Reserve gegen zu optimistische Prognosen, an drei Stellen: Die Ladung gilt erst als gesichert, wenn der erwartete PV-Überschuss das Füllen der Batterien plus diesen Puffer deckt; die Nachtentladung entlädt nur so weit, dass der PV-Überschuss des nächsten Tages abzüglich dieses Puffers die Batterien wieder füllt; und die Batterie-Unterstützung **Automatisch** der Verbraucher hält ihn zurück. Größer: Die Batterien werden sicherer voll, dafür bleibt weniger für Verbraucher und Nachtentladung.",
      grid_friendly_charging:
        "Statt die Batterien am Vormittag zu füllen, laden sie in der PV-Spitze: Aus PV- und Verbrauchsprognose berechnet SLEMS eine Einspeisegrenze, bei der der Überschuss darüber die Batterien bis Tagesende noch füllt. Die Batterien laden nur mit dem Überschuss darüber, die Verbraucher bekommen den darunter. Die Grenze wird laufend neu berechnet und sinkt von selbst, wenn das Laden zurückfällt. Gilt erst, wenn die Ladung gesichert ist; der Schlechtwetter-Modus und die Einspeisebegrenzung gehen vor. Ausschalten, wenn die Batterien möglichst früh voll sein sollen, z. B. für Notstrom.",
      grid_friendly_buffer:
        "Energie, die netzdienliches Laden zusätzlich zum Füllen der Batterien einplant, gegen eine zu optimistische PV- oder Verbrauchsprognose. Größer senkt die Einspeisegrenze: Die Batterien laden früher und werden zuverlässiger voll, fangen dafür weniger von der Spitze ab.",
      night_discharge:
        "Speist Energie, die morgens noch in den Batterien wäre, über Nacht gleichmäßig ein, bis die PV den Verbrauch wieder übersteigt; so haben die Batterien tagsüber Platz für die PV. Es bleiben die **Morgenreserve** und so viel, dass der PV-Überschuss des nächsten Tages abzüglich **Sicherheitspuffer gesicherte Ladung** die Batterien wieder füllt. Der Ziel-Netzüberschuss beim Entladen gilt dabei nicht, die **Maximale Einspeisung beim Entladen** schon. Nicht im Schlechtwetter-Modus.",
      market_prices:
        "Erst damit ruft SLEMS Day-Ahead-Börsenpreise aus dem Internet ab: einmal die letzten 12 Monate, danach täglich nach der Auktion (ab etwa 13 Uhr) den nächsten Tag; gespeichert wird lokal. Gebraucht für Tarife mit Börsenpreis (preisbewusste Steuerung, Preisdiagramm), den Tarifvergleich und Monatswerte wie den Referenzmarktwert. Nach dem letzten bekannten Preis plant SLEMS mit Schätzungen aus den vergangenen Tagen.",
      price_source:
        "Woher die Börsenpreise kommen; voreingestellt nach dem Land in Home Assistant. APG (Österreich) und SMARD (Deutschland/Luxemburg) sind die offiziellen Plattformen, Energy-Charts des Fraunhofer ISE bietet beide Gebotszonen und die Schweiz. Für dieselbe Gebotszone sind die Preise gleich, nur die Quelle unterscheidet sich.",
      peak_shaving:
        "Hält Energie in den Batterien für Verbrauchsspitzen zurück, z. B. bei einem Tarif mit Leistungspreis oder einem schwachen Netzanschluss: Ab der **Ladezustand-Schwelle für Spitzenabfang** abwärts decken die Batterien nur noch den Netzbezug über der **Bezugsgrenze für Spitzenabfang**, den Rest bezieht das Haus aus dem Netz. Darüber decken sie den Bezug über der Grenze auch, wenn sie sonst nicht entladen würden (der Preisplan hält Energie zurück, Netzladen läuft, ein Verbraucher ohne Batterie-Unterstützung läuft). Netzladen bleibt unter der Grenze.",
      peak_shaving_soc_threshold:
        "Ab diesem Ladezustand (aller Batterien zusammen) abwärts decken die Batterien nur noch Spitzen über der Bezugsgrenze; die Energie zwischen dem minimalen Ladezustand und der Schwelle ist damit für Spitzen reserviert. Nicht unter dem minimalen Ladezustand der Batterien. Auch die Batterie-Unterstützung **Automatisch** der Verbraucher entlädt nicht darunter.",
      peak_shaving_reserve:
        "Nur mit automatischer Grenze oder Schwelle: Anteil der Energie für Spitzen, den die Berechnung in Reserve hält, gegen mehr Verbrauch als in den letzten Tagen. Größer: mit automatischer Grenze eine höhere Grenze, mit automatischer Schwelle eine höhere Schwelle; die Batterien reichen sicherer bis zum Nachladen durch PV.",
      temperature_limit:
        "Begrenzt die Ladeleistung jeder Batterie nach ihrer gemeldeten Temperatur: bei Hitze schrittweise weniger, bei Kälte gar nicht. Schont die Zellen; das BMS behält seinen eigenen Schutz. Die Venus meldet ihre Innentemperatur, nicht die Zelltemperatur. Batterien ohne Temperatur werden nicht begrenzt, das Entladen nie.",
      temperature_high:
        "Über dieser Temperatur sinkt die Ladeleistung linear über den **Bereich der Ladeabregelung** bis auf die **Ladeleistung bei hoher Temperatur**.",
      temperature_band:
        "Temperaturbereich über der **Temperatur für Ladeabregelung**, über den die Ladeleistung von voll auf die **Ladeleistung bei hoher Temperatur** sinkt. Beispiel: 40 °C, 10 °C Bereich und 40 % → bei 45 °C 70 %, ab 50 °C 40 %. 0 °C: gleich auf die Untergrenze.",
      temperature_floor:
        "Ladeleistung am oberen Ende des Bereichs und darüber, in % der möglichen Ladeleistung. 0 %: Darüber wird nicht mehr geladen.",
      temperature_low:
        "Bei oder unter dieser Temperatur wird nicht geladen; in den 5 °C darüber steigt die Ladeleistung wieder linear auf voll. Schützt vor Laden bei Kälte, das LFP-Zellen schadet.",
      rotation_soc_threshold:
        "Bei kleiner Leistung laufen nur so viele Batterien, wie am wenigsten Verluste machen: beim Entladen die mit dem höchsten Ladezustand, beim Laden die mit dem niedrigsten. Liegt eine inaktive Batterie um mehr als diese Schwelle besser, übernimmt sie. Kleiner: Die Ladezustände bleiben enger beisammen, es wird öfter gewechselt.",
      rotation_min_interval:
        "Höchstens ein Wechsel in dieser Zeit, auch wenn die Schwelle früher überschritten ist. 0: wechseln, sobald die Schwelle überschritten ist.",
      rotation_ramp_rate:
        "Wie schnell die Leistung von einer Batterie zur anderen wandert, in W pro Sekunde: bei einem Wechsel und wenn Batterien dazukommen oder wegfallen. Kleine Leistungen sind damit schnell umverteilt; die Summe bleibt dabei immer gleich.",
      rotation_ramp_max:
        "Ein Übergang dauert nie länger, auch bei großer Leistung und kleiner Rampe. 0: sofort, ohne Übergang.",
      min_soc:
        "Bei oder unter diesem Ladezustand entlädt SLEMS die Batterie nicht mehr, erst 2 % darüber wieder, weil der Ladezustand nach einer Last wieder etwas steigt. Morgenreserve und Ladezustand-Schwelle für Spitzenabfang kommen darüber. Der Zellausgleich ignoriert die Grenze.",
      max_soc:
        "Bei oder über diesem Ladezustand lädt SLEMS die Batterie nicht mehr, erst 2 % darunter wieder. Er gilt als „voll“ für netzdienliches Laden, die gesicherte Ladung und die Prognose. 100 %: Das BMS beendet die Ladung. Die regelmäßige Vollladung und der Zellausgleich dürfen darüber laden.",
      max_charge_limit:
        "Höchste AC-Ladeleistung, die SLEMS der Batterie vorgibt, z. B. zur Schonung oder wegen einer schwachen Zuleitung; nie über dem, was die Batterie kann.",
      max_discharge_limit:
        "Höchste AC-Entladeleistung, die SLEMS der Batterie vorgibt, z. B. 800 W für ein Steckersolar-System; nie über dem, was die Batterie kann.",
      min_power_mode:
        "Kein Laden oder Entladen mit so kleiner Leistung, dass es sich nicht lohnt. **Automatisch, energetisch**: Laden erst, wenn dabei überhaupt etwas gespeichert wird (unter dem festen Verlust des Wechselrichters entlädt das Laden die Batterie sogar). **Automatisch, wirtschaftlich**: zusätzlich nur, wenn die gespeicherte Energie mehr wert ist als ihre Einspeisung, aus den gelernten Verlusten und den Preisen. Beide Automatiken wirken, sobald die Verluste unter 300 W gelernt sind. **Manuell**: der Wert darunter für beide Richtungen. Mit **Kein negativer Ziel-Netzüberschuss** gibt es keine Entladeschwelle. Die Strategie zeigt **Unter Mindestleistung**, solange sie die Batterien zurückhält.",
      min_power: "Mindestleistung bei **Manuell**, für Laden und Entladen. 0: keine.",
      communication_pause:
        "Wie lange **Kommunikation pausieren (Firmware-Update)** im Menü einer Batteriekarte die Verbindung trennt und wie viel **Pause verlängern** anhängt. Danach verbindet sich SLEMS von selbst wieder. Gilt für alle Batterien.",
      price_control:
        "Braucht einen Tarif. Reicht die gespeicherte Energie nicht für alle Stunden, bis die PV die Batterien wieder füllt, decken sie die Stunden mit dem höchsten Bezugspreis und halten ihre Energie in den günstigeren zurück (dort bezieht das Haus aus dem Netz). Der Netzbezug bleibt gleich, er wandert nur in günstigere Stunden.",
      price_raise_peak:
        "Nur mit Leistungspreis im Tarif und preisbewusster Steuerung. Bezug unter der bisherigen Monatsspitze kostet keinen Leistungspreis; darüber spart günstige Energie jeden Tag Geld, die höhere Spitze kostet aber einmal den Leistungspreis des Monats. Ein: SLEMS bezieht über der Monatsspitze, wenn die erwartete Ersparnis bis Monatsende höher ist, und nennt Grenze und Gewinn in der Kachel **Leistungsspitze diesen Monat**. Aus: nie über der Monatsspitze. Trage **Höchster Netzbezug beim Netzladen** ein, wenn du eine vereinbarte Anschlussleistung hast.",
      grid_charge:
        "Nur mit preisbewusster Steuerung. Lädt die Batterien in günstigen Stunden aus dem Netz, wenn die Energie später teureren Bezug ersetzt, nach Lade- und Entladeverlusten, Verschleißkosten und Mindestgewinn; so spät wie möglich vor dem Bedarf. Nicht, wenn die PV die Batterien ohnehin füllt.",
      grid_charge_max_soc:
        "Netzladen lädt die Batterien höchstens bis zu diesem Ladezustand. Wie viel sich lohnt, plant SLEMS ohnehin aus Preisen und Prognosen, 100 % begrenzt also nichts. Ein niedrigerer Wert hält die Batterien seltener bei hohem Ladezustand und kostet an Tagen ohne viel PV etwas Ersparnis. Mit Einspeisebegrenzung bleibt der Platz, den sie für die nächste Spitze braucht, in jedem Fall frei.",
      grid_import_max:
        "Netzladen hebt den Netzbezug (Haus plus Laden, Summe aller Phasen) nie über diesen Wert, z. B. für die vereinbarte Anschlussleistung; 0 = keine Grenze. Schützt keine einzelne Phase und nicht die Hauptsicherung. Bezugsspitzen abfangen begrenzt zusätzlich.",
      battery_export:
        "Nur mit preisbewusster Steuerung. Speist aus den Batterien ein, wenn die Vergütung der Stunde höher ist als der spätere Wert der Energie (plus Mindestgewinn und Verschleißkosten), und nimmt dafür späteren Netzbezug in Kauf; nicht unter die Morgenreserve, höchstens die maximale Einspeisung beim Entladen und die Einspeisebegrenzung. Lohnt nur mit einer Einspeisevergütung, die stündlich dem Börsenpreis folgt. Vertrag und Förderung prüfen: Manche erlauben nicht, aus dem Netz geladene Energie wieder einzuspeisen.",
      price_min_gain:
        "Energie nur in Stunden zurückhalten, die mindestens um so viel günstiger sind als die Stunden, für die sie gehalten wird (Prognosen sind unsicher).",
      night_reserve_auto:
        "Lernt die benötigte Reserve am Morgen: Jeden Tag misst SLEMS, wie viel Energie das Haus zwischen dem Zeitpunkt, an dem die PV hätte übernehmen sollen (Ende der Nachtentladung laut Plan), und dem, an dem sie es wirklich tat (PV deckt den Verbrauch 15 Minuten lang), aus Batterie oder Netz brauchte, in % des prognostizierten Tagesverbrauchs. Braucht 14 gemessene Tage; gemessen wird auch, wenn die Nachtentladung aus ist.",
      night_reserve_coverage:
        "Anteil der Morgen, für den die gelernte Reserve reicht: 90 % = an 9 von 10 Morgen. Über 100 % die größte gemessene Lücke mal diesem Wert, z. B. 110 % = 10 % mehr als der bisher schlechteste Morgen. Kleinere Werte speisen nachts mehr ein.",
      grid_friendly_buffer_auto:
        "Lernt den Puffer aus den aufgezeichneten PV-Prognosen: der Anteil, um den die Prognose zu hoch war, nicht überschritten für 85 % der prognostizierten Energie aller Tage (jeder Tag mit seiner Prognose gewichtet, so bestimmen trübe Tage nicht den Puffer eines klaren Tages), angewendet auf die heute noch erwartete PV; dazu die zu niedrige Verbrauchsprognose wie beim **Sicherheitspuffer gesicherte Ladung**, angewendet auf den Verbrauch, solange noch PV erzeugt wird. Braucht 14 aufgezeichnete Tage.",
      charge_secured_buffer_auto:
        "Lernt den Sicherheitspuffer (gesicherte Ladung und Ziel der Nachtentladung) aus zu hoher PV- und zu niedriger Verbrauchsprognose, die PV wie beim Puffer für netzdienliches Laden, beim Verbrauch die Abweichung, die an 85 % der Tage mit zu niedriger Prognose nicht überschritten wurde, angewendet auf die Prognosen des restlichen Tages bzw. der nächsten 24 Stunden.",
      grid_targets_auto:
        "Lernt beide Ziel-Netzüberschüsse daraus, wie weit die Netzleistung Richtung Bezug schwankt, während die Batterien regeln: Beim Laden hält das Ziel das Netz 90 % der Zeit auf der Einspeiseseite (20–1000 W), beim Entladen schwankt das Netz um das Ziel, je die Hälfte der Zeit auf jeder Seite (−100 bis 300 W): ein kurzer Bezug kostet dort wenig, dauerhaftes Einspeisen verschenkt Batterieenergie. Braucht zuerst etwas Regelbetrieb im Modus Aktiv.",
      grid_targets_no_import:
        "Der gelernte Ziel-Netzüberschuss beim Entladen bleibt bei 0 W oder darüber: Die Batterien zielen auf keinen Netzbezug statt auf einen leichten, dafür speisen sie etwas mehr Batterieenergie ein.",
      timing_auto:
        "Leitet Regelintervall (0,8 × Meldeintervall des Smart Meters) und Mittelungsfenster (3 × Meldeintervall) aus dem gelernten Meldeintervall ab.",
      regular_full_charge:
        "Eine Batterie, die länger als das Intervall nicht voll war (oder seit der Aufzeichnung durch SLEMS noch nie), wird zuerst geladen, bis sie einmal voll war, immer nur eine Batterie; dafür darf sie ihren maximalen Ladezustand überschreiten. Beim Entladen wird sie geschont, solange die anderen Batterien über 50 % haben. Ist sie voll, ruht sie 90 s, damit das Zell-Delta am oberen Ladeende gemessen wird. LFP-Batterien kalibrieren ihren Ladezustand nur bei einer Vollladung.",
      full_charge_interval:
        "Tage nach der letzten Vollladung, ab denen eine Batterie zuerst geladen wird.",
      learn_capacity:
        "SLEMS lernt die nutzbare Kapazität immer aus Lade- und Entladevorgängen über mindestens 20 % Ladezustand (DC-Energie / Änderung des Ladezustands; Vorgänge mit einem Sprung des Ladezustands werden verworfen). Ein: Die gelernte Kapazität wird zur Planung verwendet, sobald drei Vorgänge gemessen sind. Aus: Es gilt die eingestellte Kapazität.",
      consumer_learning:
        "SLEMS lernt im Betriebsmodus Aktiv immer mit: die Leistung im eingeschalteten Zustand (leistungsgeregelte Verbraucher: die typische Leistung bei Volllast, gemessen bei einer Vorgabe ab 90 % der maximalen Leistung, sobald das Gerät der Vorgabe gefolgt ist) und ob der eigene Thermostat den Verbraucher trotz Vorgabe abschaltet. Ein: Es plant mit der gemessenen Leistung (Ein/Aus-Verbraucher) bzw. mit der gelernten Volllast-Leistung (leistungsgeregelte Verbraucher: Prognose, Tagesziel, Einspeisebegrenzung; angesteuert werden sie weiter bis zu ihrer maximalen Leistung, weil ihre Leistung schwankt, z. B. mit der Wassertemperatur). Aus: Es gelten die eingestellten Werte. Ein selbst taktender Thermostat (zwei Pausen innerhalb von 30 Tagen) wird in jedem Fall berücksichtigt: SLEMS steuert den Verbraucher in seinen Pausen weiter, statt ihn als gesättigt zu behandeln.",
      feed_in_cap:
        "Hält die Einspeisung am Netzanschlusspunkt unter PV-Leistung × Grenze. Aus PV- und Verbrauchsprognose plant SLEMS, wie viel Energie über der Grenze die Batterien aufnehmen müssen, hält dafür Platz frei (Nachtentladung, sonst Einspeisen von Batterieenergie vor der Spitze, möglichst spät und nie über der Grenze) und warnt, wenn es sich nicht ausgeht. Hat Vorrang vor netzdienlichem Laden, Nachtentladung und Batterievorrang.",
      pv_peak_power: "Spitzenleistung der PV-Anlage, auf die sich die Grenze bezieht.",
      feed_in_cap_limit: "Anteil der PV-Spitzenleistung, der höchstens eingespeist werden darf, z. B. 60 %.",
      feed_in_cap_buffer:
        "Zusätzlicher Platz zur prognostizierten Energie über der Grenze, in % davon, gegen eine zu niedrige PV-Prognose. Negative Werte planen mit weniger.",
      target_hours:
        "Wie viele Stunden das Tagesziel je Zeitraum braucht (von einer Frist zur nächsten), in halben Stunden. Bei Laufzeit zählt die Zeit, in der der Verbraucher Leistung zieht (ab 50 W; bei einer Wärmepumpe mit Warmwasser-Freigabe nur im Warmwasserbetrieb). Bei Freigabezeit zählt die Zeit, in der SLEMS ihn eingeschaltet bzw. freigegeben hat, auch wenn er dabei nichts zieht (z. B. weil sein eigener Thermostat oder deine Automation ihn noch nicht gestartet hat).",
      target_type:
        "Laufzeit: Zeit, in der der Verbraucher Leistung zieht. Freigabezeit: Zeit, in der SLEMS ihn eingeschaltet hat, für Geräte mit eigener Regelung (Luftentfeuchter mit Hygrostat). Energie: kWh. Temperatur: Mindest- und Zieltemperatur seines Speichers (Temperaturfühler). Ladestand: der des Autos an einer Wallbox (sein Sensor und die Batteriekapazität des Autos); erreicht, bleibt die Wallbox bis zur Frist aus. Gezählt von Frist zu Frist; zuerst aus dem Überschuss. Ein Temperaturziel gilt von Mitternacht (oder dem frühesten Beginn) bis zur Frist: Nach der Frist bleibt der Verbraucher bis dahin aus, auch mit Überschuss (außer **Minimum spätestens wieder nach** ist gesetzt und die Temperatur fällt unter das Minimum).",
      release_window:
        "Einmal geöffnet, bleibt die Freigabe mindestens so lange offen, auch ohne Überschuss, bis das Tagesziel erreicht oder seine Frist vorbei ist (z. B. damit deine Automation auf einen Kompressorlauf der Wärmepumpe warten kann). Startet sie in dieser Zeit, kann ein Teil aus Batterien oder Netz kommen. Mit der Quelle **Nur Überschuss** gilt das nur, solange der Verbraucher läuft: Bis dahin schließt die Freigabe ohne Überschuss und öffnet bei neuem Überschuss wieder. SLEMS plant nur die Energie, die der Verbraucher wirklich aufnimmt; anders als die Mindestlaufzeit zählt die Freigabedauer nicht für **Takten vermeiden**. 0: aus.",
      surplus_window:
        "SLEMS sucht mit PV- und Verbrauchsprognose das Fenster, in dem für einen Start zu jeder Zeit möglichst wenig Energie aus Batterien oder Netz nötig ist. Es liegt zwischen dem frühesten Beginn und dem erzwungenen Lauf und bestimmt den Start: Eine Warmwasserladung oder eine Mindestlaufzeit kann darüber hinausgehen.\n**Nach Überschuss**: SLEMS gibt frei, sobald genug Überschuss da ist. Danach bleibt die Freigabe für die **Freigabedauer** offen, anschließend solange der Überschuss reicht. Es wird kein Fenster geplant.\n**Nach Prognose**: Das Fenster steht auf der Karte und im Tagesdiagramm, und SLEMS gibt zusätzlich während des ganzen Fensters frei, auch wenn der Überschuss kurz fehlt. Dann kann ein Teil aus Batterien oder Netz kommen. Mit der Quelle **Nur Überschuss** wird das Fenster nur angezeigt.",
      window_before_forced:
        "Die Freigabe öffnet zusätzlich um die **Freigabedauer** vor dem spätesten Start, auch ohne Überschuss, aber nicht erzwungen. Erzwungen wird erst ab dem spätesten Start, wenn deine Automation den Verbraucher bis dahin nicht gestartet hat. Nur mit einer Quelle über den Überschuss hinaus; so ein Lauf nutzt Batterien oder Netz wie der erzwungene, nur früher.",
      compensate_switch_diff:
        "Für einen Verbraucher mit einer **Schaltdifferenz** (in seiner Konfiguration): Seine eigene Regelung startet eine Ladung erst so weit unter der Solltemperatur.\n**An**: Bei einem erzwungenen Lauf, der Freigabe davor und **Minimum spätestens wieder nach** ist das **Ladeziel** mindestens die Temperatur des Speichers plus die Schaltdifferenz, höchstens die Zieltemperatur. Die Ladung startet und das Minimum wird eingehalten; dafür lädt so ein Lauf immer mindestens um die Schaltdifferenz, auch aus Batterien oder Netz.\n**Aus**: Das Ladeziel bleibt beim Minimum (plus der Reserve bis zur Frist). Das Gerät entscheidet selbst: Es startet erst, wenn der Speicher um die Schaltdifferenz darunter liegt, der Speicher kann also so weit unter das Minimum fallen. SLEMS plant bis dahin keinen erzwungenen Lauf ein und meldet das verfehlte Ziel nicht.\nAus dem Überschuss ändert sich nichts: Das Ladeziel ist die Zieltemperatur, und SLEMS gibt frei, sobald eine Ladung starten würde.",
      force_to_target:
        "Mit einer Quelle über den Überschuss hinaus: Der erzwungene Lauf und die Freigabe davor laden bis zur **Zieltemperatur** statt bis zum Minimum, bis sie im Zeitraum einmal erreicht wurde. Der Speicher bekommt so jeden Tag eine Vollladung, auch ohne Überschuss; mit der preisbewussten Steuerung in der günstigsten Zeit vor der Frist. Das **Ladeziel** ist dann die Zieltemperatur. Dafür kommt an trüben Tagen mehr Energie aus Batterien oder Netz.\n**Aus**: Bis zur Zieltemperatur lädt nur der Überschuss; ohne ihn hält SLEMS das Minimum.\n**Minimum spätestens wieder nach** lädt weiterhin nur bis zum Minimum.",
      target_earliest_enabled:
        "Vor dem frühesten Beginn wird der Verbraucher nicht eingeschaltet, auch nicht mit Überschuss (z. B. ein Luftentfeuchter erst ab 10:00). Gezählt bis zur Frist; die späteste Startzeit liegt nie davor.",
      target_min_again:
        "Sicherheitsnetz: Fällt die Temperatur unter das Minimum und ist die Frist weiter weg als diese Zeit (z. B. nach dem Duschen am Abend), setzt SLEMS ein Ersatzziel: das Minimum bis dahin wieder. Zuerst aus dem Überschuss, mit der Preissteuerung im günstigsten Fenster, am Ende erzwungen, nach der **Quelle** (mit **Nur Überschuss** ohne erzwungenen Lauf). Es endet, sobald das Minimum erreicht ist; wird es nicht rechtzeitig erreicht, meldet das eine Benachrichtigung. 0: aus, nach der Frist wartet der Verbraucher wie bisher auf den nächsten Zeitraum.",
      target_sensor:
        "Für welche Temperatur Mindest- und Zieltemperatur gelten: das Mittel beider Fühler oder einer davon (z. B. der obere Fühler für das Warmwasser am Hahn). Fühler 1 ist der Temperaturfühler des Speichers, Fühler 2 der zweite in der Konfiguration des Verbrauchers. Die späteste Startzeit wird mit der für den gewählten Fühler gelernten Energie pro Grad geschätzt (bis sie gelernt ist, mit der des Mittelwerts).",
      battery_support:
        "Ob die Batterien den Verbraucher versorgen dürfen, während er ohne PV-Überschuss läuft (von Hand eingeschaltet, Mindestlaufzeit, erzwungener Lauf des Tagesziels).\n**Immer**: wie jede andere Last.\n**Automatisch**: nur mit der Energie, die die Batterien bis zum nächsten Laden durch PV übrig haben.\n**Nie**: aus dem Netz.\nDie Quelle des Tagesziels entscheidet etwas anderes: ob SLEMS den Verbraucher ohne Überschuss einschaltet, um sein Ziel zu erreichen; mit der Quelle „Überschuss + Batterie“ nutzt ein solcher Lauf die Batterien unabhängig von dieser Einstellung.",
      target_source:
        "Was den Rest decken darf, wenn der Überschuss bis zur Frist nicht reicht. Mit Batterie (und Netz) läuft der Verbraucher ab der spätesten Startzeit unabhängig vom Überschuss. Nur Überschuss: Das Ziel kann verfehlt werden (Benachrichtigung).",
      target_priority:
        "Der Verbraucher bekommt den Überschuss vor den Batterien, wenn der prognostizierte Überschuss bis zur Frist für den Rest seines Ziels plus das Füllen der Batterien knapp ist.",
      target_deadline: "Ende des Tageszeitraums, z. B. 22:00; auch über Mitternacht (06:00 = bis zum nächsten Morgen).",
      cap_mode:
        "**Unterstützend**: bekommt bei aktiver Einspeisebegrenzung keinen sonstigen Überschuss, nur den Überschuss über der Grenze, den die Batterien nicht aufnehmen können. Zeigt die Prognose, dass eine Spitze nicht in die Batterien passt, läuft er ab Beginn der Spitze, damit seine Leistung über die ganze Spitze genutzt wird.\n**Normal**: Überschuss wie ohne Einspeisebegrenzung; über der Grenze nimmt er, was Batterien und unterstützende Verbraucher nicht schaffen, bevor abgeregelt wird.\n**Nie**: Überschuss wie ohne Einspeisebegrenzung, nie den Überschuss über der Grenze.",
      feed_in_cap_auto_buffer:
        "Verwendet statt des festen Puffers die aufgezeichneten Abweichungen der PV-Prognose: Von den Tagen mit mehr PV als prognostiziert hebt die Unterschätzung, die an 80 % davon nicht überschritten wurde, die PV-Prognose an. Braucht 14 aufgezeichnete Tage; bis dahin gilt der feste Puffer.",
      peak_shaving_grid_limit:
        "Unterhalb der Ladezustand-Schwelle kommt Verbrauch bis zu dieser Leistung aus dem Netz; die Batterien decken nur, was darüber hinausgeht. Mit einem Leistungspreis im Tarif gilt die Grenze im Mittel über die Viertelstunde (oder Stunde), wie der Tarif misst: Eine kurze Spitze, z. B. während die Batterien an ihrer Leistungsgrenze sind, wird im Rest der Viertelstunde ausgeglichen, und erzwungene Verbraucher (Tagesziel) treten zurück, wenn die Batterien den Bezug darüber nicht decken können. Sie liegt nie unter dem, was die Monatsspitze schon kostet.",
      peak_grid_charge:
        "Nur mit Leistungspreis im Tarif: Unter der Schwelle laden die Batterien vor der nächsten erwarteten Spitze aus dem Netz nach, in den günstigsten Viertelstunden (mit festem Preis möglichst spät) und nur so weit, dass der Bezug unter der Grenze bleibt; das Laden kostet also keinen Leistungspreis. Die Energie für Spitzen muss dann nur bis zum Ende des nächsten Spitzenblocks reichen; der Modus Wirtschaftlich rechnet die Ladeverluste ein.",
      peak_shaving_mode:
        "**Wirtschaftlich** (Standard, braucht einen Leistungspreis im Tarif): die Grenze mit den niedrigsten erwarteten Kosten bis Monatsende und ihre Schwelle. Eine niedrigere Grenze spart Leistungspreis, braucht aber mehr zurückgehaltene Energie; was davon noch da ist, wenn PV die Batterien wieder füllt, nimmt dem PV-Überschuss Platz (Bezugspreis minus Einspeisevergütung je kWh). Grenzen, die die Batterien nicht halten können, scheiden aus. Ohne Leistungspreis wie mit automatischer Grenze.\n**Automatische Grenze**: Die Grenze wird so berechnet, dass die Energie zwischen minimalem Ladezustand und eingestellter Schwelle (abzüglich Reserve) reicht, bis PV die Batterien wieder füllt.\n**Automatische Schwelle**: Du stellst die Grenze ein (z. B. die Leistung, die mit Leistungspreis nichts mehr kostet), die Schwelle wird so berechnet, dass die Energie für die Spitzen darüber (plus Reserve) zurückbleibt, bis PV die Batterien wieder füllt.\n**Manuell**: Grenze und Schwelle wie eingestellt.\nBeide Berechnungen verwenden die Verbrauchsspitzen der letzten Tage.",
      battery_share_when_secured:
        "Bis die Ladung gesichert ist, bekommen die Batterien den gesamten Überschuss. Gesichert: Der Ladezustand liegt mindestens bei **Batterievorrang unter Ladezustand** und der erwartete PV-Überschuss des restlichen Tages deckt das Füllen der Batterien plus den **Sicherheitspuffer gesicherte Ladung**. Ab dann bekommen die Batterien diesen Anteil des Überschusses, die Verbraucher den Rest nach ihrer Priorität; was eine Seite nicht aufnehmen kann, bekommt die andere. 100 %: Die Verbraucher bekommen nur, was die Batterien nicht aufnehmen können; 0 %: zuerst die Verbraucher. Gilt nur ohne netzdienliches Laden (mit ihm entscheidet seine Einspeisegrenze die Aufteilung); ein knappes Tagesziel und die Einspeisebegrenzung haben Vorrang.",
      charge_grid_target:
        "Netzleistung, die beim Laden der Batterien angepeilt wird: so viel wird eingespeist, damit ein plötzlich höherer Verbrauch gedeckt ist, bevor er aus dem Netz kommt. 0 bis 5000 W; 0 W lädt mit dem ganzen Überschuss. Gelernt: 20 bis 1000 W.",
      discharge_grid_target:
        "Netzleistung, die angepeilt wird, während die Batterien den Verbrauch decken. Positiv: so viel Batterieenergie wird als Puffer gegen plötzlichen Verbrauch eingespeist. Negativ: ein leichter Bezug ist erlaubt, z. B. −50 W überlässt 50 W dem Netz. −1000 bis 1000 W. Gelernt: −100 bis 300 W.",
      discharge_max_grid_export:
        "Harte Grenze der Einspeisung, solange Batterien entladen. 0 W: nie Batterieenergie einspeisen. Zum Abschalten der Grenze auf das Maximum stellen.",
      night_reserve:
        "Energie, die morgens, wenn die PV-Erzeugung den Verbrauch übersteigt, über dem minimalen Ladezustand in den Batterien bleiben soll: für Morgen, an denen die PV später übernimmt als prognostiziert. In % des prognostizierten Verbrauchs des kommenden Tages, nicht des Ladezustands. Beispiel: 14 kWh Prognose, 25 % → 3,5 kWh bleiben. Die Nachtentladung geht nicht darunter (es bleibt mehr, wenn die PV-Prognose die Batterien von dort nicht wieder füllen kann), und Verbraucher mit Batterie-Unterstützung „Automatisch“ nutzen sie nicht.",
    },
    cellDelta: "Zell-Delta",
    cellDeltaHint: "live, nur nahe Vollladung aussagekräftig",
    topCellDelta: "Zell-Delta am oberen Ladeende",
    noTopMeasurement: "noch keine Messung",
    statusGreen: "gut",
    statusYellow: "leichtes Ungleichgewicht",
    statusOrange: "mittleres Ungleichgewicht",
    statusRed: "starkes Ungleichgewicht",
    balancingSuggested: "Zellausgleich empfohlen",
    balancingSuggestedText:
      "Die Zellen wichen am oberen Ladeende um {delta} mV voneinander ab. Der aktive Zellausgleich hält die Batterie nahe der Vollladung, damit das BMS die Zellen angleichen kann. Das dauert meist viele Stunden.",
    startBalancing: "Zellausgleich starten",
    cancelBalancing: "Zellausgleich abbrechen",
    balancing: "Zellausgleich",
    startBalancingTitle: "Zellausgleich für {name} starten?",
    startBalancingText:
      "Die Batterie verlässt die normale Steuerung: Sie lädt bis in den oberen Spannungsbereich (aus dem PV-Überschuss, mindestens mit 95 W; ohne Überschuss gleichen die anderen Batterien aus), ist für eine Messung im Standby, entlädt etwas und wiederholt das, bis das Zell-Delta im normalen Bereich liegt (unter 190 mV) oder 6 Stunden lang nicht mehr gesunken ist, höchstens 24 h. Das BMS gleicht nur wenige mV pro Tag aus. Ihre Entladung wird eingespeist, außer die anderen Batterien laden ohnehin.",
    balancingNotNeeded: "Die letzte Messung ({delta} mV) liegt im normalen Bereich; ein Zellausgleich ist kaum nötig.",
    startBalancingConfirm: "Starten",
    balancingNeedsActive: "Der Zellausgleich kann nur im Betriebsmodus „Aktiv“ gestartet werden.",
    balancingNeedsEnabled: "Der Zellausgleich braucht eine aktivierte Batterie.",
    balancingNeedsCommunication: "Der Zellausgleich kann nicht gestartet werden, solange die Kommunikation pausiert ist.",
    balancingNeedsNoSelfTest: "Nicht während eines Selbsttests.",
    selfTestStart: "Selbsttest starten",
    selfTestCancel: "Selbsttest abbrechen",
    selfTestTitle: "Selbsttest von {name}",
    selfTestText:
      "SLEMS lässt die Batterie einige Minuten ruhen, lädt sie mit {power}, lässt sie wieder ruhen und entlädt sie mit {power}. So lange halten die anderen Batterien und die Verbraucher ihre Vorgaben; es kann also etwas Energie aus dem Netz kommen oder eingespeist werden. SLEMS vergleicht die Wirkung am Smart Meter mit den Werten der Batterie: Vorzeichen, Einheiten, Energiezähler, Ladezustand, Reaktionszeit. Läuft die Batterie in die falsche Richtung oder viel zu stark, endet der Test sofort. Danach gibt SLEMS die Batterie frei und prüft am Smart Meter, dass sie die Testleistung wirklich verlässt. Am besten zu einer ruhigen Zeit (keine großen Verbraucher, die schalten, wenig wechselnde PV).",
    selfTestConfirm: "Starten",
    selfTestNeedsActive: "Der Selbsttest kann nur im Betriebsmodus „Aktiv“ gestartet werden.",
    selfTestNeedsEnabled: "Der Selbsttest braucht eine aktivierte Batterie.",
    selfTestNeedsCommunication: "Der Selbsttest kann nicht gestartet werden, solange die Kommunikation pausiert ist.",
    selfTestNeedsNoBalancing: "Nicht während eines Zellausgleichs.",
    selfTestOtherRunning: "Der Selbsttest einer anderen Batterie läuft.",
    selfTestRunningChip: "Selbsttest",
    selfTestPendingChip: "Selbsttest geplant",
    selfTestRunning: "Selbsttest läuft. So lange halten die anderen Batterien und die Verbraucher ihre Vorgaben.",
    selfTestProgress: "{phase} (Schritt {step} von {steps}), seit {minutes} min, meist {typical} min",
    selfTestPhases: {
      prepare: "Übernahme", quiet: "Register in Ruhe lesen", idle: "Standby", small_charge: "kleiner Ladeschritt",
      settle: "Abwarten", charge: "Laden", rest: "Standby", small_discharge: "kleiner Entladeschritt",
      discharge: "Entladen", release: "Rückgabe", release_late: "Nachlesen",
      charge_to: "Laden auf {soc}", discharge_to: "Entladen auf {soc}",
    },
    selfTestProblem: { warning: "Selbsttest auffällig", failed: "Selbsttest hat Fehler gefunden" },
    selfTestUnclear: "Selbsttest teilweise unklar",
    selfTestUnclearText: "nichts Falsches gefunden, aber nicht alles prüfbar; wiederhole ihn mit einer Batterie, die weder voll noch leer ist",
    selfTestProblemText: "siehe ⋮ → Details",
    selfTestSection: "Selbsttest",
    selfTestLast: "Letzter Selbsttest",
    selfTestResults: { ok: "in Ordnung", unclear: "teilweise unklar", warning: "auffällig", failed: "Fehler gefunden", cancelled: "abgebrochen", not_active: "abgebrochen (nicht aktiv)", paused: "abgebrochen (Kommunikation pausiert)", grid_stale: "abgebrochen (Smart Meter meldet nicht)", unreadable: "abgebrochen (Batterie nicht lesbar)" },
    selfTestOutcomes: { ok: "in Ordnung", warning: "auffällig", failed: "Fehler", unclear: "unklar", skipped: "nicht geprüft" },
    selfTestChecks: {
      effect_charge: "Laden wirkt am Smart Meter",
      effect_discharge: "Entladen wirkt am Smart Meter",
      power_sign: "Vorzeichen der Batterieleistung",
      power_scale: "Höhe der Batterieleistung",
      response: "Reaktionszeit",
      counters: "Energiezähler",
      soc: "Ladezustand",
      soc_room: "Platz für beide Richtungen",
      release: "Rückgabe an die eigene Logik",
    },
    selfTestExplain: {
      effect_ok: "Smart Meter {meter} bei einer Vorgabe von {expected}.",
      effect_none: "Der Smart Meter hat sich nicht bewegt ({meter} bei einer Vorgabe von {expected}): Der Befehl kommt nicht an. Falsche Entität oder falsches Register, Fernsteuerung nicht freigegeben, oder die Batterie hängt nicht hinter dem Smart Meter.",
      effect_reversed: "Der Smart Meter hat sich in die Gegenrichtung bewegt ({meter} bei einer Vorgabe von {expected}): Die Vorgabe ist invertiert (Einstellung „Vorzeichen des Sollwerts umkehren“) oder Laden und Entladen sind vertauscht.",
      effect_partial: "Nur ein Teil kam an ({meter} bei einer Vorgabe von {expected}): Die Batterie begrenzt selbst (Ladezustand, Temperatur, eigene Grenzen) oder die Vorgabe hat einen falschen Faktor.",
      effect_too_large: "Der Smart Meter hat sich um mehr als das Doppelte der Vorgabe bewegt ({meter} bei einer Vorgabe von {expected}): Die Vorgabe hat einen falschen Faktor (z. B. W statt 0,1 kW).",
      effect_aborted: "SLEMS hat den Test sofort beendet und die Batterie freigegeben.",
      effect_unclear: "Der Hausverbrauch hat zu stark geschwankt (±{spread}); wiederhole den Test zu einer ruhigeren Zeit.",
      effect_unclear_charge_small: "Die Batterie war fast voll und konnte nur mit {expected} laden, zu wenig gegen den schwankenden Hausverbrauch (±{spread}). Kein Fehler; wiederhole den Test, wenn die Batterie nicht voll ist.",
      effect_unclear_discharge_small: "Die Batterie war fast leer und konnte nur mit {expected} entladen, zu wenig gegen den schwankenden Hausverbrauch (±{spread}). Kein Fehler; wiederhole den Test, wenn die Batterie nicht leer ist.",
      power_sign_ok: "Die Batterie meldet ihre Leistung mit dem richtigen Vorzeichen.",
      power_sign_failed: "Die Batterie meldet ihre Leistung mit umgekehrtem Vorzeichen: Einstellung „Vorzeichen der Leistung umkehren“ umschalten.",
      power_scale_ok: "Die gemeldete Leistung passt zum Smart Meter (Faktor {factor}).",
      power_scale_warning: "Die gemeldete Leistung weicht um den Faktor {factor} vom Smart Meter ab, z. B. DC- statt AC-Leistung oder große Verluste; nimm den Sensor der AC-Leistung, wenn es einen gibt.",
      power_scale_failed: "Die gemeldete Leistung weicht um den Faktor {factor} vom Smart Meter ab: falsche Einheit (z. B. kW statt W) oder falscher Faktor.",
      power_unclear: "Nicht prüfbar: Der Smart Meter hat den Befehl nicht deutlich gezeigt.",
      power_skipped: "Kein Leistungssensor eingerichtet.",
      response_ok: "Bis der Smart Meter es zeigt: Laden {charge}, Entladen {discharge}.",
      response_warning: "Träge: Laden {charge}, Entladen {discharge}, bis der Smart Meter es zeigt. SLEMS regelt mit dieser Batterie langsamer; prüfe das Abfrageintervall ihrer Integration.",
      response_unclear: "Der Smart Meter hat den Befehl nicht deutlich gezeigt.",
      counters_ok: "Der Ladezähler stieg beim Laden, der Entladezähler beim Entladen.",
      counters_swapped: "Lade- und Entladezähler sind vertauscht.",
      counters_falling: "Ein Zähler ist gefallen statt gestiegen.",
      counters_unit: "Ein Zähler stieg um ein Vielfaches der bewegten Energie: falsche Einheit (z. B. Wh statt kWh).",
      counters_both: "Beide Zähler stiegen gleichzeitig.",
      counters_resolution: "Nicht prüfbar: Die Zähler haben sich im kurzen Test nicht bewegt (zu grob); kein Fehler.",
      counters_skipped: "Keine Energiezähler eingerichtet.",
      soc_ok: "Zwischen {min} und {max}, ohne Sprünge.",
      soc_range: "Der Ladezustand lag außerhalb von 0–100 % ({min}–{max}): falsches Register oder falscher Faktor.",
      soc_jump: "Der Ladezustand sprang um {jump} Prozentpunkte.",
      soc_against: "Der Ladezustand bewegte sich gegen die Richtung der Leistung.",
      soc_room_ok_charge: "Die Batterie war fast leer ({from}): SLEMS hat sie zuerst auf {target} geladen, damit sie im Test entladen kann.",
      soc_room_ok_discharge: "Die Batterie war fast voll ({from}): SLEMS hat sie zuerst auf {target} entladen, damit sie im Test laden kann.",
      soc_room_not_reached_charge: "Die Batterie hat {target} in 30 Minuten nicht erreicht (nur {to}); das Entladen wurde nicht geprüft. Wiederhole den Test, wenn sie mehr geladen ist.",
      soc_room_not_reached_discharge: "Die Batterie ist in 30 Minuten nicht auf {target} gesunken (nur {to}); das Laden wurde nicht geprüft. Wiederhole den Test, wenn sie weniger voll ist.",
      release_ok: "Freigegeben: Der Smart Meter zeigt, dass die Batterie die Testleistung verlassen hat ({change}).",
      release_readback: "Die Batterie konnte nicht an ihre eigene Logik zurückgegeben werden; SLEMS versucht es weiter.",
      release_held: "Bei Freigabe „Standby“ blieb die Batterie bei der Testleistung ({change}), obwohl sie die Freigabe bestätigt hat: Sie wird noch ferngesteuert. Prüfe, wie die Batterie freigegeben wird (z. B. die Fernsteuerungs-Entität oder das Freigabe-Skript).",
      release_partial: "Bei Freigabe „Standby“ ging die Batterie nur teilweise zurück ({change} nach einem Schritt von {step}).",
      release_same: "Nach der Freigabe blieb die Batterie ungefähr bei der Testleistung ({change}); vielleicht will ihre eigene Logik genau das. Nicht prüfbar; wiederhole den Test zu einer anderen Zeit.",
      release_noisy: "Nicht prüfbar: Weder der Smart Meter noch die Leistung der Batterie haben die Freigabe deutlich gezeigt.",
      release_no_step: "Nicht prüfbar: Der letzte Schritt war am Smart Meter nicht zu sehen.",
    },
    lastBalancing: "Letzter Zellausgleich",
    balancingResults: {
      done: "abgeschlossen",
      cancelled: "abgebrochen",
      timeout: "beendet: Abschlussentladung nicht fertig",
      telemetry: "beendet: Batterie nicht lesbar",
    },
    cancel: "Abbrechen",
    disableBatteryTitle: "{name} deaktivieren?",
    disableBatteryText:
      "Die Batterie wird dann von SLEMS nicht mehr eingeplant und gesteuert und folgt ihrer eigenen Logik. Entlädt sie gerade, übernehmen die anderen Batterien innerhalb von 5 Sekunden.",
    disableBatteryConfirm: "Deaktivieren",
    groups: {
      mode: "Betrieb",
      priority: "Batterievorrang und Netz-Zielwerte",
      temperature: "Ladebegrenzung nach Temperatur",
      feedInCap: "Einspeisebegrenzung",
      gridFriendly: "Netzdienliches Laden",
      night: "Nachtentladung",
      peak: "Bezugsspitzen abfangen",
      rotation: "Mehrere Batterien",
      fullCharge: "Regelmäßige Vollladung",
      price: "Preise",
      pvPriority: "Batterievorrang und gesicherte Ladung",
      dischargeExport: "Einspeisung beim Entladen",
      nightReserve: "Nachtentladung und Morgenreserve",
      priceControl: "Preisbewusste Steuerung",
      gridCharge: "Laden aus dem Netz",
      batteryExport: "Entladen ins Netz",
      communication: "Kommunikation",
      gain: "Verstärkung",
      timing: "Takt und Mittelung",
      gridTargets: "Netz-Zielwerte",
      measured: "Gemessene Werte",
    },
    clusters: {
      operation: "Betrieb",
      pvCharging: "Laden aus PV",
      gridConnection: "Netzanschluss",
      discharging: "Entladen",
      prices: "Preise",
      batteries: "Batterien",
      control: "Regelung",
    },
  },
};

// Settings tab: limits of every battery (translation keys of its entities).
const BATTERY_SETTINGS = [
  "min_soc",
  "max_soc",
  "max_charge_limit",
  "max_discharge_limit",
  "min_power_mode",
  "min_power",
  "learn_capacity",
  "learned_capacity",
];

// Settings with a learned value: number key -> [switch key, attribute of the
// sensor "learned_values" (see learning.py)].
// The third element: the bases of the value in the attribute "learning_progress".
const LEARNED_SETTINGS = {
  grid_friendly_buffer: ["grid_friendly_buffer_auto", "grid_friendly_buffer_kwh", ["pv"]],
  charge_secured_buffer: ["charge_secured_buffer_auto", "charge_secured_buffer_kwh", ["pv", "consumption"]],
  charge_grid_target: ["grid_targets_auto", "charge_grid_target_w", ["grid_target_charge"]],
  discharge_grid_target: ["grid_targets_auto", "discharge_grid_target_w", ["grid_target_discharge"]],
  control_interval: ["timing_auto", "control_interval_s", []],
  surplus_average_window: ["timing_auto", "surplus_average_window_s", []],
  night_reserve: ["night_reserve_auto", "night_reserve_pct", ["morning"]],
};

// Settings tab: translation keys of the system entities per group.
// Settings shown only while the switch they belong to is on.
const SETTING_SHOWN_WITH = {
  night_reserve_coverage: "night_reserve_auto",
  grid_targets_no_import: "grid_targets_auto",
  full_charge_interval: "regular_full_charge",
};
// Settings shown only while the switch they belong to is off.
const SETTING_HIDDEN_WITH = {
  battery_share_when_secured: "grid_friendly_charging",
};
// Settings shown only while a sensor has a value (e.g. a power price in the tariff).
const SETTING_SHOWN_WITH_VALUE = {
  peak_grid_charge: "power_peak",
  price_raise_peak: "power_peak",
};
// Settings hidden while a select has one of these options.
const SETTING_HIDDEN_IN = {
  peak_shaving_reserve: ["peak_shaving_mode", ["manual"]],
};

// What a setting needs to have an effect (the settings tab moves the others to its end).
const SETTINGS_NEED_TARIFF = [
  "price_control",
  "price_min_gain",
  "price_raise_peak",
  "grid_charge",
  "grid_charge_max_soc",
  "grid_import_max",
  "battery_export",
  "peak_grid_charge",
];
const SETTINGS_NEED_BATTERY = [
  "auto_gain",
  "control_gain",
  "battery_response_time",
  "battery_priority_auto",
  "battery_priority_soc",
  "battery_share_when_secured",
  "charge_secured_buffer_auto",
  "charge_secured_buffer",
  "grid_targets_auto",
  "grid_targets_no_import",
  "charge_grid_target",
  "discharge_grid_target",
  "discharge_max_grid_export",
  "feed_in_cap",
  "pv_peak_power",
  "feed_in_cap_limit",
  "feed_in_cap_auto_buffer",
  "feed_in_cap_buffer",
  "grid_friendly_charging",
  "grid_friendly_buffer_auto",
  "grid_friendly_buffer",
  "night_reserve_auto",
  "night_reserve",
  "night_reserve_coverage",
  "night_discharge",
  "price_min_gain",
  "price_raise_peak",
  "grid_charge",
  "grid_charge_max_soc",
  "grid_import_max",
  "battery_export",
  "peak_shaving",
  "peak_shaving_mode",
  "peak_grid_charge",
  "peak_shaving_grid_limit",
  "peak_shaving_soc_threshold",
  "peak_shaving_reserve",
  "temperature_limit",
  "temperature_high",
  "temperature_band",
  "temperature_floor",
  "temperature_low",
  "regular_full_charge",
  "full_charge_interval",
];
const SETTINGS_NEED_ANY_BATTERY = ["communication_pause"];
// Settings without effect without PV (PV power entities or batteries with own PV; PV_SETTINGS in assistant.py).
const SETTINGS_NEED_PV = [
  "grid_friendly_charging",
  "grid_friendly_buffer_auto",
  "grid_friendly_buffer",
  "charge_secured_buffer_auto",
  "charge_secured_buffer",
  "battery_priority_auto",
  "battery_priority_soc",
  "battery_share_when_secured",
  "feed_in_cap",
  "pv_peak_power",
  "feed_in_cap_limit",
  "feed_in_cap_auto_buffer",
  "feed_in_cap_buffer",
  "night_discharge",
];
const SETTINGS_NEED_BATTERIES = ["rotation_soc_threshold", "rotation_min_interval", "rotation_ramp_rate", "rotation_ramp_max"];

// Power from which a consumer counts as running (RUNNING_W in consumer_targets.py).
const CONSUMER_RUNNING_W = 50;

// SoC from which a battery counts as full (FULL_SOC_PCT in delivery_monitor.py).
const FULL_SOC_PCT = 99;
// A battery not full for longer than this is named in the overview.
const FULL_CHARGE_NOTE_DAYS = 14;

// Main functions shown as tiles on the first section of the settings tab:
// switch key, section and block in SETTING_CLUSTERS.
const SETTING_FEATURES = [
  ["grid_friendly_charging", "pvCharging", "gridFriendly"],
  ["feed_in_cap", "gridConnection", "feedInCap"],
  ["night_discharge", "discharging", "nightReserve"],
  ["peak_shaving", "discharging", "peak"],
  ["price_control", "prices", "priceControl"],
];

// Settings tab: sections (clusters) in the navigation, each with blocks of settings.
const SETTING_CLUSTERS = [
  ["operation", [["mode", ["operating_mode", "vacation"]]]],
  [
    "pvCharging",
    [
      ["pvPriority", ["battery_priority_auto", "battery_priority_soc", "battery_share_when_secured", "charge_secured_buffer_auto", "charge_secured_buffer"]],
      ["gridFriendly", ["grid_friendly_charging", "grid_friendly_buffer_auto", "grid_friendly_buffer"]],
    ],
  ],
  [
    "gridConnection",
    [
      ["feedInCap", ["feed_in_cap", "pv_peak_power", "feed_in_cap_limit", "feed_in_cap_auto_buffer", "feed_in_cap_buffer"]],
      ["dischargeExport", ["discharge_max_grid_export"]],
    ],
  ],
  [
    "discharging",
    [
      ["nightReserve", ["night_discharge", "night_reserve_auto", "night_reserve", "night_reserve_coverage"]],
      [
        "peak",
        [
          "peak_shaving",
          "peak_shaving_mode",
          "peak_grid_charge",
          "peak_shaving_grid_limit",
          "peak_shaving_soc_threshold",
          "peak_shaving_reserve",
        ],
      ],
    ],
  ],
  [
    "prices",
    [
      ["priceControl", ["price_control", "price_min_gain", "price_raise_peak", "price_source", "market_prices"]],
      ["gridCharge", ["grid_charge", "grid_charge_max_soc", "grid_import_max"]],
      ["batteryExport", ["battery_export"]],
    ],
  ],
  [
    "batteries",
    [
      ["communication", ["communication_pause"]],
      ["temperature", ["temperature_limit", "temperature_high", "temperature_band", "temperature_floor", "temperature_low"]],
      ["fullCharge", ["regular_full_charge", "full_charge_interval"]],
      ["rotation", ["rotation_soc_threshold", "rotation_min_interval", "rotation_ramp_rate", "rotation_ramp_max"]],
    ],
  ],
  [
    "control",
    [
      ["gain", ["auto_gain", "control_gain"]],
      ["timing", ["timing_auto", "control_interval", "surplus_average_window"]],
      ["gridTargets", ["grid_targets_auto", "grid_targets_no_import", "charge_grid_target", "discharge_grid_target"]],
      ["measured", ["meter_interval", "battery_response_time"]],
    ],
  ],
];

/** Mean of two values, null if one is missing. */
const midpoint = (a, b) =>
  a === null || a === undefined || b === null || b === undefined ? null : (a + b) / 2;

/** "HH:MM" of the start of a half hour slot (0 = 00:00, 48 = 24:00). */
const slotTime = (slot) => `${String(Math.floor(slot / 2)).padStart(2, "0")}:${slot % 2 ? "30" : "00"}`;

/** Consecutive rows with a value for ``key``; a missing value starts a new run. */
function runs(rows, key) {
  const result = [];
  let current = [];
  for (const row of rows) {
    if (row[key] === null || row[key] === undefined) {
      if (current.length) result.push(current);
      current = [];
    } else {
      current.push(row);
    }
  }
  if (current.length) result.push(current);
  return result;
}

/** One polyline per run of points; a single point becomes a dot. ``dash``: true or a dash pattern. */
function polylines(pointRuns, color, dash) {
  return pointRuns
    .map((points) =>
      points.length === 1
        ? `<circle cx="${points[0][0]}" cy="${points[0][1]}" r="2.5" fill="${color}"/>`
        : `<polyline points="${points.map((p) => p.join(",")).join(" ")}" fill="none" stroke="${color}"
          stroke-width="2" stroke-linejoin="round" stroke-linecap="round" ${dash ? `stroke-dasharray="${dash === true ? "5 4" : dash}"` : ""}/>`
    )
    .join("");
}

// Comparison series of the simulation (plan with the current settings): dotted.
const COMPARE_DASH = "1 4";

// Limit lines of the day chart, each in the colour of the series it limits
// greyed and with its own dash: the PV level of the feed-in cap, the grid
// export of grid friendly charging, the grid import of peak shaving (below 0).
// While more than one is drawn they are hidden until switched on.
const LIMIT_SERIES = ["capLine", "gridFriendlyLine", "peakLine"];
const LIMIT_DASH = { capLine: "5 4", gridFriendlyLine: "9 3 2 3", peakLine: "12 4" };
// Series drawn below the zero line (grid import and its limit).
const NEGATIVE_SERIES = ["importForecast", "importActual", "peakLine"];
// Bars below the zero line: what the batteries deliver, next to the grid import.
const NEGATIVE_BARS = ["plannedDischarge", "actualDischarge"];

/** ``color`` mixed half with ``grey``: a limit line in the hue of its series. */
function greyed(color, grey) {
  const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  const [a, b] = [rgb(color), rgb(grey)];
  return `#${a.map((v, i) => Math.round((v + b[i]) / 2).toString(16).padStart(2, "0")).join("")}`;
}

// localStorage keys of the day chart series hidden via the legend and of the
// series hidden by default that were switched on.
// Top cell delta below which balancing is hardly needed (green status limit).
const BALANCING_NORMAL_MV = 200;
const HIDDEN_SERIES_KEY = "slems-hidden-series";
const SHOWN_SERIES_KEY = "slems-shown-series";
// localStorage key of the limit lines switched on or off in the legend (key -> shown).
const LIMIT_CHOICE_KEY = "slems-limit-series";
// localStorage key of the comparison tariffs hidden in the tariff comparison.
const HIDDEN_TARIFFS_KEY = "slems-hidden-tariffs";
// Simulated settings the comparison with other hardware uses (price aware control).
const HW_PRICE_SETTINGS = [
  "price_control",
  "price_min_gain_ct",
  "grid_charge",
  "grid_charge_max_soc_pct",
  "battery_export",
  "discharge_max_grid_export_w",
  "feed_in_cap",
  "feed_in_cap_limit_pct",
  "pv_peak_power_kwp",
];
// localStorage key: "1" shows import costs and feed-in credit of a tariff summed.
const TARIFF_SUM_KEY = "slems-tariff-sum";
// localStorage key of the view of the simulation tab: "day" (day plan) or "months" (recorded months).
const SIM_VIEW_KEY = "slems-sim-view";
// localStorage key of the period of the history tab: "7", "14", "30" or "month".
const HISTORY_PERIOD_KEY = "slems-history-period";
// localStorage key of the bars of the history tab: "slems", "all" (with the batteries) or "peaks".
const HISTORY_VIEW_KEY = "slems-history-view";
const HISTORY_VIEWS = ["slems", "all", "peaks"];
const HISTORY_PERIODS = ["7", "14", "30", "month"];
// History tab: the columns of the controls and the class of each judgement
// ("h-ok", "h-mid", "h-bad"; others are neutral).
const HISTORY_PARTS = ["peak", "price", "cap", "grid_friendly", "morning", "targets", "forecast"];
const HISTORY_CLASSES = {
  peak: { good: "ok", tight: "mid", much: "mid", raised: "bad", over: "bad" },
  price: { good: "ok", loss: "mid" },
  cap: { good: "ok", over: "mid" },
  grid_friendly: { good: "ok", missed: "bad" },
  morning: { good: "ok", small: "bad", large: "mid" },
  targets: { good: "ok", missed: "mid" },
  forecast: { good: "ok", off: "mid" },
};
// localStorage key: "devices" shows the energy flow by device (see _flowNodes).
const FLOW_VIEW_KEY = "slems-flow-view";
// localStorage key of the section shown in the settings tab.
const SETTINGS_SECTION_KEY = "slems-settings-section";
// The suggestions of the settings assistant are asked for again after this time (ms).
const ASSISTANT_REFRESH_MS = 5 * 60 * 1000;
const ASSISTANT_SPINNER_MS = 300;
// Goals of the settings assistant (GOALS in assistant.py) and the localStorage key
// of the assistant's choice: "off", "balanced" (no goal) or a goal.
const ASSISTANT_GOALS = ["self_consumption", "costs", "grid", "battery_first", "battery_care"];
const ASSISTANT_GOAL_KEY = "slems-assistant-goal";
// Menu id of a flow box: this prefix and the device of its consumer.
const FLOW_MENU_PREFIX = "flow-";
// Series hidden until switched on in the legend.
const DEFAULT_HIDDEN_SERIES = ["capExcess"];

// Energy the feed-in cap forecasts to be curtailed (status colour "critical", not a series colour).
const CURTAILED_COLOR = "#d03b3b";

// Below this SoC threshold the peak shaving card warns about the little energy left.
const PEAK_SHAVING_NOTE_PCT = 20;

// Smallest width of a battery box in the energy flow before they are stacked.
const MIN_FLOW_BOX_W = 130;

// Icon of a consumer in the energy flow by its type.
const CONSUMER_ICONS = { heat_pump: "mdi:heat-pump", heating_rod: "mdi:water-boiler", wallbox: "mdi:ev-station" };

// SLEMS icon (copy of assets/icon.svg) in the crossing of the energy flow lines.
const ICON_URL = new URL("slems-icon.svg", import.meta.url).href;

// The first tile is the combined status (see _statusTile).
// "expected_export" is computed in the panel (see _exportTile).
const OVERVIEW_TILES = [
  "allocation_strategy",
  "battery_soc_total",
  "battery_energy_total",
  "feed_in_limit",
  "expected_surplus_energy",
  "expected_export",
  "pv_forecast_today",
  "consumption_forecast_today",
  "pv_forecast_tomorrow",
  "consumption_forecast_tomorrow",
];

/**
 * Expected grid export (mean W) of a day plan row: the export of the
 * projection, without the part above the feed-in cap (curtailed).
 */
function planExportW(row) {
  if (row?.grid_w === null || row?.grid_w === undefined) return null;
  return Math.min(
    Math.max(0, -row.grid_w),
    row.cap_line_wh === undefined ? Infinity : row.cap_line_wh - (row.consumption_wh ?? 0)
  );
}

/** Selector that finds a control again after its section was drawn anew. */
function focusSelector(element) {
  const attributes = ["data-action", "data-entity", "data-sim", "data-device", "data-series", "data-tab", "data-key"];
  const parts = attributes
    .filter((name) => element.hasAttribute(name))
    .map((name) => `[${name}="${CSS.escape(element.getAttribute(name))}"]`);
  return parts.length ? element.tagName.toLowerCase() + parts.join("") : null;
}

const escapeHtml = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

// Hint texts may mark words bold with **…** and break lines with \n (e.g. the options of a setting).
const hintHtml = (text) => escapeHtml(text).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replaceAll("\n", "<br>");
const hintPlain = (text) => String(text ?? "").replaceAll("**", "");

class SlemsPanel extends HTMLElement {
  constructor() {
    super();
    this._tab = "overview";
    this._showTable = false;
    // Simulation tab: form values, last result (see _simulate).
    this._sim = { form: null, result: null, serial: 0, timer: null, requested: false };
    // View of the simulation tab: "day" (day plan) or "months" (recorded months).
    this._simView = "day";
    try {
      if (localStorage.getItem(SIM_VIEW_KEY) === "months") this._simView = "months";
    } catch (err) {
      // Storage not available: the day plan first.
    }
    // Comparison with the simulation's hardware (slems/hardware_comparison):
    // key of the values asked for, last result, newest request. The tariff
    // comparison shows it with "simulated" chosen (_hwView); while a new one
    // is calculated, the last usable result (last) dimmed.
    this._hw = { key: null, result: null, last: null, serial: 0, timer: null };
    this._hwView = "simulated";
    // Tariff comparison (slems/tariff_comparison), loaded once per visit of the tab.
    this._tariffs = { result: null, requested: false };
    // History tab (slems/history): loaded once per visit and period; ``day``: the day shown in detail.
    // ``view``: the bars per day by SLEMS ("slems"), against no batteries ("all") or the prevented peaks ("peaks").
    this._history = { period: "14", result: null, requested: false, day: null, view: "slems", hidden: new Set() };
    try {
      const period = localStorage.getItem(HISTORY_PERIOD_KEY);
      if (HISTORY_PERIODS.includes(period)) this._history.period = period;
      const view = localStorage.getItem(HISTORY_VIEW_KEY);
      if (HISTORY_VIEWS.includes(view)) this._history.view = view;
    } catch (err) {
      // Not readable: the default period.
    }
    // Comparison tariffs hidden in the table (kept in the browser).
    this._hiddenTariffs = new Set();
    this._tariffSum = false;
    try {
      this._hiddenTariffs = new Set(JSON.parse(localStorage.getItem(HIDDEN_TARIFFS_KEY) || "[]"));
      this._tariffSum = localStorage.getItem(TARIFF_SUM_KEY) === "1";
    } catch (err) {
      // Storage not available: all tariffs shown, sides apart.
    }
    // Prices of the day shown (slems/price_chart): day, result, time of the request.
    this._prices = { day: null, result: null, at: 0, loading: false };
    // Series of the day chart switched off in its legend (kept in the browser).
    this._hiddenSeries = new Set(DEFAULT_HIDDEN_SERIES);
    try {
      const shown = JSON.parse(localStorage.getItem(SHOWN_SERIES_KEY) || "[]");
      const hidden = JSON.parse(localStorage.getItem(HIDDEN_SERIES_KEY) || "[]");
      this._hiddenSeries = new Set([...DEFAULT_HIDDEN_SERIES.filter((k) => !shown.includes(k)), ...hidden]);
    } catch (err) {
      // Storage not available: the default series shown.
    }
    // Limit lines switched on or off in the legend; the others follow LIMIT_SERIES.
    this._limitChoice = {};
    try {
      this._limitChoice = JSON.parse(localStorage.getItem(LIMIT_CHOICE_KEY) || "{}");
      // A limit line hidden before the choice was kept on its own stays hidden.
      for (const key of LIMIT_SERIES) if (!(key in this._limitChoice) && this._hiddenSeries.has(key)) this._limitChoice[key] = false;
    } catch (err) {
      // Not stored: the default applies.
    }
    this._flowView = "sum";
    try {
      if (localStorage.getItem(FLOW_VIEW_KEY) === "devices") this._flowView = "devices";
    } catch (err) {
      // Storage not available: the summed view.
    }
    this._settingsSection = null;
    // Text in the search field of the settings tab (not remembered).
    this._settingsSearch = "";
    // Suggestions of the settings assistant (slems/assistant), asked for while shown.
    this._assistant = { result: null, at: 0, pending: false, slow: false, goal: "" };
    // Assistant switched on and its goal ("": balanced, none); only remembered by the browser.
    this._assistantOn = false;
    this._assistantGoal = "";
    try {
      this._settingsSection = localStorage.getItem(SETTINGS_SECTION_KEY);
      const mode = localStorage.getItem(ASSISTANT_GOAL_KEY);
      this._assistantOn = ASSISTANT_GOALS.includes(mode) || mode === "balanced";
      if (ASSISTANT_GOALS.includes(mode)) this._assistantGoal = mode;
    } catch (err) {
      // Storage not available: the first section, the assistant off.
    }
    this._chartDay = "today";
    // Settings whose explanation is shown (translation keys).
    this._openHints = new Set();
    this._stats = { pv: {}, house: {}, soc: {}, charge: {}, discharge: {}, gridCharge: {}, export: {}, import: {} };
    this._statsFetched = 0;
    this._sections = {};
    this._renderQueued = false;
  }

  set hass(hass) {
    this._hass = hass;
    // Hyphenation of long words in narrow tiles follows the language.
    this.lang = hass?.locale?.language || hass?.language || "en";
    // Entity names in the language of the frontend, not of the server.
    if (hass?.loadBackendTranslation && this._entityLanguage !== this.lang) {
      this._entityLanguage = this.lang;
      hass.loadBackendTranslation("entity", DOMAIN).then(() => {
        this._sections = {};
        this._queueRender();
      });
    }
    if (hass && this._renamed === undefined) {
      // Entities renamed by the user keep their name (only the full registry knows).
      this._renamed = new Set();
      hass
        .callWS({ type: "config/entity_registry/list" })
        .then((entries) => {
          this._renamed = new Set(entries.filter((e) => e.platform === DOMAIN && e.name).map((e) => e.entity_id));
          this._sections = {};
          this._queueRender();
        })
        .catch(() => {});
    }
    this._queueRender();
  }

  set panel(panel) {
    this._config = panel?.config || {};
    this._queueRender();
  }

  set narrow(narrow) {
    this._narrow = narrow;
    this._queueRender();
  }

  connectedCallback() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this._buildSkeleton();
    }
    this._statsTimer = setInterval(() => this._fetchStats(true), STATS_REFRESH_MS);
    this._queueRender();
  }

  disconnectedCallback() {
    clearInterval(this._statsTimer);
  }

  // --- helpers ---------------------------------------------------------------

  get _t() {
    const language = this._hass?.locale?.language || this._hass?.language || "en";
    return language.startsWith("de") ? STRINGS.de : STRINGS.en;
  }

  get _colors() {
    return this._hass?.themes?.darkMode ? COLORS.dark : COLORS.light;
  }

  /** SLEMS entities by "device|key" and "|key" (any device): [registry
   * position, entity id] of the first. Built again only when Home Assistant
   * hands over another entity registry (it keeps the object until it changes). */
  _entityIndex() {
    const entities = this._hass.entities || {};
    if (this._entityIndexOf !== entities) {
      const index = new Map();
      let position = 0;
      for (const e of Object.values(entities)) {
        if (e.platform !== DOMAIN || !e.translation_key) continue;
        const item = [position++, e.entity_id];
        for (const name of [`${e.device_id}|${e.translation_key}`, `|${e.translation_key}`]) {
          if (!index.has(name)) index.set(name, item);
        }
      }
      this._entityIndexOf = entities;
      this._entityIndexMap = index;
    }
    return this._entityIndexMap;
  }

  _entityId(key, deviceId) {
    const device = deviceId ?? this._config?.system_device_id;
    const index = this._entityIndex();
    const prefix = device ? `${device}|` : "|";
    // Daily target and release of a heat pump's hot water are "hot_water_" keys.
    const found = [index.get(prefix + key), index.get(`${prefix}hot_water_${key}`)].filter(Boolean);
    return found.sort((a, b) => a[0] - b[0])[0]?.[1];
  }

  _state(key, deviceId) {
    const id = this._entityId(key, deviceId);
    return id ? this._hass.states[id] : undefined;
  }

  _number(stateObj) {
    const value = parseFloat(stateObj?.state);
    return Number.isFinite(value) ? value : null;
  }

  /** How well the consumption and PV forecasts matched (backtest / recorded days). */
  _renderAccuracy() {
    const t = this._t;
    const kwh = (v) =>
      `${new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 1 }).format(v)} kWh`;
    const block = (key, title, basis) => {
      const st = this._state(key);
      if (!st) return "";
      const a = st.attributes;
      const accuracy = this._number(st);
      const days = a.evaluated_days ?? 0;
      // A few days say little: an error of 200 % on day 3 is no accuracy yet.
      const collecting = accuracy === null || days < MIN_ACCURACY_DAYS;
      const rows = [];
      if (collecting) {
        rows.push([
          t.accuracy,
          `<span class="muted">${t.collectingData.replace("{n}", days).replace("{min}", MIN_ACCURACY_DAYS)}</span>`,
        ]);
      } else {
        rows.push([t.accuracy, `${this._percent(accuracy)} <span class="muted">(${t.lastDays.replace("{n}", a.evaluated_days)})</span>`]);
        if (a.bias_pct !== null && a.bias_pct !== undefined) {
          const direction = a.bias_pct > 0 ? t.tooHigh : t.tooLow;
          rows.push([t.tendency, Math.abs(a.bias_pct) < 1 ? t.balanced : `${direction} (${this._percent(Math.abs(a.bias_pct))})`]);
        }
        if (a.hourly_error_pct !== null && a.hourly_error_pct !== undefined) {
          rows.push([t.hourlyCourse, t.hourlyDeviation.replace("{pct}", this._percent(a.hourly_error_pct))]);
        }
      }
      rows.push([t.dataBasis, basis(a)]);
      if (a.nowcast_w > 0) {
        const watts = new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 0 }).format(a.nowcast_w);
        rows.push([t.nowcast, t.nowcastText.replace("{w}", watts)]);
      }
      if (a.tomorrow_forecast_kwh !== null && a.tomorrow_forecast_kwh !== undefined) {
        const error = collecting ? null : a.tomorrow_expected_error_kwh;
        rows.push([
          t.tomorrowExpected,
          `${kwh(a.tomorrow_forecast_kwh)}${error !== null && error !== undefined ? ` ± ${kwh(error)}` : ""}`,
        ]);
      }
      return `<div><h3>${title}</h3><dl>${rows.map(([l, v]) => this._row(l, v, st.entity_id)).join("")}</dl></div>`;
    };
    const consumption = block("consumption_forecast_accuracy", t.consumptionForecastTitle, (a) =>
      t.consumptionBasis.replace("{days}", a.history_days) +
      (a.heat_pump_days ? t.heatPumpBasis.replace("{days}", a.heat_pump_days) : "")
    );
    const pv = block("pv_forecast_accuracy", t.pvForecastTitle, (a) =>
      t.pvBasis.replace("{days}", a.recorded_days)
    );
    this._setSection(
      "accuracy",
      consumption || pv
        ? `<h2>${t.forecastAccuracy}</h2><span class="hint">${t.forecastAccuracyHint}</span><div class="accuracy">${consumption}${pv}</div>`
        : ""
    );
  }

  /**
   * Operating mode and problems in one tile: problems first (the most
   * important one, "+n" for further ones), otherwise the operating mode.
   */
  _statusTile() {
    const t = this._t;
    const problems = [];
    if (this._state("control_status")?.state === "grid_stale") problems.push(t.gridStale);
    for (const battery of this._config.batteries || []) {
      if (this._state("communication_paused", battery.device_id)?.state === "on") continue;
      if (this._state("battery_soc", battery.device_id)?.state === "unavailable") {
        problems.push(`${battery.name}: ${t.unreadable}`);
      } else if (this._state("not_responding", battery.device_id)?.state === "on") {
        problems.push(`${battery.name}: ${t.notResponding}`);
      }
    }
    for (const key of this._capProblems()) problems.push(t.capProblems[key]);
    const mode = this._state("operating_mode");
    const value = problems.length
      ? `<span class="value problem-value"><ha-icon icon="mdi:alert-circle"></ha-icon>${escapeHtml(problems[0])}${
          problems.length > 1 ? ` (+${problems.length - 1})` : ""
        }</span>`
      : `<span class="value">${escapeHtml(mode ? this._format(mode) : "–")}</span>`;
    const moreInfo = mode ? ` data-more-info="${mode.entity_id}"` : "";
    return `<div class="tile${problems.length ? " wide" : ""}"${moreInfo}><span class="label">${t.status}</span>${value}</div>`;
  }

  /** Sensor of the feed-in cap while it is switched on, otherwise null. */
  _capState() {
    if (this._state("feed_in_cap")?.state !== "on") return null;
    return this._state("feed_in_cap_energy") || null;
  }

  _capProblems() {
    const a = this._capState()?.attributes || {};
    return [...(a.problems || []), ...(a.limit_exceeded ? ["limit_exceeded"] : [])];
  }

  /** Time zone of the times shown, as chosen in the user profile of Home
   * Assistant (server or browser; undefined: the browser's). */
  _displayZone() {
    return this._hass?.locale?.time_zone === "server" ? this._hass?.config?.time_zone : undefined;
  }

  /** Date (YYYY-MM-DD) and hour of day (with the minutes as a fraction) of a
   * moment in the time zone of Home Assistant: the plans, the chart axes and
   * the days of the backend count in it, whatever the browser's is. */
  _serverParts(moment) {
    const zone = this._hass?.config?.time_zone;
    if (this._serverFormat?.zone !== zone) {
      this._serverFormat = {
        zone,
        format: new Intl.DateTimeFormat("en-CA", {
          timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
        }),
      };
    }
    const parts = Object.fromEntries(this._serverFormat.format.formatToParts(moment).map((part) => [part.type, part.value]));
    return { date: `${parts.year}-${parts.month}-${parts.day}`, hour: Number(parts.hour) + Number(parts.minute) / 60 };
  }

  /** Date (YYYY-MM-DD) of today or tomorrow in the time zone of Home Assistant. */
  _serverDate(day) {
    const today = this._serverParts(new Date()).date;
    if (day !== "tomorrow") return today;
    const [year, month, date] = today.split("-").map(Number);
    return new Date(Date.UTC(year, month - 1, date + 1)).toISOString().slice(0, 10);
  }

  /** Hour on the axis of the day chart (``day``: "today" or "tomorrow") of
   * an ISO timestamp: hours from that day's midnight on its wall clock. */
  _chartHour(iso, day = this._chartDay) {
    const { date, hour } = this._serverParts(new Date(iso));
    const days = (Date.parse(date) - Date.parse(this._serverDate(day))) / 86400000;
    return hour + 24 * days;
  }

  /** Clock text of an hour on a chart axis (wall clock of the plan's day). */
  _axisClock(hour) {
    return new Date(Date.UTC(2000, 0, 1) + hour * 3600000).toLocaleTimeString(this._hass?.locale?.language, {
      hour: "2-digit", minute: "2-digit", timeZone: "UTC",
    });
  }

  /** Time of day of an ISO timestamp. */
  _time(iso) {
    if (!iso) return "–";
    return new Date(iso).toLocaleTimeString(this._hass?.locale?.language, {
      hour: "2-digit", minute: "2-digit", timeZone: this._displayZone(),
    });
  }

  /** Time of an ISO timestamp; with the weekday when it is not today. */
  _clock(iso) {
    if (!iso) return "–";
    const date = new Date(iso);
    const time = this._time(iso);
    const zone = this._displayZone();
    const day = (moment) => moment.toLocaleDateString("en-CA", { timeZone: zone });
    if (day(date) === day(new Date())) return time;
    return `${date.toLocaleDateString(this._hass?.locale?.language, { weekday: "short", timeZone: zone })} ${time}`;
  }

  /** Overview tile of the feed-in cap: energy to absorb and export before the peak. */
  _capTile() {
    const t = this._t;
    const energy = this._capState();
    if (!energy) return "";
    const a = energy.attributes || {};
    let label = t.feedInCap;
    let value;
    if (!a.peak_start) {
      value = t.capNoPeak.replace("{limit}", this._watts(a.limit_w));
    } else {
      label += ` ${this._clock(a.peak_start)}–${this._time(a.peak_end)}`;
      const parts = [t.capAbsorb.replace("{absorb}", this._kwh((this._number(energy) || 0) * 1000))];
      if (a.export_needed_kwh >= 0.05) {
        parts.push(
          t.capExport
            .replace("{export}", this._kwh(a.export_needed_kwh * 1000))
            .replace("{time}", this._clock(a.export_until))
        );
      }
      value = parts.join(" · ");
    }
    return `<div class="tile wide" data-more-info="${energy.entity_id}"><span class="label">${escapeHtml(label)}</span>
      <span class="value">${escapeHtml(value)}</span></div>`;
  }

  /** Peak power of the month with a power price: what counts, its extra cost and the running interval. */
  _peakTile() {
    const s = this._state("power_peak");
    const billed = this._number(s);
    if (!s || billed === null) return "";
    const t = this._t;
    const a = s.attributes || {};
    const language = this._hass?.locale?.language || "en";
    const kw = (value) => new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(value);
    const money = new Intl.NumberFormat(language, { style: "currency", currency: this._currency() });
    const day = (iso) => new Date(iso).toLocaleDateString(language, { day: "numeric", month: "numeric", timeZone: this._displayZone() });
    const running =
      a.interval_counted === false
        ? t.peakNotCounted
        : (a.interval_min === 60 ? t.peakHour : t.peakQuarter).replace("{mean}", kw(a.interval_mean_kw ?? 0));
    // Free up to the peak itself unless the minimum or rounding up raise it: then it says nothing new
    // (the free power is searched in steps, so it may lie a few W beside the peak).
    const free = kw(a.free_kw ?? billed);
    const beyondPeak = Math.abs((a.free_kw ?? billed) - (a.measured_kw ?? 0)) > 0.011;
    // The plan for an import above the peak: named as running only in a period it acts in,
    // otherwise with the time it starts (it looks up to 36 hours ahead).
    const raisedNow = a.raised_from && new Date(a.raised_from).getTime() <= Date.now();
    const raisedDay = a.raised_from && day(a.raised_from) !== day(new Date().toISOString()) ? `${day(a.raised_from)} ` : "";
    const raisedLine =
      a.raised_limit_kw === null || a.raised_limit_kw === undefined || !a.raised_from
        ? null
        : (raisedNow ? t.peakRaised : t.peakRaisedPlanned)
            .replace("{kw}", kw(a.raised_limit_kw))
            .replace("{gain}", money.format(a.raised_gain ?? 0))
            .replace("{time}", `${raisedDay}${this._time(a.raised_from)}`);
    const lines = [
      a.peak_start && a.measured_kw > (a.min_kw ?? 0)
        ? t.peakHighest.replace("{kw}", kw(a.measured_kw)).replace("{time}", `${day(a.peak_start)} ${this._time(a.peak_start)}`)
        : t.peakMinimum,
      beyondPeak ? t.peakFree.replace("{kw}", free) : null,
      t.peakCost.replace("{extra}", money.format(a.extra_cost ?? 0)).replace("{cost}", money.format(a.cost ?? 0)),
      running,
      raisedLine,
    ];
    const hint = t.tileHints.power_peak;
    const info = `<button class="info" data-action="toggle-hint" data-key="power_peak" title="${escapeHtml(hintPlain(hint))}" aria-label="${escapeHtml(hintPlain(hint))}"><ha-icon icon="mdi:information-outline"></ha-icon></button>`;
    const open = this._openHints.has("power_peak") ? `<span class="setting-hint">${hintHtml(hint)}</span>` : "";
    return `<div class="tile" data-more-info="${s.entity_id}"><span class="label">${escapeHtml(this._name(s))}${info}</span>
      <span class="value">${escapeHtml(kw(billed))} kW</span>${lines.filter((line) => line !== null).map((line) => `<span class="sub">${escapeHtml(line)}</span>`).join("")}${open}</div>`;
  }

  /** Batteries not full for longer than FULL_CHARGE_NOTE_DAYS (a note, not a problem). */
  _fullChargeNotes() {
    const t = this._t;
    return (this._config.batteries || [])
      .map((battery) => {
        const moment = new Date(this._state("last_full_charge", battery.device_id)?.state ?? "");
        if (Number.isNaN(moment.getTime())) return "";
        const days = Math.floor((Date.now() - moment.getTime()) / 86400000);
        if (days <= FULL_CHARGE_NOTE_DAYS) return "";
        const text = t.fullChargeOverdueText.replace("{name}", battery.name).replace("{days}", days);
        return `<div class="info-box"><ha-icon icon="mdi:battery-alert-variant-outline"></ha-icon><span><b>${escapeHtml(t.fullChargeOverdue)}</b> – ${escapeHtml(text)}</span></div>`;
      })
      .join("");
  }

  /** Problem notes of the feed-in cap for the overview (and the buffer note). */
  _capNotes() {
    const t = this._t;
    const a = this._capState()?.attributes || {};
    // Batteries left out of the planning explain a lack of room.
    const missing = (a.missing_batteries || []).length
      ? ` ${t.capMissing.replace(
          "{batteries}",
          a.missing_batteries.map((b) => `${b.name} (${t.batteryMissing[b.reason] || b.reason})`).join(", ")
        )}`
      : "";
    const problems = this._capProblems()
      .map((key) => {
        const text = t.capProblemTexts[key]
          .replace("{space}", this._kwh((a.required_space_kwh || 0) * 1000))
          .replace("{export}", this._kwh((a.export_needed_kwh || 0) * 1000))
          .replace("{curtailed}", this._kwh((a.curtailed_kwh || 0) * 1000));
        return `<div class="problem"><ha-icon icon="mdi:alert-circle"></ha-icon><span><b>${escapeHtml(t.capProblems[key])}</b> – ${escapeHtml(text + (key === "limit_exceeded" ? "" : missing))}</span></div>`;
      })
      .join("");
    const note = a.buffer_short
      ? `<div class="info-box"><ha-icon icon="mdi:information-outline"></ha-icon><span><b>${escapeHtml(t.capBufferShort)}</b> – ${escapeHtml(t.capBufferShortText + missing)}</span></div>`
      : "";
    const takeover = (a.takeover_kwh || 0) > 0.1 && !this._capProblems().length
      ? `<div class="info-box"><ha-icon icon="mdi:information-outline"></ha-icon><span><b>${escapeHtml(t.capTakeover)}</b> – ${escapeHtml(
          t.capTakeoverText
            .replace("{energy}", this._kwh(a.takeover_kwh * 1000))
            .replace("{consumers}", (a.takeover_consumers || []).join(", "))
        )}</span></div>`
      : "";
    return problems + note + takeover;
  }

  /** Limit and buffer in use below the feed-in cap settings. */
  _capNote() {
    const t = this._t;
    const energy = this._state("feed_in_cap_energy");
    if (!energy) return "";
    const a = energy.attributes || {};
    const pct = a.buffer_pct ?? this._number(this._state("feed_in_cap_buffer"));
    const buffer = pct === null || pct === undefined ? "–" : `${pct > 0 ? "+" : ""}${this._percent(pct)}`;
    let source = "";
    if (a.buffer_source === "auto") source = t.capBufferAuto.replace("{days}", a.buffer_days);
    else if (this._state("feed_in_cap_auto_buffer")?.state === "on") source = t.capBufferWaiting.replace("{days}", a.buffer_days ?? 0);
    const text = t.capNote
      .replace("{limit}", this._watts(a.limit_w))
      .replace("{buffer}", buffer)
      .replace("{source}", source)
      .replace("{min}", this._kwh((a.min_buffer_kwh ?? 0) * 1000));
    return `<p class="setting-note"><ha-icon icon="mdi:information-outline"></ha-icon>${escapeHtml(text)}</p>`;
  }

  /** Value of an overview tile; the feed-in limit explains why it has none. */
  _tileValue(stateObj) {
    const stored = this._storedOf(stateObj);
    if (stored) return stored;
    const reason = stateObj.attributes?.reason;
    const noLimit = this._t.feedInLimitReasons;
    if (this._number(stateObj) === null && reason && noLimit[reason] && this._entityId("feed_in_limit") === stateObj.entity_id) {
      return noLimit[reason];
    }
    return this._format(stateObj);
  }

  /** ⋮ menu of a battery card: enable, pause communication, cell balancing, details. */
  _batteryMenu(battery) {
    const t = this._t;
    const s = (key) => this._state(key, battery.device_id);
    const open = this._openMenu === battery.device_id;
    const button = `<button class="menu-button" data-action="battery-menu" data-device="${battery.device_id}" aria-label="${t.menu}" aria-expanded="${open}"><ha-icon icon="mdi:dots-vertical"></ha-icon></button>`;
    if (!open) return `<div class="menu-wrap">${button}</div>`;
    const name = escapeHtml(battery.name);
    const item = (action, label, attrs = "") => `<button class="menu-item" data-action="${action}"${attrs}>${label}</button>`;
    const items = [];
    const enabled = s("battery_enabled");
    if (enabled) {
      items.push(
        enabled.state === "off"
          ? item("menu-enable", t.enableBattery, ` data-entity="${enabled.entity_id}"`)
          : item("menu-disable", t.disableBattery, ` data-entity="${enabled.entity_id}" data-name="${name}"`)
      );
    }
    const pause = s("communication_paused");
    if (pause) {
      items.push(
        pause.state === "on"
          ? item("menu-resume", t.resumeCommunication, ` data-entity="${pause.entity_id}"`)
          : item("menu-pause", t.pauseCommunication, ` data-entity="${pause.entity_id}" data-name="${name}"`)
      );
      if (pause.state === "on") items.push(item("menu-extend", this._extendLabel(), ` data-entity="${pause.entity_id}"`));
    }
    const balancing = s("cell_balancing");
    if (balancing) {
      const blocked = this._balancingBlocked(battery.device_id);
      items.push(
        balancing.state === "on"
          ? item("balancing-off", t.cancelBalancing, ` data-entity="${balancing.entity_id}"`)
          : item("balancing-on", t.startBalancing, ` data-entity="${balancing.entity_id}" data-name="${name}" data-delta="${escapeHtml(s("top_cell_delta")?.state ?? "")}"${blocked ? ` disabled title="${escapeHtml(blocked)}"` : ""}`)
      );
    }
    const selfTest = s("self_test");
    if (selfTest) {
      const blocked = this._selfTestBlocked(battery.device_id);
      const power = this._selfTestPower(battery.device_id);
      items.push(
        selfTest.state === "on"
          ? item("self-test-off", t.selfTestCancel, ` data-entity="${selfTest.entity_id}"`)
          : item("self-test-on", t.selfTestStart, ` data-entity="${selfTest.entity_id}" data-name="${name}" data-power="${escapeHtml(power)}"${blocked ? ` disabled title="${escapeHtml(blocked)}"` : ""}`)
      );
    }
    const probe = this._entityId("probe_response", battery.device_id);
    if (probe) items.push(item("menu-probe", t.probeResponse, ` data-entity="${probe}"`));
    items.push(item("menu-details", t.details, ` data-device="${battery.device_id}"`));
    items.push(item("menu-device", t.deviceView, ` data-device="${battery.device_id}"`));
    return `<div class="menu-wrap">${button}<div class="menu" role="menu">${items.join("")}</div></div>`;
  }

  /** Items of the menu of a consumer, on its card and on its flow box. */
  _consumerMenuItems(c) {
    const t = this._t;
    const s = (key) => this._state(key, c.device_id);
    const name = escapeHtml(c.name);
    const item = (action, label, attrs = "") => `<button class="menu-item" data-action="${action}"${attrs}>${escapeHtml(label)}</button>`;
    const items = [];
    const control = s("consumer_control");
    // A heat pump: its switch controls only the hot water and stays in that section.
    if (control && !this._hotWater(c)) {
      items.push(
        control.state === "off"
          ? item("menu-control-on", t.enableControl, ` data-entity="${control.entity_id}"`)
          : item("menu-control-off", t.disableControl, ` data-entity="${control.entity_id}"`)
      );
    }
    const chargeNow = s("charge_now");
    if (chargeNow) {
      const soc = s("charge_now_soc");
      const blocked = control?.state === "off" ? ` disabled title="${escapeHtml(t.chargeNowNeedsControl)}"` : "";
      items.push(
        chargeNow.state === "on"
          ? item("charge-now-off", t.chargeNowStop, ` data-entity="${chargeNow.entity_id}"`)
          : item("charge-now-on", t.chargeNowStart, ` data-entity="${chargeNow.entity_id}" data-soc="${soc?.entity_id ?? ""}" data-name="${name}"${blocked}`)
      );
    }
    const relearn = this._entityId("relearn_phase", c.device_id);
    if (relearn && s("phase")) items.push(item("relearn-phase", t.relearnPhaseMenu, ` data-entity="${relearn}" data-name="${name}"`));
    items.push(item("menu-details", t.details, ` data-device="${c.device_id}"`));
    items.push(item("menu-history", t.history, ` data-entity="${c.power_entity}"`));
    items.push(item("menu-device", t.deviceView, ` data-device="${c.device_id}"`));
    return items.join("");
  }

  _consumerMenu(c) {
    const open = this._openMenu === c.device_id;
    const button = `<button class="menu-button" data-action="battery-menu" data-device="${c.device_id}" aria-label="${this._t.menu}" aria-expanded="${open}"><ha-icon icon="mdi:dots-vertical"></ha-icon></button>`;
    return `<div class="menu-wrap">${button}${open ? `<div class="menu" role="menu">${this._consumerMenuItems(c)}</div>` : ""}</div>`;
  }

  /** Charge now; with the car's state of charge first asks up to which one. */
  _startChargeNow(entityId, socEntityId, name) {
    const t = this._t;
    const start = () => this._call("switch", "turn_on", { entity_id: entityId });
    const soc = socEntityId ? this._hass.states[socEntityId] : null;
    if (!soc) {
      start();
      return;
    }
    const a = soc.attributes;
    const field = `<div class="setting"><span>${escapeHtml(t.chargeNowUntil)}</span><span class="number">
      <input type="number" id="charge-now-soc" aria-label="${escapeHtml(t.chargeNowUntil)}" value="${escapeHtml(String(Math.round(this._number(soc) ?? a.max)))}"
        min="${a.min}" max="${a.max}" step="${a.step}"><span class="unit">${escapeHtml(a.unit_of_measurement || "")}</span></span></div>`;
    this._confirm(
      t.chargeNowTitle.replace("{name}", name),
      t.chargeNowText,
      t.chargeNowStart,
      async () => {
        const value = parseFloat(this.shadowRoot.getElementById("charge-now-soc")?.value);
        if (Number.isFinite(value)) {
          const set = await this._call("number", "set_value", {
            entity_id: socEntityId,
            value: Math.min(a.max, Math.max(a.min, value)),
          });
          if (!set) return;
        }
        start();
      },
      false,
      field
    );
  }

  /** Why a cell balancing run cannot be started right now (null if it can). */
  _balancingBlocked(deviceId) {
    const t = this._t;
    if (this._state("battery_enabled", deviceId)?.state === "off") return t.balancingNeedsEnabled;
    if (this._state("communication_paused", deviceId)?.state === "on") return t.balancingNeedsCommunication;
    if (this._state("operating_mode")?.state !== "active") return t.balancingNeedsActive;
    if (this._state("self_test", deviceId)?.state === "on") return t.balancingNeedsNoSelfTest;
    return null;
  }

  /** Why a self-test cannot be started right now (null if it can). */
  _selfTestBlocked(deviceId) {
    const t = this._t;
    if (this._state("battery_enabled", deviceId)?.state === "off") return t.selfTestNeedsEnabled;
    if (this._state("communication_paused", deviceId)?.state === "on") return t.selfTestNeedsCommunication;
    if (this._state("operating_mode")?.state !== "active") return t.selfTestNeedsActive;
    if (this._state("cell_balancing", deviceId)?.state === "on") return t.selfTestNeedsNoBalancing;
    const other = (this._config.batteries || []).some(
      (b) => b.device_id !== deviceId && this._state("self_test_result", b.device_id)?.state === "running"
    );
    return other ? t.selfTestOtherRunning : null;
  }

  /** Power of the test steps (see self_test.self_test_power_w). */
  _selfTestPower(deviceId) {
    const power = this._config.batteries?.find((b) => b.device_id === deviceId)?.test_power_w;
    return power ? this._watts(Math.round(power)) : "–";
  }

  /** Enabled items of an open menu (the menus of the flow boxes share one place). */
  _menuItems(deviceId) {
    const toggle = this.shadowRoot.querySelector(`[data-action='battery-menu'][data-device="${deviceId}"]`);
    const wrap = deviceId.startsWith(FLOW_MENU_PREFIX) ? this._flowRoot?.querySelector(".flow-menu") : toggle?.closest(".menu-wrap");
    return [...(wrap?.querySelectorAll(".menu-item:not([disabled])") || [])];
  }

  /** Keyboard in the ⋮ menu: arrows move, Escape closes it and returns to its button. */
  /** Empties the search field of the settings tab; ``render`` false when the caller draws anyway. */
  _clearSettingsSearch(render = true) {
    this._settingsSearch = "";
    const field = this.shadowRoot.querySelector("[data-action='settings-search']");
    if (field) field.value = "";
    if (render) {
      this._render();
      field?.focus();
    }
  }

  /** Typing in the search field of the settings tab shows the hits right away. */
  _onInput(event) {
    if (event.target.dataset?.action !== "settings-search") return;
    this._settingsSearch = event.target.value;
    this._render();
  }

  _onMenuKey(event) {
    if (event.key === "Escape" && event.target.dataset?.action === "settings-search") {
      event.preventDefault();
      this._clearSettingsSearch();
      return;
    }
    // A flow box with a menu is no button element.
    if ((event.key === "Enter" || event.key === " ") && event.target.matches?.(".fbox[data-action='battery-menu']")) {
      event.preventDefault();
      event.target.click();
      return;
    }
    const deviceId = this._openMenu;
    if (!deviceId) return;
    if (event.key === "Escape") {
      event.preventDefault();
      this._openMenu = null;
      this._render();
      this.shadowRoot.querySelector(`[data-action='battery-menu'][data-device="${deviceId}"]`)?.focus();
      return;
    }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    const items = this._menuItems(deviceId);
    if (!items.length) return;
    event.preventDefault();
    const index = items.indexOf(this.shadowRoot.activeElement);
    const step = event.key === "ArrowDown" ? 1 : -1;
    items[(index + step + items.length) % items.length].focus();
  }

  /** Handles the ⋮ menu; returns true if the click was consumed. */
  _onMenuClick(event) {
    const t = this._t;
    const toggle = event.target.closest("[data-action='battery-menu']");
    if (toggle) {
      this._openMenu = this._openMenu === toggle.dataset.device ? null : toggle.dataset.device;
      this._render();
      // The card is drawn anew: move the focus into the opened menu.
      if (this._openMenu) this._menuItems(this._openMenu)[0]?.focus();
      return true;
    }
    const item = event.target.closest(
      ".menu-item, [data-action='menu-resume'], [data-action='menu-extend'], [data-action='self-test-off'], [data-action='menu-details']"
    );
    const wasOpen = this._openMenu;
    if (wasOpen && !event.target.closest(".menu-wrap")) {
      this._openMenu = null;
      this._render();
    }
    if (!item) return false;
    this._openMenu = null;
    const entityId = item.dataset.entity;
    switch (item.dataset.action) {
      case "menu-enable":
        this._call("switch", "turn_on", { entity_id: entityId });
        break;
      case "menu-disable":
        this._confirm(
          t.disableBatteryTitle.replace("{name}", item.dataset.name),
          t.disableBatteryText,
          t.disableBatteryConfirm,
          () => this._call("switch", "turn_off", { entity_id: entityId })
        );
        break;
      case "menu-pause":
        this._confirm(
          t.pauseTitle.replace("{name}", item.dataset.name),
          t.pauseText.replace("{min}", this._number(this._state("communication_pause")) ?? 20),
          t.pauseConfirm,
          () => this._call("switch", "turn_on", { entity_id: entityId }),
          false
        );
        break;
      case "menu-resume":
        this._call("switch", "turn_off", { entity_id: entityId });
        break;
      case "menu-probe":
        this._call("button", "press", { entity_id: entityId });
        break;
      case "self-test-on":
        this._confirm(
          t.selfTestTitle.replace("{name}", item.dataset.name),
          t.selfTestText.replaceAll("{power}", item.dataset.power),
          t.selfTestConfirm,
          () => this._call("switch", "turn_on", { entity_id: entityId }),
          false
        );
        break;
      case "self-test-off":
        this._call("switch", "turn_off", { entity_id: entityId });
        break;
      case "menu-extend":
        // Switching the pause on again extends it.
        this._call("switch", "turn_on", { entity_id: entityId });
        break;
      case "hub-bad-weather-on":
        this._confirm(t.badWeatherTitle, t.badWeatherText, t.badWeatherConfirm, () =>
          this._call("switch", "turn_on", { entity_id: entityId })
        , false);
        break;
      case "hub-bad-weather-off":
        this._call("switch", "turn_off", { entity_id: entityId });
        break;
      case "hub-details":
        this._detailsDevice = "control";
        this._renderDetails();
        this.shadowRoot.getElementById("details").showModal();
        break;
      case "menu-history":
        this._moreInfo(entityId);
        break;
      case "menu-control-on":
        this._call("switch", "turn_on", { entity_id: entityId });
        break;
      case "menu-control-off":
      case "charge-now-off":
        this._call("switch", "turn_off", { entity_id: entityId });
        break;
      case "charge-now-on":
        this._startChargeNow(entityId, item.dataset.soc, item.dataset.name);
        break;
      case "menu-details":
        this._detailsDevice = item.dataset.device;
        // From the note on a battery card: what it points to is the test result.
        this._selfTestOpen = !item.classList.contains("menu-item");
        this._renderDetails();
        this.shadowRoot.getElementById("details").showModal();
        break;
      case "menu-device":
        // Navigation inside the Home Assistant frontend without a reload.
        history.pushState(null, "", `/config/devices/device/${item.dataset.device}`);
        window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
        return true;
      default:
        // balancing-on / balancing-off: handled by the caller.
        this._render();
        return false;
    }
    this._render();
    return true;
  }

  /** Details dialog of a battery: firmware, device data, counters. */
  _renderDetails() {
    const deviceId = this._detailsDevice;
    const dialog = this.shadowRoot?.getElementById("details");
    if (!deviceId || !dialog) return;
    if (deviceId === "control") {
      this._renderControlDetails();
      return;
    }
    const consumer = (this._config.consumers || []).find((c) => c.device_id === deviceId);
    if (consumer) {
      this._renderConsumerDetails(consumer);
      return;
    }
    const t = this._t;
    const battery = (this._config.batteries || []).find((b) => b.device_id === deviceId);
    const s = (key) => this._state(key, deviceId);
    const firmware = s("firmware");
    const info = firmware?.attributes || {};
    const device = this._hass.devices?.[deviceId];
    const stored = s("stored_energy");
    const response = this._state("battery_response_time");
    const seconds = (v) =>
      `${new Intl.NumberFormat(this._hass.locale?.language || "en", { maximumFractionDigits: 1, minimumFractionDigits: 1 }).format(v)} s`;
    const ownResponse = response?.attributes?.per_battery?.[battery?.id];
    const joint = this._number(response);
    const rows = [
      [t.model, device?.model],
      [t.deviceName, info.device_name],
      [t.emsVersion, info.ems_version, firmware?.entity_id],
      [t.vmsVersion, info.vms_version, firmware?.entity_id],
      [t.bmsVersion, info.bms_version, firmware?.entity_id],
      [t.commFirmware, info.comm_module_firmware, firmware?.entity_id],
      [t.macAddress, info.mac_address],
      [
        t.capacity,
        stored?.attributes?.capacity_kwh !== undefined
          ? `${new Intl.NumberFormat(this._hass.locale?.language || "en", { maximumFractionDigits: 2 }).format(stored.attributes.capacity_kwh)} kWh`
          : undefined,
        stored?.entity_id,
      ],
      [t.cycles, s("cycle_count") && this._format(s("cycle_count")), s("cycle_count")?.entity_id],
      [
        t.wearCost,
        s("wear_cost") && `${this._format(s("wear_cost"))}${s("wear_cost").attributes.estimated ? ` (${t.wearEstimated})` : ""}`,
        s("wear_cost")?.entity_id,
      ],
      [t.totalCharged, s("total_charging_energy") && this._format(s("total_charging_energy")), s("total_charging_energy")?.entity_id],
      [t.totalDischarged, s("total_discharging_energy") && this._format(s("total_discharging_energy")), s("total_discharging_energy")?.entity_id],
      [t.lastFullCharge, this._moment(s("last_full_charge")?.state), s("last_full_charge")?.entity_id],
      [`${t.cellDelta}<span class="sub">${t.cellDeltaHint}</span>`, s("cell_delta") && this._format(s("cell_delta")), s("cell_delta")?.entity_id],
      [t.topDeltaMeasured, this._moment(s("top_cell_delta")?.attributes?.measured_at), s("top_cell_delta")?.entity_id],
      [
        t.responseTime,
        ownResponse !== undefined
          ? seconds(ownResponse)
          : joint !== null
            ? t.responseNotLearned.replace("{value}", seconds(joint))
            : undefined,
        response?.entity_id,
      ],
      [t.deadTime, this._deadTimeText(response?.attributes?.probes?.[battery?.id], seconds), response?.entity_id],
    ].filter(([, value]) => value !== undefined && value !== null && value !== "");
    this.shadowRoot.getElementById("details-title").textContent = `${t.details}: ${battery?.name ?? ""}`;
    this.shadowRoot.getElementById("details-close").textContent = t.close;
    // Estimated wear costs: where to enter the real values.
    const wearHint = s("wear_cost")?.attributes?.estimated ? `<dd class="muted dl-note">${escapeHtml(t.wearHint)}</dd>` : "";
    this._setSection(
      "details-body",
      (rows.length
        ? rows.map(([label, value, entityId]) => this._row(label, escapeHtml(String(value)), entityId)).join("") + wearHint
        : `<dd class="muted">${t.noDetails}</dd>`) +
        this._phaseRow(deviceId, battery?.name) +
        this._selfTestDetails(s("self_test_result"))
    );
  }

  /** Details dialog of a consumer: what its card leaves out. */
  _renderConsumerDetails(c) {
    const t = this._t;
    const s = (key) => this._state(key, c.device_id);
    const planned = s("planned_power");
    const attrs = planned?.attributes || {};
    const control = s("consumer_control");
    const off = control?.state === "off";
    const hotWater = this._hotWater(c);
    const targetType = s("target_type")?.state;
    const source = s("target_source")?.state;
    const targeted = c.controllable && !off && targetType && targetType !== "none";
    const planText = targeted ? this._planText(attrs, source) : "";
    const support = s("battery_support");
    const seconds = (v) =>
      v === null || v === undefined
        ? "–"
        : `${new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 1 }).format(v)} s`;
    const rows = [
      planned ? this._row(t.planned, escapeHtml(this._plannedText(planned, off)), planned.entity_id) : "",
      this._phaseRow(c.device_id, c.name),
      c.controllable ? this._row(t.consumerResponseTime, `${seconds(attrs.response_on_s)} / ${seconds(attrs.response_off_s)}`, planned?.entity_id) : "",
      c.controllable ? this._row(t.gridResponseTime, `${seconds(attrs.grid_response_on_s)} / ${seconds(attrs.grid_response_off_s)}`, planned?.entity_id) : "",
      targeted ? this._row(this._targetWaitsForTomorrow(attrs) ? (hotWater ? t.hotWaterTargetProgressTomorrow : t.targetProgressTomorrow) : hotWater ? t.hotWaterTargetProgress : t.targetProgress, escapeHtml(this._targetText(attrs, source)), planned?.entity_id) : "",
      planText ? this._row(hotWater ? t.hotWaterTargetPlan : t.targetPlan, escapeHtml(planText), planned?.entity_id) : "",
      support ? this._row(t.batterySupport, escapeHtml(this._supportText(support)), support.entity_id) : "",
    ].join("");
    this.shadowRoot.getElementById("details-title").textContent = `${t.details}: ${c.name}`;
    this.shadowRoot.getElementById("details-close").textContent = t.close;
    this._setSection("details-body", rows || `<dd class="muted">${t.noDetails}</dd>`);
  }

  /** Dead time of the battery's last probe step (see response_probe). */
  _deadTimeText(probe, seconds) {
    const t = this._t;
    if (probe?.running) return t.deadTimeRunning;
    const parts = [];
    if (probe?.dead_time_s !== undefined && probe?.dead_time_s !== null) {
      parts.push(t.deadTimeValue.replace("{value}", seconds(probe.dead_time_s)).replace("{when}", this._moment(probe.at * 1000) ?? ""));
    }
    if (probe?.failed) parts.push(t.deadTimeFailed[probe.failed] ?? t.deadTimeFailed.other);
    return parts.length ? parts.join(", ") : t.deadTimeNotMeasured;
  }

  /** Result of the last self-test with an explanation per check. */
  _selfTestDetails(stateObj) {
    const t = this._t;
    const a = stateObj?.attributes;
    if (!a?.finished_at || !a.checks) return "";
    const result = t.selfTestResults[stateObj.state] ?? stateObj.state;
    const head = this._row(t.selfTestLast, escapeHtml(`${this._moment(a.finished_at)} · ${result}`), stateObj.entity_id);
    const lines = a.checks
      .map((check) => {
        const outcome = t.selfTestOutcomes[check.outcome] || check.outcome;
        const text = this._selfTestExplain(check);
        return `<li class="self-test-${escapeHtml(check.outcome)}"><b>${escapeHtml(t.selfTestChecks[check.key] || check.key)}: ${escapeHtml(outcome)}</b>${
          text ? `<br>${escapeHtml(text)}` : ""
        }</li>`;
      })
      .join("");
    const open = this._selfTestOpen;
    const toggle = lines
      ? `<button class="link card-toggle self-test-toggle" data-action="toggle-self-test" aria-expanded="${open}">
          <ha-icon icon="${open ? "mdi:chevron-up" : "mdi:chevron-down"}"></ha-icon>${open ? t.selfTestHide : t.selfTestShow}</button>`
      : "";
    return `<h3 class="card-subheading self-test-heading">${t.selfTestSection}</h3>${head}${toggle}${open && lines ? `<ul class="self-test-checks">${lines}</ul>` : ""}`;
  }

  /** Explanation of one self-test check with its measured values. */
  _selfTestExplain(check) {
    const texts = this._t.selfTestExplain;
    const language = this._hass?.locale?.language || "en";
    const number = (v, digits = 1) => new Intl.NumberFormat(language, { maximumFractionDigits: digits }).format(v);
    const watts = (v) => (v === null || v === undefined ? "–" : this._watts(Math.abs(v)));
    const signed = (v) => (v === null || v === undefined ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${this._watts(Math.abs(v))}`);
    const seconds = (v) => (v === null || v === undefined ? "–" : `${number(v)} s`);
    const percent = (v) => (v === null || v === undefined ? "–" : `${number(v)} %`);
    const fill = (key) =>
      (texts[key] || "")
        .replace("{meter}", signed(check.meter_w))
        .replace("{expected}", signed(check.expected_w))
        .replace("{spread}", watts(check.spread_w))
        .replace("{factor}", check.factor ?? check.ratio ?? "–")
        .replace("{charge}", seconds(check.charge_s))
        .replace("{discharge}", seconds(check.discharge_s))
        .replace("{min}", percent(check.min_pct))
        .replace("{max}", percent(check.max_pct))
        .replace("{jump}", check.jump_pct ?? "–")
        .replace("{change}", signed(check.change_w))
        .replace("{step}", signed(check.step_w))
        .replace("{from}", percent(check.from_pct))
        .replace("{to}", percent(check.to_pct))
        .replace("{target}", percent(check.target_pct));
    const outcome = check.outcome;
    if (check.key.startsWith("effect_")) {
      if (outcome === "ok") return fill("effect_ok");
      if (outcome === "unclear") {
        // A small step: the battery was nearly full (charge) or empty (discharge).
        return fill(check.reason === "small" ? `effect_unclear_${check.key.slice("effect_".length)}_small` : "effect_unclear");
      }
      return fill(`effect_${check.reason}`) + (check.aborted ? ` ${texts.effect_aborted}` : "");
    }
    if (check.key === "power_sign" || check.key === "power_scale") {
      if (outcome === "skipped" || outcome === "unclear") return check.key === "power_sign" ? fill(`power_${outcome}`) : "";
      return fill(`${check.key}_${outcome}`);
    }
    if (check.key === "response") return fill(`response_${outcome}`);
    if (check.key === "counters") {
      if (outcome === "ok") return fill("counters_ok");
      if (outcome === "skipped") return fill(check.reason === "resolution" ? "counters_resolution" : "counters_skipped");
      return fill(`counters_${check.reason}`);
    }
    if (check.key === "soc") return outcome === "ok" ? fill("soc_ok") : check.reason ? fill(`soc_${check.reason}`) : "";
    if (check.key === "soc_room") {
      if (outcome === "ok") return fill(`soc_room_ok_${check.direction}`);
      return outcome === "unclear" ? fill(`soc_room_not_reached_${check.direction}`) : "";
    }
    if (check.key === "release") return fill(`release_${check.reason ?? (outcome === "failed" ? "readback" : "ok")}`);
    return "";
  }

  /** Details dialog of the control: timing, smart meter (Modbus statistics), battery response. */
  _renderControlDetails() {
    const t = this._t;
    const language = this._hass.locale?.language || "en";
    const num = (value, digits) =>
      new Intl.NumberFormat(language, { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(value);
    const seconds = (value) => (value === null || value === undefined ? undefined : `${num(value, 1)} s`);
    const ms = (value) => (value === null || value === undefined ? "–" : `${num(value, 0)} ms`);
    const mode = (auto) => ` (${auto ? t.automatic : t.fixed})`;
    const status = this._state("control_status");
    const a = status?.attributes || {};
    const gain = this._state("control_gain_current");
    const meter = this._state("meter_interval");
    const modbus = meter?.attributes?.modbus;
    const response = this._state("battery_response_time");
    const perBattery = response?.attributes?.per_battery || {};
    const section = (title) => `<dt class="dl-section">${escapeHtml(title)}</dt>`;
    const rows = (list) =>
      list
        .filter(([, value]) => value !== undefined && value !== null && value !== "")
        .map(([label, value, entityId]) => this._row(escapeHtml(label), escapeHtml(String(value)), entityId))
        .join("");
    const control = rows([
      [t.controlStatus, status && this._format(status), status?.entity_id],
      [t.gainCurrent, gain && this._format(gain), gain?.entity_id],
      [t.gainSetting, a.gain_setting !== undefined ? num(a.gain_setting, 2) + mode(a.gain_auto) : undefined],
      [t.controlInterval, a.control_interval_s !== undefined ? seconds(a.control_interval_s) + mode(a.timing_auto) : undefined],
      [t.averageWindow, a.average_window_s !== undefined ? seconds(a.average_window_s) + mode(a.timing_auto) : undefined],
    ]);
    const meterRows = rows([
      [t.meterSource, meter?.attributes?.source === "modbus" ? "Modbus" : meter ? "Entity" : undefined, meter?.entity_id],
      [t.meterInterval, seconds(this._number(meter)), meter?.entity_id],
      ...(modbus
        ? [
            [t.meterAge, seconds(modbus.age_s)],
            [t.roundTrip, `${ms(modbus.round_trip_median_ms)} / ${ms(modbus.round_trip_p95_ms)} / ${ms(modbus.round_trip_max_ms)}`],
            [t.meterErrors, modbus.last_error ? `${modbus.errors} (${modbus.last_error})` : `${modbus.errors}`],
            [t.meterFallback, this._duration(modbus.fallback_today_s)],
          ]
        : []),
    ]);
    const batteryRows = rows([
      [t.allBatteries, seconds(this._number(response)) ?? t.notLearned, response?.entity_id],
      ...(this._config.batteries || []).map((battery) => [battery.name, seconds(perBattery[battery.id]) ?? t.notLearned]),
    ]);
    this.shadowRoot.getElementById("details-title").textContent = t.controlDetails;
    this.shadowRoot.getElementById("details-close").textContent = t.close;
    this._setSection(
      "details-body",
      section(t.sectionControl) + control + section(t.sectionMeter) + meterRows + section(t.sectionBatteries) + batteryRows
    );
  }

  /** "1 h 5 min" / "5 min" / "40 s" for a duration in seconds. */
  _duration(totalSeconds) {
    const s = Math.round(totalSeconds ?? 0);
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    return h ? (m ? `${h} h ${m} min` : `${h} h`) : m ? `${m} min` : `${s} s`;
  }

  /** Energy the storage of a consumer can still take, or how far the learning is. */
  _storageText(storage) {
    const t = this._t;
    const a = storage.attributes || {};
    if (a.until_cycling_kwh === null || a.until_cycling_kwh === undefined) {
      return t.storageLearning.replace("{runs}", `${a.runs ?? 0}`).replace("{marks}", `${a.cycling_marks ?? 0}`);
    }
    const cycling = this._kwh(a.until_cycling_kwh * 1000);
    if (a.full_temperature_c === null || a.full_temperature_c === undefined) {
      return t.storageUntilCycling.replace("{energy}", cycling);
    }
    return t.storageUntilFull.replace("{cycling}", cycling).replace("{full}", this._kwh(a.until_full_kwh * 1000));
  }

  /** "28.09.2026, 14:32 (vor 2 Tagen)" for an ISO time; undefined without a valid one. */
  _moment(iso) {
    const moment = iso ? new Date(iso) : null;
    if (!moment || Number.isNaN(moment.getTime())) return undefined;
    const language = this._hass?.locale?.language || "en";
    const absolute = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" }).format(moment);
    const seconds = (moment.getTime() - Date.now()) / 1000;
    const [value, unit] =
      Math.abs(seconds) < 3600
        ? [Math.round(seconds / 60), "minute"]
        : Math.abs(seconds) < 86400
          ? [Math.round(seconds / 3600), "hour"]
          : [Math.round(seconds / 86400), "day"];
    const relative = new Intl.RelativeTimeFormat(language, { numeric: "auto" }).format(value, unit);
    return `${absolute} (${relative})`;
  }

  /** A dt/dd pair; with an entity both open its more-info dialog on click. */
  /** Release of a consumer started by the user's automation, with its latest start. */
  _releaseRow(consumer) {
    const release = this._state("release", consumer.device_id);
    if (!release) return "";
    const hotWater = this._hass.entities?.[release.entity_id]?.translation_key === "hot_water_release";
    const t = this._t;
    const forced = this._state("forced", consumer.device_id)?.state === "on";
    let text = release.state !== "on" ? t.releaseOff : forced ? t.releaseForced : t.releaseOn;
    const latest = this._state("latest_start", consumer.device_id)?.state;
    if (latest && !["unknown", "unavailable"].includes(latest)) {
      text += ` · ${t.releaseLatest.replace("{time}", this._clock(latest))}`;
    }
    return this._row(hotWater ? t.hotWaterRelease : t.release, escapeHtml(text), release.entity_id);
  }

  /** Phase of a battery or consumer: "L2", "not learned yet", chosen by the user or another one measured lately. */
  _phaseText(stateObj) {
    if (!stateObj) return undefined;
    const t = this._t;
    const known = !["unknown", "unavailable"].includes(stateObj.state);
    let text = known ? this._format(stateObj) : t.phaseNotLearned;
    if (known && stateObj.attributes?.chosen) text += ` (${t.phaseChosen})`;
    const other = stateObj.attributes?.measured_now;
    if (other) {
      text += ` · ${t.phaseMeasuredNow.replace("{phase}", other === "three_phase" ? t.threePhases : other.toUpperCase())}`;
    }
    return text;
  }

  /** Row "Phase" of a battery or consumer with "Learn again" (only with the smart meter's power per phase). */
  _phaseRow(deviceId, name) {
    const phase = this._state("phase", deviceId);
    if (!phase) return "";
    const button = this._entityId("relearn_phase", deviceId);
    const relearn = button
      ? ` <button class="link" data-action="relearn-phase" data-entity="${button}" data-name="${escapeHtml(name ?? "")}">${escapeHtml(this._t.relearnPhase)}</button>`
      : "";
    return this._row(this._t.phase, escapeHtml(this._phaseText(phase)) + relearn, phase.entity_id);
  }

  _relearnPhase(button) {
    const t = this._t;
    this._confirm(
      t.relearnPhaseTitle.replace("{name}", button.dataset.name),
      t.relearnPhaseText,
      t.relearnPhase,
      () => this._call("button", "press", { entity_id: button.dataset.entity }),
      false
    );
  }

  _row(label, valueHtml, entityId) {
    const moreInfo = entityId ? ` data-more-info="${entityId}"` : "";
    return `<dt${moreInfo}>${label}</dt><dd${moreInfo}>${valueHtml}</dd>`;
  }

  /** "2,09 von 5,12 kWh" for a stored energy sensor with its capacity. */
  _storedOf(stateObj) {
    const stored = this._number(stateObj);
    const capacity = stateObj?.attributes?.capacity_kwh;
    if (stored === null || capacity === null || capacity === undefined) return null;
    const format = (v) =>
      new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 2, minimumFractionDigits: 2 }).format(v);
    return this._t.storedOf.replace("{stored}", format(stored)).replace("{capacity}", format(capacity));
  }

  /**
   * Battery power, +charge / -discharge: grid side if reported (the AC power
   * sensor uses +discharge like the Home Assistant energy dashboard), else
   * the battery power.
   */
  /** "Full" or "Empty" for an idle battery SLEMS charges or discharges no further, "Standby" otherwise. */
  _idleText(deviceId) {
    const t = this._t;
    const blocked = (key) => {
      const st = this._state(key, deviceId);
      return this._number(st) === 0 && ["soc", "bms"].includes(st.attributes.reason);
    };
    // At 100 % the BMS ends the charge, the SoC window does not block it.
    if (blocked("allowed_charge_power") || this._number(this._state("battery_soc", deviceId)) >= FULL_SOC_PCT) return t.batteryFull;
    if (blocked("allowed_discharge_power")) return t.batteryEmpty;
    return t.idle;
  }

  _batteryPower(deviceId) {
    const ac = this._number(this._state("ac_power", deviceId));
    return ac !== null ? -ac : this._number(this._state("battery_power", deviceId));
  }

  /** Power of a foreign entity in W (it may report W, kW or MW). */
  _powerW(stateObj) {
    const value = this._number(stateObj);
    if (value === null) return null;
    const factor = { kW: 1000, MW: 1000000 }[stateObj.attributes?.unit_of_measurement] ?? 1;
    return value * factor;
  }

  _format(stateObj) {
    if (!stateObj) return "–";
    if (this._hass.formatEntityState) return this._hass.formatEntityState(stateObj);
    const unit = stateObj.attributes.unit_of_measurement;
    return unit ? `${stateObj.state} ${unit}` : stateObj.state;
  }

  _name(stateObj) {
    if (!stateObj) return "";
    const entry = this._hass.entities?.[stateObj.entity_id];
    // Not renamed by the user: the translated name in the frontend language.
    if (entry?.platform === DOMAIN && entry.translation_key && !this._renamed?.has(stateObj.entity_id)) {
      const domain = stateObj.entity_id.split(".")[0];
      const translated = this._hass.localize?.(`component.${DOMAIN}.entity.${domain}.${entry.translation_key}.name`);
      if (translated) return translated;
    }
    const device = entry?.device_id ? this._hass.devices?.[entry.device_id] : undefined;
    let name = stateObj.attributes.friendly_name || stateObj.entity_id;
    const prefix = device?.name_by_user || device?.name;
    if (prefix && name.startsWith(prefix + " ")) name = name.slice(prefix.length + 1);
    return name;
  }

  /** Energy (Wh) in kWh. */
  _kwh(wh) {
    const language = this._hass?.locale?.language || "en";
    return `${new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(wh / 1000)} kWh`;
  }

  /** "45 min" or "2,5 h". */
  _minutes(minutes) {
    const language = this._hass?.locale?.language || "en";
    if (minutes < 60) return `${Math.round(minutes)} min`;
    return `${new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(minutes / 60)} h`;
  }

  _percent(value) {
    const language = this._hass?.locale?.language || "en";
    return `${new Intl.NumberFormat(language, { maximumFractionDigits: 0 }).format(value)} %`;
  }

  _watts(value) {
    if (value === null || value === undefined) return "–";
    const language = this._hass?.locale?.language || "en";
    if (Math.abs(value) >= 1000) {
      return `${new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(value / 1000)} kW`;
    }
    return `${new Intl.NumberFormat(language, { maximumFractionDigits: 0 }).format(value)} W`;
  }

  /** A service call; resolves to whether it went through. Home Assistant shows
   * a refusal itself (e.g. a value out of range); then ``control`` gets back
   * the value it was drawn with and everything is drawn again from the
   * states, so no control keeps a value that was not applied. */
  async _call(domain, service, data, control = null) {
    try {
      await this._hass.callService(domain, service, data);
      return true;
    } catch (err) {
      console.warn(`SLEMS: ${domain}.${service} refused`, err);
      if (control?.type === "checkbox") control.checked = control.defaultChecked;
      else if (control?.tagName === "SELECT") control.value = [...control.options].find((o) => o.defaultSelected)?.value ?? control.value;
      else if (control) control.value = control.getAttribute("value") ?? "";
      this._sections = {};
      this._queueRender();
      return false;
    }
  }

  _setSection(name, html) {
    const element = this.shadowRoot.getElementById(name);
    if (!element || this._sections[name] === html) return;
    // The focused control and a value being typed survive the new drawing
    // (focused without scrolling, otherwise the page jumps back to the control on each update).
    const active = this.shadowRoot.activeElement;
    const key = active && element.contains(active) ? focusSelector(active) : null;
    const typed =
      key && active.matches("input:not([type=checkbox]), select") && active.value !== active.getAttribute("value")
        ? active.value
        : null;
    element.innerHTML = html;
    this._sections[name] = html;
    const again = key ? element.querySelector(key) : null;
    if (again) {
      if (typed !== null && active.tagName === "INPUT") again.value = typed;
      again.focus({ preventScroll: true });
    }
  }

  _queueRender() {
    if (this._renderQueued || !this.shadowRoot || !this._hass || !this._config) return;
    this._renderQueued = true;
    requestAnimationFrame(() => {
      this._renderQueued = false;
      this._render();
    });
  }

  // --- skeleton ----------------------------------------------------------------

  _buildSkeleton() {
    this.shadowRoot.innerHTML = `
      <style>${STYLE}</style>
      <div class="page">
        <header>
          <ha-menu-button id="menu"></ha-menu-button>
          <h1>SLEMS</h1>
          <nav id="tabs"></nav>
        </header>
        <main id="content"></main>
      </div>
      <dialog id="confirm">
        <h2 id="confirm-title"></h2>
        <p id="confirm-text"></p>
        <div id="confirm-extra"></div>
        <div class="dialog-buttons">
          <button class="link" data-answer="cancel"></button>
          <button class="danger" data-answer="confirm"></button>
        </div>
      </dialog>
      <dialog id="details">
        <h2 id="details-title"></h2>
        <dl id="details-body"></dl>
        <div class="dialog-buttons"><button class="link" data-answer="close" id="details-close"></button></div>
      </dialog>`;
    const dialog = this.shadowRoot.getElementById("confirm");
    dialog.addEventListener("click", (event) => {
      const answer = event.target.closest("button")?.dataset.answer;
      if (answer) dialog.close(answer);
      else if (event.target === dialog) dialog.close("cancel"); // click on the backdrop
    });
    dialog.addEventListener("close", () => {
      if (dialog.returnValue === "confirm") this._confirmAction?.();
      this._confirmAction = null;
    });
    const details = this.shadowRoot.getElementById("details");
    details.addEventListener("click", (event) => {
      if (event.target.closest("[data-answer]") || event.target === details) {
        details.close();
        return;
      }
      const relearn = event.target.closest("[data-action='relearn-phase']");
      if (relearn) {
        this._relearnPhase(relearn);
        return;
      }
      if (event.target.closest("[data-action='toggle-self-test']")) {
        this._selfTestOpen = !this._selfTestOpen;
        this._renderDetails();
        return;
      }
      const moreInfo = event.target.closest("[data-more-info]");
      if (moreInfo) this._moreInfo(moreInfo.dataset.moreInfo);
    });
    details.addEventListener("close", () => {
      this._detailsDevice = null;
    });
    this.shadowRoot.getElementById("tabs").addEventListener("click", (event) => {
      const tab = event.target.closest("button")?.dataset.tab;
      if (tab) {
        if (tab === "simulation" && this._tab !== "simulation") {
          // Starts with the real settings on every visit.
          this._sim = { form: null, result: null, serial: this._sim.serial + 1, timer: null, requested: false };
          this._tariffs = { result: null, requested: false };
          clearTimeout(this._hw.timer);
          this._hw = { key: null, result: null, last: null, serial: this._hw.serial + 1, timer: null };
        }
        // Every visit loads the current record.
        if (tab === "history" && this._tab !== "history") {
          this._history.requested = false;
          // Parts hidden in the bars are shown again: forgotten, they would make the saving look wrong.
          this._history.hidden.clear();
        }
        this._tab = tab;
        this._sections = {};
        this._render();
      }
    });
    const content = this.shadowRoot.getElementById("content");
    this._resizeObserver = new ResizeObserver(() => {
      const width = content.clientWidth;
      if (width !== this._lastWidth) {
        this._lastWidth = width;
        this._sections.daychart = undefined;
        this._queueRender();
      }
    });
    this._resizeObserver.observe(content);
    content.addEventListener("click", (event) => this._onClick(event));
    content.addEventListener("keydown", (event) => this._onMenuKey(event));
    content.addEventListener("change", (event) => this._onChange(event));
    content.addEventListener("input", (event) => this._onInput(event));
    // The mouse wheel over a focused number field would change and save its
    // value while scrolling the page; the field loses the focus instead.
    content.addEventListener(
      "wheel",
      (event) => {
        if (event.target.matches?.('input[type="number"]') && event.target === this.shadowRoot.activeElement) {
          event.target.blur();
        }
      },
      { passive: true }
    );
    content.addEventListener("pointermove", (event) => {
      this._onChartHover(event);
      this._onPriceHover(event);
    });
    // Touch: a tap (or a horizontal drag) on the chart shows the hour and keeps
    // it; a tap elsewhere hides it. The mouse hides it when leaving the chart.
    content.addEventListener("pointerdown", (event) => {
      if (event.pointerType === "mouse") return;
      if (event.target.closest?.("svg.chart")) this._onChartHover(event);
      else this._hideTooltip();
      if (event.target.closest?.("svg.price-chart")) this._onPriceHover(event);
      else this._hidePriceTip();
    });
    content.addEventListener(
      "pointerleave",
      (event) => {
        if (event.pointerType === "mouse" && event.target.matches?.("svg.chart")) this._hideTooltip();
        if (event.pointerType === "mouse" && event.target.matches?.("svg.price-chart")) this._hidePriceTip();
      },
      true
    );
  }

  _render() {
    if (!this._hass || !this.shadowRoot) return;
    this._renderDetails();
    const menu = this.shadowRoot.getElementById("menu");
    menu.hass = this._hass;
    menu.narrow = this._narrow;
    const t = this._t;
    const tabs = ["overview", "batteries", "consumers", "history", "simulation", "settings"];
    this._setSection(
      "tabs",
      tabs
        .map(
          (tab) =>
            `<button data-tab="${tab}" class="${tab === this._tab ? "active" : ""}">${tab === "history" ? t.historyTab : t[tab]}</button>`
        )
        .join("")
    );
    this.toggleAttribute("dark", Boolean(this._hass.themes?.darkMode));
    // The active tab stays visible in the sideways scrolling tab row (phones);
    // only the row scrolls, never the page.
    if (this._shownTab !== this._tab) {
      this._shownTab = this._tab;
      const nav = this.shadowRoot.getElementById("tabs");
      const active = nav.querySelector("button.active");
      if (active && nav.scrollWidth > nav.clientWidth) {
        const left = active.getBoundingClientRect().left - nav.getBoundingClientRect().left + nav.scrollLeft;
        nav.scrollLeft = left - (nav.clientWidth - active.offsetWidth) / 2;
      }
    }
    const content = this.shadowRoot.getElementById("content");
    content.style.setProperty("--c-pv", this._colors.pv);
    content.style.setProperty("--c-battery", this._colors.battery);
    content.style.setProperty("--c-grid", this._colors.grid);
    content.style.setProperty("--c-consumer", this._colors.consumer);
    content.style.setProperty("--c-house", this._colors.house);
    if (content.dataset.tab !== this._tab) {
      content.dataset.tab = this._tab;
      content.innerHTML = this._layout();
      this._sections = { tabs: this._sections.tabs };
      // A new visit of the settings tab starts without search.
      this._settingsSearch = "";
    }
    if (this._tab === "overview") this._renderOverview();
    else if (this._tab === "batteries") this._renderBatteries();
    else if (this._tab === "consumers") this._renderConsumers();
    else if (this._tab === "simulation") this._renderSimulation();
    else if (this._tab === "history") this._renderHistory();
    else this._renderSettings();
  }

  _layout() {
    if (this._tab === "overview") {
      return `
        <div id="banner"></div>
        <div class="grid two">
          <section class="card"><div class="chart-head"><h2>${this._t.energyFlow}</h2><div id="flow-view"></div></div><div id="flow"></div></section>
          <section class="card"><div id="tiles" class="tiles"></div></section>
        </div>
        <section class="card"><div id="daychart"></div></section>
        <div id="pricechart"></div>
        <section class="card"><div id="accuracy"></div></section>`;
    }
    if (this._tab === "simulation") {
      return `
        <div class="sim-layout">
          <div id="simview"></div>
          <div class="sim-main">
            <div class="sim-view" data-view="day">
              <section class="card"><div id="simnote"></div><div id="daychart"></div></section>
              <div id="pricechart"></div>
              <section class="card"><div id="simmetrics"></div></section>
            </div>
            <div class="sim-view" data-view="months"><div id="tariffs"></div></div>
          </div>
          <section class="card sim-side"><div id="simintro"></div><div id="simcontrols"></div></section>
        </div>`;
    }
    if (this._tab === "history") return `<div id="history" class="history"></div>`;
    if (this._tab === "settings") {
      // The search field is drawn once: typing never redraws it.
      // In the columns of the navigation: search and assistant above the section.
      return `<div class="settings-top"><div></div><div class="settings-top-main">
        <div id="settingssearch" class="settings-search"></div><div id="settingsview" class="settings-view"></div></div></div>
        <div id="settings-list"></div>`;
    }
    return `<div id="${this._tab}-list" class="grid cards"></div>`;
  }

  // --- overview ------------------------------------------------------------------

  _renderOverview() {
    const t = this._t;
    this._setSection(
      "banner",
      (this._state("control_status")?.state === "grid_stale"
        ? `<div class="problem"><ha-icon icon="mdi:alert-circle"></ha-icon><span><b>${t.gridStale}</b> – ${t.gridStaleText}</span></div>`
        : "") + this._capNotes() + this._fullChargeNotes()
    );
    this._renderFlow();
    this._setSection(
      "tiles",
      this._statusTile() +
      this._capTile() +
      this._peakTile() +
      OVERVIEW_TILES.map((key) => [key, this._state(key)])
        // The feed-in limit is hidden while grid friendly charging is switched off.
        .filter(([key, s]) => (s || key === "expected_export") && !(key === "feed_in_limit" && s.attributes?.reason === "disabled"))
        .map(([key, s]) => {
          if (key === "expected_export") return this._exportTile();
          const hint = t.tileHints[key];
          const info = hint
            ? `<button class="info" data-action="toggle-hint" data-key="${key}" title="${escapeHtml(hintPlain(hint))}" aria-label="${escapeHtml(hintPlain(hint))}"><ha-icon icon="mdi:information-outline"></ha-icon></button>`
            : "";
          const open = hint && this._openHints.has(key) ? `<span class="setting-hint">${hintHtml(hint)}</span>` : "";
          const priority = key === "allocation_strategy" ? this._priorityText() : "";
          return `<div class="tile" data-more-info="${s.entity_id}"><span class="label">${escapeHtml(this._name(s))}${info}</span>
                  <span class="value">${escapeHtml(this._tileValue(s))}</span>${priority ? `<span class="sub">${escapeHtml(priority)}</span>` : ""}${open}</div>`;
        })
        .join("")
    );
    this._fetchStats(false);
    this._renderDayChart();
    this._renderPriceChart();
    this._renderAccuracy();
  }

  /** "Extend pause (+20 min)" with the configured pause duration. */
  _extendLabel() {
    return this._t.extendPause.replace("{min}", this._number(this._state("communication_pause")) ?? 20);
  }

  /** Daily target mode ("boost" / "forced") of a consumer whose target goes before the batteries. */
  _priorityMode(consumer) {
    const mode = this._state("planned_power", consumer.device_id)?.attributes?.target_mode;
    return mode === "boost" || mode === "forced" ? mode : null;
  }

  /** Badge of a consumer in the energy flow: no power for days although switched on,
   *  priority of its daily target, or "grid" while it runs from the grid because the
   *  batteries must not cover it. */
  _consumerBadge(consumer, gridW) {
    const t = this._t;
    if (this._state("planned_power", consumer.device_id)?.attributes?.no_power_days) return t.noPowerBadge;
    if (this._state("planned_power", consumer.device_id)?.attributes?.charge_now) return t.chargeNowChip;
    const priority = { boost: t.targetBoostChip, forced: t.targetForcedChip }[this._priorityMode(consumer)];
    if (priority) return priority;
    const support = this._state("battery_support", consumer.device_id);
    const power = this._powerW(this._hass.states[consumer.power_entity]);
    if (support && support.attributes?.battery_covers === false && (power ?? 0) >= 50 && (gridW ?? 0) > 10) {
      return t.gridBadge;
    }
    return "";
  }

  /** "Before the batteries: ELWA 2" while daily targets take the surplus first. */
  _priorityText() {
    const names = (this._config.consumers || []).filter((c) => this._priorityMode(c)).map((c) => c.name);
    const parts = names.length ? [this._t.priorityConsumers.replace("{names}", names.join(", "))] : [];
    // Price hold: which hours the batteries keep their energy for.
    const a = this._state("allocation_strategy")?.attributes || {};
    // The price plan works in periods (quarter hours): W per period start.
    const periodMin = a.price_plan_period_min || 60;
    const energyWh = (entries) => entries.reduce((sum, [, w]) => sum + (w * periodMin) / 60, 0);
    if (a.price_hold_slots?.length && a.price_hold_until) {
      parts.push(
        this._t.priceHoldText
          .replace("{price}", this._priceNumber(a.price_covered_from_ct))
          .replace("{duration}", this._minutes(a.price_hold_slots.length * periodMin))
          .replace("{until}", this._time(a.price_hold_until))
      );
    }
    const exports = Object.entries(a.battery_export || {});
    if (exports.length) {
      const wh = energyWh(exports);
      parts.push(this._t.batteryExportText.replace("{energy}", this._kwh(wh)).replace("{time}", this._time(exports[0][0])));
    }
    // The switch only acts within the price aware control.
    if (
      this._state("price_control")?.state === "on" &&
      this._state("battery_export")?.state === "on" &&
      a.battery_export_effective === false
    ) {
      parts.push(this._t.batteryExportNoEffect);
    }
    const caps = Object.keys(a.charge_caps || {}).sort();
    if (caps.length) {
      // The end of the last capped period: from then on the batteries take the surplus again.
      const until = new Date(new Date(caps[caps.length - 1]).getTime() + periodMin * 60e3).toISOString();
      parts.push(this._t.priceRoomText.replace("{time}", this._time(until)));
    }
    const charge = Object.entries(a.grid_charge || {});
    if (charge.length) {
      const wh = energyWh(charge);
      parts.push(
        this._t.gridChargeText
          .replace("{energy}", this._kwh(wh))
          .replace("{time}", this._time(charge[0][0]))
          .replace("{saving}", this._priceNumber(a.grid_charge_saving_ct ?? 0))
      );
    }
    return parts.join(" · ");
  }

  /** Grid export today: measured until now plus the export the plan still expects. */
  _exportTile() {
    const t = this._t;
    const limit = this._state("feed_in_limit");
    const plan = limit?.attributes?.day_plan || [];
    const now = Date.now();
    let restWh = null;
    for (const row of plan) {
      const start = new Date(row.start).getTime();
      const end = start + 3600e3;
      const exportW = planExportW(row);
      if (end <= now || exportW === null) continue;
      // The current hour: the plan holds the mean of its remaining part.
      restWh = (restWh ?? 0) + exportW * (start < now ? (end - now) / 3600e3 : 1);
    }
    if (restWh === null) return "";
    const soFar = limit.attributes.exported_today_kwh;
    const language = this._hass?.locale?.language || "en";
    const kwh = (value) => new Intl.NumberFormat(language, { maximumFractionDigits: 1, minimumFractionDigits: 1 }).format(value);
    const total = (soFar ?? 0) + restWh / 1000;
    const detail = t.exportDetail
      .replace("{so_far}", soFar === null || soFar === undefined ? "–" : kwh(soFar))
      .replace("{rest}", kwh(restWh / 1000));
    return `<div class="tile" data-more-info="${limit.entity_id}"><span class="label">${escapeHtml(t.expectedExport)}</span>
            <span class="value">${escapeHtml(kwh(total))} kWh</span><span class="sub">${escapeHtml(detail)}</span></div>`;
  }

  // --- energy flow ---------------------------------------------------------------
  //
  // Rounded boxes in a three column grid (PV on top; grid, hub, house in the
  // middle; one box per battery and per consumer below). The connectors are
  // drawn in an SVG overlay from the measured box positions, so the layout
  // adapts to any number of batteries and to the screen width. The DOM is
  // built once per set of batteries/consumers; afterwards only texts, classes
  // and animation speeds are updated so the animation keeps running smoothly.
  //
  // By device (only offered with batteries that have own PV modules): one box
  // per PV system on top, and such a battery as a group below the hub: its
  // inverter with the power at its connection, under it its PV and the DC
  // side of its battery. Summed, their PV is part of the PV box and the
  // battery shows the power its inverter stage takes including that PV.

  /** Batteries that report own PV modules. */
  _ownPvBatteries() {
    return (this._config.batteries || []).filter((b) => this._entityId("own_pv_power", b.device_id));
  }

  _flowNodes(byDevice) {
    const t = this._t;
    const num = (key, device) => this._number(this._state(key, device));
    const grid = num("grid_power");
    const pvIcon = "mdi:solar-power-variant";
    const pvs = byDevice
      ? (this._config.pv_entities || []).map((entityId, i) => {
          const stateObj = this._hass.states[entityId];
          return { id: `pv-${i}`, role: "pv", icon: pvIcon, title: stateObj?.attributes?.friendly_name || entityId, power: this._powerW(stateObj), entity: entityId };
        })
      : [{ id: "pv", role: "pv", icon: pvIcon, title: t.pv, power: num("pv_power"), entity: this._entityId("pv_power") }];
    const nodes = [
      ...pvs,
      {
        id: "grid",
        role: "grid",
        icon: "mdi:transmission-tower",
        title: t.grid,
        power: grid,
        detail: grid === null ? "" : grid > 10 ? t.import : grid < -10 ? t.export : "",
        entity: this._entityId("grid_power"),
      },
      { id: "house", role: "house", icon: "mdi:home-lightning-bolt", title: t.house, power: num("house_power"), entity: this._entityId("house_power") },
    ];
    for (const battery of this._config.batteries || []) {
      const ownPv = byDevice ? this._entityId("own_pv_power", battery.device_id) : undefined;
      if (ownPv) {
        // Power at the connection, +input / -output.
        const output = num("output_power", battery.device_id);
        const connection = output === null ? null : (num("input_power", battery.device_id) ?? 0) - output;
        nodes.push(
          {
            id: `inverter-${battery.id}`,
            role: "inverter",
            group: battery.id,
            icon: "mdi:sine-wave",
            title: battery.name,
            power: connection,
            detail: connection === null ? "" : connection > 10 ? t.deviceInput : connection < -10 ? t.deviceOutput : "",
            entity: this._entityId("output_power", battery.device_id),
          },
          { id: `ownpv-${battery.id}`, role: "pv", group: battery.id, icon: pvIcon, title: t.pv, power: num("own_pv_power", battery.device_id), entity: ownPv }
        );
      }
      // Own PV by device: the DC side; otherwise grid side (AC) power if the
      // driver reports it. +charge / -discharge.
      const power = ownPv ? num("battery_power", battery.device_id) : this._batteryPower(battery.device_id);
      const enabled = this._state("battery_enabled", battery.device_id)?.state !== "off";
      const balancing = this._state("cell_balancing", battery.device_id)?.state === "on";
      const notResponding = this._state("not_responding", battery.device_id)?.state === "on";
      const paused = this._state("communication_paused", battery.device_id)?.state === "on";
      const unreadable = !paused && this._state("battery_soc", battery.device_id)?.state === "unavailable";
      const trialState = this._state("profile_trial", battery.device_id)?.state;
      const inTrial = TRIAL_STATES.includes(trialState);
      nodes.push({
        id: `battery-${battery.id}`,
        role: "battery",
        group: ownPv ? battery.id : undefined,
        icon: "mdi:home-battery",
        title: ownPv ? t.battery : battery.name,
        power,
        soc: num("battery_soc", battery.device_id),
        entity: (!ownPv && this._entityId("ac_power", battery.device_id)) || this._entityId("battery_power", battery.device_id),
        disabled: !enabled || balancing || notResponding || unreadable || paused || inTrial,
        // Controlled, but watched closely after a firmware update (see trial.py).
        note: trialState === "observing" ? t.observedAfterUpdate : "",
        detail: paused
          ? t.paused
          : unreadable
          ? t.unreadable
          : inTrial
          ? t.trial
          : !enabled
          ? t.disabled
          : notResponding
            ? t.notResponding
            : balancing
            ? t.balancing
            : power === null ? "" : power > 10 ? t.charging : power < -10 ? t.discharging : this._idleText(battery.device_id),
      });
    }
    for (const consumer of this._config.consumers || []) {
      if (consumer.show_in_flow === false) continue;
      const vehicle = this._vehicleDetail(consumer);
      nodes.push({
        id: `consumer-${consumer.id}`,
        role: "consumer",
        menu: `${FLOW_MENU_PREFIX}${consumer.device_id}`,
        icon: CONSUMER_ICONS[consumer.type] || "mdi:power-plug",
        title: consumer.name,
        power: this._powerW(this._hass.states[consumer.power_entity]),
        entity: consumer.power_entity,
        // The car at a wallbox, else the temperature of its storage (the
        // sensor chosen for the daily target).
        detail: vehicle ? vehicle.text : this._consumerTemperature(consumer),
        detailIcon: vehicle ? vehicle.icon : "mdi:water-boiler",
        detailTitle: vehicle ? vehicle.title : t.storageTemperature,
        disabled: Boolean(vehicle?.unplugged),
        badge: this._consumerBadge(consumer, grid),
      });
    }
    return nodes;
  }

  /** The car at a wallbox: its state of charge, or whether one is plugged in; null without either. */
  _vehicleDetail(consumer) {
    const attrs = this._state("planned_power", consumer.device_id)?.attributes || {};
    const t = this._t;
    if (attrs.plugged === false) return { text: t.unplugged, icon: "mdi:power-plug-off-outline", title: t.unplugged, unplugged: true };
    const soc = attrs.vehicle_soc_pct;
    if (soc !== null && soc !== undefined) {
      const language = this._hass?.locale?.language || "en";
      return { text: `${new Intl.NumberFormat(language, { maximumFractionDigits: 0 }).format(soc)} %`, icon: "mdi:car-electric", title: t.vehicleSoc };
    }
    if (attrs.plugged === true) return { text: t.plugged, icon: "mdi:car-electric", title: t.plugged };
    return null;
  }

  /** "52 °C" for a consumer with temperature sensors, "" otherwise. */
  _consumerTemperature(consumer) {
    const value = this._state("planned_power", consumer.device_id)?.attributes?.temperature_c;
    if (value === null || value === undefined) return "";
    const language = this._hass?.locale?.language || "en";
    return `${new Intl.NumberFormat(language, { maximumFractionDigits: 1 }).format(value)} °C`;
  }

  _renderFlow() {
    const container = this.shadowRoot.getElementById("flow");
    if (!container) return;
    const t = this._t;
    const offered = this._ownPvBatteries().length > 0;
    const byDevice = offered && this._flowView === "devices";
    const view = this.shadowRoot.getElementById("flow-view");
    const toggle = offered
      ? `<div class="segmented" role="group" aria-label="${escapeHtml(t.flowView)}">
          <button data-action="flow-sum" class="${byDevice ? "" : "active"}" aria-pressed="${!byDevice}">${t.flowSum}</button>
          <button data-action="flow-devices" class="${byDevice ? "active" : ""}" aria-pressed="${byDevice}">${t.flowDevices}</button>
        </div>`
      : "";
    if (view && view.innerHTML !== toggle) view.innerHTML = toggle;
    const nodes = this._flowNodes(byDevice);
    const key = nodes.map((n) => `${n.id}:${n.title}:${n.entity}`).join("|") + t.pv;
    if (container.dataset.key !== key) {
      container.dataset.key = key;
      container.innerHTML = this._flowSkeleton(nodes, byDevice);
      this._flowRoot = container.querySelector(".flow-root");
      this._flowObserver?.disconnect();
      this._flowObserver = new ResizeObserver(() => this._layoutFlow());
      this._flowObserver.observe(this._flowRoot);
    }
    for (const node of nodes) this._updateFlowNode(node);
    this._updateHub();
    this._updateFlowMenu();
    this._layoutFlow();
  }

  /** Logo in the energy flow: menu button, bad weather badge and the menu itself. */
  _updateHub() {
    const button = this._flowRoot?.querySelector(".hub-button");
    if (!button) return;
    const t = this._t;
    const badWeather = this._state("bad_weather");
    const active = badWeather?.state === "on";
    const until = this._clock(badWeather?.attributes?.until);
    const label = active ? t.badWeatherUntil.replace("{time}", until) : t.controlMenu;
    button.title = label;
    button.setAttribute("aria-label", label);
    button.querySelector(".hub-badge").hidden = !active;
    const open = this._openMenu === "hub";
    button.setAttribute("aria-expanded", String(open));
    const item = (action, text, attrs = "") => `<button class="menu-item" data-action="${action}"${attrs}>${escapeHtml(text)}</button>`;
    const items = [];
    if (badWeather) {
      items.push(
        active
          ? item("hub-bad-weather-off", t.badWeatherOff.replace("{time}", until), ` data-entity="${badWeather.entity_id}"`)
          : item("hub-bad-weather-on", t.badWeather, ` data-entity="${badWeather.entity_id}"`)
      );
    }
    items.push(item("hub-details", t.controlDetails));
    const html = open ? `<div class="menu" role="menu">${items.join("")}</div>` : "";
    const slot = this._flowRoot.querySelector(".hub-menu");
    if (slot.innerHTML !== html) slot.innerHTML = html;
  }

  /** The open menu of a consumer's flow box, below that box. */
  _updateFlowMenu() {
    const slot = this._flowRoot?.querySelector(".flow-menu");
    if (!slot) return;
    const open = this._openMenu?.startsWith(FLOW_MENU_PREFIX) ? this._openMenu : null;
    const consumer = open && (this._config.consumers || []).find((c) => `${FLOW_MENU_PREFIX}${c.device_id}` === open);
    for (const box of this._flowRoot.querySelectorAll(".fbox[data-action='battery-menu']")) {
      box.setAttribute("aria-expanded", String(box.dataset.device === open));
    }
    const html = consumer ? `<div class="menu" role="menu">${this._consumerMenuItems(consumer)}</div>` : "";
    if (slot.innerHTML !== html) slot.innerHTML = html;
    const box = consumer && this._flowRoot.querySelector(`.fbox[data-device="${open}"]`);
    if (!box) return;
    const root = this._flowRoot.getBoundingClientRect();
    const rect = box.getBoundingClientRect();
    const width = slot.firstElementChild.offsetWidth;
    slot.style.left = `${Math.max(0, Math.min(rect.left - root.left, root.width - width))}px`;
    slot.style.top = `${rect.bottom - root.top + 4}px`;
  }

  _flowSkeleton(nodes, byDevice) {
    const moreInfo = (entityId) => (entityId ? ` data-more-info="${entityId}"` : "");
    const box = (n) => `
      <div class="fbox ${n.role}" data-node="${n.id}"${
        n.menu
          ? ` data-action="battery-menu" data-device="${n.menu}" tabindex="0" role="button" aria-haspopup="menu" aria-expanded="false"`
          : moreInfo(n.entity)
      }>
        <div class="fbox-head">
          <span class="fbox-icon"><ha-icon icon="${n.icon}"></ha-icon></span>
          <span class="fbox-title">${escapeHtml(n.title)}</span>
          ${n.role === "consumer" ? `<span class="fbox-badge" data-field="badge" hidden></span>` : ""}
        </div>
        <div class="fbox-value" data-field="value">–</div>
        ${n.role === "battery" ? `<div class="fbox-soc"><div class="bar"><div data-field="socbar"></div></div><span data-field="soc">–</span></div>` : ""}
        ${
          n.role === "consumer"
            ? `<div class="fbox-detail" data-field="detailbox"><ha-icon data-field="detailicon" hidden></ha-icon><span data-field="detail"></span></div>`
            : `<div class="fbox-detail" data-field="detail"></div>`
        }
        ${n.role === "battery" ? `<div class="fbox-note" data-field="note" hidden><ha-icon icon="mdi:eye-outline"></ha-icon><span data-field="notetext"></span></div>` : ""}
      </div>`;
    const byRole = (role) => nodes.filter((n) => n.role === role && !n.group).map(box).join("");
    const node = (id) => nodes.find((n) => n.id === id);
    const batteries = nodes
      .filter((n) => n.role === "battery")
      .map((n) =>
        n.group
          ? `<div class="fgroup" data-group="${n.group}">${box(node(`inverter-${n.group}`))}
              <div class="fgroup-parts">${box(node(`ownpv-${n.group}`))}${box(n)}</div></div>`
          : box(n)
      )
      .join("");
    const hasConsumers = nodes.some((n) => n.role === "consumer");
    const pvs = byRole("pv");
    return `
      <div class="flow-root ${hasConsumers ? "" : "no-consumers"} ${byDevice ? "by-device" : ""} ${pvs ? "" : "no-pv"}">
        <svg class="flow-lines" aria-hidden="true"></svg>
        <div class="menu-wrap flow-menu"></div>
        ${pvs ? `<div class="fcell top">${pvs}</div>` : ""}
        <div class="fcell left">${byRole("grid")}</div>
        <div class="fcell center"><div class="menu-wrap hub-wrap">
          <button class="hub-button" data-action="battery-menu" data-device="hub" aria-expanded="false">
            <img class="hub" data-node="hub" src="${ICON_URL}" alt="SLEMS">
            <span class="hub-badge" hidden><ha-icon icon="mdi:weather-pouring"></ha-icon></span>
          </button><div class="hub-menu"></div></div></div>
        <div class="fcell right">${byRole("house")}</div>
        <div class="fcell batteries">${batteries}</div>
        ${hasConsumers ? `<div class="fcell consumers">${byRole("consumer")}</div>` : ""}
      </div>`;
  }

  _updateFlowNode(n) {
    const element = this._flowRoot?.querySelector(`[data-node="${n.id}"]`);
    if (!element) return;
    const set = (field, text) => {
      const target = element.querySelector(`[data-field="${field}"]`);
      if (target && target.textContent !== text) target.textContent = text;
    };
    const shown = ["grid", "battery", "inverter"].includes(n.role) ? Math.abs(n.power ?? 0) : n.power;
    set("value", n.power === null ? "–" : this._watts(shown));
    set("detail", n.detail || "");
    const detailIcon = element.querySelector('[data-field="detailicon"]');
    if (detailIcon) {
      detailIcon.hidden = !n.detail;
      if (n.detailIcon && detailIcon.icon !== n.detailIcon) detailIcon.icon = n.detailIcon;
    }
    const detailBox = element.querySelector('[data-field="detailbox"]');
    if (detailBox && detailBox.title !== (n.detailTitle || "")) detailBox.title = n.detailTitle || "";
    const badge = element.querySelector('[data-field="badge"]');
    if (badge) {
      set("badge", n.badge || "");
      badge.hidden = !n.badge;
    }
    if (n.role === "battery") {
      set("notetext", n.note || "");
      const note = element.querySelector('[data-field="note"]');
      if (note) note.hidden = !n.note;
      set("soc", n.soc === null ? "–" : `${Math.round(n.soc)} %`);
      const bar = element.querySelector('[data-field="socbar"]');
      if (bar) bar.style.width = `${Math.max(0, Math.min(100, n.soc ?? 0))}%`;
    }
    element.classList.toggle("disabled", Boolean(n.disabled));
    element.classList.toggle("active", n.power !== null && Math.abs(n.power) >= 10);
    this._flowPower = this._flowPower || {};
    this._flowPower[n.id] = n.power;
  }

  _layoutFlow() {
    const root = this._flowRoot;
    if (!root || !root.isConnected) return;
    // Batteries side by side only if every box keeps a readable width,
    // otherwise one below the other (phones, many batteries).
    // A device group (inverter above its PV and battery) takes two boxes.
    const batteryCell = root.querySelector(".fcell.batteries");
    const items = batteryCell ? [...batteryCell.children] : [];
    if (batteryCell) {
      const units = items.reduce((sum, item) => sum + (item.dataset.group ? 2 : 1), 0);
      const gap = parseFloat(getComputedStyle(batteryCell).columnGap) || 0;
      const fits = units * MIN_FLOW_BOX_W + (units - 1) * gap <= batteryCell.clientWidth;
      batteryCell.classList.toggle("stacked", !fits);
    }
    const base = root.getBoundingClientRect();
    if (!base.width) return;
    const rectOf = (element) => {
      if (!element) return null;
      const r = element.getBoundingClientRect();
      return { x: r.left - base.left, y: r.top - base.top, w: r.width, h: r.height };
    };
    const rect = (id) => rectOf(root.querySelector(`[data-node="${id}"]`));
    const hub = rect("hub");
    if (!hub) return;
    const hx = hub.x + hub.w / 2;
    const hy = hub.y + hub.h / 2;
    const c = this._colors;
    const connectors = [];
    // Each connector is defined in the direction of positive power.
    const pvs = [...root.querySelectorAll(".fcell.top [data-node]")].map((e) => e.dataset.node);
    if (pvs.length) {
      // Several PV systems (by device) join on a bus above the hub.
      const pvRects = pvs.map(rect);
      const busY = (Math.max(...pvRects.map((r) => r.y + r.h)) + hub.y) / 2;
      pvs.forEach((id, i) => {
        const r = pvRects[i];
        const x = r.x + r.w / 2;
        connectors.push({ id, color: c.pv, points: [[x, r.y + r.h], [x, busY], [hx, busY], [hx, hy]] });
      });
    }
    // Horizontal connectors run at the height of the hub (inside both boxes
    // even if they differ in height), so they stay straight.
    const level = (r) => Math.min(Math.max(hy, r.y + 12), r.y + r.h - 12);
    const grid = rect("grid");
    if (grid) connectors.push({ id: "grid", color: c.grid, points: [[grid.x + grid.w, level(grid)], [hx, hy]] });
    const house = rect("house");
    if (house) connectors.push({ id: "house", color: c.house, points: [[hx, hy], [house.x, level(house)]] });
    // The hub connects to a battery box or to the inverter of a group.
    const heads = items.map((item) => (item.dataset.group ? `inverter-${item.dataset.group}` : item.dataset.node));
    const headRects = heads.map(rect);
    if (items.length && batteryCell?.classList.contains("stacked")) {
      // Stacked: a trunk runs down left of the boxes (the consumers' trunk
      // is on the right) and branches into the left edge of every box.
      const trunkX = Math.min(...items.map((item) => rectOf(item).x)) - 10;
      const bendY = (hub.y + hub.h + headRects[0].y) / 2;
      heads.forEach((id, i) => {
        const r = headRects[i];
        const y = r.y + r.h / 2;
        connectors.push({
          id,
          color: c.battery,
          points: [[hx, hy], [hx, bendY], [trunkX, bendY], [trunkX, y], [r.x, y]],
        });
      });
    } else if (items.length) {
      const busY = (hy + Math.min(...headRects.map((r) => r.y))) / 2;
      heads.forEach((id, i) => {
        const r = headRects[i];
        connectors.push({ id, color: c.battery, points: [[hx, hy], [hx, busY], [r.x + r.w / 2, busY], [r.x + r.w / 2, r.y]] });
      });
    }
    for (const item of items) {
      const group = item.dataset.group;
      if (!group) continue;
      // PV up into the inverter, the inverter down into the battery.
      const inverter = rect(`inverter-${group}`);
      const ix = inverter.x + inverter.w / 2;
      const bottom = inverter.y + inverter.h;
      const pv = rect(`ownpv-${group}`);
      const battery = rect(`battery-${group}`);
      const midY = (bottom + Math.min(pv.y, battery.y)) / 2;
      const px = pv.x + pv.w / 2;
      const bx = battery.x + battery.w / 2;
      connectors.push({ id: `ownpv-${group}`, color: c.pv, points: [[px, pv.y], [px, midY], [ix, midY], [ix, bottom]] });
      connectors.push({ id: `battery-${group}`, color: c.battery, points: [[ix, bottom], [ix, midY], [bx, midY], [bx, battery.y]] });
    }
    const consumers = [...root.querySelectorAll(".fcell.consumers [data-node]")].map((e) => e.dataset.node);
    if (house && consumers.length) {
      // Consumers are stacked below the house: a trunk runs down along the
      // left of the column and branches into the left edge of every box.
      const consumerRects = consumers.map(rect);
      const trunkX = Math.min(...consumerRects.map((r) => r.x)) - 10;
      const startX = house.x + house.w / 2;
      const startY = house.y + house.h;
      const bendY = (startY + consumerRects[0].y) / 2;
      consumers.forEach((id, i) => {
        const r = consumerRects[i];
        const y = r.y + r.h / 2;
        connectors.push({
          id,
          color: c.consumer,
          points: [[startX, startY], [startX, bendY], [trunkX, bendY], [trunkX, y], [r.x, y]],
        });
      });
    }
    const svg = root.querySelector(".flow-lines");
    svg.setAttribute("viewBox", `0 0 ${base.width} ${base.height}`);
    const markup = connectors
      .map((connector) => {
        const d = roundedPath(connector.points, 12);
        const power = this._flowPower?.[connector.id] ?? null;
        const active = power !== null && Math.abs(power) >= 10;
        // Faster dots for higher power, quantised to avoid restarting the animation.
        const duration = active ? Math.max(0.5, Math.min(4, Math.round((2500 / Math.abs(power)) * 4) / 4)) : 0;
        const width = active ? Math.min(5, 2 + Math.abs(power) / 1500) : 2;
        return `<path class="fline-base" d="${d}"/>
          ${active ? `<path class="fline ${power < 0 ? "reverse" : ""}" d="${d}" style="stroke:${connector.color};stroke-width:${width.toFixed(1)};animation-duration:${duration}s"/>` : ""}`;
      })
      .join("");
    if (svg.dataset.markup !== markup) {
      svg.dataset.markup = markup;
      svg.innerHTML = markup;
    }
  }

  async _fetchStats(force) {
    if (!this._hass || (!force && Date.now() - this._statsFetched < STATS_REFRESH_MS)) return;
    this._statsFetched = Date.now();
    const pvId = this._entityId("pv_power");
    const houseId = this._entityId("house_power");
    const socId = this._entityId("battery_soc_total");
    const batteryId = this._entityId("battery_power_total");
    const gridId = this._entityId("grid_power");
    const ids = [pvId, houseId, socId, batteryId, gridId].filter(Boolean);
    if (!ids.length) return;
    // From before midnight of Home Assistant's day (an hour more for a clock
    // change); the half hours below keep only that day.
    const today = this._serverDate("today");
    const start = new Date(Date.now() - (this._serverParts(new Date()).hour + 1) * 3600000);
    try {
      const result = await this._hass.callWS({
        type: "recorder/statistics_during_period",
        start_time: start.toISOString(),
        end_time: new Date().toISOString(),
        statistic_ids: ids,
        period: "5minute",
        types: ["mean"],
        units: { power: "W" },
      });
      // 5 minute means into half hours (slot 0 = 00:00–00:30); ``map`` per sample.
      const bySlot = (rows, map = (v) => v) => {
        const sums = {};
        for (const row of rows || []) {
          if (row.mean === null || row.mean === undefined) continue;
          const { date, hour } = this._serverParts(new Date(row.start));
          if (date !== today) continue;
          const slot = Math.floor(hour * 2);
          const entry = (sums[slot] ||= [0, 0]);
          entry[0] += map(row.mean);
          entry[1] += 1;
        }
        return Object.fromEntries(Object.entries(sums).map(([slot, [sum, n]]) => [slot, sum / n]));
      };
      // Charging while importing: up to the smaller of both from the grid.
      const importAt = new Map((result[gridId] || []).map((row) => [row.start, Math.max(0, row.mean ?? 0)]));
      const gridCharge = (result[batteryId] || []).map((row) => ({
        start: row.start,
        mean: row.mean === null || row.mean === undefined ? null : Math.min(Math.max(0, row.mean), importAt.get(row.start) ?? 0),
      }));
      this._stats = {
        pv: bySlot(result[pvId]),
        house: bySlot(result[houseId]),
        soc: bySlot(result[socId]),
        // Battery power is +charge / -discharge; only the charging part.
        charge: bySlot(result[batteryId], (v) => Math.max(0, v)),
        // The discharging part on its own: both in one half hour do not cancel out.
        discharge: bySlot(result[batteryId], (v) => Math.max(0, -v)),
        gridCharge: bySlot(gridCharge),
        // Grid power is +import / -export, each side on its own.
        export: bySlot(result[gridId], (v) => Math.max(0, -v)),
        import: bySlot(result[gridId], (v) => Math.max(0, v)),
      };
      this._sections.daychart = undefined;
      this._queueRender();
    } catch (err) {
      // Statistics are optional for the chart; keep the forecast visible.
      console.debug("SLEMS: statistics not available", err);
    }
  }

  /** Day plans of the real planning: {today, tomorrow} (rows of the backend). */
  _realPlans() {
    const attributes = this._state("feed_in_limit")?.attributes || {};
    return { today: attributes.day_plan || [], tomorrow: attributes.day_plan_tomorrow || [] };
  }

  /**
   * Chart rows of ``plans`` for the selected day; ``compare`` (other plans)
   * adds their state of charge and feed-in as comparison series.
   */
  _chartRows(plans = this._realPlans(), compare = null, limits = this._liveLimits()) {
    const today = this._chartDay === "today";
    const plan = (today ? plans.today : plans.tomorrow) || [];
    const comparePlan = compare ? (today ? compare.today : compare.tomorrow) || [] : [];
    const exportOf = planExportW;
    // Half hours; all values are mean powers (W). The plan rows are hourly
    // (Wh per hour = mean W); PV and the feed-in cap also come per half hour.
    const perHalf = (wh) => (wh === null || wh === undefined ? null : wh * 2);
    // Limit lines: grid friendly charging today from now while PV is forecast, peak shaving all day.
    const nowSlot = Math.floor(this._serverParts(new Date()).hour * 2);
    const gridFriendlyW = today ? limits.gridFriendlyW ?? null : null;
    const peakW = limits.peakW ?? null;
    return plan.flatMap((row, hour) =>
      [0, 1].map((half) => {
        const slot = hour * 2 + half;
        const gridRow = row.grid_half_w
          ? { ...row, grid_w: row.grid_half_w[half], consumption_wh: row.consumption_half_w?.[half] ?? row.consumption_wh }
          : row;
        return {
          slot,
          hour: hour + half / 2,
          pvForecast: row.pv_half_w?.[half] ?? row.pv_wh,
          // Forecasts with one value per hour are drawn at the middle of the hour.
          pvHourly: !row.pv_half_w || row.pv_half_w[0] === row.pv_half_w[1],
          // Hourly, around a run whose start is known also per half hour.
          consumptionForecast: row.consumption_half_w?.[half] ?? row.consumption_wh,
          consumptionHourly: !row.consumption_half_w,
          // Part of it: planned load of the consumers' daily targets.
          // Per half hour also 0, so the line of a run starts and ends at the zero line.
          consumerForecast: row.consumer_half_w ? row.consumer_half_w[half] : row.consumer_wh || null,
          // The projection is hourly; around such a run it has each half.
          plannedCharge: row.planned_charge_half_w ? row.planned_charge_half_w[half] : row.planned_charge_w,
          plannedGridCharge: (row.planned_grid_charge_half_w ? row.planned_grid_charge_half_w[half] : row.planned_grid_charge_w) ?? null,
          plannedDischarge: (row.planned_discharge_half_w ? row.planned_discharge_half_w[half] : row.planned_discharge_w) ?? null,
          // With the feed-in cap the inverter curtails the export above the limit.
          exportForecast: exportOf(gridRow),
          importForecast: gridRow.grid_w === null || gridRow.grid_w === undefined ? null : Math.max(0, gridRow.grid_w),
          gridHourly: !row.grid_half_w,
          gridFriendlyLine: gridFriendlyW !== null && slot >= nowSlot && (row.pv_wh || 0) > 0 ? gridFriendlyW : null,
          peakLine: peakW,
          socCompare: !compare
            ? null
            : half
              ? comparePlan[hour]?.soc_pct ?? null
              : midpoint(comparePlan[hour - 1]?.soc_pct, comparePlan[hour]?.soc_pct),
          exportCompare: compare ? exportOf(comparePlan[hour]) : null,
          // Projected total state of charge at the end of the half hour: the
          // projection is hourly, the first half is interpolated (tooltip and
          // table; the line uses the hour ends).
          socForecast: row.soc_half_pct
            ? row.soc_half_pct[half] ?? null
            : half
              ? row.soc_pct
              : midpoint(plan[hour - 1]?.soc_pct, row.soc_pct),
          // Feed-in cap: PV level above which is capped, power above it and the curtailed part.
          capLine: row.cap_line_wh ?? null,
          capExcess: row.cap_excess_half_wh ? perHalf(row.cap_excess_half_wh[half]) : null,
          // Lost above the limit as the projection expects it (batteries full or
          // charging too slowly), split over the half hours like the excess.
          capCurtailed: (() => {
            const lost = row.cap_lost_wh;
            if (lost === undefined || lost === null) {
              return row.cap_curtailed_half_wh ? perHalf(row.cap_curtailed_half_wh[half]) : null;
            }
            const halves = row.cap_excess_half_wh || [];
            const total = (halves[0] || 0) + (halves[1] || 0);
            return perHalf(total > 0 ? (lost * (halves[half] || 0)) / total : lost / 2);
          })(),
          capLostReason: row.cap_lost_reason ?? null,
          // Measured values exist for today only.
          pvActual: today ? this._stats.pv[slot] ?? null : null,
          consumptionActual: today ? this._stats.house[slot] ?? null : null,
          socActual: today ? this._stats.soc[slot] ?? null : null,
          actualCharge: today ? this._stats.charge[slot] ?? null : null,
          actualDischarge: today ? this._stats.discharge[slot] ?? null : null,
          // The measured charging again, by where it mostly came from.
          ...(() => {
            const source = today ? chargeSource(this._stats.charge[slot], this._stats.gridCharge[slot]) : null;
            const charge = this._stats.charge[slot];
            return {
              actualGridCharge: source === "grid" ? charge : null,
              actualMixedCharge: source === "mixed" ? charge : null,
            };
          })(),
          exportActual: today ? this._stats.export[slot] ?? null : null,
          importActual: today ? this._stats.import[slot] ?? null : null,
        };
      })
    );
  }

  /** Limits of the live control for the day chart (W, null without). */
  _liveLimits() {
    return {
      gridFriendlyW: this._powerW(this._state("feed_in_limit")),
      peakW: this._powerW(this._state("peak_shaving_limit")),
    };
  }

  /** Limit lines: the choice in the legend, else hidden while more than one is drawn. */
  _applyLimitDefaults(rows) {
    const drawn = LIMIT_SERIES.filter((key) => rows.some((r) => r[key] !== null && r[key] !== undefined));
    for (const key of LIMIT_SERIES) {
      const hidden = key in this._limitChoice ? !this._limitChoice[key] : drawn.length > 1;
      if (hidden) this._hiddenSeries.add(key);
      else this._hiddenSeries.delete(key);
    }
  }

  /** Where the projected state of charge line starts: [hour of day, %]. */
  _socStart(todayPlan = this._realPlans().today) {
    if (this._chartDay === "today") {
      const soc = this._number(this._state("battery_soc_total"));
      return soc === null ? null : [this._serverParts(new Date()).hour, soc];
    }
    const last = todayPlan[todayPlan.length - 1]?.soc_pct;
    return last === null || last === undefined ? null : [0, last];
  }

  /**
   * The day chart in section "daychart"; the simulation passes its rows,
   * titles and the plan of today (start of tomorrow's state of charge).
   */
  _renderDayChart(options = {}) {
    const t = this._t;
    const rows = options.rows || this._chartRows();
    this._applyLimitDefaults(rows);
    this._socStartPlan = options.todayPlan || this._realPlans().today;
    const day = this._chartDay;
    const titles = options.titles || [t.dayChart, t.dayChartTomorrow];
    const header = `
      <div class="chart-head">
        <div><h2>${day === "today" ? titles[0] : titles[1]}</h2><span class="hint">${t.dayChartHint}</span></div>
        <div class="chart-actions">
          <div class="segmented" role="group">
            <button data-action="day-today" class="${day === "today" ? "active" : ""}" aria-pressed="${day === "today"}">${t.today}</button>
            <button data-action="day-tomorrow" class="${day === "tomorrow" ? "active" : ""}" aria-pressed="${day === "tomorrow"}">${t.tomorrow}</button>
          </div>
          <button class="link" data-action="toggle-table">${this._showTable ? t.showChart : t.showTable}</button>
        </div>
      </div>`;
    if (!rows.length) {
      this._setSection("daychart", `${header}<p class="empty">${t.noData}</p>`);
      return;
    }
    if (this._showTable) {
      this._setSection("daychart", header + this._chartTable(rows));
      return;
    }
    this._chartData = rows;
    this._laneSpans = [];
    this._setSection(
      "daychart",
      header + this._legend(rows) + this._chartSvg(rows) + (options.rows ? "" : this._targetLanes()) +
        `<div class="tooltip" id="tooltip" hidden></div>`
    );
    this._showTooltip();
  }

  _legend(rows) {
    const t = this._t;
    const has = (key) => rows.some((r) => r[key] !== null && r[key] !== undefined && r[key] !== 0);
    // A click on an entry shows or hides the series.
    const item = (key, color, label, style) => {
      if (!has(key)) return "";
      const hidden = this._hiddenSeries.has(key);
      return `<button class="legend-item${hidden ? " off" : ""}" data-action="toggle-series" data-series="${key}" aria-pressed="${!hidden}"><svg width="22" height="10">${
        style === "bar"
          ? `<rect x="4" y="0" width="14" height="10" rx="2" fill="${color}"/>`
          : style === "stripes"
          ? `${stripes(`legend-${key}`, ...color)}<rect x="4" y="0" width="14" height="10" rx="2" fill="url(#legend-${key})"/>`
          : `<line x1="1" y1="5" x2="21" y2="5" stroke="${color}" stroke-width="2" stroke-linecap="round" ${
              style === "dash"
                ? 'stroke-dasharray="4 3"'
                : style === "dot"
                  ? `stroke-dasharray="${COMPARE_DASH}"`
                  : style !== "solid"
                    ? `stroke-dasharray="${style}"`
                    : ""
            }/>`
      }</svg>${label}</button>`;
    };
    const c = this._colors;
    return `<div class="legend">
      ${item("pvForecast", c.pv, t.pvForecast, "dash")}${item("pvActual", c.pv, t.pvActual, "solid")}
      ${item("consumptionForecast", c.house, t.consumptionForecast, "dash")}${item("consumptionActual", c.house, t.consumptionActual, "solid")}
      ${item("consumerForecast", c.consumer, t.consumerForecast, "dash")}
      ${item("exportForecast", c.grid, t.exportForecast, "dash")}${item("exportActual", c.grid, t.exportActual, "solid")}
      ${item("importForecast", c.grid, t.importForecast, "dash")}${item("importActual", c.grid, t.importActual, "solid")}
      ${item("plannedCharge", `${c.battery}66`, t.plannedCharge, "bar")}${item("plannedGridCharge", `${c.grid}66`, t.plannedGridCharge, "bar")}
      ${item("actualCharge", c.battery, t.actualCharge, "bar")}${item("actualGridCharge", c.grid, t.actualGridCharge, "bar")}
      ${item("actualMixedCharge", [c.battery, c.grid], t.actualMixedCharge, "stripes")}
      ${item("plannedDischarge", `${c.battery}66`, t.plannedDischarge, "bar")}${item("actualDischarge", `${c.battery}b3`, t.actualDischarge, "bar")}
      ${item("socForecast", c.battery, t.socForecast, "dash")}${item("socActual", c.battery, t.socActual, "solid")}
      ${item("exportCompare", c.muted, t.exportCompare, "dot")}${item("socCompare", c.muted, t.socCompare, "dot")}
      ${item("capLine", greyed(c.pv, c.muted), t.capLine, LIMIT_DASH.capLine)}${item("capExcess", `${c.pv}73`, t.capExcess, "bar")}
      ${item("gridFriendlyLine", greyed(c.battery, c.muted), t.gridFriendlyLine, LIMIT_DASH.gridFriendlyLine)}
      ${item("peakLine", greyed(c.grid, c.muted), t.peakLine, LIMIT_DASH.peakLine)}
      ${item("capCurtailed", CURTAILED_COLOR, t.capCurtailed, "bar")}</div>`;
  }

  _chartSvg(rows) {
    const c = this._colors;
    // Draw in real pixels so text keeps its size on narrow screens.
    const available = this.shadowRoot.getElementById("daychart")?.clientWidth || 720;
    const width = Math.max(280, Math.round(available));
    const height = width < 500 ? 220 : 260;
    // The total state of charge is drawn on top with its own scale (0–100 %) on the right.
    const hasSoc = rows.some((r) => r.socForecast !== null && r.socForecast !== undefined) ||
      rows.some((r) => r.socCompare !== null && r.socCompare !== undefined) ||
      rows.some((r) => r.socActual !== null && r.socActual !== undefined);
    const pad = { left: 52, right: hasSoc ? 46 : 22, top: 10, bottom: 26 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    // 0 % on the 0 W line (grid import is drawn below it).
    const ys = (value) => zeroY - (Math.max(0, Math.min(100, value)) / 100) * (zeroY - pad.top);
    const plotBottom = pad.top + plotH;
    const shown = (key) => !this._hiddenSeries.has(key);
    // The scale follows the series shown.
    const scaled = [
      "pvForecast", "consumptionForecast", "consumerForecast", "plannedCharge", "actualCharge", "pvActual", "consumptionActual",
      "exportForecast", "exportActual", "exportCompare",
    ].filter(shown);
    const values = rows.flatMap((r) => scaled.map((key) => r[key]));
    // The PV limit of the feed-in cap is always drawn completely (hide it in
    // the legend to get a smaller scale), the energy above it on top.
    if (shown("capLine")) for (const r of rows) if (r.capLine !== null && r.capLine !== undefined) values.push(r.capLine);
    if (shown("capExcess") || shown("capCurtailed")) {
      for (const r of rows) if (r.capExcess > 0) values.push(r.capLine + r.capExcess);
    }
    if (shown("gridFriendlyLine")) for (const r of rows) if (r.gridFriendlyLine !== null) values.push(r.gridFriendlyLine);
    const max = Math.max(100, ...values.filter((v) => v !== null && v !== undefined));
    // Grid import and its limit below the zero line, only where there is any.
    const below = [...NEGATIVE_SERIES, ...NEGATIVE_BARS].filter(shown)
      .filter((key) => key === "peakLine" || rows.some((r) => r[key] > 0))
      .flatMap((key) => rows.map((r) => r[key]))
      .filter((v) => v !== null && v !== undefined);
    const low = below.length ? Math.max(0, ...below) : 0;
    const step = niceStep((max + low) / 4);
    const top = Math.ceil(max / step) * step;
    const bottom = low > 0 ? -Math.ceil(low / step) * step : 0;
    const x = (hour) => pad.left + (hour / 24) * plotW;
    const y = (value) => pad.top + plotH - ((value - bottom) / (top - bottom)) * plotH;
    const zeroY = y(0);
    this._chartGeometry = { pad, plotW, width };
    const socLines = [];
    if (hasSoc) {
      for (const v of [0, 25, 50, 75, 100]) {
        socLines.push(`<text x="${width - pad.right + 6}" y="${ys(v) + 4}" text-anchor="start" class="tick">${escapeHtml(this._percent(v))}</text>`);
      }
      const start = this._socStart(this._socStartPlan);
      // Forecast points at the end of each hour (second half hour rows).
      const hourEnds = rows.filter((r) => r.slot % 2 === 1);
      const forecast = runs(hourEnds, "socForecast").map((run) => run.map((r) => [x(r.hour + 0.5), ys(r.socForecast)]));
      if (start && forecast.length) forecast[0].unshift([x(start[0]), ys(start[1])]);
      const actual = runs(rows, "socActual").map((run) => run.map((r) => [x(r.hour + 0.25), ys(r.socActual)]));
      // The comparison first, so the simulation is drawn on top.
      if (shown("socCompare")) {
        const compare = runs(hourEnds, "socCompare").map((run) => run.map((r) => [x(r.hour + 0.5), ys(r.socCompare)]));
        socLines.push(polylines(compare, c.muted, COMPARE_DASH));
      }
      if (shown("socForecast")) socLines.push(polylines(forecast, c.battery, true));
      if (shown("socActual")) socLines.push(polylines(actual, c.battery, false));
    }

    const gridLines = [];
    for (let v = bottom; v <= top; v += step) {
      gridLines.push(`<line x1="${pad.left}" x2="${width - pad.right}" y1="${y(v)}" y2="${y(v)}" stroke="${v === 0 ? c.axis : c.grid_line}" stroke-width="1"/>
        <text x="${pad.left - 6}" y="${y(v) + 4}" text-anchor="end" class="tick">${escapeHtml(this._watts(Math.abs(v)))}</text>`);
    }
    const labelled = width < 500 ? [0, 6, 12, 18, 24] : [0, 3, 6, 9, 12, 15, 18, 21, 24];
    const hourTicks = labelled
      .map((h) => `<text x="${x(h)}" y="${height - 8}" text-anchor="middle" class="tick">${String(h).padStart(2, "0")}:00</text>`)
      .join("");
    // A faint vertical line per hour (solid where labelled) and a mark on the time axis.
    const hourLines = Array.from({ length: 25 }, (_, h) => {
      const solid = labelled.includes(h);
      return `<line x1="${x(h)}" x2="${x(h)}" y1="${pad.top}" y2="${plotBottom}" stroke="${c.grid_line}" stroke-width="1"${
        solid ? "" : ' stroke-dasharray="2 4"'
      }/><line x1="${x(h)}" x2="${x(h)}" y1="${plotBottom}" y2="${plotBottom + 4}" stroke="${c.axis}" stroke-width="1"/>`;
    }).join("");
    const slot = plotW / 48;
    // Per half hour the planned charging (light) on the left, the measured one on the right.
    const gap = slot > 8 ? 1 : 0.5;
    const barW = Math.max(1, slot / 2 - gap);
    const bar = (r, key, offset, color) => {
      const h = Math.max(1, zeroY - y(r[key]));
      return `<path d="${roundedTopBar(x(r.hour) + offset, y(r[key]), barW, h)}" fill="${color}"/>`;
    };
    // The planned charging from the grid on top of the part from PV.
    const plannedBar = (r) => {
      const fromGrid = shown("plannedGridCharge") ? Math.min(r.plannedGridCharge || 0, r.plannedCharge) : 0;
      if (!fromGrid) return bar(r, "plannedCharge", gap / 2, `${c.battery}66`);
      const left = x(r.hour) + gap / 2;
      const split = y(r.plannedCharge - fromGrid);
      return `${fromGrid < r.plannedCharge ? `<rect x="${left}" y="${split}" width="${barW}" height="${Math.max(0, zeroY - split)}" fill="${c.battery}66"/>` : ""}<path d="${roundedTopBar(
        left, y(r.plannedCharge), barW, Math.max(1, (fromGrid < r.plannedCharge ? split : zeroY) - y(r.plannedCharge))
      )}" fill="${c.grid}66"/>`;
    };
    // The measured charging in the colour of its source, striped when both charged.
    const actualColor = (r) =>
      r.actualGridCharge && shown("actualGridCharge") ? c.grid : r.actualMixedCharge && shown("actualMixedCharge") ? "url(#chart-stripes)" : c.battery;
    // Discharging hangs below the zero line, planned and measured side by side like the charging.
    const barDown = (r, key, offset, color) =>
      `<path d="${roundedBottomBar(x(r.hour) + offset, zeroY, barW, Math.max(1, y(-r[key]) - zeroY))}" fill="${color}"/>`;
    const bars = rows
      .map((r) =>
        (r.plannedCharge > 0 && shown("plannedCharge") ? plannedBar(r) : "") +
        (r.actualCharge > 0 && shown("actualCharge") ? bar(r, "actualCharge", slot / 2 + gap / 2, actualColor(r)) : "") +
        (r.plannedDischarge > 0 && shown("plannedDischarge") ? barDown(r, "plannedDischarge", gap / 2, `${c.battery}66`) : "") +
        (r.actualDischarge > 0 && shown("actualDischarge") ? barDown(r, "actualDischarge", slot / 2 + gap / 2, `${c.battery}b3`) : "")
      )
      .join("");
    // Hourly values (both halves equal) get one point in the middle of the hour
    // instead of two, so the line has no steps.
    const hourlyKeys = {
      consumptionForecast: (r) => r.consumptionHourly,
      consumerForecast: (r) => r.consumptionHourly,
      capLine: () => true,
      exportForecast: (r) => r.gridHourly,
      exportCompare: () => true,
      importForecast: (r) => r.gridHourly,
      pvForecast: (r) => r.pvHourly,
    };
    const path = (key, color, dash) => {
      if (!shown(key)) return "";
      if (NEGATIVE_SERIES.includes(key) && !rows.some((r) => r[key] > 0)) return "";
      const sign = NEGATIVE_SERIES.includes(key) ? -1 : 1;
      const hourly = hourlyKeys[key] || (() => false);
      const points = rows.filter((r) => !hourly(r) || r.slot % 2 === 0);
      return polylines(
        runs(points, key).map((run) => run.map((r) => [x(r.hour + (hourly(r) ? 0.5 : 0.25)), y(sign * r[key])])),
        color,
        dash
      );
    };
    // A limit as a level over the half hours it applies to, with its value at
    // the right end on the side its series does not reach (the import stays
    // above the line of peak shaving), inside the plot.
    const level = (key, color) => {
      if (!shown(key)) return "";
      const sign = NEGATIVE_SERIES.includes(key) ? -1 : 1;
      const all = runs(rows, key);
      const last = all.at(-1)?.at(-1);
      let label = "";
      if (last) {
        const lineY = y(sign * last[key]);
        const below = sign < 0 ? lineY + 13 <= plotBottom - 2 : lineY - 5 < pad.top + 10;
        label = `<text x="${x(last.hour + 0.5) - 2}" y="${below ? lineY + 13 : lineY - 5}" class="tick" text-anchor="end" style="fill:${color}">${escapeHtml(this._watts(last[key]))}</text>`;
      }
      return label + all
        .map((run) => {
          const segments = [];
          let start = run[0];
          for (let i = 1; i <= run.length; i++) {
            if (i < run.length && run[i][key] === start[key]) continue;
            const end = run[i - 1];
            segments.push(`<line x1="${x(start.hour)}" x2="${x(end.hour + 0.5)}" y1="${y(sign * start[key])}" y2="${y(sign * start[key])}"
              stroke="${color}" stroke-width="2" stroke-linecap="round" stroke-dasharray="${LIMIT_DASH[key]}"/>`);
            start = run[i];
          }
          return segments.join("");
        })
        .join("");
    };
    // Energy above the feed-in limit as a bar on the limit line, the curtailed part on top.
    const capBars = rows
      .filter((r) => r.capExcess > 0 && (shown("capExcess") || shown("capCurtailed")))
      .map((r) => {
        const capW = Math.max(1, slot - 2 * gap);
        const base = y(r.capLine);
        const top = y(r.capLine + r.capExcess);
        const curtailed = r.capCurtailed > 0 ? y(r.capLine + r.capExcess - r.capCurtailed) : top;
        return `${shown("capExcess") ? `<rect x="${x(r.hour) + gap}" y="${top}" width="${capW}" height="${Math.max(1, base - top)}" fill="${c.pv}" fill-opacity="0.45"/>` : ""}${
          curtailed > top && shown("capCurtailed") ? `<rect x="${x(r.hour) + gap}" y="${top}" width="${capW}" height="${curtailed - top}" fill="${CURTAILED_COLOR}"/>` : ""
        }`;
      })
      .join("");
    const capLine = !shown("capLine") ? "" : polylines(
      runs(
        rows.filter((r) => r.slot % 2 === 0),
        "capLine"
      ).map((run) => run.map((r) => [x(r.hour + 0.5), y(r.capLine)])),
      greyed(c.pv, c.muted),
      LIMIT_DASH.capLine
    );
    const nowHour = this._serverParts(new Date()).hour;
    const showNow = this._chartDay === "today";
    return `
      <div class="chart-wrap"><svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" class="chart" role="img" aria-label="${this._t.dayChart}">
        ${stripes("chart-stripes", c.battery, c.grid)}${hourLines}${gridLines.join("")}${hourTicks}${bars}${capBars}${capLine}
        ${path("pvForecast", c.pv, true)}${path("pvActual", c.pv, false)}
        ${path("consumptionForecast", c.house, true)}${path("consumptionActual", c.house, false)}
        ${path("consumerForecast", c.consumer, true)}
        ${path("exportCompare", c.muted, COMPARE_DASH)}${path("exportForecast", c.grid, true)}${path("exportActual", c.grid, false)}
        ${path("importForecast", c.grid, true)}${path("importActual", c.grid, false)}
        ${level("gridFriendlyLine", greyed(c.battery, c.muted))}${level("peakLine", greyed(c.grid, c.muted))}
        ${socLines.join("")}
        ${showNow ? `<line x1="${x(nowHour)}" x2="${x(nowHour)}" y1="${pad.top}" y2="${plotBottom}" stroke="${c.muted}" stroke-dasharray="2 3"/>
        <text x="${x(nowHour) + 4}" y="${pad.top + 10}" class="tick">${this._t.now}</text>` : ""}
        <line id="crosshair" x1="0" x2="0" y1="${pad.top}" y2="${plotBottom}" stroke="${c.muted}" visibility="hidden"/>
        <rect class="hit" x="${pad.left}" y="${pad.top}" width="${plotW}" height="${plotBottom - pad.top}" fill="transparent"/>
      </svg></div>`;
  }

  /** Swatch style of a part of a daily target lane (legend and tooltip). */
  _laneSwatch(kind) {
    const c = this._colors;
    return {
      period: `background:${c.consumer};opacity:0.3`,
      net: `border:2px dashed ${c.consumer};box-sizing:border-box`,
      release: `background:${c.consumer};opacity:0.6`,
      surplus: `border:2px solid ${c.pv};box-sizing:border-box`,
      forced: `background:${c.consumer};opacity:0.9`,
      running: `background:repeating-linear-gradient(45deg, ${c.consumer} 0 2px, transparent 2px 4px)`,
      deadline: `background:${c.consumer};width:2px`,
    }[kind];
  }

  /** Per consumer with a daily target a lane under the day chart, on the time
   * axis of the chart: its period (faint), the release (the planned surplus
   * window and the window before the forced run as one span where they
   * overlap), the surplus window outlined, the forced run and the deadline.
   * Under the safety net its replacement target is outlined dashed, with a
   * dashed line at its end; release and forced run then refer to it.
   * While a hot water charge runs the release it started in stays, the
   * release still to come and the forced run give way to the charge until
   * about the target temperature; an interrupted charge brings them back.
   * The spans are kept in _laneSpans for the tooltip of the day chart. */
  _targetLanes() {
    const geometry = this._chartGeometry;
    if (!geometry) return "";
    const t = this._t;
    const c = this._colors;
    const { pad, plotW, width } = geometry;
    const hourOf = (iso) => this._chartHour(iso);
    const x = (hour) => pad.left + (Math.max(0, Math.min(24, hour)) / 24) * plotW;
    const visible = (from, until) => until > 0 && from < 24 && until > from;
    const lanes = [];
    const kinds = new Set();
    for (const consumer of this._config.consumers || []) {
      const attrs = this._state("planned_power", consumer.device_id)?.attributes || {};
      if (!attrs.target_type || attrs.target_type === "none" || !attrs.target_deadline) continue;
      if (this._state("consumer_control", consumer.device_id)?.state === "off") continue;
      const end = hourOf(attrs.target_deadline);
      // A temperature target without an earliest start applies from midnight.
      const start = attrs.target_earliest ? hourOf(attrs.target_earliest) : attrs.target_type === "temperature" ? Math.floor(end / 24) * 24 : end - 24;
      // Safety net: the replacement target, to which the latest start and window then refer.
      const net = attrs.target_net_until ? [hourOf(attrs.target_net_since), hourOf(attrs.target_net_until)] : null;
      if ((end <= 0 || start >= 24) && !(net && visible(...net))) continue;
      const runTo = net ? net[1] : end;
      const done = attrs.target_mode === "done";
      const source = this._state("target_source", consumer.device_id)?.state;
      // Also a reached target, if its storage cools below the minimum by the deadline.
      const latest = source !== "surplus" && attrs.target_latest_start ? hourOf(attrs.target_latest_start) : null;
      const opens = latest !== null && attrs.target_window_opens ? hourOf(attrs.target_window_opens) : null;
      const runEnd = latest !== null ? Math.min(runTo, latest + (attrs.target_run_s ? attrs.target_run_s / 3600 : runTo - latest)) : null;
      const clock = (hour) => this._axisClock(hour);
      const label = (template, from, until) => template.replace("{from}", clock(from)).replace("{until}", clock(until));
      const surplus = attrs.target_surplus_window ? attrs.target_surplus_window.map(hourOf) : null;
      // A hot water charge running in the period (not one the heat pump started on its own before it).
      const nowHour = hourOf(new Date().toISOString());
      const running = Boolean(attrs.hot_water_active) && !done && attrs.target_mode !== "waiting";
      const runUntil = running && attrs.target_run_s ? nowHour + attrs.target_run_s / 3600 : null;
      // Released for the surplus window (with the source "surplus only" just
      // shown) and before the forced run; while running only up to now.
      const releases = [];
      if (surplus && source !== "surplus") releases.push([...surplus]);
      if (opens !== null && latest > opens) releases.push([opens, latest]);
      const merged = [];
      for (const [from, until] of releases.filter(([from]) => !running || from <= nowHour).sort((a, b) => a[0] - b[0])) {
        const last = merged[merged.length - 1];
        if (last && from <= last[1]) last[1] = Math.max(last[1], until);
        else merged.push([from, until]);
      }
      const forced = latest !== null && !running ? [latest, runEnd] : null;
      // Ordered from the most specific span, which the tooltip shows.
      const parts = [];
      const part = (kind, from, until, template, outline = false) => {
        if (visible(from, until)) parts.push({ kind, from, until, outline, label: label(template, from, until) });
      };
      if (runUntil !== null) part("running", nowHour, runUntil, t.laneRunning);
      if (forced) part("forced", ...forced, t.laneForced);
      if (surplus) part("surplus", ...surplus, t.laneSurplus, true);
      for (const [from, until] of merged) part("release", from, until, t.laneWindow);
      // Its own control starts a charge only below this temperature (switching differential).
      const below = attrs.target_start_below_c;
      const startBelow = below === null || below === undefined
        ? ""
        : `, ${t.targetStartBelow.replace(
            "{temperature}",
            `${new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 1 }).format(below)} °C`
          )}`;
      if (net) part("net", ...net, `${t.laneNet}${startBelow}`, true);
      part("period", start, end, done ? `${t.lanePeriod} · ${t.laneDone}` : t.lanePeriod);
      if (!parts.length) continue;
      this._laneSpans.push({
        name: consumer.name,
        spans: parts.map(({ from, until, kind, label }) => ({ from, until, swatch: this._laneSwatch(kind), label })),
      });
      const rect = ({ kind, from, until, outline, label }) => {
        kinds.add(kind);
        const fill = {
          period: `fill="${c.consumer}" fill-opacity="0.18"`,
          release: `fill="${c.consumer}" fill-opacity="0.45"`,
          forced: `fill="${c.consumer}" fill-opacity="0.9"`,
          running: `fill="url(#lane-running)"`,
        }[kind];
        const stroke = kind === "net" ? `stroke="${c.consumer}" stroke-dasharray="3 2"` : `stroke="${c.pv}"`;
        const shape = outline
          ? `x="${x(from) + 0.75}" y="0.75" width="${Math.max(2, x(until) - x(from) - 1.5)}" height="8.5" fill="none" ${stroke} stroke-width="1.5"`
          : `x="${x(from)}" y="0" width="${Math.max(2, x(until) - x(from))}" height="10" ${fill}`;
        return `<rect ${shape} rx="3"><title>${escapeHtml(`${consumer.name}: ${label}`)}</title></rect>`;
      };
      // Drawn from the background up: the outline of the surplus window on top.
      const order = ["period", "release", "forced", "running", "net", "surplus"];
      const shapes = [...parts].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind)).map(rect);
      if (end > 0 && end <= 24) {
        kinds.add("deadline");
        shapes.push(`<line x1="${x(end)}" x2="${x(end)}" y1="-3" y2="13" stroke="${c.consumer}" stroke-width="2"/>`);
      }
      if (net && net[1] > 0 && net[1] <= 24) {
        shapes.push(`<line x1="${x(net[1])}" x2="${x(net[1])}" y1="-3" y2="13" stroke="${c.consumer}" stroke-width="2" stroke-dasharray="3 2"/>`);
      }
      lanes.push({ name: `${consumer.name}${done ? ` · ${t.laneDone}` : ""}`, shapes: shapes.join("") });
    }
    if (!lanes.length) return "";
    const laneH = 30;
    const height = lanes.length * laneH + 4;
    const legend = ["period", "net", "release", "surplus", "forced", "running", "deadline"]
      .filter((kind) => kinds.has(kind))
      .map((kind) => `<span><span class="swatch" style="${this._laneSwatch(kind)}"></span>${escapeHtml(t.laneLegend[kind])}</span>`)
      .join("");
    return `<div class="lanes"><h3 class="lanes-title">${t.lanesTitle}</h3><svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" class="chart" role="img" aria-label="${escapeHtml(t.lanesTitle)}">
      <defs><pattern id="lane-running" patternUnits="userSpaceOnUse" width="4" height="4" patternTransform="rotate(45)"><rect width="2" height="4" fill="${c.consumer}"/></pattern></defs>
      ${lanes
        .map(
          (lane, i) => `<g transform="translate(0 ${i * laneH})"><text x="${pad.left}" y="9" class="tick">${escapeHtml(lane.name)}</text>
            <g transform="translate(0 14)"><line x1="${pad.left}" x2="${width - pad.right}" y1="5" y2="5" stroke="${c.grid_line}"/>${lane.shapes}</g></g>`
        )
        .join("")}</svg><div class="lanes-legend" style="padding-left:${(pad.left / width) * 100}%">${legend}</div></div>`;
  }

  _chartTable(rows) {
    const t = this._t;
    const cell = (v) => (v === null || v === undefined ? "–" : escapeHtml(this._watts(v)));
    const percent = (v) => (v === null || v === undefined ? "–" : escapeHtml(this._percent(v)));
    const cap = rows.some((r) => r.capLine !== null && r.capLine !== undefined);
    const has = (key) => rows.some((r) => r[key] !== null && r[key] !== undefined && r[key] !== 0);
    // Grid import and the limits only where there are any.
    const extra = ["importForecast", "importActual", "gridFriendlyLine", "peakLine"].filter(has);
    return `<div class="table-wrap"><table>
      <thead><tr><th>${t.hour}</th><th>${t.pvForecast}</th><th>${t.pvActual}</th><th>${t.consumptionForecast}</th>
      <th>${t.consumptionActual}</th><th>${t.consumerForecast}</th><th>${t.exportForecast}</th><th>${t.exportActual}</th><th>${t.plannedCharge}</th><th>${t.plannedGridCharge}</th><th>${t.actualChargeTotal}</th><th>${t.plannedDischarge}</th><th>${t.actualDischarge}</th><th>${t.socForecast}</th><th>${t.socActual}</th>
      ${cap ? `<th>${t.capLine}</th><th>${t.capExcess}</th><th>${t.capCurtailed}</th>` : ""}${extra.map((key) => `<th>${t[key]}</th>`).join("")}</tr></thead>
      <tbody>${rows
        .map(
          (r) => `<tr><td>${slotTime(r.slot)}</td><td>${cell(r.pvForecast)}</td><td>${cell(r.pvActual)}</td>
          <td>${cell(r.consumptionForecast)}</td><td>${cell(r.consumptionActual)}</td><td>${cell(r.consumerForecast)}</td><td>${cell(r.exportForecast)}</td><td>${cell(r.exportActual)}</td><td>${cell(r.plannedCharge)}</td><td>${cell(r.plannedGridCharge)}</td><td>${cell(r.actualCharge)}</td><td>${cell(r.plannedDischarge)}</td><td>${cell(r.actualDischarge)}</td>
          <td>${percent(r.socForecast)}</td><td>${percent(r.socActual)}</td>${
            cap ? `<td>${cell(r.capLine)}</td><td>${cell(r.capExcess)}</td><td>${cell(r.capCurtailed)}</td>` : ""
          }${extra.map((key) => `<td>${cell(r[key])}</td>`).join("")}</tr>`
        )
        .join("")}</tbody></table></div>`;
  }

  _onChartHover(event) {
    const svg = event.target.closest?.("svg.chart");
    if (!svg || !this._chartData || !this._chartGeometry) return;
    const { pad, plotW, width } = this._chartGeometry;
    const rect = svg.getBoundingClientRect();
    const viewX = ((event.clientX - rect.left) / rect.width) * width;
    // Kept, so the tooltip survives a redraw of the chart with new data.
    this._tooltipAt = { slot: Math.floor(((viewX - pad.left) / plotW) * 48), clientY: event.clientY };
    this._showTooltip();
  }

  _showTooltip() {
    const svg = this.shadowRoot.querySelector("svg.chart");
    if (!svg || !this._tooltipAt || !this._chartData || !this._chartGeometry) return;
    const { pad, plotW, width } = this._chartGeometry;
    const rect = svg.getBoundingClientRect();
    const { slot, clientY } = this._tooltipAt;
    const row = this._chartData[slot];
    const tooltip = this.shadowRoot.getElementById("tooltip");
    const crosshair = this.shadowRoot.getElementById("crosshair");
    if (!row || !tooltip) {
      this._hideTooltip();
      return;
    }
    const cx = pad.left + ((slot + 0.5) / 48) * plotW;
    crosshair.setAttribute("x1", cx);
    crosshair.setAttribute("x2", cx);
    crosshair.setAttribute("visibility", "visible");
    const t = this._t;
    const c = this._colors;
    // Lines get the stroke of the legend ("dash": forecast, "solid": measured,
    // else the dash pattern), bars and areas a filled field.
    const mark = (color, line) =>
      line
        ? `<svg class="swatch-line" width="14" height="10"><line x1="1" y1="5" x2="13" y2="5" stroke="${color}" stroke-width="2" stroke-linecap="round" ${
            line === "solid" ? "" : `stroke-dasharray="${line === "dash" ? "4 3" : line}"`
          }/></svg>`
        : `<span class="swatch" style="background:${color}"></span>`;
    const entry = (color, label, value, line) =>
      value === null || value === undefined
        ? ""
        : `<div>${mark(color, line)}${label}<b>${escapeHtml(this._watts(value))}</b></div>`;
    // Series hidden in the legend are left out.
    const v = (key) => (this._hiddenSeries.has(key) ? null : row[key]);
    const stripesCss = `repeating-linear-gradient(45deg, ${c.battery} 0 2px, ${c.grid} 2px 4px)`;
    const actual = v("actualGridCharge")
      ? entry(c.grid, t.actualGridCharge, v("actualCharge"))
      : v("actualMixedCharge")
        ? entry(stripesCss, t.actualMixedCharge, v("actualCharge"))
        : entry(c.battery, t.actualCharge, v("actualCharge"));
    const percentEntry = (color, label, value, line) =>
      value === null || value === undefined
        ? ""
        : `<div>${mark(color, line)}${label}<b>${escapeHtml(this._percent(value))}</b></div>`;
    // Consumers whose daily target has a span in this half hour.
    const laneEntries = (this._laneSpans || [])
      .map((lane) => {
        const span = lane.spans.find((s) => s.from < (slot + 1) / 2 && s.until > slot / 2);
        return span
          ? `<div><span class="swatch" style="${span.swatch}"></span>${escapeHtml(
              lane.name
            )}<b>${escapeHtml(span.label)}</b></div>`
          : "";
      })
      .join("");
    tooltip.innerHTML = `<div class="tt-title">${slotTime(slot)}–${slotTime(slot + 1)}</div>
      ${entry(c.pv, t.pvForecast, v("pvForecast"), "dash")}${entry(c.pv, t.pvActual, v("pvActual"), "solid")}
      ${entry(c.house, t.consumptionForecast, v("consumptionForecast"), "dash")}${entry(c.house, t.consumptionActual, v("consumptionActual"), "solid")}
      ${entry(c.consumer, t.consumerForecast, v("consumerForecast"), "dash")}
      ${v("importForecast") > 0 ? "" : entry(c.grid, t.exportForecast, v("exportForecast"), "dash")}${v("importActual") > 0 ? "" : entry(c.grid, t.exportActual, v("exportActual"), "solid")}
      ${v("importForecast") > 0 ? entry(c.grid, t.importForecast, v("importForecast"), "dash") : ""}${v("importActual") > 0 ? entry(c.grid, t.importActual, v("importActual"), "solid") : ""}
      ${entry(greyed(c.pv, c.muted), t.capLine, v("capLine"), LIMIT_DASH.capLine)}${entry(greyed(c.battery, c.muted), t.gridFriendlyLine, v("gridFriendlyLine"), LIMIT_DASH.gridFriendlyLine)}${entry(greyed(c.grid, c.muted), t.peakLine, v("peakLine"), LIMIT_DASH.peakLine)}
      ${entry(c.battery, t.plannedCharge, v("plannedCharge"))}${v("plannedGridCharge") > 0 ? entry(c.grid, t.plannedGridCharge, v("plannedGridCharge")) : ""}${actual}
      ${v("plannedDischarge") > 0 ? entry(`${c.battery}66`, t.plannedDischarge, v("plannedDischarge")) : ""}${v("actualDischarge") > 0 ? entry(`${c.battery}b3`, t.actualDischarge, v("actualDischarge")) : ""}
      ${percentEntry(c.battery, t.socForecast, v("socForecast"), "dash")}${percentEntry(c.battery, t.socActual, v("socActual"), "solid")}
      ${entry(c.muted, t.exportCompare, v("exportCompare"), COMPARE_DASH)}${percentEntry(c.muted, t.socCompare, v("socCompare"), COMPARE_DASH)}
      ${v("capExcess") > 0 ? entry(c.pv, t.capExcess, v("capExcess")) : ""}${
        v("capCurtailed") > 0
          ? entry(
              CURTAILED_COLOR,
              row.capLostReason ? `${t.capCurtailed} (${t.capLostReasons[row.capLostReason]})` : t.capCurtailed,
              v("capCurtailed")
            )
          : ""
      }${laneEntries}`;
    tooltip.hidden = false;
    // Position relative to the chart card, next to the cursor.
    const card = this.shadowRoot.getElementById("daychart").getBoundingClientRect();
    const left = (cx / width) * rect.width + (rect.left - card.left);
    const flip = left > card.width * 0.6;
    const top = Math.min(clientY - card.top + 12, card.height - tooltip.offsetHeight - 8);
    tooltip.style.left = `${flip ? left - tooltip.offsetWidth - 12 : left + 12}px`;
    tooltip.style.top = `${Math.max(0, top)}px`;
  }

  _hideTooltip() {
    this._tooltipAt = null;
    const tooltip = this.shadowRoot?.getElementById("tooltip");
    if (tooltip) tooltip.hidden = true;
    this.shadowRoot?.getElementById("crosshair")?.setAttribute("visibility", "hidden");
  }

  // --- price chart ----------------------------------------------------------------
  //
  // Below the day chart (overview and simulation), on the same time axis: the
  // price of a kWh with the current tariff per quarter hour (import, feed-in
  // credit; in the simulation with the tariffs chosen there) and the market
  // price. Only shown when a tariff exists.

  async _loadPrices(day, tariffs) {
    const state = this._prices;
    state.loading = true;
    try {
      const result = await this._hass.callWS({ type: `${DOMAIN}/price_chart`, day, ...tariffs });
      Object.assign(state, { day, result, at: Date.now() });
    } catch (err) {
      console.error("SLEMS: prices failed", err);
      Object.assign(state, { day, result: { available: false }, at: Date.now() });
    }
    state.loading = false;
    this._sections.pricechart = undefined;
    this._queueRender();
  }

  _renderPriceChart() {
    const state = this._prices;
    const day = this._chartDay;
    // New prices for another day, every 15 minutes, after midnight and when
    // fetching the market prices or the price aware control is switched.
    const switches = `${this._state("market_prices")?.state}/${this._state("price_control")?.state}`;
    const form = this._tab === "simulation" ? this._sim.form : null;
    const tariffs = { import_tariff: form?.import_tariff || "", export_tariff: form?.export_tariff || "" };
    const tariffKey = `${tariffs.import_tariff}/${tariffs.export_tariff}`;
    const stale =
      state.switches !== switches ||
      state.tariffs !== tariffKey ||
      state.day !== day ||
      Date.now() - state.at > 15 * 60 * 1000 ||
      (state.result?.slots?.length && !state.result.slots[0].start.startsWith(this._serverDate(day)));
    if (stale && !state.loading && this._hass) {
      state.switches = switches;
      state.tariffs = tariffKey;
      this._loadPrices(day, tariffs);
    }
    const result = state.day === day ? state.result : null;
    if (!result?.available) {
      // The prices of the other day are on their way: what is shown stays
      // until they are here. An empty card shortens the page, and a view
      // scrolled far down jumps.
      if (!(state.loading && state.day !== day)) this._setSection("pricechart", "");
      return;
    }
    const t = this._t;
    const slots = result.slots.map((slot) => ({
      ...slot,
      hour: Number(slot.start.slice(11, 13)) + Number(slot.start.slice(14, 16)) / 60,
    }));
    this._priceData = slots;
    const has = (key) => slots.some((slot) => slot[key] !== null && slot[key] !== undefined);
    const c = this._colors;
    const series = [
      ["import", c.house, t.priceImport.replace("{tariff}", result.tariff), false],
      ["export", c.grid, t.priceExport.replace("{tariff}", result.export_tariff || result.tariff), false],
      ["spot", c.muted, t.priceSpot, true],
    ].filter(([key]) => has(key));
    this._priceSeries = series;
    const legend = `<div class="legend">${series
      .map(
        ([, color, label, dashed]) =>
          `<span class="legend-item"><svg width="22" height="10"><line x1="1" y1="5" x2="21" y2="5" stroke="${color}" stroke-width="2" stroke-linecap="round"${
            dashed ? ' stroke-dasharray="4 3"' : ""
          }/></svg>${escapeHtml(label)}</span>`
      )
      .join("")}</div>`;
    const body = this._showTable
      ? this._priceTable(slots, series)
      : this._priceSvg(slots, series) + `<div class="tooltip" id="pricetip" hidden></div>`;
    const source =
      (slots.some((slot) => slot.estimated) ? `<p class="hint">${escapeHtml(t.priceEstimated)}</p>` : "") +
      (result.attribution ? `<p class="hint">${escapeHtml(t.tariffSource.replace("{source}", result.attribution))}</p>` : "");
    this._setSection(
      "pricechart",
      `<section class="card"><h2>${escapeHtml(t.priceTitle)}</h2><span class="hint">${escapeHtml(t.priceHint.replace("{minor}", this._minor()))}</span>
        ${legend}${body}${source}</section>`
    );
  }


  /** Currency set in Home Assistant (Settings → System → General). */
  _currency() {
    return (this._hass?.config?.currency || "EUR").toUpperCase();
  }

  /** Symbol of a hundredth of the currency (ct, Rp., …). */
  _minor() {
    return { EUR: "ct", CHF: "Rp.", GBP: "p", USD: "¢" }[this._currency()] || "ct";
  }

  _priceNumber(value) {
    const language = this._hass?.locale?.language || "en";
    return `${new Intl.NumberFormat(language, { minimumFractionDigits: 1, maximumFractionDigits: 1 }).format(value)} ${this._minor()}`;
  }

  _priceSvg(slots, series) {
    const c = this._colors;
    // The same margins as the day chart, so the hours are aligned.
    const geometry = this._chartGeometry;
    const available = this.shadowRoot.getElementById("pricechart")?.clientWidth || 720;
    const width = geometry?.width || Math.max(280, Math.round(available));
    const pad = { left: geometry?.pad.left ?? 52, right: geometry?.pad.right ?? 22, top: 10, bottom: 26 };
    const height = width < 500 ? 150 : 180;
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const values = slots.flatMap((slot) => series.map(([key]) => slot[key])).filter((v) => v !== null && v !== undefined);
    const low = Math.min(0, ...values);
    const high = Math.max(1, ...values);
    const step = niceStep((high - low) / 4);
    const bottom = Math.floor(low / step) * step;
    const top = Math.ceil(high / step) * step;
    const x = (hour) => pad.left + (hour / 24) * plotW;
    const y = (value) => pad.top + plotH - ((value - bottom) / (top - bottom)) * plotH;
    this._priceGeometry = { pad, plotW, width };
    const gridLines = [];
    for (let v = bottom; v <= top + step / 2; v += step) {
      gridLines.push(`<line x1="${pad.left}" x2="${width - pad.right}" y1="${y(v)}" y2="${y(v)}" stroke="${
        Math.abs(v) < step / 2 ? c.axis : c.grid_line
      }" stroke-width="1"/><text x="${pad.left - 6}" y="${y(v) + 4}" text-anchor="end" class="tick">${escapeHtml(this._priceNumber(v))}</text>`);
    }
    const labelled = width < 500 ? [0, 6, 12, 18, 24] : [0, 3, 6, 9, 12, 15, 18, 21, 24];
    const hourTicks = labelled
      .map((h) => `<text x="${x(h)}" y="${height - 8}" text-anchor="middle" class="tick">${String(h).padStart(2, "0")}:00</text>`)
      .join("");
    const hourLines = labelled
      .map((h) => `<line x1="${x(h)}" x2="${x(h)}" y1="${pad.top}" y2="${pad.top + plotH}" stroke="${c.grid_line}" stroke-width="1"/>`)
      .join("");
    // A step per quarter hour; a gap where a price is missing. Estimated
    // prices (after the last known market price) are drawn faint.
    const stepLine = (key, color, dashed) => {
      const parts = { known: [], estimated: [] };
      let open = null;
      slots.forEach((slot, index) => {
        const value = slot[key];
        if (value === null || value === undefined) {
          open = null;
          return;
        }
        const kind = slot.estimated ? "estimated" : "known";
        const next = slots[index + 1];
        const end = next && next.hour > slot.hour ? next.hour : slot.hour + 0.25;
        const yv = y(value).toFixed(1);
        parts[kind].push(open === kind ? `V${yv}` : `M${x(slot.hour).toFixed(1)} ${yv}`, `H${x(end).toFixed(1)}`);
        open = kind;
      });
      return Object.entries(parts)
        .filter(([, path]) => path.length)
        .map(
          ([kind, path]) =>
            `<path d="${path.join(" ")}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round"${
              dashed ? ' stroke-dasharray="4 3"' : ""
            }${kind === "estimated" ? ' opacity="0.4"' : ""}/>`
        )
        .join("");
    };
    // The market price first, so the tariff prices are drawn on top.
    const lines = [...series].reverse().map(([key, color, , dashed]) => stepLine(key, color, dashed)).join("");
    let now = "";
    if (this._chartDay === "today") {
      const nx = x(this._serverParts(new Date()).hour);
      now = `<line x1="${nx}" x2="${nx}" y1="${pad.top}" y2="${pad.top + plotH}" stroke="${c.muted}" stroke-width="1" stroke-dasharray="2 3"/>`;
    }
    return `<svg class="price-chart" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="${escapeHtml(this._t.priceTitle)}">
      ${gridLines.join("")}${hourLines}${now}${lines}${hourTicks}
      <line id="pricecross" x1="0" x2="0" y1="${pad.top}" y2="${pad.top + plotH}" stroke="${c.muted}" visibility="hidden"/></svg>`;
  }

  _priceTable(slots, series) {
    const t = this._t;
    // Hourly means, as in the table of the day chart.
    const hours = new Map();
    for (const slot of slots) {
      const hour = Math.floor(slot.hour);
      const entry = hours.get(hour) || {};
      for (const [key] of series) {
        if (slot[key] === null || slot[key] === undefined) continue;
        (entry[key] ||= []).push(slot[key]);
      }
      hours.set(hour, entry);
    }
    const mean = (list) => (list?.length ? this._priceNumber(list.reduce((a, b) => a + b, 0) / list.length) : "–");
    return `<div class="table-wrap"><table><thead><tr><th>${escapeHtml(t.priceTime)}</th>${series
      .map(([, , label]) => `<th>${escapeHtml(label)}</th>`)
      .join("")}</tr></thead><tbody>${[...hours.entries()]
      .map(
        ([hour, entry]) =>
          `<tr><td>${String(hour).padStart(2, "0")}:00</td>${series.map(([key]) => `<td>${escapeHtml(mean(entry[key]))}</td>`).join("")}</tr>`
      )
      .join("")}</tbody></table></div>`;
  }

  _onPriceHover(event) {
    const svg = event.target.closest?.("svg.price-chart");
    if (!svg || !this._priceData || !this._priceGeometry) return;
    const { pad, plotW, width } = this._priceGeometry;
    const rect = svg.getBoundingClientRect();
    const viewX = ((event.clientX - rect.left) / rect.width) * width;
    const hour = ((viewX - pad.left) / plotW) * 24;
    const slot = [...this._priceData].reverse().find((s) => s.hour <= hour);
    const tooltip = this.shadowRoot.getElementById("pricetip");
    const cross = this.shadowRoot.getElementById("pricecross");
    if (!slot || hour >= 24 || !tooltip || !cross) {
      this._hidePriceTip();
      return;
    }
    const cx = pad.left + ((slot.hour + 0.125) / 24) * plotW;
    cross.setAttribute("x1", cx);
    cross.setAttribute("x2", cx);
    cross.setAttribute("visibility", "visible");
    const time = (h) => `${String(Math.floor(h) % 24).padStart(2, "0")}:${String(Math.round((h % 1) * 60)).padStart(2, "0")}`;
    tooltip.innerHTML = `<div class="tt-title">${time(slot.hour)}–${time(slot.hour + 0.25)}${
      slot.estimated ? ` (${escapeHtml(this._t.priceEstimatedShort)})` : ""
    }</div>${this._priceSeries
      .map(([key, color, label]) =>
        slot[key] === null || slot[key] === undefined
          ? ""
          : `<div><span class="swatch" style="background:${color}"></span>${escapeHtml(label)}<b>${escapeHtml(this._priceNumber(slot[key]))}</b></div>`
      )
      .join("")}`;
    tooltip.hidden = false;
    const card = this.shadowRoot.getElementById("pricechart").getBoundingClientRect();
    const left = (cx / width) * rect.width + (rect.left - card.left);
    const flip = left > card.width * 0.6;
    tooltip.style.left = `${flip ? left - tooltip.offsetWidth - 12 : left + 12}px`;
    tooltip.style.top = `${Math.max(0, Math.min(event.clientY - card.top + 12, card.height - tooltip.offsetHeight - 8))}px`;
  }

  _hidePriceTip() {
    const tooltip = this.shadowRoot?.getElementById("pricetip");
    if (tooltip) tooltip.hidden = true;
    this.shadowRoot?.getElementById("pricecross")?.setAttribute("visibility", "hidden");
  }

  // --- simulation ------------------------------------------------------------------
  //
  // Day plans with other settings, calculated by SLEMS (slems/simulate) from
  // the current state of charge and forecasts. Nothing is stored or used by
  // the control; the values start with the real settings on every visit.

  async _simulate() {
    if (!this._hass) return;
    const sim = this._sim;
    const request = { type: `${DOMAIN}/simulate` };
    if (sim.form) Object.assign(request, JSON.parse(JSON.stringify(sim.form)));
    const serial = ++sim.serial;
    try {
      const result = await this._hass.callWS(request);
      if (serial !== sim.serial) return;
      sim.result = result;
      if (!sim.form) {
        sim.form = this._simBaseForm(result.base);
        if (sim.pending || sim.hardware) {
          // A suggestion or a plant limit of the settings assistant to show.
          Object.assign(sim.form.settings, sim.pending || {});
          for (const [field, added] of Object.entries(sim.hardware || {})) {
            sim.form.battery[field] = (Number(sim.form.battery[field]) || 0) + added;
          }
          sim.pending = null;
          sim.hardware = null;
          this._simSchedule();
        } else {
          this._hwSchedule();
        }
      }
    } catch (err) {
      console.error("SLEMS: simulation failed", err);
      sim.result = { available: false };
    }
    this._sections.daychart = undefined;
    this._sections.simcontrols = undefined;
    this._queueRender();
  }

  _simBaseForm(base) {
    return {
      settings: { ...(base?.settings || {}) },
      battery: { ...(base?.battery || {}) },
      pv_pct: 0,
      consumption_pct: 0,
      import_tariff: "",
      export_tariff: "",
    };
  }

  _simSchedule() {
    clearTimeout(this._sim.timer);
    this._sim.timer = setTimeout(() => this._simulate(), 250);
    this._hwSchedule();
  }

  // What the simulated PV, consumption and batteries would have changed in the
  // recorded months (see hardware_comparison.py); only asked for again when
  // those values change.

  _hwRequest() {
    const form = this._sim.form;
    if (!form) return null;
    // The price settings only count with the price aware control switched on.
    const settings = form.settings?.price_control
      ? Object.fromEntries(HW_PRICE_SETTINGS.map((key) => [key, form.settings[key]]))
      : { price_control: false };
    return { settings, battery: { ...form.battery }, pv_pct: form.pv_pct, consumption_pct: form.consumption_pct };
  }

  _hwSchedule() {
    if (this._simView !== "months") return;
    const request = this._hwRequest();
    const key = request && JSON.stringify(request);
    if (!key || key === this._hw.key) return;
    this._hw.key = key;
    clearTimeout(this._hw.timer);
    this._hw.timer = setTimeout(() => this._loadHardware(request), 600);
    this._sections.tariffs = undefined;
    this._queueRender();
  }

  async _loadHardware(request) {
    if (!this._hass) return;
    const hw = this._hw;
    const serial = ++hw.serial;
    let result;
    try {
      result = await this._hass.callWS({ type: `${DOMAIN}/hardware_comparison`, ...request });
    } catch (err) {
      console.error("SLEMS: hardware comparison failed", err);
      result = { available: false, changed: true, tariffs: [], months: [] };
    }
    if (serial !== hw.serial) return;
    hw.result = { ...result, key: JSON.stringify(request) };
    if (result.changed && result.available && result.months?.length) hw.last = hw.result;
    this._sections.tariffs = undefined;
    this._queueRender();
  }

  /** The simulated values that differ from the real ones, in words. */
  _hwChanges() {
    const form = this._sim.form;
    const base = this._sim.result?.base?.battery || {};
    const t = this._t;
    const language = this._hass?.locale?.language || "en";
    const number = (v, digits = 1) => new Intl.NumberFormat(language, { maximumFractionDigits: digits }).format(v);
    const signed = (v) => `${v > 0 ? "+" : "−"}${number(Math.abs(v), 0)} %`;
    const changes = [];
    if (form.pv_pct) changes.push(`${t.hwPv} ${signed(form.pv_pct)}`);
    if (form.consumption_pct) changes.push(`${t.hwConsumption} ${signed(form.consumption_pct)}`);
    for (const [key, label, unit, digits] of [
      ["capacity_kwh", t.simCapacity, "kWh", 2],
      ["min_soc_pct", t.simMinSoc, "%", 1],
      ["max_soc_pct", t.simMaxSoc, "%", 1],
      ["max_charge_w", t.simChargePower, "W", 0],
      ["max_discharge_w", t.simDischargePower, "W", 0],
    ]) {
      const value = form.battery?.[key];
      if (value !== undefined && base[key] !== undefined && value !== base[key]) {
        changes.push(`${label} ${number(base[key], digits)} → ${number(value, digits)} ${unit}`);
      }
    }
    return changes.join(", ");
  }

  /**
   * The simulated hardware for the tariff comparison: "unchanged" (no
   * simulated PV, consumption or battery value differs), "loading" (with the
   * last usable result, if any), "unavailable" or "ready" with the result of
   * slems/hardware_comparison.
   */
  _hwInfo() {
    if (!this._sim.form || !this._sim.result) return { state: "unchanged", changes: "" };
    const changes = this._hwChanges();
    if (!changes) return { state: "unchanged", changes };
    const hw = this._hw;
    const result = hw.result;
    if (!result || result.key !== hw.key) return { state: "loading", changes, result: hw.last };
    if (!result.changed) return { state: "unchanged", changes: "" };
    if (!result.available || !result.months.length) return { state: "unavailable", changes };
    return { state: "ready", changes, result };
  }

  /**
   * The recorded months of the tariff comparison with the simulated hardware:
   * each value plus the change the battery model calculates for it (simulated
   * minus current hardware, see hardware_comparison.py) in ``hwDelta``; the
   * saving of the price aware control from the simulated hardware. Months the
   * model has no data for stay as recorded (``hwMissing``).
   */
  _hwMonths(months, hw) {
    const models = new Map(hw.months.map((month) => [month.month, month]));
    return months.map((month) => {
      const model = models.get(month.month);
      if (!model) return { ...month, savings: {}, hwMissing: true };
      const { current, simulated } = model;
      const delta = {
        import_kwh: (simulated.import_kwh || 0) - (current.import_kwh || 0),
        export_kwh: (simulated.export_kwh || 0) - (current.export_kwh || 0),
        costs: {},
      };
      const costs = {};
      for (const [id, cost] of Object.entries(month.costs)) {
        // Peak shaving is estimated with the current batteries only.
        const { peak_saving: _saving, peak_limit_kw: _limit, ...rest } = cost;
        const before = current.costs[id];
        const after = simulated.costs[id];
        if (!before || !after) {
          costs[id] = rest;
          continue;
        }
        const change = {};
        for (const key of ["import", "export", "total"]) change[key] = after[key] - before[key];
        costs[id] = { ...rest, import: cost.import + change.import, export: cost.export + change.export, total: cost.total + change.total };
        delta.costs[id] = change;
      }
      const savings = {};
      for (const [id, priced] of Object.entries(simulated.price_costs || {})) {
        if (simulated.costs[id]) savings[id] = simulated.costs[id].total - priced;
      }
      return {
        ...month,
        import_kwh: Math.max(0, (month.import_kwh || 0) + delta.import_kwh),
        export_kwh: Math.max(0, (month.export_kwh || 0) + delta.export_kwh),
        costs,
        savings,
        hwDelta: delta,
      };
    });
  }

  _renderSimulation() {
    const t = this._t;
    const sim = this._sim;
    const view = this._simView;
    this._setSection(
      "simview",
      `<div class="segmented" role="group">${[
        ["day", t.simViewDay],
        ["months", t.simViewMonths],
      ]
        .map(
          ([key, label]) =>
            `<button data-action="sim-view" data-view="${key}" class="${view === key ? "active" : ""}" aria-pressed="${view === key}">${escapeHtml(label)}</button>`
        )
        .join("")}</div>`
    );
    for (const element of this.shadowRoot.querySelectorAll(".sim-view")) element.hidden = element.dataset.view !== view;
    if (view === "months") this._renderTariffs();
    if (!sim.result) {
      if (!sim.requested) {
        sim.requested = true;
        this._simulate();
      }
      this._setSection("daychart", `<p class="empty">…</p>`);
      return;
    }
    this._setSection("simintro", `<p class="hint">${hintHtml(t.simIntro)}</p>`);
    this._setSection("simcontrols", this._simControls());
    if (view !== "day") return;
    if (!sim.result.available) {
      this._setSection("daychart", `<p class="empty">${t.noData}</p>`);
      this._setSection("simmetrics", "");
      return;
    }
    // In the afternoon most of today is already measured, not simulated.
    const afternoon = this._chartDay === "today" && this._serverParts(new Date()).hour >= 12;
    this._setSection(
      "simnote",
      afternoon
        ? `<div class="info-box sim-note"><ha-icon icon="mdi:information-outline"></ha-icon><span>${escapeHtml(t.simAfternoon)}</span>
            <button class="link" data-action="day-tomorrow">${escapeHtml(t.simShowTomorrow)}</button></div>`
        : ""
    );
    const plans = { today: sim.result.day_plan, tomorrow: sim.result.day_plan_tomorrow };
    this._fetchStats(false);
    this._renderDayChart({
      rows: this._chartRows(plans, this._realPlans(), {
        gridFriendlyW: sim.result.feed_in_limit_w,
        peakW: sim.result.peak_limit_w,
      }),
      titles: [t.simToday, t.simTomorrow],
      todayPlan: plans.today,
    });
    // The prices of the day shown, as in the overview (same conditions).
    this._renderPriceChart();
    this._setSection("simmetrics", this._simMetrics());
  }

  _simMetrics() {
    const t = this._t;
    const day = this._chartDay;
    const real = this._sim.result.real_metrics?.[day];
    const simulated = this._sim.result.metrics?.[day];
    if (!real || !simulated) return "";
    const kwh = (v) => this._kwh((v ?? 0) * 1000);
    const watts = (v) => this._watts(v ?? 0);
    const percent = (v) => (v === null || v === undefined ? "–" : this._percent(v));
    const rows = [
      [t.mExport, "export_kwh", kwh],
      [t.mImport, "import_kwh", kwh],
      [t.mMaxImport, "max_import_w", watts],
      [t.mMaxExport, "max_export_w", watts],
      [t.mCurtailed, "curtailed_kwh", kwh],
      [t.mSocEnd, "soc_end_pct", percent],
    ];
    const costs = "import_cost" in simulated && "import_cost" in real;
    // The power price of the month (with a power price in the tariff).
    const realPower = this._sim.result.real_metrics?.power;
    const simPower = this._sim.result.metrics?.power;
    if (realPower || simPower) {
      const language = this._hass?.locale?.language || "en";
      const money = new Intl.NumberFormat(language, { style: "currency", currency: this._currency() });
      const kw = (v) => (v === null || v === undefined ? "–" : `${new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(v)} kW`);
      real.power_planned_kw = realPower?.planned_kw;
      real.power_billed_kw = realPower?.billed_kw;
      real.power_cost = realPower?.cost;
      simulated.power_planned_kw = simPower?.planned_kw;
      simulated.power_billed_kw = simPower?.billed_kw;
      simulated.power_cost = simPower?.cost;
      rows.push(
        [t.mPowerPlanned, "power_planned_kw", kw],
        [t.mPowerBilled, "power_billed_kw", kw],
        [t.mPowerCost, "power_cost", (v) => (v === null || v === undefined ? "–" : money.format(v))]
      );
    }
    if (costs) {
      const language = this._hass?.locale?.language || "en";
      const money = new Intl.NumberFormat(language, { style: "currency", currency: this._currency() });
      const amount = (v) => (v === null || v === undefined ? "–" : money.format(v));
      const net = (m) => (m.import_cost === null || m.export_credit === null ? null : Math.round((m.import_cost - m.export_credit) * 100) / 100);
      real.net_cost = net(real);
      simulated.net_cost = net(simulated);
      rows.push(
        [t.mImportCost, "import_cost", amount],
        [t.mExportCredit, "export_credit", amount],
        [t.mNetCost, "net_cost", amount]
      );
    }
    // The costs of a day do not show what the energy stored at its end is worth.
    const socGap = (simulated.soc_end_pct ?? NaN) - (real.soc_end_pct ?? NaN);
    const stored =
      Math.abs(socGap) >= 1
        ? `<p class="hint">${escapeHtml(
            (socGap > 0 ? t.simStoredMore : t.simStoredLess)
              .replace("{sim}", percent(simulated.soc_end_pct))
              .replace("{real}", percent(real.soc_end_pct))
          )}</p>`
        : "";
    return `<h3>${escapeHtml(day === "today" ? t.simMetricsToday : t.simMetricsTomorrow)}</h3>
      <div class="table-wrap"><table class="sim-metrics">
      <thead><tr><th></th><th>${escapeHtml(t.simCurrent)}</th><th>${escapeHtml(t.simSimulated)}</th></tr></thead>
      <tbody>${rows
        .map(([label, key, format]) => {
          const changed = real[key] !== simulated[key];
          return `<tr><td>${escapeHtml(label)}</td><td>${escapeHtml(format(real[key]))}</td>
            <td class="${changed ? "changed" : ""}">${escapeHtml(format(simulated[key]))}</td></tr>`;
        })
        .join("")}</tbody></table></div>${costs ? `<p class="hint">${escapeHtml(t.simCostNote)}</p>${stored}` : ""}`;
  }

  // Passive comparison of the recorded months with each tariff (see tariff_comparison.py).

  async _loadTariffs() {
    try {
      this._tariffs.result = await this._hass.callWS({ type: `${DOMAIN}/tariff_comparison` });
    } catch (err) {
      console.error("SLEMS: tariff comparison failed", err);
      this._tariffs.result = { tariffs: [], months: [] };
    }
    this._sections.tariffs = undefined;
    this._queueRender();
  }

  /** What the estimate of the price aware control includes, as a list in words. */
  _savingActions(backtest) {
    const t = this._t;
    const actions = [t.tariffSavingHold];
    if (backtest.grid_charge) actions.push(t.tariffSavingCharge);
    if (backtest.battery_export) actions.push(t.tariffSavingExport);
    const last = actions.pop();
    return actions.length ? `${actions.join(", ")}${t.tariffSavingAnd}${last}` : last;
  }

  /** "2026-05" as a short month name, the current month marked "to date". */
  _monthLabel(month) {
    const language = this._hass?.locale?.language || "en";
    const thisMonth = this._serverDate("today").slice(0, 7);
    const [year, number] = month.split("-").map(Number);
    const label = new Date(year, number - 1, 1).toLocaleDateString(language, { month: "short", year: "numeric" });
    return month === thisMonth ? `${label} (${this._t.tariffToDate})` : label;
  }

  _renderTariffs() {
    const state = this._tariffs;
    if (!state.requested && this._hass) {
      state.requested = true;
      this._loadTariffs();
    }
    const t = this._t;
    const result = state.result;
    if (!result) {
      this._setSection("tariffs", `<section class="card"><h2>${escapeHtml(t.tariffTitle)}</h2><p class="empty">…</p></section>`);
      return;
    }
    if (!result.tariffs?.length) {
      this._setSection(
        "tariffs",
        `<section class="card"><h2>${escapeHtml(t.tariffTitle)}</h2><p class="empty">${hintHtml(t.tariffNone)}</p></section>`
      );
      return;
    }
    const language = this._hass?.locale?.language || "en";
    const money = new Intl.NumberFormat(language, { style: "currency", currency: this._currency() });
    const energy = new Intl.NumberFormat(language, { maximumFractionDigits: 0 });
    const sign = (value) => (value > 0 ? "+" : value < 0 ? "−" : "±");
    const signed = (value) => sign(value) + money.format(Math.abs(value));
    const signedEnergy = (value) => sign(Math.round(value)) + energy.format(Math.abs(value));
    const tariffs = result.tariffs;
    const current = tariffs.find((tariff) => tariff.role === "current");
    const others = current ? tariffs.filter((tariff) => tariff !== current) : [];
    // The simulated hardware: the recorded values plus the change of the battery model.
    const hw = this._hwInfo();
    const switchable = hw.state === "ready" || (hw.state === "loading" && Boolean(hw.result));
    const simulated = switchable && this._hwView === "simulated";
    const stale = simulated && hw.state === "loading";
    const months = simulated ? this._hwMonths(result.months, hw.result) : result.months;
    let unpriced = false;
    let peakFromHours = false;
    let peakSaving = false;
    const sums = { import_kwh: 0, export_kwh: 0, costs: {}, savings: {} };
    if (simulated) sums.hwDelta = { import_kwh: 0, export_kwh: 0, costs: {} };
    // The saving of the price aware control: with the simulated hardware from
    // its comparison (only with the price aware control on in the simulation).
    const backtest = simulated
      ? hw.result.price_control && { grid_charge: this._sim.form.settings?.grid_charge, battery_export: this._sim.form.settings?.battery_export }
      : result.backtest;
    for (const month of months) {
      sums.import_kwh += month.import_kwh || 0;
      sums.export_kwh += month.export_kwh || 0;
      for (const [id, value] of Object.entries(month.savings || {})) sums.savings[id] = (sums.savings[id] || 0) + value;
      for (const [id, cost] of Object.entries(month.costs)) {
        const sum = (sums.costs[id] ||= { total: 0, import: 0, export: 0, unpriced_kwh: 0 });
        for (const key of Object.keys(sum)) sum[key] += cost[key] || 0;
      }
      if (month.hwDelta) {
        sums.hwDelta.import_kwh += month.hwDelta.import_kwh;
        sums.hwDelta.export_kwh += month.hwDelta.export_kwh;
        for (const [id, change] of Object.entries(month.hwDelta.costs)) {
          const sum = (sums.hwDelta.costs[id] ||= { total: 0, import: 0, export: 0 });
          for (const key of Object.keys(sum)) sum[key] += change[key];
        }
      }
    }
    // The saving of the price aware control only where there is one (a fixed price saves nothing).
    const withSaving = new Set(
      backtest ? tariffs.filter((tariff) => Math.abs(sums.savings[tariff.id] || 0) >= 0.005).map((tariff) => tariff.id) : []
    );
    const shown = tariffs.filter((tariff) => tariff === current || !this._hiddenTariffs.has(tariff.id));
    const sum = this._tariffSum;
    // Per tariff the import costs and the feed-in credit (or both summed as
    // costs), below the change by the simulated hardware, the difference to
    // the current tariff (green: better, red: worse) and the saving of the
    // price control.
    const sides = sum ? [["total", 1]] : [["import", 1], ["export", -1]];
    const toneOf = (worse) => (worse <= -0.005 ? "better" : worse >= 0.005 ? "worse" : "");
    const cells = (month, tariff) => {
      const cost = month.costs[tariff.id];
      if (!cost) return sides.map(() => "<td>–</td>").join("");
      if (cost.unpriced_kwh > 0) unpriced = true;
      if (cost.peak_from_hours) peakFromHours = true;
      const base = current && tariff !== current ? month.costs[current.id] : null;
      const change = month.hwDelta?.costs[tariff.id];
      return sides
        .map(([key, costSign], index) => {
          let html = `${escapeHtml(money.format(cost[key]))}${cost.unpriced_kwh > 0 ? "*" : ""}${cost.peak_from_hours && key !== "export" ? "†" : ""}`;
          if (change && Math.abs(change[key]) >= 0.005) {
            html += `<span class="sub ${toneOf(change[key] * costSign)}">${escapeHtml(t.hwDeltaShort.replace("{amount}", signed(change[key])))}</span>`;
          }
          let tone = "";
          if (base) {
            const diff = cost[key] - base[key];
            // A higher feed-in credit is better, higher costs are worse.
            tone = toneOf(diff * costSign);
            html += `<span class="sub">${escapeHtml(signed(diff))}</span>`;
          }
          const saving = month.savings?.[tariff.id];
          if (index === 0 && withSaving.has(tariff.id) && saving !== undefined) {
            html += `<span class="sub">${escapeHtml(t.tariffSavingShort.replace("{amount}", money.format(saving)))}</span>`;
          }
          if (index === 0 && cost.peak_saving) {
            peakSaving = true;
            const kw = new Intl.NumberFormat(language, { maximumFractionDigits: 1 }).format(cost.peak_limit_kw);
            html += `<span class="sub">${escapeHtml(t.tariffPeakSaving.replace("{amount}", money.format(cost.peak_saving)).replace("{kw}", kw))}</span>`;
          }
          const edge = !sum && index === 0 ? " side-start" : "";
          return `<td class="${tone}${edge}">${html}</td>`;
        })
        .join("");
    };
    const energyCell = (month, key) =>
      `<td>${escapeHtml(energy.format(month[key] || 0))}${
        month.hwDelta && Math.round(month.hwDelta[key]) ? `<span class="sub">${escapeHtml(signedEnergy(month.hwDelta[key]))}</span>` : ""
      }</td>`;
    const row = (label, month, extraClass = "") =>
      `<tr class="${extraClass}"><td>${escapeHtml(label)}</td>
        ${energyCell(month, "import_kwh")}${energyCell(month, "export_kwh")}
        ${shown.map((tariff) => cells(month, tariff)).join("")}</tr>`;
    const tariffName = (tariff) => escapeHtml(tariff === current ? `${tariff.name} (${t.tariffCurrent})` : tariff.name);
    const span = sum ? "" : ' rowspan="2"';
    const head =
      `<tr><th${span}>${escapeHtml(t.tariffMonth)}</th><th${span}>${escapeHtml(t.tariffImport)} (kWh)</th><th${span}>${escapeHtml(t.tariffExport)} (kWh)</th>
      ${shown.map((tariff) => `<th${sum ? "" : ' colspan="2" class="side-start"'}>${tariffName(tariff)}</th>`).join("")}</tr>` +
      (sum
        ? ""
        : `<tr>${shown
            .map(() => `<th class="side side-start">${escapeHtml(t.tariffImportCost)}</th><th class="side">${escapeHtml(t.tariffExportCredit)}</th>`)
            .join("")}</tr>`);
    const body = months.length
      ? [...months].reverse().map((month) => row(this._monthLabel(month.month), month)).join("") + row(t.tariffSum, sums, "sum")
      : `<tr><td colspan="${3 + shown.length * sides.length}" class="empty">${escapeHtml(t.tariffEmpty)}</td></tr>`;
    // Chips to show or hide the comparison tariffs, and the switch to sum the sides.
    const sumChip = `<button class="legend-item${sum ? "" : " off"}" data-action="toggle-tariff-sum" aria-pressed="${sum}">${escapeHtml(t.tariffSumSides)}</button>`;
    const chips = others.length
      ? `<div class="legend">${sumChip}</div><div class="legend">${others
          .map((tariff) => {
            const hidden = this._hiddenTariffs.has(tariff.id);
            return `<button class="legend-item${hidden ? " off" : ""}" data-action="toggle-tariff" data-tariff="${escapeHtml(tariff.id)}" aria-pressed="${!hidden}">${escapeHtml(tariff.name)}</button>`;
          })
          .join("")}</div>`
      : `<div class="legend">${sumChip}</div>`;
    // Current or simulated hardware, once the simulated one is calculated.
    const hwView = this._hwView;
    const spinner = hw.state === "loading" ? `<ha-icon class="spin" icon="mdi:loading"></ha-icon>` : "";
    const hwSwitch =
      switchable
        ? `<div class="hw-view">${spinner}<span>${escapeHtml(t.hwView)}</span><div class="segmented" role="group">${[
            ["current", t.hwViewCurrent],
            ["simulated", t.hwViewSimulated],
          ]
            .map(
              ([key, label]) =>
                `<button data-action="hw-view" data-view="${key}" class="${hwView === key ? "active" : ""}" aria-pressed="${hwView === key}">${escapeHtml(label)}</button>`
            )
            .join("")}</div></div>`
        : spinner && `<div class="hw-view">${spinner}<span>${escapeHtml(t.hwView)}</span></div>`;
    const hwLine = {
      unchanged: t.hwUnchanged,
      loading: stale ? t.hwReloading : t.hwLoading,
      unavailable: t.hwUnavailable,
      ready: simulated ? t.hwChanges.replace("{changes}", hw.changes) : t.hwChangesOff.replace("{changes}", hw.changes),
    }[hw.state];
    const foreign = tariffs.filter((tariff) => tariff.foreign_currency);
    const missing = months.filter((month) => month.hwMissing).map((month) => this._monthLabel(month.month));
    const measuredPeak = result.months.some((month) => Object.values(month.costs).some((cost) => cost.peak_saving));
    const notes = [
      simulated ? t.hwHint : "",
      unpriced ? t.tariffUnpriced : "",
      peakFromHours ? t.tariffPeakFromHours : "",
      peakSaving ? t.tariffPeakSavingHint : "",
      simulated && measuredPeak ? t.hwNoPeak : "",
      tariffs.some((tariff) => tariff.dynamic && !tariff.foreign_currency) && !result.market_prices ? t.tariffNoPrices : "",
      foreign.length ? t.tariffForeignCurrency.replace("{names}", foreign.map((tariff) => tariff.name).join(", ")) : "",
      result.power_hours > 0 ? t.tariffGridPower : "",
      withSaving.size ? (simulated ? t.hwPriceNote : t.tariffSavingHint).replace("{actions}", this._savingActions(backtest)) : "",
      simulated && !hw.result.price_control ? t.hwNoPrice : "",
      !simulated && result.measured?.runs
        ? t.tariffMeasured.replace("{amount}", money.format(result.measured.total_eur)).replace("{runs}", result.measured.runs)
        : "",
      missing.length ? t.hwMissing.replace("{months}", missing.join(", ")) : "",
      simulated ? t.hwLimits : "",
      result.attribution ? t.tariffSource.replace("{source}", result.attribution) : "",
    ].filter(Boolean);
    this._setSection(
      "tariffs",
      `<section class="card"><div class="chart-head"><h2>${escapeHtml(t.tariffTitle)}</h2>${hwSwitch}</div>
        <p class="hint">${escapeHtml(t.tariffHint)}</p>
        ${hwLine ? `<p class="hint">${hintHtml(hwLine)}</p>` : ""}
        <p class="hint">${escapeHtml(sum ? t.tariffSigns : t.tariffSidesHint)}${others.length ? ` ${escapeHtml(t.tariffDiffHint)}` : ""}</p>${chips}
        <div class="table-wrap${stale ? " stale" : ""}"><table class="tariff-table"><thead>${head}</thead><tbody>${body}</tbody></table></div>
        ${notes.map((note) => `<p class="hint">${escapeHtml(note)}</p>`).join("")}</section>`
    );
  }

  // --- history -------------------------------------------------------------------

  // How the controls worked per day and what they saved (see control_history.py).

  async _loadHistory() {
    const period = this._history.period;
    let result;
    try {
      result = await this._hass.callWS({ type: `${DOMAIN}/history`, period });
    } catch (err) {
      console.error("SLEMS: history failed", err);
      result = { days: [], totals: null, power_price: null, has_tariff: true };
    }
    // Another period was chosen meanwhile.
    if (period !== this._history.period) return;
    this._history.result = result;
    this._sections.history = undefined;
    this._queueRender();
  }

  /** Formatters of the history tab for the user's language and currency. */
  _historyFormat() {
    const language = this._hass?.locale?.language || "en";
    const money = new Intl.NumberFormat(language, { style: "currency", currency: this._currency() });
    const one = new Intl.NumberFormat(language, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
    const two = new Intl.NumberFormat(language, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    const sign = (value) => (value > 0 ? "+" : value < 0 ? "−" : "±");
    const clock = (iso) => new Date(iso).toLocaleTimeString(language, { hour: "2-digit", minute: "2-digit" });
    return {
      money: (value) => money.format(value),
      signed: (value) => sign(Math.round(value * 100)) + money.format(Math.abs(value)),
      kwh: (wh) => one.format((wh || 0) / 1000),
      // Small energies (protection charges) with two decimals.
      kwh2: (wh) => two.format((wh || 0) / 1000),
      kw: (value) => two.format(value),
      percent: (value) => `${sign(value)}${Math.abs(value)} %`,
      day: (iso, options) => new Date(`${iso}T12:00:00`).toLocaleDateString(language, options),
      clock,
      // Time of day, with the date in front when it is not on ``day``.
      moment: (iso, day) => {
        const date = new Date(iso);
        const local = `${date.getFullYear()}-${`${date.getMonth() + 1}`.padStart(2, "0")}-${`${date.getDate()}`.padStart(2, "0")}`;
        if (local === day) return clock(iso);
        return `${date.toLocaleDateString(language, { day: "2-digit", month: "2-digit" })} ${clock(iso)}`;
      },
    };
  }

  /** Chip and second line of one control of a day in the table of the history tab. */
  _historyCell(part, value, f) {
    const h = this._t.hist;
    if (!value) return `<span class="muted">–</span>`;
    const css = HISTORY_CLASSES[part][value.verdict];
    const chip = (label) => `<span class="h-chip${css ? ` h-${css}` : ""}">${escapeHtml(label)}</span>`;
    const sub = (text) => (text ? `<span class="sub">${escapeHtml(text)}</span>` : "");
    const verdict = h.verdicts[part]?.[value.verdict] || "";
    if (part === "peak") {
      return (
        chip(verdict) +
        sub(
          value.displaced_wh >= 300
            ? h.peakDisplaced.replace("{kwh}", f.kwh2(value.displaced_wh))
            : value.quiet
              ? h.peakQuiet.replace("{needed}", f.kwh2(value.needed_wh)).replace("{expected}", f.kwh2(value.expected_wh))
              : h.peakSub.replace("{highest}", f.kw(value.highest_kw)).replace("{limit}", f.kw(value.limit_kw)) +
                (value.usual_kw != null ? h.peakUsual.replace("{kw}", f.kw(value.usual_kw)) : "")
        )
      );
    }
    if (part === "price") return chip(f.signed(value.saving_eur)) + sub(h.runsSub.replace("{count}", value.runs.length));
    if (part === "cap") {
      return (
        chip(value.saving_eur != null ? f.signed(value.saving_eur) : verdict) +
        sub(
          value.verdict === "over"
            ? h.kwhOver.replace("{kwh}", f.kwh(value.over_wh))
            : h.kwhAbsorbed.replace("{kwh}", f.kwh(value.absorbed_wh))
        )
      );
    }
    if (part === "grid_friendly") {
      return (
        chip(verdict.replace("{time}", value.full_at || "")) +
        sub(
          value.verdict === "same"
            ? h.sameSub
            : value.verdict === "missed" && value.missing_wh != null
              ? h.kwhMissing.replace("{kwh}", f.kwh(value.missing_wh))
              : ""
        )
      );
    }
    if (part === "morning") {
      return (
        chip(verdict) +
        sub(
          value.verdict === "large"
            ? h.kwhLeft.replace("{kwh}", f.kwh(value.left_wh))
            : h.kwhImport.replace("{kwh}", f.kwh(value.import_wh))
        )
      );
    }
    if (part === "targets") {
      const missed = value.items.filter((item) => item.result !== "met").map((item) => item.name);
      const energy = value.items.reduce((sum, item) => sum + (item.surplus_pct != null ? item.wh : 0), 0);
      const surplus = value.items.reduce((sum, item) => sum + (item.surplus_pct != null ? item.wh * item.surplus_pct : 0), 0);
      return (
        chip(h.ofTotal.replace("{met}", value.met).replace("{total}", value.total)) +
        sub(missed.length ? missed.join(", ") : energy > 0 ? h.surplus.replace("{pct}", Math.round(surplus / energy)) : "")
      );
    }
    return value.pv_pct != null ? chip(f.percent(value.pv_pct)) : `<span class="muted">–</span>`;
  }

  /** The bars of the saving per day (oldest left). */
  _historyChart(rows, f) {
    const h = this._t.hist;
    const withPeaks = rows.some((row) => row.peaks?.actual_kw != null && row.peaks.month_actual_kw != null);
    const view = this._history.view === "peaks" && !withPeaks ? "slems" : this._history.view;
    const views = `<div class="segmented" role="group">${HISTORY_VIEWS.filter((key) => key !== "peaks" || withPeaks)
      .map(
        (key) =>
          `<button data-action="history-view" data-key="${key}" class="${view === key ? "active" : ""}" aria-pressed="${
            view === key
          }">${escapeHtml(h.views[key])}</button>`
      )
      .join("")}</div>`;
    if (view === "peaks") return this._historyPeaks(rows, f, views);
    const days = rows.filter((row) => row.total_eur != null).reverse();
    if (!days.length) return "";
    // "all": against no batteries, the part of the batteries below the one of SLEMS.
    const all = view === "all";
    const batteryOf = (row) =>
      row.no_battery_cost_eur != null && row.usual_cost_eur != null
        ? row.no_battery_cost_eur - row.usual_cost_eur + (row.battery_power_eur ?? 0)
        : null;
    // The parts of the bars by what saved or cost (€ of a day). A control is
    // listed where it was switched on in the period, also if it saved nothing.
    const on = (key) => days.some((row) => row.enabled?.includes(key));
    const parts = [
      // Always listed: its entry is the view with or without the batteries.
      { key: "battery", label: h.legendBattery, shown: all || days.some((row) => batteryOf(row) != null), of: batteryOf },
      { key: "price", label: h.cols.price, shown: on("price_control"), of: (row) => row.price?.saving_eur },
      { key: "cap", label: h.cols.cap, shown: on("feed_in_cap"), of: (row) => row.cap?.saving_eur },
      {
        key: "power",
        label: h.legendPowerPeak,
        shown: on("peak_shaving") && days.some((row) => row.power_eur != null),
        of: (row) => row.power_eur,
      },
      {
        key: "hold",
        label: h.partHold,
        shown: on("peak_shaving"),
        of: (row) => -(row.peak?.hold_cost_eur ?? 0),
        cost: true,
      },
    ].filter((part) => part.shown || (part.key !== "battery" && days.some((row) => Math.abs(part.of(row) ?? 0) >= 0.005)));
    const hidden = this._history.hidden;
    const slems = parts.filter((part) => part.key !== "battery");
    const onlyBattery = slems.every((part) => hidden.has(part.key));
    // Without the batteries something of SLEMS has to be left to see.
    if (!all && onlyBattery) hidden.clear();
    const isOff = (part) => (part.key === "battery" ? !all : hidden.has(part.key));
    const visible = parts.filter((part) => !isOff(part));
    const partly = slems.some(isOff);
    // The parts stacked: positive ones up from zero, negative ones down from it.
    const partsOf = (row) => visible.map((part) => [part, part.of(row) ?? 0]);
    // With parts hidden the sum of the visible ones, else as in the table.
    const totalOf = (row) =>
      partly
        ? partsOf(row).reduce((sum, [, value]) => sum + value, 0)
        : row.total_eur + (all ? batteryOf(row) ?? 0 : 0);
    // The peaks of the day for the tooltip: measured, uncontrolled, without batteries.
    const peaksText = (row) => {
      const peaks = [
        row.peak?.highest_kw != null ? h.tipPeak.replace("{kw}", f.kw(row.peak.highest_kw)) : "",
        row.peaks?.usual_kw != null ? h.tipPeakUsual.replace("{kw}", f.kw(row.peaks.usual_kw)) : "",
        all && row.peaks?.no_battery_kw != null ? h.tipPeakNoBattery.replace("{kw}", f.kw(row.peaks.no_battery_kw)) : "",
      ].filter(Boolean);
      return peaks.length ? `\n${peaks.join(", ")}` : "";
    };
    const up = (row) => partsOf(row).reduce((sum, [, value]) => sum + Math.max(0, value), 0);
    const down = (row) => partsOf(row).reduce((sum, [, value]) => sum + Math.min(0, value), 0);
    const step = 80;
    // Few days keep the width of two weeks, so their bars do not grow huge.
    const width = Math.max(days.length, 14) * step;
    const highest = Math.max(0.01, ...days.map(up));
    const lowest = Math.min(0, ...days.map(down));
    const top = 24;
    const plot = 110;
    const scale = plot / (highest - lowest);
    const zero = top + highest * scale;
    const every = Math.ceil(days.length / 16);
    const bars = days
      .map((row, index) => {
        const x = index * step + 16;
        let above = zero;
        let below = zero;
        const tooltip = escapeHtml(
          `${f.day(row.day, { weekday: "short", day: "2-digit", month: "2-digit" })}: ${f.signed(totalOf(row))}` +
            partsOf(row)
              .filter(([, value]) => Math.abs(value) >= 0.005)
              .map(([part, value]) => `\n${part.label} ${f.signed(value)}`)
              .join("") +
            peaksText(row)
        );
        const rects = partsOf(row)
          .filter(([, value]) => Math.abs(value) >= 0.005)
          .map(([part, value]) => {
            // A small loss stays visible.
            const size = Math.max(value > 0 ? 1 : 3, Math.abs(value) * scale);
            const y = value > 0 ? (above -= size) : ((below += size), below - size);
            const css = `part-${part.key} ${value > 0 ? "gain" : "loss"}`;
            return `<rect class="${css}${row.running ? " running" : ""}" x="${x}" y="${y}" width="48" height="${size}"><title>${tooltip}</title></rect>`;
          })
          .join("");
        const label =
          index % every === 0
            ? `<text x="${x + 24}" y="${top + plot + 34}" text-anchor="middle">${escapeHtml(
                f.day(row.day, { day: "2-digit", month: "2-digit" })
              )}</text>`
            : "";
        const value =
          days.length <= 16
            ? `<text class="value" x="${x + 24}" y="${above - 6}" text-anchor="middle">${escapeHtml(f.kw(totalOf(row)))}</text>`
            : "";
        return `${rects}${value}${label}`;
      })
      .join("");
    // Every entry hides and shows its part. Its swatch is split diagonally: the colour
    // of the gain with a plus, the one of the loss with a minus; costs only have the minus.
    const swatch = (part) =>
      `<svg class="swatch-pair part-${part.key}" width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">${
        part.cost
          ? `<rect class="loss" width="22" height="22"></rect><path class="loss-sign" d="M7 11H15"></path>`
          : `<rect class="gain" width="22" height="22"></rect><path class="loss" d="M0 0V22H22Z"></path>
            <path class="gain-sign" d="M12.2 6.6H18.6M15.4 3.4V9.8"></path><path class="loss-sign" d="M3.2 15.6H9.6"></path>`
      }</svg>`;
    const legend = parts.length
      ? `<div class="legend">${parts
          .map((part) => {
            const off = isOff(part);
            return `<button class="legend-item${off ? " part-off" : ""}" data-action="history-part" data-key="${
              part.key
            }" aria-pressed="${!off}">${swatch(part)}${escapeHtml(part.label)}</button>`;
          })
          .join("")}</div>`
      : "";
    // What the bars compare depends on what is shown.
    const hint = all ? (onlyBattery ? h.chartHintBattery : h.chartHintAll) : h.chartHint;
    const hiddenNote =
      partly && !(all && onlyBattery)
        ? `<p class="hint">${escapeHtml(
            h.hiddenNote.replace(
              "{names}",
              slems
                .filter(isOff)
                .map((part) => part.label)
                .join(", ")
            )
          )}</p>`
        : "";
    return `<section class="card"><div class="chart-head"><h2>${escapeHtml(h.chartTitle)}</h2>${views}</div>${legend}
      <div class="table-wrap"><svg class="history-chart" data-end="${(days.length * step + 16) / width}" viewBox="0 0 ${width} ${top + plot + 44}" style="min-width:${Math.round(width * 0.8)}px" role="img" aria-label="${escapeHtml(h.chartLabel)}">
        <line x1="0" y1="${zero}" x2="${width}" y2="${zero}"></line>${bars}</svg></div>
      <p class="hint">${escapeHtml(hint)}</p>${hiddenNote}</section>`;
  }

  /** The highest import per day: measured, and what SLEMS prevented above it. */
  _historyPeaks(rows, f, views) {
    const h = this._t.hist;
    const days = rows.filter((row) => row.peaks?.actual_kw != null && row.peaks.month_actual_kw != null).reverse();
    const step = 80;
    const width = Math.max(days.length, 14) * step;
    const top = 28;
    const plot = 170;
    const zero = top + plot;
    const highest = Math.max(
      0.1,
      ...days.flatMap(({ peaks }) => [peaks.actual_kw, peaks.usual_kw ?? 0, peaks.month_actual_kw, peaks.month_usual_kw])
    );
    const yOf = (kw) => zero - (kw / highest) * plot;
    const few = days.length <= 16;
    const every = Math.ceil(days.length / 16);
    const rect = (css, x, from, to) =>
      to - from >= 0.005
        ? `<rect class="${css}" x="${x}" y="${yOf(to)}" width="48" height="${yOf(from) - yOf(to)}"${
            css === "peak-prevented" ? ' fill="url(#history-hatch)"' : ""
          }></rect>`
        : "";
    const bars = days
      .map((row, index) => {
        const x = index * step + 16;
        const { actual_kw: actual, month_actual_kw: month } = row.peaks;
        const usual = row.peaks.usual_kw ?? actual;
        const prevented = Math.max(0, usual - Math.max(actual, month));
        const raised = Math.max(0, usual - month);
        const tooltip = `${f.day(row.day, { weekday: "short", day: "2-digit", month: "2-digit" })}: ${[
          h.tipPeak.replace("{kw}", f.kw(actual)),
          h.tipPeakUsual.replace("{kw}", f.kw(usual)),
        ].join(", ")}${row.power_eur != null ? `\n${h.legendPower} ${f.signed(row.power_eur)}` : ""}`;
        const middle = x + 24;
        const date = f.day(row.day, { day: "2-digit", month: "2-digit" });
        return `<g><title>${escapeHtml(tooltip)}</title>${rect("peak", x, 0, actual)}${rect(
          "peak-harmless", x, actual, Math.min(usual, month)
        )}${rect("peak-prevented", x, usual - prevented, usual)}${
          few
            ? `<text class="value" x="${middle}" y="${yOf(Math.max(usual, actual)) - 6}" text-anchor="middle">${escapeHtml(
                f.kw(Math.max(usual, actual))
              )}</text>`
            : ""
        }${index % every === 0 ? `<text x="${middle}" y="${zero + 18}" text-anchor="middle">${escapeHtml(date)}</text>` : ""}${
          few && raised >= 0.005
            ? `<text class="prevented" x="${middle}" y="${zero + 35}" text-anchor="middle">${escapeHtml(`−${f.kw(raised)} kW`)}</text>`
            : ""
        }</g>`;
      })
      .join("");
    // The month's peaks as lines over the days of each month.
    const lines = days
      .map((row, index) => {
        const line = (css, kw) =>
          `<line class="${css}" x1="${index * step}" y1="${yOf(kw)}" x2="${(index + 1) * step}" y2="${yOf(kw)}"></line>`;
        return line("month-usual", row.peaks.month_usual_kw) + line("month-actual", row.peaks.month_actual_kw);
      })
      .join("");
    const newest = days[days.length - 1].peaks;
    const item = (css, label) =>
      `<span class="legend-item"><span class="swatch history-${css}"></span>${escapeHtml(label)}</span>`;
    return `<section class="card"><div class="chart-head"><h2>${escapeHtml(h.peaksTitle)}</h2>${views}</div>
      <div class="legend">${item("peak", h.legendPeak)}${item("prevented", h.legendPrevented)}${item(
        "harmless", h.legendHarmless
      )}${item("month-actual", h.legendMonthActual.replace("{kw}", f.kw(newest.month_actual_kw)))}${item(
        "month-usual", h.legendMonthUsual.replace("{kw}", f.kw(newest.month_usual_kw))
      )}</div>
      <div class="table-wrap"><svg class="history-chart" data-end="${(days.length * step + 16) / width}" viewBox="0 0 ${width} ${zero + 44}" style="min-width:${Math.round(width * 0.8)}px" role="img" aria-label="${escapeHtml(h.peaksLabel)}">
        <defs><pattern id="history-hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect class="hatch" width="3.5" height="7"></rect></pattern></defs>
        <line x1="0" y1="${zero}" x2="${width}" y2="${zero}"></line>${lines}${bars}</svg></div>
      <p class="hint">${escapeHtml(h.peaksHint)}</p></section>`;
  }

  /** The chosen day of the history tab in sentences. */
  _historyDetail(row, f) {
    const h = this._t.hist;
    const blocks = [];
    const block = (title, cell, lines) =>
      blocks.push(
        `<div><h3>${escapeHtml(title)} ${cell}</h3>${lines
          .filter(Boolean)
          .map((line) => `<span class="sub">${escapeHtml(line)}</span>`)
          .join("")}</div>`
      );
    const chipOnly = (part) => this._historyCell(part, row[part], f).replace(/<span class="sub">.*<\/span>$/, "");
    const fill = (text, values) => Object.entries(values).reduce((out, [key, value]) => out.replace(`{${key}}`, value), text);
    const { peak, price, cap, grid_friendly: gridFriendly, morning, targets, forecast } = row;
    if (peak) {
      block(h.cols.peak, chipOnly("peak"), [
        fill(h.detailPeak, {
          limit: f.kw(peak.limit_kw),
          highest: f.kw(peak.highest_kw),
          at: peak.at || "–",
          soc: Math.round(peak.soc_min_pct),
        }),
        peak.held_wh != null && peak.needed_wh != null
          ? fill(h.detailPeakHeld, {
              held: f.kwh(peak.held_wh),
              cushion: f.kwh(peak.cushion_wh),
              needed: f.kwh(peak.needed_wh),
              expected: f.kwh(peak.expected_wh),
            })
          : "",
        peak.charged_wh > 0
          ? fill(h.detailPeakCharged, {
              charged: f.kwh(peak.charged_wh),
              cost: peak.hold_cost_eur != null ? f.money(peak.hold_cost_eur - (peak.displaced_eur ?? 0)) : "–",
            })
          : "",
        peak.displaced_wh > 0
          ? fill(h.detailPeakDisplaced, {
              kwh: f.kwh2(peak.displaced_wh),
              cost: peak.displaced_eur != null ? f.money(peak.displaced_eur) : "–",
            })
          : "",
      ]);
    }
    if (price) {
      block(
        h.cols.price,
        chipOnly("price"),
        [
          ...price.runs.map((run) =>
            fill(h.detailRun, {
              start: f.moment(run.start, row.day),
              end: f.moment(run.end, row.day),
              acts: run.acts.map((act) => h.acts[act] || act).join(", ") || "–",
              saving: f.signed(run.saving_eur),
            })
          ),
          price.floor_wh > 0 ? h.detailPriceFloor.replace("{kwh}", f.kwh2(price.floor_wh)) : "",
          price.displaced_wh > 0 ? h.detailPriceDisplaced.replace("{kwh}", f.kwh2(price.displaced_wh)) : "",
        ]
      );
    }
    if (cap) {
      block(h.cols.cap, chipOnly("cap"), [
        fill(h.detailCap, { absorbed: f.kwh(cap.absorbed_wh), over: f.kwh(cap.over_wh), usual: f.kwh(cap.usual_curtailed_wh) }),
        cap.expected_wh != null && cap.above_wh != null
          ? fill(h.detailCapForecast, { expected: f.kwh(cap.expected_wh), above: f.kwh(cap.above_wh) })
          : "",
        cap.export_wh > 0
          ? fill(h.detailCapExport, {
              export: f.kwh(cap.export_wh),
              cost: cap.export_cost_eur != null ? f.money(cap.export_cost_eur) : "–",
            })
          : "",
      ]);
    }
    if (gridFriendly) {
      const missing = f.kwh(gridFriendly.missing_wh);
      block(h.cols.grid_friendly, chipOnly("grid_friendly"), [
        {
          good: h.detailFull.replace("{time}", gridFriendly.full_at),
          missed: h.detailNotFull.replace("{missing}", missing),
          same: h.detailNotFullSame.replace("{missing}", missing),
          open: h.detailOpen,
        }[gridFriendly.verdict],
      ]);
    }
    if (morning) {
      block(h.cols.morning, chipOnly("morning"), [
        fill(h.detailMorning, {
          planned: morning.planned || "–",
          until: morning.until || "–",
          import: f.kwh(morning.import_wh),
          left: morning.left_wh != null ? f.kwh(morning.left_wh) : "–",
        }),
      ]);
    }
    if (targets) {
      block(
        h.cols.targets,
        chipOnly("targets"),
        targets.items.map((item) =>
          [
            fill(h.detailTarget, {
              name: item.name,
              result: item.result === "met" ? h.targetMet : h.targetMissed,
              kwh: f.kwh(item.wh),
            }),
            item.surplus_pct != null ? h.surplus.replace("{pct}", item.surplus_pct) : "",
            item.controlled ? "" : h.targetUncontrolled,
          ]
            .filter(Boolean)
            .join(", ")
        )
      );
    }
    if (forecast) {
      block(h.cols.forecast, chipOnly("forecast"), [
        forecast.pv_pct != null
          ? fill(h.detailPv, { actual: f.kwh(forecast.pv_wh), forecast: f.kwh(forecast.pv_forecast_wh) })
          : "",
        forecast.load_pct != null
          ? fill(h.detailLoad, { actual: f.kwh(forecast.load_wh), forecast: f.kwh(forecast.load_forecast_wh) })
          : "",
      ]);
    }
    if (row.cost_eur != null) {
      block(h.costs, "", [
        fill(h.detailCosts, {
          cost: f.money(row.cost_eur),
          usual: row.usual_cost_eur != null ? f.money(row.usual_cost_eur) : "–",
          noBattery: row.no_battery_cost_eur != null ? f.money(row.no_battery_cost_eur) : "–",
        }),
        row.power_eur != null ? h.detailPowerShare.replace("{amount}", f.money(row.power_eur)) : "",
      ]);
    }
    if (row.protect) {
      block(
        h.protectTitle,
        "",
        row.protect.items.map((item) =>
          fill(h.protectItem, { name: item.name, starts: item.starts, kwh: f.kwh2(item.wh) })
        )
      );
    }
    if (row.observed_h > 0 && (row.pauses > 0 || (!row.running && row.observed_h < 23.5))) {
      block(h.notes, "", [fill(h.detailObserved, { hours: f.kwh(row.observed_h * 1000), pauses: row.pauses })]);
    }
    const title = h.detailTitle.replace("{day}", f.day(row.day, { weekday: "long", day: "2-digit", month: "2-digit" }));
    return `<section class="card"><h2>${escapeHtml(title)}</h2><div class="history-detail">${
      blocks.join("") || `<p class="empty">${escapeHtml(h.detailOpen)}</p>`
    }</div></section>`;
  }

  _renderHistory() {
    const state = this._history;
    if (!state.requested && this._hass) {
      state.requested = true;
      this._loadHistory();
    }
    const h = this._t.hist;
    const f = this._historyFormat();
    const head = `<div class="history-head"><p class="hint">${escapeHtml(h.intro)}</p>
      <div class="segmented" role="group">${HISTORY_PERIODS.map(
        (key) =>
          `<button data-action="history-period" data-key="${key}" class="${state.period === key ? "active" : ""}" aria-pressed="${
            state.period === key
          }">${escapeHtml(h.periods[key])}</button>`
      ).join("")}</div></div>`;
    const result = state.result;
    const rows = result?.days || [];
    if (!result || !rows.length) {
      this._setSection("history", `${head}<section class="card"><p class="empty">${result ? escapeHtml(h.empty) : "…"}</p></section>`);
      return;
    }
    const totals = result.totals;
    const power = result.power_price;
    const tile = (label, main, sub = "", css = "") =>
      `<div class="tile"><span class="label">${escapeHtml(label)}</span><span class="history-tile-main${
        css ? ` ${css}` : ""
      }">${escapeHtml(main)}</span>${sub ? `<span class="hint">${escapeHtml(sub)}</span>` : ""}</div>`;
    // First row: the energy costs of the three plants; second: the savings.
    const costs = [];
    const savings = [];
    const monthName = power ? f.day(`${power.month}-01`, { month: "long" }) : "";
    const powerPart = (eur) => h.totalSub.replace("{power}", f.signed(eur));
    if (totals?.days) {
      if (totals.no_battery_cost_eur != null) costs.push(tile(h.noBatteryCost, f.money(totals.no_battery_cost_eur)));
      costs.push(tile(h.usualCost, f.money(totals.usual_cost_eur)), tile(h.cost, f.money(totals.cost_eur)));
      savings.push(
        tile(
          h.saving,
          f.money(totals.saving_eur),
          // Only the runs of the price aware control come from the model.
          !totals.price_eur
            ? h.uncertaintyNone
            : totals.uncertainty_eur != null
              ? h.uncertainty.replace("{amount}", f.money(totals.uncertainty_eur))
              : h.uncertaintyUnknown
        )
      );
    }
    // What the month saved in the power price so far; the part of the period where that differs.
    const periodPower = totals?.days ? totals.power_eur : null;
    if (power || periodPower != null) {
      const value = power ? power.saving_eur : periodPower;
      const notes = [
        power ? h.powerPriceSub.replace("{actual}", f.kw(power.actual_kw)).replace("{usual}", f.kw(power.usual_kw)) : "",
        power && periodPower != null && Math.abs(periodPower - value) >= 0.01
          ? h.powerPricePeriod.replace("{amount}", f.signed(periodPower))
          : "",
      ].filter(Boolean);
      savings.push(
        tile(
          power ? h.powerPriceMonth.replace("{month}", monthName) : h.powerPrice,
          f.signed(value),
          notes.join("; "),
          value >= 0.005 ? "good" : value <= -0.005 ? "bad" : ""
        )
      );
    }
    // The headline: what SLEMS and the batteries saved in the period, energy and
    // power price, and the part of each; without the plant without batteries SLEMS alone.
    let hero = "";
    if (totals?.days) {
      const battery = totals.battery_eur != null ? totals.battery_eur + (totals.battery_power_eur ?? 0) : null;
      const sum = totals.total_eur + (battery ?? 0);
      const split = (energy, powerEur) =>
        powerEur != null
          ? `<span class="hint">${escapeHtml(powerPart(powerEur).replace("{energy}", f.signed(energy)))}</span>`
          : "";
      const line = (label, eur, hint) =>
        `<div><span class="history-hero-part">${escapeHtml(label)}${hint}</span><b>${escapeHtml(f.signed(eur))}</b></div>`;
      const slemsSplit = split(totals.saving_eur, totals.power_eur);
      hero = `<div class="history-hero"><span class="history-hero-value ${sum < -0.004 ? "bad" : "good"}">${escapeHtml(
        f.signed(sum)
      )}</span><div class="history-hero-text"><span class="history-hero-label">${escapeHtml(
        (battery != null ? h.heroBoth : h.heroLabel).replace("{period}", h.heroPeriods[state.period])
      )}</span>${battery != null ? `<span class="hint">${escapeHtml(h.heroAgainst)}</span>` : slemsSplit}</div></div>${
        battery != null
          ? `<div class="history-hero-parts">${line("SLEMS", totals.total_eur, slemsSplit)}${line(
              h.legendBattery, battery, split(totals.battery_eur, totals.battery_power_eur)
            )}</div>`
          : ""
      }`;
    }
    // Protection charges of the batteries in the period, per battery.
    const protect = {};
    for (const row of rows) {
      for (const item of row.protect?.items || []) protect[item.name] = (protect[item.name] || 0) + item.starts;
    }
    const protectLine = totals?.protect_starts
      ? `<p class="hint">${escapeHtml(
          `${h.protectLine.replace("{count}", totals.protect_starts).replace("{kwh}", f.kwh2(totals.protect_wh))} (${Object.entries(protect)
            .map(([name, starts]) => `${name}: ${starts}`)
            .join(", ")})`
        )}</p>`
      : "";
    const parts = totals?.days
      ? [
          totals.price_eur ? `${escapeHtml(h.partPrice)} <b>${escapeHtml(f.signed(totals.price_eur))}</b>` : "",
          totals.cap_eur ? `${escapeHtml(h.partCap)} <b>${escapeHtml(f.signed(totals.cap_eur))}</b>` : "",
          totals.hold_eur ? `${escapeHtml(h.partHold)} <b>${escapeHtml(f.signed(-totals.hold_eur))}</b>` : "",
        ].filter(Boolean)
      : [];
    const tiles = [costs, savings].filter((list) => list.length).map((list) => `<div class="tiles">${list.join("")}</div>`);
    const summary = tiles.length
      ? `<section class="card"><h2>${escapeHtml(h.savingTitle)}</h2>${hero}
          ${
            totals?.days
              ? `<p class="hint">${escapeHtml(
                  h.daysNote
                    .replace("{days}", totals.days)
                    .replace("{first}", f.day(result.first, { day: "2-digit", month: "2-digit" }))
                )}</p>`
              : ""
          }
          ${tiles.join("")}
          ${parts.length ? `<div class="history-parts">${parts.map((part) => `<span>${part}</span>`).join("")}</div>` : ""}${protectLine}</section>`
      : result.has_tariff === false
        ? `<section class="card"><p class="empty">${hintHtml(h.noTariff)}</p></section>`
        : "";

    const selected = rows.find((row) => row.day === state.day) || rows.find((row) => !row.running) || rows[0];
    const body = rows
      .map((row) => {
        const label = f.day(row.day, { weekday: "short", day: "2-digit", month: "2-digit" });
        const note = [
          row.running
            ? h.running
            : row.pauses > 0 || (row.observed_h > 0 && row.observed_h < 23.5)
              ? h.observed.replace("{hours}", f.kwh(row.observed_h * 1000))
              : "",
          row.protect ? h.protectNote.replace("{count}", row.protect.starts) : "",
        ]
          .filter(Boolean)
          .join(" · ");
        const saving =
          row.total_eur != null
            ? `<span class="${row.total_eur < -0.004 ? "loss" : ""}">${escapeHtml(f.money(row.total_eur))}</span>${
                row.power_eur != null
                  ? `<span class="sub">${escapeHtml(
                      h.totalSub.replace("{energy}", f.signed(row.saving_eur ?? 0)).replace("{power}", f.signed(row.power_eur))
                    )}</span>`
                  : ""
              }`
            : `<span class="muted">–</span>`;
        // The whole line selects the day; the button keeps it reachable by keyboard.
        return `<tr class="${row === selected ? "selected" : ""}" data-action="history-day" data-key="${row.day}"><th scope="row"><button class="link" data-action="history-day" data-key="${
          row.day
        }" aria-pressed="${row === selected}">${escapeHtml(label)}</button>${
          note ? `<span class="sub">${escapeHtml(note)}</span>` : ""
        }</th><td>${saving}</td>${HISTORY_PARTS.map((part) => `<td>${this._historyCell(part, row[part], f)}</td>`).join("")}</tr>`;
      })
      .join("");
    const judged = (part) => rows.filter((row) => row[part] && !["open"].includes(row[part].verdict));
    const count = (part) => {
      const list = judged(part);
      return list.length
        ? h.ofTotal.replace("{met}", list.filter((row) => HISTORY_CLASSES[part][row[part].verdict] === "ok").length).replace("{total}", list.length)
        : "";
    };
    const errors = rows.filter((row) => row.forecast?.pv_pct != null).map((row) => Math.abs(row.forecast.pv_pct));
    const targetRows = rows.filter((row) => row.targets);
    const sums = {
      peak: count("peak"),
      price: totals?.price_eur ? f.signed(totals.price_eur) : "",
      cap: totals?.cap_eur ? f.signed(totals.cap_eur) : count("cap"),
      grid_friendly: count("grid_friendly"),
      morning: count("morning"),
      targets: targetRows.length
        ? h.ofTotal
            .replace("{met}", targetRows.reduce((sum, row) => sum + row.targets.met, 0))
            .replace("{total}", targetRows.reduce((sum, row) => sum + row.targets.total, 0))
        : "",
      forecast: errors.length ? `± ${Math.round(errors.reduce((sum, value) => sum + value, 0) / errors.length)} %` : "",
    };
    const table = `<section class="card"><h2>${escapeHtml(h.tableTitle)}</h2><p class="hint">${escapeHtml(h.tableHint)}</p>
      <div class="table-wrap"><table class="history-table"><thead><tr><th scope="col">${escapeHtml(h.cols.day)}</th><th scope="col">${escapeHtml(
        h.cols.saving
      )}</th>${HISTORY_PARTS.map((part) => `<th scope="col">${escapeHtml(h.cols[part])}</th>`).join("")}</tr></thead>
      <tbody>${body}<tr class="sum"><th scope="row">${escapeHtml(h.total)}</th><td>${
        totals?.days ? escapeHtml(f.money(totals.total_eur)) : ""
      }</td>${HISTORY_PARTS.map((part) => `<td>${escapeHtml(sums[part])}</td>`).join("")}</tr></tbody></table></div>
      ${h.explain.map((note) => `<p class="hint">${hintHtml(note)}</p>`).join("")}</section>`;
    this._setSection("history", head + summary + this._historyChart(rows, f) + table + this._historyDetail(selected, f));
    // On a narrow screen the bars scroll sideways: start at the newest day (right).
    // A redrawn section has a new element, so this runs once per drawing.
    const chart = this.shadowRoot.querySelector(".history-chart");
    const wrap = chart?.parentElement;
    if (wrap && !wrap.dataset.scrolled) {
      wrap.dataset.scrolled = "1";
      // The newest bar ends at this share of the width (fewer days leave room on the right).
      const end = parseFloat(chart.dataset.end) * wrap.scrollWidth;
      wrap.scrollLeft = Math.max(0, end - wrap.clientWidth + 24);
    }
  }

  /** Input for a simulation value; entity keys take name, unit and limits from the real setting. */
  _simField(path, { entity, label, unit, min, max, step, disabled = false } = {}) {
    const t = this._t;
    const [group, key] = path.includes(".") ? path.split(".") : [null, path];
    const form = this._sim.form;
    const value = group ? form[group]?.[key] : form[key];
    const stateObj = entity ? this._state(entity) : null;
    const a = stateObj?.attributes || {};
    const name = label ?? (stateObj ? this._name(stateObj) : key);
    const hint = entity ? t.settingHints[entity] : null;
    const info = hint
      ? `<button class="info" data-action="toggle-hint" data-key="${entity}" title="${escapeHtml(hintPlain(hint))}" aria-label="${escapeHtml(hintPlain(hint))}"><ha-icon icon="mdi:information-outline"></ha-icon></button>${
          this._openHints.has(entity) ? `<span class="setting-hint">${hintHtml(hint)}</span>` : ""
        }`
      : "";
    if (typeof value === "boolean") {
      return `<div class="setting"><span>${escapeHtml(name)}${info}</span><label class="switch">
        <input type="checkbox" data-sim="${path}" data-kind="sim-bool" aria-label="${escapeHtml(name)}" ${value ? "checked" : ""}${disabled ? " disabled" : ""}><span></span></label></div>`;
    }
    const stepValue = step ?? a.step ?? 1;
    const decimals = String(stepValue).split(".")[1]?.length ?? 0;
    const shown = Number.isFinite(value) ? Number(value).toFixed(decimals) : "";
    return `<div class="setting"><span>${escapeHtml(name)}${info}</span><span class="number">
      <input type="number" data-sim="${path}" data-kind="sim-number" aria-label="${escapeHtml(name)}" value="${escapeHtml(shown)}"
        min="${min ?? a.min ?? ""}" max="${max ?? a.max ?? ""}" step="${stepValue}"${disabled ? " disabled" : ""}><span class="unit">${escapeHtml(unit ?? a.unit_of_measurement ?? "")}</span></span></div>`;
  }

  /** Whether the simulation plans with a power price: the chosen import tariff, else the current one. */
  _simPowerPriced() {
    const chosen = this._sim.form?.import_tariff;
    if (chosen) return Boolean((this._sim.result?.base?.tariffs?.import || []).find((o) => o.id === chosen)?.power_price);
    return this._number(this._state("power_peak")) !== null;
  }

  /** Select of a simulation setting with the options and their names of the real select entity. */
  _simSelect(path, entity) {
    const [group, key] = path.split(".");
    const value = this._sim.form?.[group]?.[key];
    const stateObj = this._state(entity);
    if (!stateObj) return "";
    const name = this._name(stateObj);
    const label = (option) => (this._hass.formatEntityState ? this._hass.formatEntityState(stateObj, option) : option);
    return `<div class="setting"><span>${escapeHtml(name)}</span><select data-sim="${path}" data-kind="sim-select" aria-label="${escapeHtml(name)}">
      ${(stateObj.attributes.options || []).map((o) => `<option value="${escapeHtml(o)}" ${o === value ? "selected" : ""}>${escapeHtml(label(o))}</option>`).join("")}
      </select></div>`;
  }

  // A comparison tariff whose import or feed-in side the price aware control
  // plans with (empty: the current tariff); only with comparison tariffs for that side.
  _simTariff(key, side, label) {
    const choices = this._sim.result?.base?.tariffs?.[side] || [];
    if (!choices.length) return "";
    const value = this._sim.form?.[key] || "";
    const options = [{ id: "", name: this._t.simCurrentTariff }, ...choices];
    return `<div class="setting"><span>${escapeHtml(label)}</span><select data-sim="${key}" data-kind="sim-select" aria-label="${escapeHtml(label)}">
      ${options.map((o) => `<option value="${escapeHtml(o.id)}" ${o.id === value ? "selected" : ""}>${escapeHtml(o.name)}</option>`).join("")}
      </select></div>`;
  }

  /** The battery priority threshold the simulation plans with today and tomorrow. */
  _simBatteryPriority() {
    const r = this._sim.result;
    if (!r || r.battery_priority_pct === null || r.battery_priority_pct === undefined) return "";
    const tomorrow = r.battery_priority_tomorrow_pct ?? r.battery_priority_pct;
    const text = this._t.simBatteryPriority
      .replace("{today}", this._percent(r.battery_priority_pct))
      .replace("{tomorrow}", this._percent(tomorrow));
    return `<div class="setting-extra"><span class="setting-effective">${escapeHtml(text)}</span></div>`;
  }

  _simControls() {
    const t = this._t;
    const s = this._sim.form?.settings || {};
    const field = (path, options) => this._simField(path, options);
    const setting = (key, entity, options = {}) => field(`settings.${key}`, { entity, ...options });
    const group = (title, body) => `<div class="sim-group"><h3>${escapeHtml(title)}</h3><div class="settings">${body}</div></div>`;
    const option = (title, switchKey, switchEntity, children) =>
      group(title, setting(switchKey, switchEntity) + (s[switchKey] ? children : ""));
    return `
      <div class="sim-actions"><button class="link" data-action="sim-reset">${escapeHtml(t.simReset)}</button></div>
      ${(() => {
        // The tariff of everything that uses prices: price plan, daily targets, power price.
        const tariffs = this._simTariff("import_tariff", "import", t.simImportTariff) + this._simTariff("export_tariff", "export", t.simExportTariff);
        return tariffs ? group(t.simTariff, tariffs) : "";
      })()}
      ${group(
        t.simForecast,
        field("pv_pct", { label: t.simPv, unit: "%", min: -90, max: 100, step: 5 }) +
          field("consumption_pct", { label: t.simConsumption, unit: "%", min: -90, max: 200, step: 5 })
      )}
      ${group(
        t.simBatteries,
        field("battery.capacity_kwh", { label: t.simCapacity, unit: "kWh", min: 0.5, max: 500, step: 0.1 }) +
          field("battery.min_soc_pct", { label: t.simMinSoc, unit: "%", min: 0, max: 100, step: 1 }) +
          field("battery.max_soc_pct", { label: t.simMaxSoc, unit: "%", min: 0, max: 100, step: 1 }) +
          field("battery.max_charge_w", { label: t.simChargePower, unit: "W", min: 0, max: 100000, step: 100 }) +
          field("battery.max_discharge_w", { label: t.simDischargePower, unit: "W", min: 0, max: 100000, step: 100 })
      )}
      ${group(
        t.groups.priority,
        setting("battery_priority_auto", "battery_priority_auto") +
          setting("battery_priority_soc_pct", "battery_priority_soc", { disabled: s.battery_priority_auto }) +
          this._simBatteryPriority() +
          setting("charge_secured_buffer_kwh", "charge_secured_buffer") +
          setting("discharge_max_grid_export_w", "discharge_max_grid_export", { max: 100000 })
      )}
      ${option(t.groups.gridFriendly, "grid_friendly_charging", "grid_friendly_charging",
        setting("grid_friendly_buffer_kwh", "grid_friendly_buffer"))}
      ${option(t.groups.night, "night_discharge", "night_discharge", setting("night_reserve_pct", "night_reserve"))}
      ${option(t.groups.price, "price_control", "price_control",
        setting("price_min_gain_ct", "price_min_gain") +
          setting("grid_charge", "grid_charge") +
          (s.grid_charge
            ? setting("grid_charge_max_soc_pct", "grid_charge_max_soc") +
              setting("grid_import_max_w", "grid_import_max")
            : "") +
          setting("battery_export", "battery_export"))}
      ${option(t.groups.peak, "peak_shaving", "peak_shaving",
        this._simSelect("settings.peak_shaving_mode", "peak_shaving_mode") +
          (this._simPowerPriced() ? setting("peak_grid_charge", "peak_grid_charge") : "") +
          setting("peak_shaving_grid_limit_w", "peak_shaving_grid_limit", { disabled: ["auto_limit", "economic"].includes(s.peak_shaving_mode) }) +
          setting("peak_shaving_soc_threshold_pct", "peak_shaving_soc_threshold", { min: 0, disabled: ["auto_threshold", "economic"].includes(s.peak_shaving_mode) }) +
          (s.peak_shaving_mode !== "manual" ? setting("peak_shaving_reserve_pct", "peak_shaving_reserve") : ""))}
      ${option(t.groups.feedInCap, "feed_in_cap", "feed_in_cap",
        setting("pv_peak_power_kwp", "pv_peak_power") +
          setting("feed_in_cap_limit_pct", "feed_in_cap_limit") +
          setting("feed_in_cap_auto_buffer", "feed_in_cap_auto_buffer") +
          setting("feed_in_cap_buffer_pct", "feed_in_cap_buffer", { disabled: s.feed_in_cap_auto_buffer }))}`;
  }

  _onSimChange(target) {
    const path = target.dataset.sim;
    const [group, key] = path.includes(".") ? path.split(".") : [null, path];
    const form = this._sim.form;
    let value;
    if (target.dataset.kind === "sim-bool") value = target.checked;
    else if (target.dataset.kind === "sim-select") value = target.value;
    else {
      value = parseFloat(target.value);
      if (!Number.isFinite(value)) return;
      // Typed values are not held to min and max by the browser.
      const [min, max] = [parseFloat(target.min), parseFloat(target.max)];
      if (Number.isFinite(min)) value = Math.max(min, value);
      if (Number.isFinite(max)) value = Math.min(max, value);
    }
    if (group) form[group][key] = value;
    else form[key] = value;
    this._sections.simcontrols = undefined;
    this._render();
    this._simSchedule();
  }

  // --- batteries & consumers -----------------------------------------------------

  _renderBatteries() {
    const t = this._t;
    const batteries = this._config.batteries || [];
    if (!batteries.length) {
      this._setSection("batteries-list", `<p class="empty">${t.noBatteries}</p>`);
      return;
    }
    this._setSection(
      "batteries-list",
      batteries
        .map((b) => {
          const s = (key) => this._state(key, b.device_id);
          const soc = this._number(s("battery_soc"));
          const enabled = s("battery_enabled");
          const notResponding = s("not_responding");
          const direction = (value, idle = t.idle) => {
            if (value === null || value === undefined) return undefined;
            const text = value > 10 ? t.charging : value < -10 ? t.discharging : idle;
            return { text: `${this._watts(Math.abs(value))} (${text})` };
          };
          const rows = [
            [t.storedEnergy, s("stored_energy") && { text: this._storedOf(s("stored_energy")) ?? this._format(s("stored_energy")) }, s("stored_energy")?.entity_id],
            [t.powerGridSide, direction(this._batteryPower(b.device_id), this._idleText(b.device_id)), (s("ac_power") || s("battery_power"))?.entity_id],
            [t.setPoint, direction(this._number(s("planned_power"))), s("planned_power")?.entity_id],
            [t.efficiency, s("round_trip_efficiency"), s("round_trip_efficiency")?.entity_id],
            [t.state, s("inverter_state"), s("inverter_state")?.entity_id],
            [t.temperature, s("internal_temperature"), s("internal_temperature")?.entity_id],
          ].filter(([, st]) => st);
          let problem = "";
          const selfTest = s("self_test_result");
          const testRunning = selfTest?.state === "running";
          const trialState = s("profile_trial")?.state;
          const progress = testRunning ? this._selfTestProgress(selfTest, TRIAL_STATES.includes(trialState)) : "";
          const cancelTest = `<button class="link" data-action="self-test-off" data-entity="${s("self_test")?.entity_id}">${t.selfTestCancel}</button>`;
          const pause = s("communication_paused");
          if (pause?.state === "on") {
            const until = this._time(pause.attributes.paused_until);
            const text = (pause.attributes.reason === "firmware_update" ? t.pausedFirmware : t.pausedManual).replace("{time}", until);
            problem = `<div class="info-box"><ha-icon icon="mdi:pause-circle-outline"></ha-icon><span>${escapeHtml(text)}</span>
              <button class="link" data-action="menu-resume" data-entity="${pause.entity_id}">${t.resume}</button>
              <button class="link" data-action="menu-extend" data-entity="${pause.entity_id}">${escapeHtml(this._extendLabel())}</button></div>`;
          } else if (s("battery_soc")?.state === "unavailable") {
            problem = `<div class="problem"><ha-icon icon="mdi:alert-circle"></ha-icon><span><b>${t.unreadable}</b> – ${t.unreadableText}</span></div>`;
          } else if ([...TRIAL_STATES, "observing"].includes(trialState)) {
            const box = trialState === "failed" ? "problem" : "info-box";
            const icon = trialState === "failed" ? "mdi:alert-circle" : "mdi:clipboard-check-outline";
            // A test started again after a failed or unclear trial shows its progress as well.
            const running = testRunning && trialState !== "observing";
            problem = `<div class="${box}"><ha-icon icon="${icon}"></ha-icon><span>${escapeHtml(t.trialText[trialState])}${
              running ? progress : ""
            }</span>${running ? cancelTest : ""}</div>`;
          } else if (notResponding?.state === "on") {
            const attrs = notResponding.attributes;
            const retry = this._time(attrs.retry_at);
            const text = t.notRespondingText
              .replace("{reason}", t.notRespondingReasons[attrs.reason] || attrs.reason || "–")
              .replace("{time}", retry);
            problem = `<div class="problem"><ha-icon icon="mdi:alert-circle"></ha-icon><span><b>${t.notResponding}</b> – ${escapeHtml(text)}</span></div>`;
          } else if (notResponding?.attributes?.bms_full_soc != null) {
            const text = t.bmsFullText.replace("{soc}", Math.round(notResponding.attributes.bms_full_soc));
            problem = `<div class="info-box"><ha-icon icon="mdi:battery-check-outline"></ha-icon><span>${escapeHtml(text)}</span></div>`;
          } else if (notResponding?.attributes?.bms_empty_soc != null) {
            const text = t.bmsEmptyText.replace("{soc}", Math.round(notResponding.attributes.bms_empty_soc));
            problem = `<div class="info-box"><ha-icon icon="mdi:battery-outline"></ha-icon><span>${escapeHtml(text)}</span></div>`;
          }
          if (!problem && testRunning) {
            problem = `<div class="info-box"><ha-icon icon="mdi:battery-check-outline"></ha-icon><span>${escapeHtml(
              t.selfTestRunning
            )}${progress}</span>${cancelTest}</div>`;
          } else if (!problem && selfTest?.state === "unclear") {
            problem = `<div class="info-box"><ha-icon icon="mdi:battery-check-outline"></ha-icon><span><b>${t.selfTestUnclear}</b> – ${escapeHtml(
              t.selfTestUnclearText
            )}</span><button class="link" data-action="menu-details" data-device="${b.device_id}">${t.selfTestProblemText}</button></div>`;
          } else if (!problem && (selfTest?.state === "warning" || selfTest?.state === "failed")) {
            problem = `<div class="problem"><ha-icon icon="mdi:battery-alert-variant-outline"></ha-icon><span><b>${
              t.selfTestProblem[selfTest.state]
            }</b> – </span><button class="link" data-action="menu-details" data-device="${b.device_id}">${t.selfTestProblemText}</button></div>`;
          }
          const selfTestChip =
            selfTest?.state === "running"
              ? `<span class="chip">${t.selfTestRunningChip}</span>`
              : selfTest?.state === "pending"
                ? `<span class="chip">${t.selfTestPendingChip}</span>`
                : "";
          return `<section class="card">
            <div class="card-head"><h2>${escapeHtml(b.name)}</h2>${this._batteryMenu(b)}</div>
            ${this._cardChips(`${selfTestChip}${enabled?.state === "off" ? `<span class="chip">${t.disabled}</span>` : ""}${
              s("last_full_charge")?.attributes?.preferred ? `<span class="chip" title="${escapeHtml(t.fullChargeDueHint)}">${t.fullChargeDue}</span>` : ""
            }`)}
            ${problem}
            <div class="soc"${s("battery_soc")?.entity_id ? ` data-more-info="${s("battery_soc").entity_id}"` : ""}><div class="soc-bar"><div style="width:${soc ?? 0}%"></div></div>
              <span>${soc === null ? "–" : Math.round(soc) + " %"}</span></div>
            <dl>${rows.map(([label, st, entityId]) => this._row(label, escapeHtml(st.text ?? this._format(st)), entityId)).join("")}</dl>
            ${this._cellSection(b)}
          </section>`;
        })
        .join("")
    );
  }

  /** Progress of a running self-test: step of all, the time so far and the usual
   * duration (the steps end once the battery delivers, so no remaining time). */
  _selfTestProgress(selfTest, trial) {
    const t = this._t;
    const { phase, step, steps, started_at: startedAt } = selfTest.attributes;
    if (!step || !steps) return "";
    const minutes = startedAt ? Math.max(0, Math.floor((Date.now() - new Date(startedAt).getTime()) / 60000)) : 0;
    const text = t.selfTestProgress
      .replace("{phase}", (t.selfTestPhases[phase] || phase || "–").replace("{soc}", `${selfTest.attributes.room_target_pct} %`))
      .replace("{step}", step)
      .replace("{steps}", steps)
      .replace("{minutes}", minutes)
      .replace("{typical}", trial ? "8–9" : "5–10");
    return `<br>${escapeHtml(text)}<span class="test-bar"><span style="width:${Math.round((step / steps) * 100)}%"></span></span>`;
  }

  _cellSection(battery) {
    const t = this._t;
    const s = (key) => this._state(key, battery.device_id);
    const top = s("top_cell_delta");
    const phase = s("balancing_phase");
    const switchState = s("cell_balancing");
    if (!top) return "";
    const status = top?.attributes?.status;
    const statusLabel = { green: t.statusGreen, yellow: t.statusYellow, orange: t.statusOrange, red: t.statusRed }[status];
    const icon = { green: "mdi:check-circle", yellow: "mdi:alert-circle-outline", orange: "mdi:alert", red: "mdi:alert-octagon" }[status];
    const topValue =
      top && this._number(top) !== null
        ? `${escapeHtml(this._format(top))}${status ? ` <span class="status ${status}"><ha-icon icon="${icon}"></ha-icon>${statusLabel}</span>` : ""}`
        : `<span class="muted">${t.noTopMeasurement}</span>`;
    const balancing = switchState?.state === "on";
    const blocked = this._balancingBlocked(battery.device_id);
    const disabled = blocked ? ` disabled title="${escapeHtml(blocked)}"` : "";
    const hint = blocked ? `<span class="muted balancing-hint">${blocked}</span>` : "";
    let action = "";
    if (switchState && balancing) {
      action = `<div class="balancing-run"><ha-icon icon="mdi:scale-balance"></ha-icon>
          <span>${escapeHtml(this._format(phase))}</span>
          <button class="link" data-action="balancing-off" data-entity="${switchState.entity_id}">${t.cancelBalancing}</button></div>`;
    } else if (switchState && top?.attributes?.suggest_balancing) {
      const text = t.balancingSuggestedText.replace("{delta}", Math.round(this._number(top)));
      action = `<div class="suggestion" title="${escapeHtml(text)}">
          <ha-icon icon="mdi:scale-unbalanced"></ha-icon>
          <span class="suggestion-text"><b>${t.balancingSuggested}</b><span>${escapeHtml(text)}</span></span>
          ${hint}<button class="primary" data-action="balancing-on" data-entity="${switchState.entity_id}" data-name="${escapeHtml(battery.name)}" data-delta="${escapeHtml(top?.state ?? "")}"${disabled}>${t.startBalancing}</button>
        </div>`;
    }
    const result = t.balancingResults[phase?.attributes?.last_result];
    const lastRun = !balancing && result ? `<dt>${t.lastBalancing}</dt><dd>${escapeHtml(result)}</dd>` : "";
    return `<div class="cells">
        <dl>
          ${this._row(t.topCellDelta, topValue, top?.entity_id)}
          ${lastRun}
        </dl>
        ${action}
      </div>`;
  }

  _renderConsumers() {
    const t = this._t;
    const consumers = this._config.consumers || [];
    if (!consumers.length) {
      this._setSection("consumers-list", `<p class="empty">${t.noConsumers}</p>`);
      return;
    }
    this._setSection(
      "consumers-list",
      consumers
        .map((c) => {
          const measured = this._hass.states[c.power_entity];
          const planned = this._state("planned_power", c.device_id);
          const attrs = planned?.attributes || {};
          const control = this._state("consumer_control", c.device_id);
          const hotWater = this._hotWater(c);
          const chips = [
            !c.controllable ? t.notControlled : "",
            control?.state === "off" ? t.controlOff : "",
            attrs.blocked ? t.blocked : "",
            attrs.saturated ? t.saturated : "",
            attrs.resting ? t.resting : "",
            attrs.running_on_its_own ? t.runningOnItsOwn : "",
            attrs.charge_now ? t.chargeNowChip : "",
            attrs.target_net_until ? t.targetNetChip : "",
            attrs.target_mode === "boost" ? t.targetBoostChip : "",
            attrs.target_mode === "forced" ? t.targetForcedChip : "",
          ]
            .filter(Boolean)
            .map((chip) => `<span class="chip">${chip}</span>`)
            .join("");
          // The car at a wallbox, and up to where it charges now.
          const vehicle = this._vehicleDetail(c);
          const vehicleRow = vehicle ? this._row(t.vehicle, escapeHtml(vehicle.text), planned?.entity_id) : "";
          const chargeNow = control?.state !== "off" ? this._state("charge_now", c.device_id) : null;
          const chargeNowSoc = chargeNow?.state === "on" ? this._state("charge_now_soc", c.device_id) : null;
          const chargeNowSection = chargeNowSoc
            ? `<div class="settings card-setting">${this._control(chargeNowSoc, { label: t.chargeNowUntil })}</div>`
            : "";
          // Switched on for days by SLEMS but no power: probably off or broken.
          const noPower = attrs.no_power_days
            ? `<div class="problem"><ha-icon icon="mdi:power-plug-off-outline"></ha-icon><span>${escapeHtml(
                t.noPowerText.replace("{days}", attrs.no_power_days)
              )}</span></div>`
            : "";
          const targetRows = this._consumerTargetRows(c);
          const heatingEnergy = this._heatingForecast(c);
          const heating = heatingEnergy
            ? this._row(heatingEnergy.label, escapeHtml(t.aboutEnergy.replace("{energy}", this._kwh(heatingEnergy.wh))), this._entityId("consumption_forecast_today"))
            : "";
          const hotWaterStatus = c.type === "heat_pump" ? this._row(t.state, escapeHtml(this._heatPumpState(c, measured)), c.power_entity) : "";
          return `<section class="card">
            <div class="card-head"><h2>${escapeHtml(c.name)}</h2>${this._consumerMenu(c)}</div>
            ${this._cardChips(chips)}
            ${noPower}
            <dl>
              ${hotWaterStatus}
              ${this._row(t.currentPower, escapeHtml(this._format(measured)), c.power_entity)}
              ${heating}
              ${vehicleRow}
              ${hotWater ? "" : targetRows}
            </dl>${
              // A heat pump: the switch controls only its hot water, not the heat pump.
              control && hotWater
                ? `<div class="settings card-setting">${this._control(control, { label: t.hotWaterControl })}${targetRows ? `<dl class="section-values">${targetRows}</dl>` : ""}</div>`
                : ""
            }${chargeNowSection}</section>`;
        })
        .join("")
    );
  }

  /** Labels below the name of a card, nothing without any. */
  _cardChips(chips) {
    return chips ? `<div class="chips card-chips">${chips}</div>` : "";
  }

  /** What a heat pump does now; heating and hot water apart only with a hot water release. */
  _heatPumpState(c, measured) {
    const states = this._t.heatPumpState;
    if ((this._powerW(measured) ?? 0) < CONSUMER_RUNNING_W) return states.standby;
    if (!this._hotWater(c)) return states.running;
    return this._state("planned_power", c.device_id)?.attributes?.hot_water_active ? states.hotWater : states.heating;
  }

  /**
   * Forecast energy of a heat pump today, without its hot water if controlled.
   * The forecast knows all heat pumps together: only with a single one.
   */
  _heatingForecast(c) {
    if (c.type !== "heat_pump" || (this._config.consumers || []).filter((other) => other.type === "heat_pump").length !== 1) return null;
    const hourly = this._state("consumption_forecast_today")?.attributes?.hourly;
    const total = (hourly || []).reduce((sum, hour) => sum + (hour.heat_pump_wh ?? 0), 0);
    if (total <= 0) return null;
    const t = this._t;
    if (!this._hotWater(c)) return { label: t.forecastToday, wh: total };
    const attrs = this._state("planned_power", c.device_id)?.attributes || {};
    const hotWater = (attrs.target_period_energy_wh ?? 0) + (attrs.target_energy_wh ?? 0);
    return { label: t.heatingToday, wh: Math.max(0, total - hotWater) };
  }

  /** Rows of a consumer's card about its daily target (of a heat pump: its hot water). */
  _consumerTargetRows(c) {
    const t = this._t;
    const planned = this._state("planned_power", c.device_id);
    const attrs = planned?.attributes || {};
    const type = this._state("target_type", c.device_id)?.state;
    const source = this._state("target_source", c.device_id)?.state;
    const targeted = c.controllable && this._state("consumer_control", c.device_id)?.state !== "off" && type && type !== "none";
    const temperature = this._consumerTemperature(c);
    const heater = c.type === "heating_rod" || this._hotWater(c);
    const windowText = targeted ? this._targetWindowText(attrs, source) : "";
    const energy = targeted && heater ? this._targetEnergyText(attrs) : "";
    const state = targeted ? this._targetStateText(attrs, source) : "";
    const row = (label, text) => (text ? this._row(label, escapeHtml(text), planned?.entity_id) : "");
    return (
      row(t.temperature, temperature) +
      row(this._targetWindowLabel(attrs, source), windowText) +
      row(t.energyNeed, energy) +
      row(this._targetWaitsForTomorrow(attrs) ? t.targetProgressTomorrow : t.targetProgress, state) +
      this._releaseRow(c)
    );
  }

  /** Whether the time window row shows a planned window (surplus window or
   * release before the forced run) rather than the set time. */
  _targetWindowPlanned(attrs, source) {
    return Boolean(attrs.target_surplus_window || (source !== "surplus" && attrs.target_latest_start && attrs.target_window_opens));
  }

  /** Label of the time window row: a planned release, a surplus window only
   * shown (source "surplus only"), else the set time. */
  _targetWindowLabel(attrs, source) {
    const t = this._t;
    if (attrs.target_surplus_window && source === "surplus") return t.laneLegend.surplus;
    return this._targetWindowPlanned(attrs, source) ? t.releasePlanned : t.timeWindow;
  }

  /** Planned window if there is one, else the set time: "12:08–14:38", "bis 15:30". */
  _targetWindowText(attrs, source) {
    const range = (from, until) => `${this._clock(from)}–${this._time(until)}`;
    if (attrs.target_surplus_window) return range(...attrs.target_surplus_window);
    if (this._targetWindowPlanned(attrs, source)) {
      return range(attrs.target_window_opens, attrs.target_latest_start);
    }
    if (attrs.target_net_until) return this._t.targetNetUntil.replace("{time}", this._clock(attrs.target_net_until));
    if (!attrs.target_deadline) return "";
    // A temperature target applies from midnight without an earliest start.
    if (attrs.target_earliest && this._serverParts(new Date(attrs.target_earliest)).hour) {
      return range(attrs.target_earliest, attrs.target_deadline);
    }
    return this._t.targetUntil.replace("{time}", this._clock(attrs.target_deadline));
  }

  /** Whether a daily target waits for its earliest start on a later day (after the deadline until midnight or that start). */
  _targetWaitsForTomorrow(attrs) {
    return (
      attrs.target_mode === "waiting" &&
      Boolean(attrs.target_earliest) &&
      this._serverParts(new Date(attrs.target_earliest)).date !== this._serverDate("today")
    );
  }

  /** Energy still needed, once reached that of the coming period: "noch ca. 2,5 kWh", "morgen ca. 3 kWh". */
  _targetEnergyText(attrs) {
    const t = this._t;
    const text = (template, wh) => template.replace("{energy}", this._kwh(wh));
    const isToday = (iso) => this._serverParts(new Date(iso)).date === this._serverDate("today");
    const energy = attrs.target_energy_wh;
    if (attrs.target_mode === "done" || energy === 0) {
      const next = attrs.target_energy_next_wh;
      if (!next || !attrs.target_energy_next_at) return "";
      return text(isToday(attrs.target_energy_next_at) ? t.targetEnergyToday : t.targetEnergyTomorrow, next);
    }
    if (energy > 0) {
      return text(this._targetWaitsForTomorrow(attrs) ? t.targetEnergyTomorrow : t.targetEnergyLeft, energy);
    }
    return attrs.target_type === "temperature" ? t.targetEnergyLearning : "";
  }

  /** "1,5 / 2 h · wartet bis 10:30"; of a temperature target only the state. */
  _targetStateText(attrs, source) {
    const parts = attrs.target_type === "temperature" ? [] : [this._targetProgressText(attrs)];
    // Safety net: the replacement target, unless the time window row shows it already.
    const windowShowsNet = !this._targetWindowPlanned(attrs, source) && !attrs.target_surplus_window;
    if (attrs.target_net_until && !windowShowsNet) parts.push(this._t.targetNetUntil.replace("{time}", this._clock(attrs.target_net_until)));
    return [...parts, ...this._targetModeTexts(attrs)].join(" · ");
  }

  /** Planned power of a consumer; with current control also "(6 A, 3 phases)". */
  _plannedText(planned, controlOff = false) {
    if (controlOff) return this._t.plannedControlOff;
    const a = planned.attributes || {};
    const text = this._format(planned);
    if (a.saturated && this._number(planned) !== null) return `${text} (${this._t.heldCommand})`;
    if (a.current_a === null || a.current_a === undefined || !this._number(planned)) return text;
    return `${text} (${this._t.currentDetail(a.current_a, a.phases)})`;
  }

  /** "Automatic · budget 2.3 kWh · the batteries do not cover it" for a consumer's battery support. */
  _supportText(support) {
    const t = this._t;
    const a = support.attributes || {};
    const parts = [this._format(support)];
    if (support.state === "auto" && a.budget_kwh !== null && a.budget_kwh !== undefined) {
      parts.push(t.supportBudget.replace("{kwh}", this._kwh(a.budget_kwh * 1000)));
    }
    parts.push(a.battery_covers ? t.supportFromBattery : t.supportFromGrid);
    return parts.join(" · ");
  }

  /** Whether the consumer's daily target is the hot water of a heat pump. */
  _hotWater(c) {
    const id = this._entityId("target_type", c.device_id);
    return Boolean(id && this._hass.entities?.[id]?.translation_key === "hot_water_target_type");
  }

  /** Release window of a consumer started by the user's automation. */
  _releaseSection(c) {
    const t = this._t;
    const window = this._state("release_window", c.device_id);
    if (!window) return null;
    const controls = [[window, t.releaseWindow]];
    const type = this._state("target_type", c.device_id)?.state;
    const source = this._state("target_source", c.device_id)?.state;
    if (parseFloat(window.state) > 0 && type && type !== "none" && source !== "surplus") {
      controls.push([this._state("window_before_forced", c.device_id), t.windowBeforeForced]);
    }
    if (type && type !== "none") controls.push([this._state("surplus_window", c.device_id), t.surplusWindow]);
    const title = this._hotWater(c) ? t.hotWaterReleaseSection : t.releaseSection;
    return { card: "release", title, rows: controls.map(([st, label]) => [st, { label }]) };
  }

  /** Settings of a consumer's daily target (only the ones of its kind). */
  _targetSection(c) {
    const t = this._t;
    const s = (key) => this._state(key, c.device_id);
    const kind = s("target_type");
    if (!kind) return null;
    const type = kind.state;
    const controls = [[kind, t.targetKind]];
    if (type === "runtime" || type === "enabled") controls.push([s("target_hours"), t.targetHours]);
    if (type === "energy") controls.push([s("target_energy"), t.targetEnergy]);
    if (type === "soc") controls.push([s("target_soc"), t.targetSoc]);
    if (type === "temperature") {
      controls.push(
        [s("target_sensor"), t.targetSensor],
        [s("target_min_temperature"), t.targetMin],
        [s("target_max_temperature"), t.targetMax],
        [s("target_min_again"), t.targetMinAgain]
      );
      const toTarget = s("force_to_target");
      if (toTarget) controls.push([toTarget, t.forceToTarget]);
      // Only for a release consumer with a switching differential.
      const compensate = s("compensate_switch_diff");
      if (compensate) controls.push([compensate, t.compensateSwitchDiff]);
    }
    if (type !== "none") {
      const earliest = s("target_earliest_enabled");
      controls.push([earliest, t.targetEarliestOn]);
      if (earliest?.state === "on") controls.push([s("target_earliest"), t.targetEarliest]);
    }
    if (type !== "none") controls.push([s("target_deadline"), t.targetDeadline], [s("target_source"), t.targetSource]);
    if (type !== "none" && type !== "temperature") controls.push([s("target_priority"), t.targetPriority]);
    // The target needs more time than its window (earliest start to deadline) has.
    const fits = this._state("planned_power", c.device_id)?.attributes?.target_fits;
    const warning = fits === false
      ? `<div class="problem"><ha-icon icon="mdi:alert-circle-outline"></ha-icon><span>${escapeHtml(
          type === "energy" ? t.targetNoFitEnergy : t.targetNoFit
        )}</span></div>`
      : "";
    const title = this._hotWater(c) ? t.hotWaterTargetSection : t.targetSection;
    return { card: "target", title, note: warning, rows: controls.map(([st, label]) => [st, { label }]) };
  }

  /**
   * The settings of a consumer in blocks for the settings tab: [{card, title,
   * rows: [[state, options of _control]], note}], none without settings.
   */
  _consumerBlocks(c) {
    const t = this._t;
    const s = (key) => this._state(key, c.device_id);
    const blocks = [];
    const control = s("consumer_control");
    // A heat pump: the switch controls only its hot water.
    if (control) {
      blocks.push({ card: "control", title: t.consumerControl, rows: [[control, { label: this._hotWater(c) ? t.hotWaterControl : null }]] });
    }
    if (c.controllable) blocks.push(this._releaseSection(c), this._targetSection(c));
    const support = s("battery_support");
    if (support) blocks.push({ card: "support", title: t.batterySupport, rows: [[support, { label: t.batterySupport }]] });
    // Only while the feed-in cap is on.
    const capMode = s("cap_mode");
    if (capMode && this._capState()) {
      const storage = s("storage_capacity");
      blocks.push({
        card: "cap",
        title: t.capSection,
        rows: [[capMode, { label: t.capRole, disabledNote: control?.state === "off" ? t.onlyWithControl : null }]],
        note: "",
        after: storage ? `<dl>${this._row(t.storageCapacity, escapeHtml(this._storageText(storage)), storage.entity_id)}</dl>` : "",
      });
    }
    const learning = s("consumer_learning");
    if (learning) {
      const learnedPower = s("learned_power") || s("learned_max_power");
      blocks.push({
        card: "learning",
        title: t.consumerLearning,
        rows: [[learning, {}], ...(learning.state === "on" && learnedPower ? [[learnedPower, {}]] : [])],
      });
    }
    return blocks
      .filter(Boolean)
      .map((block) => ({ ...block, rows: block.rows.filter(([st]) => st) }))
      .filter((block) => block.rows.length);
  }

  /** A block of _consumerBlocks as in the other sections. */
  _consumerBlockHtml(block) {
    return `<div class="setting-block" data-card="${block.card}"><h3 class="block-title">${escapeHtml(block.title)}</h3>${
      block.note || ""
    }<div class="settings">${block.rows.map(([st, options]) => this._control(st, options)).join("")}</div>${block.after || ""}</div>`;
  }

  /** "2,5 / 4 h · bis 22:00 · erzwungen ab 19:30" or "43 °C · min. 40 °C · Ziel 55 °C". */
  /** Progress of a daily target; ``paused``: its consumer's control is off, nothing is planned. */
  _targetText(attrs, source) {
    const t = this._t;
    const language = this._hass?.locale?.language || "en";
    const number = (v) => new Intl.NumberFormat(language, { maximumFractionDigits: 1 }).format(v);
    const clock = (iso) => this._time(iso);
    const mode = attrs.target_mode;
    const parts = [];
    if (attrs.target_type === "temperature") {
      const temperature = attrs.target_temperature_c;
      parts.push(temperature === null || temperature === undefined ? "– °C" : `${number(temperature)} °C`);
      parts.push(`${t.targetMinShort} ${number(attrs.target_goal)} °C`, `${t.targetGoalTemp} ${number(attrs.target_max_temperature_c)} °C`);
    } else {
      parts.push(this._targetProgressText(attrs));
    }
    // Under the safety net the replacement target instead of the deadline.
    parts.push(
      attrs.target_net_until
        ? t.targetNetUntil.replace("{time}", clock(attrs.target_net_until))
        : t.targetUntil.replace("{time}", clock(attrs.target_deadline))
    );
    if (attrs.plugged === false && mode !== "done") parts.push(t.unplugged);
    const energy = attrs.target_energy_wh;
    if (mode !== "done" && energy > 0) {
      // Waiting for a later day: the energy is that of the coming period.
      const text = this._targetWaitsForTomorrow(attrs)
        ? attrs.target_energy_estimated ? t.targetEnergyTomorrowEstimated : t.targetEnergyTomorrow
        : attrs.target_energy_estimated ? t.targetEnergyEstimated : t.targetEnergyLeft;
      parts.push(text.replace("{energy}", `${number(energy / 1000)} kWh`));
    }
    else if (mode !== "done" && attrs.target_type === "temperature" && (energy === null || energy === undefined)) {
      parts.push(t.targetEnergyLearning);
    }
    return [...parts, ...this._targetModeTexts(attrs)].join(" · ");
  }

  /** "1,5 / 2 h" of a daily target by runtime, energy or state of charge. */
  _targetProgressText(attrs) {
    const number = (v) => new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 1 }).format(v);
    if (attrs.target_type === "soc" && !attrs.target_done && (attrs.vehicle_soc_pct === null || attrs.vehicle_soc_pct === undefined)) {
      return `– / ${number(attrs.target_goal)} %`;
    }
    return `${number(attrs.target_got ?? 0)} / ${number(attrs.target_goal)} ${attrs.target_unit}`;
  }

  /** What a daily target does right now, as text. */
  _targetModeTexts(attrs) {
    const t = this._t;
    const mode = attrs.target_mode;
    if (mode === "done") return [t.targetDone];
    if (mode === "waiting") return [t.targetWaiting.replace("{time}", this._time(attrs.target_earliest))];
    // Its own control starts a charge only below this temperature (switching differential).
    const below = attrs.target_start_below_c;
    const awaits = below !== null && below !== undefined;
    const temperature = awaits
      ? `${new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 1 }).format(below)} °C`
      : "";
    if (mode === "forced") {
      if (awaits) return [t.targetForcedAwaits.replace("{temperature}", temperature)];
      if (attrs.target_price_window) return [t.targetForcedPrice];
      return [attrs.target_limited ? t.targetForcedLimit : t.targetForced];
    }
    const start = awaits ? [t.targetStartBelow.replace("{temperature}", temperature)] : [];
    if (mode === "window") return [t.targetWindow, ...start];
    if (mode === "planned") return [t.targetPlanned];
    if (mode === "boost") return [t.targetBoost];
    return start;
  }

  /** "Freigabe 12:20–14:20 · erzwungen ab 14:20 · dauert ca. 1 h 5 min": when SLEMS plans the rest. */
  _planText(attrs, source) {
    const t = this._t;
    const mode = attrs.target_mode;
    if (!attrs.target_type || attrs.target_type === "none" || mode === "none" || mode === "forced") return "";
    const parts = [];
    if (attrs.target_forecast_c !== null && attrs.target_forecast_c !== undefined && !attrs.target_net_until) {
      const temperature = `${new Intl.NumberFormat(this._hass?.locale?.language || "en", { maximumFractionDigits: 1 }).format(attrs.target_forecast_c)} °C`;
      parts.push(t.planForecast.replace("{temperature}", temperature).replace("{time}", this._clock(attrs.target_deadline)));
    }
    const forcing = source !== "surplus" && attrs.target_latest_start;
    const surplus = attrs.target_surplus_window;
    if (surplus) parts.push(t.planSurplus.replace("{from}", this._clock(surplus[0])).replace("{until}", this._time(surplus[1])));
    if (forcing && attrs.target_window_opens) {
      parts.push(t.planWindow.replace("{from}", this._clock(attrs.target_window_opens)).replace("{until}", this._time(attrs.target_latest_start)));
    }
    if (forcing) {
      const latest = attrs.target_price_window ? t.targetLatestPrice : attrs.target_limited ? t.targetLatestLimit : t.targetLatest;
      parts.push(latest.replace("{time}", this._clock(attrs.target_latest_start)));
    }
    if (attrs.target_run_s > 0) parts.push(t.planRun.replace("{duration}", this._duration(Math.round(attrs.target_run_s / 300) * 300 || 300)));
    return parts.join(" · ");
  }

  // --- settings ----------------------------------------------------------------

  /** What a setting still needs to have an effect (see SETTINGS_NEED_*). */
  _settingNeeds(key) {
    const batteries = this._config.batteries || [];
    const controllable = batteries.filter((b) => b.controllable).length;
    const needs = [];
    if (SETTINGS_NEED_TARIFF.includes(key) && this._state("control_status")?.attributes?.has_tariff === false) needs.push("tariff");
    if (SETTINGS_NEED_BATTERY.includes(key) && !controllable) needs.push("battery");
    if (SETTINGS_NEED_ANY_BATTERY.includes(key) && !batteries.length) needs.push("anyBattery");
    if (SETTINGS_NEED_BATTERIES.includes(key) && controllable < 2) needs.push("batteries");
    if (SETTINGS_NEED_PV.includes(key) && !(this._config.pv_entities || []).length && !this._ownPvBatteries().length) {
      needs.push("pv");
    }
    return needs;
  }

  /**
   * The settings tab: the assistant on top, a navigation of the sections (below
   * "batteries" one entry per battery) and the section shown.
   */
  _renderSettings() {
    const t = this._t;
    const on = this._assistantOn;
    const mode = !on ? "off" : this._assistantGoal || "balanced";
    const option = (key, label) => `<option value="${key}" ${key === mode ? "selected" : ""}>${escapeHtml(label)}</option>`;
    const select = `<label class="assistant-goal">${escapeHtml(t.assistantLabel)}
      <select data-action="assistant-goal" class="${on ? "active" : ""}">${option("off", t.assistantModeOff)}${option(
        "balanced",
        t.assistantModeBalanced
      )}${ASSISTANT_GOALS.map((key) => option(key, t.assistantGoals[key])).join("")}</select>${
      // After the select, so nothing moves when it appears.
      on && this._assistant.slow
        ? `<ha-icon class="spin" icon="mdi:loading" role="status" title="${escapeHtml(t.assistantLoading)}" aria-label="${escapeHtml(
            t.assistantLoading
          )}"></ha-icon>`
        : ""
    }</label>`;
    const hint = !on ? t.assistantOffHint : this._assistantGoal ? t.assistantGoalHints[this._assistantGoal] : t.assistantBalancedHint;
    const open = on ? Object.keys(this._simulableSuggestions()).length : 0;
    // Always a line of its own (also with the assistant off), so nothing below moves.
    this._setSection(
      "settingsview",
      `${select}<div class="assistant-info"><span class="muted">${escapeHtml(hint)}</span>${
        open ? `<button class="link" data-action="assistant-sim-all">${escapeHtml(t.assistantSimulateAll.replace("{n}", open))}</button>` : ""
      }</div>`
    );
    if (on) this._assistantFetch();
    // Never changes: the field keeps what is typed (see _onInput).
    this._setSection(
      "settingssearch",
      `<input type="search" data-action="settings-search" placeholder="${escapeHtml(t.settingsSearch)}" aria-label="${escapeHtml(
        t.settingsSearch
      )}" autocomplete="off"><button class="search-clear" data-action="settings-search-clear" aria-label="${escapeHtml(
        t.settingsSearchClear
      )}" title="${escapeHtml(t.settingsSearchClear)}"><ha-icon icon="mdi:close"></ha-icon></button>`
    );
    // Drawn again (e.g. another language): the field keeps the search.
    const field = this.shadowRoot.querySelector("[data-action='settings-search']");
    if (field && field.value !== this._settingsSearch) field.value = this._settingsSearch;
    const unavailable = [];
    const batteryEntries = (this._config.batteries || [])
      .map((b) => {
        const rows = this._batteryRows(b);
        if (!rows.length) return null;
        const open = this._openCount("batteries", b.device_id);
        const badge = this._badge(open);
        return {
          id: `battery:${b.device_id}`,
          label: b.name,
          parent: "batteries",
          open,
          badge,
          heading: `<h2 class="cluster-heading">${escapeHtml(b.name)}${badge}</h2>`,
          content: `<div class="settings">${rows.map((s) => this._control(s)).join("")}</div>`,
        };
      })
      .filter(Boolean);
    // One entry per consumer with settings; "consumers" itself opens the first.
    const consumerEntries = (this._config.consumers || [])
      .map((c) => {
        const blocks = this._consumerBlocks(c);
        if (!blocks.length) return null;
        const badge = this._clusterBadge("consumers", c.device_id);
        return {
          id: `consumer:${c.device_id}`,
          device: c.device_id,
          label: c.name,
          parent: "consumers",
          badge,
          heading: `<h2 class="cluster-heading">${escapeHtml(c.name)}${badge}</h2>`,
          content: blocks.map((block) => this._consumerBlockHtml(block)).join(""),
        };
      })
      .filter(Boolean);
    const consumersEntry = consumerEntries.length
      ? {
          ...consumerEntries[0],
          id: "consumers",
          target: consumerEntries[0].id,
          label: t.consumers,
          parent: null,
          badge: this._badge(consumerEntries.reduce((sum, entry) => sum + this._openCount("consumers", entry.device), 0)),
        }
      : null;
    const consumersAll = consumersEntry ? [consumersEntry, ...consumerEntries] : [];
    const entries = SETTING_CLUSTERS.flatMap(([cluster, cards]) => {
      let content = cards.map(([card, keys]) => this._settingCard(card, keys, unavailable)).join("");
      if (cluster === "operation") content += this._featureTiles();
      // The section "batteries" holds what applies to all batteries.
      const badge = this._clusterBadge(cluster);
      const entry = {
        id: cluster,
        label: t.clusters[cluster],
        badge,
        heading: `<h2 class="cluster-heading">${t.clusters[cluster]}${badge}</h2>`,
        content,
      };
      return cluster === "batteries" ? [entry, ...batteryEntries, ...consumersAll] : [entry];
    }).filter((entry) => entry.content);
    const query = this._settingsSearch.trim().toLocaleLowerCase();
    // While searching the hits take the place of the section.
    const shown = query ? null : entries.find((entry) => entry.id === this._settingsSection) || entries[0];
    const navButton = (entry, active, cls = "", badge = entry.badge) =>
      `<button data-action="settings-section" data-section="${escapeHtml(entry.target || entry.id)}" class="${[active ? "active" : "", cls]
        .filter(Boolean)
        .join(" ")}" aria-pressed="${active}">${escapeHtml(entry.label)}${badge}</button>`;
    const nav = entries.map((entry) => navButton(entry, !!shown && entry.id === shown.id, entry.parent ? "sub" : "")).join("");
    // Phones: the sections in one row, the batteries or consumers of the open section in a row below.
    // An entry whose section has nothing of its own (so no entry) stays in the first row.
    const ids = new Set(entries.map((entry) => entry.id));
    const parentOf = (entry) => (entry.parent && ids.has(entry.parent) ? entry.parent : null);
    const group = shown ? parentOf(shown) || shown.id : null;
    // The single batteries show only once "batteries" is open, so its badge counts theirs too (as "consumers" does).
    const batteriesOpen = batteryEntries.reduce((sum, entry) => sum + entry.open, 0);
    const phoneTop = entries
      .filter((entry) => !parentOf(entry))
      .map((entry) =>
        navButton(entry, entry.id === group, "", entry.id === "batteries" ? this._badge(this._openCount("batteries") + batteriesOpen) : entry.badge)
      )
      .join("");
    const phoneSub = entries
      .filter((entry) => parentOf(entry) && parentOf(entry) === group)
      .map((entry) => navButton(entry, entry.id === shown.id))
      .join("");
    const phoneNav = `<nav class="settings-nav-phone"><div class="nav-row">${phoneTop}</div>${
      phoneSub ? `<div class="nav-row nav-sub">${phoneSub}</div>` : ""
    }</nav>`;
    const html = `<div class="settings-nav-layout"><nav class="settings-nav">${nav}</nav>${phoneNav}${
      query
        ? this._searchResults(query)
        : shown
          ? `<section class="card settings-cluster">${shown.heading}${shown.content}</section>`
          : ""
    }</div>`;
    const rest =
      unavailable.length && !query
        ? `<div class="grid cards"><h2 class="unavailable-heading">${t.unavailableSettings}</h2>${unavailable.join("")}</div>`
        : "";
    this._setSection("settings-list", this._limitsHtml() + html + rest);
  }

  /** The settings of a battery shown; the manual minimum power only with the mode manual, the learned capacity with its switch. */
  _batteryRows(battery) {
    const manual = this._state("min_power_mode", battery.device_id)?.state === "manual";
    return BATTERY_SETTINGS.filter((key) => (key !== "min_power" || manual) && key !== "learned_capacity")
      .map((key) => this._state(key, battery.device_id))
      .filter(Boolean);
  }

  /**
   * Settings whose name or block title (first) or explanation contains ``query``,
   * each editable with the way to its section.
   */
  _searchResults(query) {
    const t = this._t;
    const hits = [];
    const consider = (stateObj, path, section, card, options = {}) => {
      const key = this._hass.entities?.[stateObj.entity_id]?.translation_key;
      const title = `${options.label ?? this._name(stateObj)} ${path}`.toLocaleLowerCase();
      // The hot water entities of a heat pump share the hints of their daily target.
      const hint = hintPlain(t.settingHints[key] ?? t.settingHints[key?.replace(/^hot_water_/, "")] ?? "").toLocaleLowerCase();
      const rank = title.includes(query) ? 0 : hint.includes(query) ? 1 : null;
      if (rank === null) return;
      const needs = this._settingNeeds(key);
      let control = this._control(stateObj, options);
      // Greyed out and locked like at the end of the sections.
      if (needs.length) {
        control = `<div class="unavailable"><p class="muted unavailable-note">${needs
          .map((need) => escapeHtml(t.settingNeeds[need]))
          .join(" ")}</p>${control.replace(/<(input|select)\b/g, "<$1 disabled")}</div>`;
      }
      hits.push({ rank, path, section, card, control });
    };
    for (const [cluster, cards] of SETTING_CLUSTERS) {
      // The section "batteries" holds what applies to all of them.
      const name = cluster === "batteries" ? t.batteriesAll : t.clusters[cluster];
      for (const [card, keys] of cards) {
        for (const key of this._shownKeys(keys)) consider(this._state(key), `${name} · ${t.groups[card]}`, cluster, card);
      }
    }
    for (const battery of this._config.batteries || []) {
      for (const stateObj of this._batteryRows(battery)) consider(stateObj, battery.name, `battery:${battery.device_id}`, null);
    }
    for (const consumer of this._config.consumers || []) {
      for (const block of this._consumerBlocks(consumer)) {
        for (const [stateObj, options] of block.rows) {
          consider(stateObj, `${consumer.name} · ${block.title}`, `consumer:${consumer.device_id}`, block.card, options);
        }
      }
    }
    // Hits in names first; within a rank the order of the sections. Hits of
    // one block stand under one heading (at the place of its best hit).
    hits.sort((a, b) => a.rank - b.rank);
    const groups = new Map();
    for (const hit of hits) {
      if (!groups.has(hit.path)) groups.set(hit.path, { ...hit, controls: [] });
      groups.get(hit.path).controls.push(hit.control);
    }
    const blocks = [...groups.values()]
      .map(
        (group) => `<div class="search-hit">
          <button class="link search-path" data-action="settings-section" data-section="${escapeHtml(group.section)}"${
            group.card ? ` data-card="${group.card}"` : ""
          }>${escapeHtml(group.path)}</button><div class="settings">${group.controls.join("")}</div></div>`
      )
      .join("");
    const count = hits.length ? t.settingsSearchHits.replace("{n}", hits.length) : t.settingsSearchNone;
    return `<section class="card settings-cluster"><h2 class="cluster-heading">${escapeHtml(count)}</h2>
      <div class="search-hits">${blocks}</div></section>`;
  }

  /**
   * Tiles of the main functions on the first section: on or off and their
   * state now; selecting one opens its section (no switch: set it there).
   */
  _featureTiles() {
    const t = this._t;
    const tiles = SETTING_FEATURES.map(([key, cluster, card]) => {
      const stateObj = this._state(key);
      if (!stateObj) return "";
      // The price control only where the tariff follows the market.
      if (key === "price_control" && !this._state("control_status")?.attributes?.market_priced) return "";
      const on = stateObj.state === "on";
      let detail = on ? t.featureOn : t.featureOff;
      if (this._settingNeeds(key).length) {
        detail = t.unavailableSettings;
      } else if (on && key === "grid_friendly_charging") {
        const limit = this._state("feed_in_limit");
        if (limit) detail = t.featureFeedInLimit.replace("{value}", this._tileValue(limit));
      } else if (on && key === "feed_in_cap") {
        const limitW = this._state("feed_in_cap_energy")?.attributes?.limit_w;
        if (limitW !== null && limitW !== undefined) detail = t.featureLimit.replace("{value}", this._watts(limitW));
      } else if (on && key === "peak_shaving") {
        const limit = this._state("peak_shaving_limit");
        if (limit && this._number(limit) !== null) detail = t.featureLimit.replace("{value}", this._format(limit));
      } else if (on && key === "night_discharge") {
        const power = this._number(this._state("night_discharge_power"));
        const soc = this._number(this._state("night_discharge_target_soc"));
        if (power && soc !== null) {
          detail = t.featureNight.replace("{power}", this._watts(power)).replace("{soc}", this._percent(soc));
        } else if (soc !== null) {
          detail = t.featureNightTarget.replace("{soc}", this._percent(soc));
        }
      }
      return `<button class="feature-tile${on ? " on" : ""}" data-action="settings-section" data-section="${cluster}" data-card="${card}">
        <span class="feature-name">${escapeHtml(t.groups[key === "night_discharge" ? "night" : card])}${this._clusterBadge(cluster, null, card)}</span>
        <span class="feature-state">${escapeHtml(detail)}</span></button>`;
    }).join("");
    return tiles ? `<div class="setting-block"><h3 class="block-title">${t.mainFunctions}</h3><div class="feature-tiles">${tiles}</div></div>` : "";
  }

  /** Block of the settings ``keys`` that have an effect; the others go to ``unavailable``. */
  /** The ``keys`` shown now (some only with or without another setting) that have an entity. */
  _shownKeys(keys) {
    return keys
      .filter((key) => !SETTING_SHOWN_WITH[key] || this._state(SETTING_SHOWN_WITH[key])?.state === "on")
      .filter((key) => !SETTING_HIDDEN_WITH[key] || this._state(SETTING_HIDDEN_WITH[key])?.state !== "on")
      .filter((key) => !SETTING_HIDDEN_IN[key] || !SETTING_HIDDEN_IN[key][1].includes(this._state(SETTING_HIDDEN_IN[key][0])?.state))
      .filter((key) => !SETTING_SHOWN_WITH_VALUE[key] || this._number(this._state(SETTING_SHOWN_WITH_VALUE[key])) !== null)
      .filter((key) => this._state(key));
  }

  _settingCard(card, keys, unavailable) {
    const t = this._t;
    const shown = this._shownKeys(keys);
    const usable = shown.filter((key) => !this._settingNeeds(key).length);
    const missing = shown.filter((key) => this._settingNeeds(key).length);
    if (missing.length) {
      const needs = [...new Set(missing.flatMap((key) => this._settingNeeds(key)))];
      // Greyed out and locked; their hints stay readable.
      const controls = missing.map((key) => this._control(this._state(key))).join("").replace(/<(input|select)\b/g, "<$1 disabled");
      unavailable.push(`<section class="card unavailable"><h2>${t.groups[card]}</h2>
          <p class="muted unavailable-note">${needs.map((need) => escapeHtml(t.settingNeeds[need])).join(" ")}</p>
          <div class="settings">${controls}</div></section>`);
    }
    if (!usable.length) return "";
    const note =
      card === "dischargeExport" ? this._exportNote() : card === "peak" ? this._peakNote() : card === "feedInCap" ? this._capNote() : "";
    return `<div class="setting-block" data-card="${card}"><h3 class="block-title">${t.groups[card]}</h3>
      <div class="settings">${usable.map((key) => this._control(this._state(key))).join("")}</div>${note}</div>`;
  }

  /** Warning when little energy is left above the minimum SoC for peak shaving. */
  _peakNote() {
    return this._peakLimitNote() + this._peakThresholdNote();
  }

  /** Notes on the limit in effect: raised by this month's peak, or too low for the batteries. */
  _peakLimitNote() {
    const limit = this._state("peak_shaving_limit");
    const effective = this._number(limit);
    const set = this._number(this._state("peak_shaving_grid_limit"));
    const notes = [];
    const mode = limit?.attributes?.mode;
    if (mode !== "auto_limit" && mode !== "economic" && effective !== null && set !== null && effective > set + 1) {
      notes.push(this._t.peakRaisedNote.replace("{limit}", this._watts(effective)));
    }
    const fallback = limit?.attributes?.economic_fallback;
    if (mode === "economic" && fallback) notes.push(this._t.peakEconomicFallback[fallback] || "");
    if (limit?.attributes?.threshold_full) notes.push(this._t.peakThresholdFullNote);
    return notes.map((text) => `<p class="setting-note"><ha-icon icon="mdi:information-outline"></ha-icon>${escapeHtml(text)}</p>`).join("");
  }

  /** Warning when little energy is left above the minimum SoC for peak shaving. */
  _peakThresholdNote() {
    const limit = this._state("peak_shaving_limit");
    // The automatic threshold sets the energy for the peaks itself.
    const mode = limit?.attributes?.mode;
    if (mode === "auto_threshold" || (mode === "economic" && !limit?.attributes?.economic_fallback)) return "";
    const threshold = limit?.attributes?.threshold_pct ?? this._number(this._state("peak_shaving_soc_threshold"));
    const minSoc = limit?.attributes?.min_soc_pct;
    const capacity = limit?.attributes?.capacity_kwh;
    if (threshold === null || minSoc === undefined || threshold >= PEAK_SHAVING_NOTE_PCT) return "";
    const usable = Math.max(0, threshold - minSoc);
    const language = this._hass?.locale?.language || "en";
    const kwh = capacity ? new Intl.NumberFormat(language, { maximumFractionDigits: 1 }).format((usable / 100) * capacity) : "–";
    const text = this._t.peakShavingNote
      .replace("{usable}", this._percent(usable))
      .replace("{min}", this._percent(minSoc))
      .replace("{kwh}", kwh);
    return `<p class="setting-note"><ha-icon icon="mdi:information-outline"></ha-icon>${escapeHtml(text)}</p>`;
  }

  /** Note when the export limit silently overrides the discharge target. */
  _exportNote() {
    const limit = this._number(this._state("discharge_max_grid_export"));
    const target = this._number(this._state("discharge_grid_target"));
    if (limit === null || target === null || limit >= target) return "";
    const text = this._t.exportBelowTarget
      .replaceAll("{limit}", this._watts(limit))
      .replace("{target}", this._watts(target));
    return `<p class="setting-note"><ha-icon icon="mdi:information-outline"></ha-icon>${escapeHtml(text)}</p>`;
  }

  // --- settings assistant (see assistant.py) ------------------------------------

  /** Asks for the suggestions once they are older than ASSISTANT_REFRESH_MS or a setting changed. */
  _assistantFetch() {
    const assistant = this._assistant;
    const goal = this._assistantGoal;
    if (!this._hass) return;
    // The suggestions depend on the settings: the states of all SLEMS numbers, switches and selects.
    const settings = Object.values(this._hass.entities || {})
      .filter((e) => e.platform === DOMAIN && /^(number|switch|select)\./.test(e.entity_id))
      .map((e) => `${e.entity_id}=${this._hass.states[e.entity_id]?.state}`)
      .join("|");
    const fresh =
      assistant.result &&
      assistant.goal === goal &&
      assistant.settings === settings &&
      Date.now() - assistant.at < ASSISTANT_REFRESH_MS;
    if (assistant.pending || fresh) return;
    assistant.pending = true;
    // The spinner only from ASSISTANT_SPINNER_MS on, so a quick answer does not make it flash.
    setTimeout(() => {
      if (!assistant.pending) return;
      assistant.slow = true;
      this._queueRender();
    }, ASSISTANT_SPINNER_MS);
    this._hass
      .callWS({ type: `${DOMAIN}/assistant`, ...(goal ? { goal } : {}) })
      .then((result) => {
        assistant.result = result;
      })
      .catch((err) => {
        console.error("SLEMS: assistant failed", err);
        assistant.result = assistant.result || { suggestions: [] };
      })
      .finally(() => {
        // Also after an error: asked again only after the next change or ASSISTANT_REFRESH_MS.
        assistant.goal = goal;
        assistant.settings = settings;
        assistant.at = Date.now();
        assistant.pending = false;
        assistant.slow = false;
        this._queueRender();
      });
  }

  /** The suggestion for a setting entity: battery settings by their device, the others of the SLEMS device. */
  _suggestion(stateObj, key) {
    const device = this._hass.entities?.[stateObj.entity_id]?.device_id;
    return (this._assistant.result?.suggestions || []).find(
      (s) => s.key === key && (s.device_id ? s.device_id === device : device === this._config.system_device_id)
    );
  }

  /**
   * Badge with the open suggestions and notes of a section (SETTING_CLUSTERS) while the assistant is shown,
   * with ``device`` of the settings of that battery or consumer, with ``card`` of that block of the section.
   */
  _clusterBadge(cluster, device = null, card = null) {
    return this._badge(this._openCount(cluster, device, card));
  }

  _badge(open) {
    if (!open) return "";
    const title = escapeHtml(this._t.assistantOpen.replace("{n}", open));
    return `<span class="nav-badge" title="${title}" aria-label="${title}">${open}</span>`;
  }

  /** Open suggestions and notes for _clusterBadge; 0 while the assistant is not shown. */
  _openCount(cluster, device = null, card = null) {
    if (!this._assistantOn || !this._assistant.result) return 0;
    const cards = (SETTING_CLUSTERS.find(([key]) => key === cluster)?.[1] || []).filter(([key]) => !card || key === card);
    const keys = new Set(device ? [] : cards.flatMap(([, cardKeys]) => cardKeys));
    let open = 0;
    for (const suggestion of this._assistant.result.suggestions || []) {
      const here = suggestion.device_id ? device && suggestion.device_id === device : keys.has(suggestion.key);
      const stateObj = here ? this._state(suggestion.key, suggestion.device_id || undefined) : null;
      if (!stateObj) continue;
      const warned = suggestion.sources.some((source) => source.params?.warn);
      if (warned || !this._suggestionMatches(stateObj, suggestion)) open += 1;
    }
    return open + (this._assistant.result.notes || []).filter((note) => note.key && keys.has(note.key)).length;
  }

  _suggestionMatches(stateObj, suggestion) {
    if (stateObj.entity_id.startsWith("switch.")) return (stateObj.state === "on") === suggestion.value;
    if (typeof suggestion.value === "number") {
      const value = parseFloat(stateObj.state);
      // Close to the value of a goal counts as set as suggested (tolerance from assistant.py).
      return Number.isFinite(value) && Math.abs(value - suggestion.value) <= (suggestion.tolerance || 0) + 1e-6;
    }
    return String(stateObj.state) === String(suggestion.value);
  }

  _suggestionExact(stateObj, suggestion) {
    return typeof suggestion.value !== "number" || Math.abs(parseFloat(stateObj.state) - suggestion.value) < 1e-6;
  }

  /** Settings field -> value of the suggestions the simulation knows that differ from the setting. */
  _simulableSuggestions() {
    const pending = {};
    for (const suggestion of this._assistant.result?.suggestions || []) {
      if (!suggestion.field || suggestion.device_id) continue;
      const stateObj = this._state(suggestion.key);
      if (stateObj && !this._suggestionMatches(stateObj, suggestion)) pending[suggestion.field] = suggestion.value;
    }
    return pending;
  }

  /** A limit of the plant or the tariff (nothing to set); with hardware changes to try in the simulation. */
  _noteHtml(note) {
    const t = this._t;
    const text = this._fillParams(t.assistantNotes[note.code] || note.code, note.params || {});
    const hardware = note.hardware
      ? `<button class="link" data-action="assistant-hw" data-hardware="${escapeHtml(JSON.stringify(note.hardware))}">${t.assistantHardware}</button>`
      : "";
    return `<span class="setting-suggest limit"><ha-icon icon="mdi:information-outline"></ha-icon><span>${hintHtml(text)} ${hardware}</span></span>`;
  }

  /** The limits of the plant not tied to a setting, above the settings. */
  _limitsHtml() {
    if (!this._assistantOn) return "";
    const notes = (this._assistant.result?.notes || []).filter((note) => !note.key);
    if (!notes.length) return "";
    return `<section class="card assistant-limits"><h2>${this._t.assistantLimits}</h2>
      <p class="muted">${escapeHtml(this._t.assistantLimitsIntro)}</p>${notes.map((note) => this._noteHtml(note)).join("")}</section>`;
  }

  /**
   * Opens the simulation with the real settings changed by ``pending`` (settings field -> value)
   * and the batteries by ``hardware`` (battery field -> amount added; then the recorded months).
   */
  _openSimulation(pending, hardware = null) {
    this._sim = { form: null, result: null, serial: this._sim.serial + 1, timer: null, requested: false, pending, hardware };
    this._tariffs = { result: null, requested: false };
    clearTimeout(this._hw.timer);
    this._hw = { key: null, result: null, last: null, serial: this._hw.serial + 1, timer: null };
    this._simView = hardware ? "months" : "day";
    this._tab = "simulation";
    this._sections = {};
    this._render();
  }

  _suggestionHtml(stateObj, domain, suggestion) {
    const t = this._t;
    const sources = suggestion.sources.map((source) => this._sourceText(source)).join(" · ");
    const warnings = suggestion.sources.filter((source) => source.params?.warn);
    if (warnings.length && this._suggestionMatches(stateObj, suggestion)) {
      // Set as suggested, but observed to fall short: shown, not as a check mark.
      const text = warnings.map((source) => this._sourceText(source)).join(" · ");
      return `<span class="setting-suggest warn"><ha-icon icon="mdi:alert-outline"></ha-icon>${escapeHtml(text)}</span>`;
    }
    const language = this._hass?.locale?.language || "en";
    if (this._suggestionMatches(stateObj, suggestion)) {
      const near = this._suggestionExact(stateObj, suggestion)
        ? t.assistantMatches
        : t.assistantNear.replace(
            "{value}",
            `${new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(suggestion.value)} ${stateObj.attributes.unit_of_measurement || ""}`.trim(),
          );
      const tip = `${near}: ${sources}`;
      return `<span class="setting-suggest ok" title="${escapeHtml(tip)}" aria-label="${escapeHtml(tip)}"><ha-icon icon="mdi:check"></ha-icon></span>`;
    }
    const value =
      typeof suggestion.value === "boolean"
        ? suggestion.value
          ? t.assistantOn
          : t.assistantOff
        : typeof suggestion.value === "number"
          ? `${new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(suggestion.value)} ${stateObj.attributes.unit_of_measurement || ""}`.trim()
          : this._hass.formatEntityState
          ? this._hass.formatEntityState(stateObj, String(suggestion.value))
          : String(suggestion.value);
    const data = escapeHtml(JSON.stringify(suggestion.value));
    const simulate = suggestion.field
      ? `<button class="link" data-action="assistant-sim" data-field="${suggestion.field}" data-value="${data}">${t.assistantSimulate}</button>`
      : "";
    return `<span class="setting-suggest">${escapeHtml(t.assistantSuggest.replace("{value}", value))} · ${escapeHtml(sources)}
      <span class="suggest-actions"><button class="link" data-action="assistant-apply" data-entity="${stateObj.entity_id}" data-value="${data}">${t.assistantApply}</button>${simulate}</span></span>`;
  }

  /** Text of a source of a suggestion (kind and code from assistant.py). */
  _sourceText(source) {
    const t = this._t;
    const p = source.params || {};
    if (source.kind === "goal") return t.assistantSources.goal.replace("{goal}", t.assistantGoals[p.goal] || p.goal);
    let text = t.assistantSources[source.code] || source.code;
    if (source.code === "not_full" && (p.days === null || p.days === undefined)) text = t.assistantSources.never_full;
    return this._fillParams(text, p);
  }

  /** ``text`` with the parameters of a source or note of the assistant put in. */
  _fillParams(text, p) {
    const t = this._t;
    const language = this._hass?.locale?.language || "en";
    const money = (v) => new Intl.NumberFormat(language, { style: "currency", currency: this._currency() }).format(v);
    let country = p.country || "";
    try {
      if (country) country = new Intl.DisplayNames([language], { type: "region" }).of(country) || country;
    } catch (err) {
      // Unknown region code: the code itself.
    }
    return text
      .replace("{name}", p.name ?? "")
      .replace("{days}", p.days ?? "")
      .replace("{country}", country)
      .replace("{pct}", p.pct === undefined || p.pct === null ? "–" : this._percent(p.pct))
      .replace("{kw}", p.kw === undefined || p.kw === null ? "–" : this._watts(p.kw * 1000))
      .replace("{of}", p.of ?? "")
      .replace("{kwh}", p.kwh === undefined || p.kwh === null ? "–" : this._kwh(p.kwh * 1000))
      .replace("{hours}", p.hours ?? "")
      .replace("{temp}", p.temp === undefined || p.temp === null ? "–" : `${new Intl.NumberFormat(language).format(p.temp)} °C`)
      .replace("{saving}", p.saving === undefined || p.saving === null ? "–" : money(p.saving))
      .replace("{months}", p.months === 1 ? t.assistantMonth : t.assistantMonths.replace("{n}", p.months ?? ""))
      .replace("{limit}", p.limit_kw === undefined || p.limit_kw === null ? "–" : this._watts(p.limit_kw * 1000));
  }

  _toggle(stateObj, label, confirmOffName = null) {
    const confirm = confirmOffName ? ` data-confirm-off="${escapeHtml(confirmOffName)}"` : "";
    return `<label class="switch" title="${escapeHtml(label)}">
      <input type="checkbox" data-entity="${stateObj.entity_id}" data-kind="switch" aria-label="${escapeHtml(label)}"${confirm} ${stateObj.state === "on" ? "checked" : ""}>
      <span></span></label>`;
  }

  // label: instead of the entity name; disabledNote: the control is shown
  // greyed out with this note.
  _control(stateObj, { label = null, disabledNote = null } = {}) {
    const domain = stateObj.entity_id.split(".")[0];
    const key = this._hass.entities?.[stateObj.entity_id]?.translation_key;
    // The hot water entities of a heat pump share the hints of their daily target.
    const hint = this._t.settingHints[key] ?? this._t.settingHints[key?.replace(/^hot_water_/, "")];
    // Title for the mouse, a click on the icon opens the text (touch screens).
    const title = label ?? this._name(stateObj);
    // The value in effect and the assistant below a setting (settings tab).
    const effective = this._tab === "settings";
    const assistant = effective && this._assistantOn;
    const inEffect = (value, how) =>
      `<span class="setting-effective">${escapeHtml(this._t.inEffect.replace("{value}", value).replace("{how}", how))}</span>`;
    let name = hint
      ? `${escapeHtml(title)}<button class="info" data-action="toggle-hint" data-key="${key}" title="${escapeHtml(hintPlain(hint))}" aria-label="${escapeHtml(hintPlain(hint))}"><ha-icon icon="mdi:information-outline"></ha-icon></button>`
      : escapeHtml(title);
    // Lines below the row over its full width: opening them does not move the control.
    let extra = hint && this._openHints.has(key) ? `<span class="setting-hint">${hintHtml(hint)}</span>` : "";
    const out = (control, cls = "") =>
      `<div class="setting-row"><div class="setting${cls}"><span>${name}</span>${control}</div>${
        extra ? `<div class="setting-extra">${extra}</div>` : ""
      }</div>`;
    const suggestion = assistant ? this._suggestion(stateObj, key) : null;
    if (suggestion) {
      const html = this._suggestionHtml(stateObj, domain, suggestion);
      // The check mark beside the name, a suggestion or a warning below.
      const check = this._suggestionMatches(stateObj, suggestion) && !suggestion.sources.some((s) => s.params?.warn);
      if (check) name += html;
      else extra += html;
    }
    if (assistant) {
      for (const note of this._assistant.result?.notes || []) if (note.key === key) extra += this._noteHtml(note);
    }
    if (effective && key === "control_gain" && this._state("auto_gain")?.state === "on") {
      const current = this._state("control_gain_current");
      if (current && this._number(current) !== null) extra += inEffect(this._format(current), this._t.automatic);
    }
    if (effective && key === "learn_capacity") {
      const device = this._hass.entities?.[stateObj.entity_id]?.device_id;
      const learnedCapacity = this._number(this._state("learned_capacity", device));
      const kwh = learnedCapacity === null ? "" : this._kwh(learnedCapacity * 1000);
      extra +=
        learnedCapacity === null
          ? `<span class="setting-hint">${escapeHtml(this._t.capacityNotLearned)}</span>`
          : stateObj.state === "on"
            ? inEffect(kwh, this._t.learned)
            : `<span class="setting-hint">${escapeHtml(this._t.capacityLearnedUnused.replace("{value}", kwh))}</span>`;
    }
    if (effective && key === "night_discharge") {
      // The buffer kept for the next day is set in another section.
      const buffer = this._state("learned_values")?.attributes?.night_buffer_in_effect_kwh;
      if (buffer !== null && buffer !== undefined) {
        extra += `<span class="setting-effective">${escapeHtml(this._t.nightBuffer.replace("{value}", this._kwh(buffer * 1000)))}
          <button class="link" data-action="settings-section" data-section="pvCharging">${escapeHtml(this._t.clusters.pvCharging)}</button></span>`;
      }
    }
    if (domain === "switch") {
      return out(this._toggle(stateObj, title));
    }
    if (effective && key === "min_power_mode" && stateObj.state !== "manual" && stateObj.state !== "off") {
      const a = stateObj.attributes;
      const watts = (w) => (w === null || w === undefined || w <= 0 ? this._t.minPowerNone : this._watts(w));
      if (a.losses_learned === false) {
        extra += `<span class="setting-hint">${escapeHtml(this._t.minPowerNotLearned)}</span>`;
      } else if (a.charge_threshold_w !== undefined || a.discharge_threshold_w !== undefined) {
        extra += `<span class="setting-effective">${escapeHtml(
          this._t.minPowerInEffect.replace("{charge}", watts(a.charge_threshold_w)).replace("{discharge}", watts(a.discharge_threshold_w))
        )}</span>`;
      }
    }
    if (effective && key === "feed_in_cap_buffer") {
      const a = this._state("feed_in_cap_energy")?.attributes || {};
      if (a.buffer_source === "auto" && a.buffer_pct !== null && a.buffer_pct !== undefined) {
        extra += inEffect(`${a.buffer_pct > 0 ? "+" : ""}${this._percent(a.buffer_pct)}`, this._t.learned);
      }
    }
    const learned = LEARNED_SETTINGS[key];
    if (learned && this._state(learned[0])?.state === "on") {
      const attributes = this._state("learned_values")?.attributes || {};
      const value = attributes[learned[1]];
      const unit = stateObj.attributes.unit_of_measurement || "";
      const language = this._hass?.locale?.language || "en";
      const digits = unit === "W" ? 0 : 2;
      const format = (v) => `${new Intl.NumberFormat(language, { maximumFractionDigits: digits }).format(v)} ${unit}`.trim();
      if (value !== null && value !== undefined && !effective) {
        return out(`<span class="readonly">${escapeHtml(format(value))} (${this._t.learned})</span>`);
      }
      if (value !== null && value !== undefined) {
        // The set value stays editable; it applies again when learning is switched off.
        extra += inEffect(format(value), this._t.learned);
      } else {
        // Not enough data yet: the set value applies and stays editable; what is missing.
        const missing = (learned[2] || [])
          .map((basis) => [basis, (attributes.learning_progress || {})[basis]])
          .filter(([, progress]) => progress && progress[0] < progress[1])
          .map(([basis, [have, need]]) => this._t.learnedBasis[basis].replace("{have}", have).replace("{need}", need))
          .join(", ");
        const partial = key === "charge_secured_buffer" ? attributes.charge_secured_buffer_partial_kwh : null;
        const hint =
          partial !== null && partial !== undefined
            ? this._t.learnedPartial.replace("{value}", format(partial)).replace("{missing}", missing)
            : missing
              ? this._t.learnedProgress.replace("{missing}", missing)
              : this._t.learnedWaiting;
        extra += `<span class="setting-hint">${hintHtml(hint)}</span>`;
      }
    }
    const peakMode = this._state("peak_shaving_mode")?.state;
    if (key === "peak_shaving_grid_limit" && (peakMode === "auto_limit" || peakMode === "economic")) {
      const limit = this._state("peak_shaving_limit");
      const text = limit ? this._format(limit) : "–";
      if (!effective) {
        return out(`<span class="readonly">${escapeHtml(text)} (${this._t.automatic})</span>`);
      }
      extra += inEffect(text, this._t.automatic);
    }
    if (key === "peak_shaving_soc_threshold" && (peakMode === "auto_threshold" || peakMode === "economic")) {
      const threshold = this._state("peak_shaving_limit")?.attributes?.threshold_pct;
      const text = threshold === null || threshold === undefined ? "–" : this._percent(threshold);
      if (!effective) {
        return out(`<span class="readonly">${escapeHtml(text)} (${this._t.automatic})</span>`);
      }
      extra += inEffect(text, this._t.automatic);
    }
    if (key === "battery_priority_soc" && this._state("battery_priority_auto")?.state === "on") {
      // Computed when PV takes over; until the first time the set value applies.
      const value = this._state("learned_values")?.attributes?.battery_priority_soc_pct;
      if (value === null || value === undefined) {
        if (effective) extra += `<span class="setting-hint">${escapeHtml(this._t.batteryPriorityWaiting)}</span>`;
      } else if (!effective) {
        return out(`<span class="readonly">${escapeHtml(this._percent(value))} (${this._t.automatic})</span>`);
      } else {
        extra += inEffect(this._percent(value), this._t.automatic);
      }
    }
    if (domain === "time") {
      const value = (stateObj.state || "").slice(0, 5);
      return out(
        `<input type="time" data-entity="${stateObj.entity_id}" data-kind="time" aria-label="${escapeHtml(title)}" value="${escapeHtml(value)}">`
      );
    }
    if (domain === "sensor") {
      return out(`<span class="readonly">${escapeHtml(this._format(stateObj))}</span>`);
    }
    if (domain === "select") {
      const options = stateObj.attributes.options || [];
      const label = (option) =>
        this._hass.formatEntityState ? this._hass.formatEntityState(stateObj, option) : option;
      if (disabledNote) extra += `<span class="setting-hint">${escapeHtml(disabledNote)}</span>`;
      // The economic peak shaving needs a power price in the tariff.
      const unavailable = (o) => key === "peak_shaving_mode" && o === "economic" && this._number(this._state("power_peak")) === null;
      return out(
        `<select data-entity="${stateObj.entity_id}" data-kind="select" aria-label="${escapeHtml(title)}"${disabledNote ? " disabled" : ""}>
        ${options.map((o) => `<option value="${escapeHtml(o)}" ${o === stateObj.state ? "selected" : ""}${unavailable(o) ? ` disabled title="${escapeHtml(this._t.peakEconomicUnavailable)}"` : ""}>${escapeHtml(label(o))}</option>`).join("")}
        </select>`,
        disabledNote ? " disabled" : ""
      );
    }
    const a = stateObj.attributes;
    // As many decimals as the step has (7000, 12, 0.5).
    const decimals = String(a.step ?? 1).split(".")[1]?.length ?? 0;
    const numeric = parseFloat(stateObj.state);
    const value = Number.isFinite(numeric) ? numeric.toFixed(decimals) : stateObj.state;
    return out(`<span class="number">
      <input type="number" data-entity="${stateObj.entity_id}" data-kind="number" aria-label="${escapeHtml(title)}" value="${escapeHtml(value)}"
        min="${a.min}" max="${a.max}" step="${a.step}"><span class="unit">${escapeHtml(a.unit_of_measurement || "")}</span></span>`);
  }

  // --- events ------------------------------------------------------------------

  _confirm(title, text, confirmLabel, action, danger = true, extraHtml = "") {
    const dialog = this.shadowRoot.getElementById("confirm");
    this.shadowRoot.getElementById("confirm-title").textContent = title;
    this.shadowRoot.getElementById("confirm-text").textContent = text;
    this.shadowRoot.getElementById("confirm-extra").innerHTML = extraHtml;
    dialog.querySelector('[data-answer="cancel"]').textContent = this._t.cancel;
    const confirmButton = dialog.querySelector('[data-answer="confirm"]');
    confirmButton.textContent = confirmLabel;
    confirmButton.className = danger ? "danger" : "primary";
    this._confirmAction = action;
    dialog.returnValue = "";
    dialog.showModal();
    dialog.querySelector('[data-answer="cancel"]').focus();
  }

  _moreInfo(entityId) {
    this.dispatchEvent(
      new CustomEvent("hass-more-info", { detail: { entityId }, bubbles: true, composed: true })
    );
  }

  _onClick(event) {
    if (this._onMenuClick(event)) return;
    // Values open the more-info dialog of their entity (not inside controls).
    const moreInfo = event.target.closest("[data-more-info]");
    if (moreInfo && !event.target.closest("button, input, select, label.switch, a")) {
      this._moreInfo(moreInfo.dataset.moreInfo);
      return;
    }
    const relearn = event.target.closest("[data-action='relearn-phase']");
    if (relearn) {
      this._relearnPhase(relearn);
      return;
    }
    const balancingButton = event.target.closest("[data-action='balancing-on'], [data-action='balancing-off']");
    if (balancingButton) {
      const entityId = balancingButton.dataset.entity;
      if (balancingButton.dataset.action === "balancing-off") {
        this._call("switch", "turn_off", { entity_id: entityId });
      } else {
        const t = this._t;
        // The last top measurement in the normal range: balancing is hardly needed.
        const delta = parseFloat(balancingButton.dataset.delta);
        const notNeeded =
          Number.isFinite(delta) && delta < BALANCING_NORMAL_MV
            ? `${t.balancingNotNeeded.replace("{delta}", Math.round(delta))} `
            : "";
        this._confirm(
          t.startBalancingTitle.replace("{name}", balancingButton.dataset.name),
          notNeeded + t.startBalancingText,
          t.startBalancingConfirm,
          () => this._call("switch", "turn_on", { entity_id: entityId }),
          false
        );
      }
      return;
    }
    const dayButton = event.target.closest("[data-action='day-today'], [data-action='day-tomorrow']");
    if (dayButton) {
      this._chartDay = dayButton.dataset.action === "day-today" ? "today" : "tomorrow";
      this._sections.daychart = undefined;
      this._sections.pricechart = undefined;
      this._render();
      return;
    }
    const historyPeriod = event.target.closest("[data-action='history-period']");
    if (historyPeriod) {
      this._history = { ...this._history, period: historyPeriod.dataset.key, requested: false };
      try {
        localStorage.setItem(HISTORY_PERIOD_KEY, this._history.period);
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._render();
      return;
    }
    const historyPart = event.target.closest("[data-action='history-part']");
    const historyView = event.target.closest("[data-action='history-view']");
    let newView = historyView?.dataset.key;
    if (historyPart) {
      const key = historyPart.dataset.key;
      const hidden = this._history.hidden;
      const off = historyPart.classList.contains("part-off");
      const shown = historyPart.parentElement.querySelectorAll(".legend-item:not(.part-off)").length;
      // The last visible part stays; the batteries switch the view.
      if (off || shown > 1) {
        if (key === "battery") newView = off ? "all" : "slems";
        else if (off) hidden.delete(key);
        else hidden.add(key);
      }
      if (!newView) {
        this._render();
        return;
      }
    }
    if (newView) {
      this._history.view = HISTORY_VIEWS.includes(newView) ? newView : "slems";
      try {
        localStorage.setItem(HISTORY_VIEW_KEY, this._history.view);
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._render();
      return;
    }
    const historyDay = event.target.closest("[data-action='history-day']");
    if (historyDay) {
      this._history.day = historyDay.dataset.key;
      this._render();
      return;
    }
    const simView = event.target.closest("[data-action='sim-view']");
    if (simView) {
      this._simView = simView.dataset.view === "months" ? "months" : "day";
      try {
        localStorage.setItem(SIM_VIEW_KEY, this._simView);
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      for (const key of ["simview", "simnote", "daychart", "pricechart", "simmetrics", "tariffs"]) this._sections[key] = undefined;
      this._hwSchedule();
      this._render();
      return;
    }
    const hwView = event.target.closest("[data-action='hw-view']");
    if (hwView) {
      this._hwView = hwView.dataset.view === "current" ? "current" : "simulated";
      this._sections.tariffs = undefined;
      this._render();
      return;
    }
    const hintButton = event.target.closest("[data-action='toggle-hint']");
    if (hintButton) {
      const key = hintButton.dataset.key;
      if (!this._openHints.delete(key)) this._openHints.add(key);
      this._render();
      return;
    }
    if (event.target.closest("[data-action='sim-reset']")) {
      this._sim.form = this._simBaseForm(this._sim.result?.base);
      this._sections.simcontrols = undefined;
      this._render();
      this._simSchedule();
      return;
    }
    const assistantApply = event.target.closest("[data-action='assistant-apply']");
    if (assistantApply) {
      const entityId = assistantApply.dataset.entity;
      const value = JSON.parse(assistantApply.dataset.value);
      const domain = entityId.split(".")[0];
      if (domain === "switch") this._call("switch", value ? "turn_on" : "turn_off", { entity_id: entityId });
      else if (domain === "select") this._call("select", "select_option", { entity_id: entityId, option: String(value) });
      else if (domain === "number") this._call("number", "set_value", { entity_id: entityId, value });
      return;
    }
    const assistantSim = event.target.closest("[data-action='assistant-sim']");
    if (assistantSim) {
      this._openSimulation({ [assistantSim.dataset.field]: JSON.parse(assistantSim.dataset.value) });
      return;
    }
    const assistantHw = event.target.closest("[data-action='assistant-hw']");
    if (assistantHw) {
      this._openSimulation({}, JSON.parse(assistantHw.dataset.hardware));
      return;
    }
    if (event.target.closest("[data-action='assistant-sim-all']")) {
      this._openSimulation(this._simulableSuggestions());
      return;
    }
    if (event.target.closest("[data-action='settings-search-clear']")) {
      this._clearSettingsSearch();
      return;
    }
    const settingsSection = event.target.closest("[data-action='settings-section']");
    if (settingsSection) {
      // Choosing a section (also from a hit) ends the search.
      if (this._settingsSearch) this._clearSettingsSearch(false);
      this._settingsSection = settingsSection.dataset.section;
      try {
        localStorage.setItem(SETTINGS_SECTION_KEY, this._settingsSection);
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._render();
      // A tile of the main functions leads to its block in the section.
      const card = settingsSection.dataset.card;
      if (card) this.shadowRoot.querySelector(`.setting-block[data-card="${card}"]`)?.scrollIntoView({ block: "start", behavior: "smooth" });
      return;
    }
    const flowView = event.target.closest("[data-action='flow-sum'], [data-action='flow-devices']");
    if (flowView) {
      this._flowView = flowView.dataset.action === "flow-devices" ? "devices" : "sum";
      try {
        localStorage.setItem(FLOW_VIEW_KEY, this._flowView);
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._renderFlow();
      return;
    }
    if (event.target.closest("[data-action='toggle-tariff-sum']")) {
      this._tariffSum = !this._tariffSum;
      try {
        localStorage.setItem(TARIFF_SUM_KEY, this._tariffSum ? "1" : "0");
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._sections.tariffs = undefined;
      this._render();
      return;
    }
    const tariffButton = event.target.closest("[data-action='toggle-tariff']");
    if (tariffButton) {
      const id = tariffButton.dataset.tariff;
      if (!this._hiddenTariffs.delete(id)) this._hiddenTariffs.add(id);
      try {
        localStorage.setItem(HIDDEN_TARIFFS_KEY, JSON.stringify([...this._hiddenTariffs]));
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._sections.tariffs = undefined;
      this._render();
      return;
    }
    const seriesButton = event.target.closest("[data-action='toggle-series']");
    if (seriesButton) {
      const key = seriesButton.dataset.series;
      if (!this._hiddenSeries.delete(key)) this._hiddenSeries.add(key);
      if (LIMIT_SERIES.includes(key)) {
        this._limitChoice[key] = !this._hiddenSeries.has(key);
        try {
          localStorage.setItem(LIMIT_CHOICE_KEY, JSON.stringify(this._limitChoice));
        } catch (err) {
          // Not stored: the choice lasts until the page is reloaded.
        }
      }
      const hidden = [...this._hiddenSeries];
      try {
        // The limit lines are kept in LIMIT_CHOICE_KEY, their defaults depend on the chart.
        localStorage.setItem(HIDDEN_SERIES_KEY, JSON.stringify(hidden.filter((k) => !LIMIT_SERIES.includes(k))));
        localStorage.setItem(
          SHOWN_SERIES_KEY,
          JSON.stringify(DEFAULT_HIDDEN_SERIES.filter((k) => !hidden.includes(k)))
        );
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._sections.daychart = undefined;
      this._render();
      return;
    }
    if (event.target.closest("[data-action='toggle-table']")) {
      this._showTable = !this._showTable;
      this._sections.daychart = undefined;
      this._render();
    }
  }

  _onChange(event) {
    const target = event.target;
    if (target.dataset?.action === "assistant-goal") {
      const mode = target.value;
      this._assistantOn = mode !== "off";
      this._assistantGoal = ASSISTANT_GOALS.includes(mode) ? mode : "";
      try {
        localStorage.setItem(ASSISTANT_GOAL_KEY, mode);
      } catch (err) {
        // Not stored: the choice lasts until the page is reloaded.
      }
      this._render();
      return;
    }
    if (target.dataset?.sim) {
      this._onSimChange(target);
      return;
    }
    const entityId = target.dataset?.entity;
    if (!entityId) return;
    const kind = target.dataset.kind;
    if (kind === "switch" && !target.checked && target.dataset.confirmOff) {
      // Keep the switch on until the user confirmed.
      target.checked = true;
      const t = this._t;
      this._confirm(
        t.disableBatteryTitle.replace("{name}", target.dataset.confirmOff),
        t.disableBatteryText,
        t.disableBatteryConfirm,
        () => this._call("switch", "turn_off", { entity_id: entityId })
      );
      return;
    }
    if (kind === "switch") {
      this._call("switch", target.checked ? "turn_on" : "turn_off", { entity_id: entityId }, target);
    } else if (kind === "select") {
      this._call("select", "select_option", { entity_id: entityId, option: target.value }, target);
    } else if (kind === "time") {
      if (target.value) this._call("time", "set_value", { entity_id: entityId, time: `${target.value}:00` }, target);
    } else if (kind === "number") {
      const value = parseFloat(target.value);
      if (Number.isFinite(value)) {
        this._call("number", "set_value", { entity_id: entityId, value }, target);
      }
    }
  }
}

function niceStep(raw) {
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const normalized = raw / magnitude;
  const nice = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 2.5 ? 2.5 : normalized <= 5 ? 5 : 10;
  return nice * magnitude;
}

function roundedPath(points, radius) {
  // Orthogonal polyline with rounded corners.
  let d = `M${points[0][0]},${points[0][1]}`;
  for (let i = 1; i < points.length - 1; i++) {
    const [px, py] = points[i - 1];
    const [x, y] = points[i];
    const [nx, ny] = points[i + 1];
    const inLen = Math.hypot(x - px, y - py);
    const outLen = Math.hypot(nx - x, ny - y);
    const r = Math.min(radius, inLen / 2, outLen / 2);
    const ax = x - ((x - px) / (inLen || 1)) * r;
    const ay = y - ((y - py) / (inLen || 1)) * r;
    const bx = x + ((nx - x) / (outLen || 1)) * r;
    const by = y + ((ny - y) / (outLen || 1)) * r;
    d += ` L${ax},${ay} Q${x},${y} ${bx},${by}`;
  }
  const last = points[points.length - 1];
  return `${d} L${last[0]},${last[1]}`;
}

/** Where measured charging of a half hour (mean W) mostly came from: "pv",
 * "grid" or "mixed" (both, striped). The grid part is estimated from 5 minute
 * means and overstated while the power fluctuates, so it counts from 50 Wh
 * (a mean of 100 W) on and "mixed" from a share of 20 % on. */
function chargeSource(charge, fromGrid) {
  if (!(charge > 0)) return null;
  const grid = fromGrid || 0;
  const share = grid / charge;
  if (grid < 100 || share < 0.2) return "pv";
  return share > 0.9 ? "grid" : "mixed";
}

/** Pattern of diagonal stripes in two colours (charging from PV and grid at once). */
function stripes(id, first, second) {
  return `<defs><pattern id="${id}" patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)"><rect width="3" height="6" fill="${first}"/><rect x="3" width="3" height="6" fill="${second}"/></pattern></defs>`;
}

/** A bar hanging from ``y`` with rounded lower corners. */
function roundedBottomBar(x, y, width, height) {
  const r = Math.min(4, width / 2, height);
  const end = y + height;
  return `M${x},${y} V${end - r} Q${x},${end} ${x + r},${end} H${x + width - r} Q${x + width},${end} ${x + width},${end - r} V${y} Z`;
}

function roundedTopBar(x, y, width, height) {
  const r = Math.min(4, width / 2, height);
  return `M${x},${y + height} V${y + r} Q${x},${y} ${x + r},${y} H${x + width - r} Q${x + width},${y} ${x + width},${y + r} V${y + height} Z`;
}

const STYLE = `
  /* Accent for text: the theme colour itself is too light on light backgrounds. */
  :host { --slems-accent: color-mix(in srgb, var(--primary-color) 62%, black); }
  :host([dark]) { --slems-accent: var(--primary-color); }
  /* The same for a saving (good) and a loss (bad) in the history tab. */
  :host { --slems-good: color-mix(in srgb, var(--success-color, #43a047) 70%, black);
    --slems-bad: color-mix(in srgb, var(--warning-color, #ffa600) 60%, black); }
  :host([dark]) { --slems-good: var(--success-color, #43a047); --slems-bad: var(--warning-color, #ffa600); }
  :host { display: block; min-height: 100%; background: var(--primary-background-color); color: var(--primary-text-color);
    font-family: var(--ha-font-family-body, system-ui, -apple-system, "Segoe UI", sans-serif); }
  .page { max-width: 1280px; margin: 0 auto; padding: 0 16px 24px; }
  header { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; min-height: 56px; }
  h1 { font-size: 20px; font-weight: 500; margin: 0 16px 0 0; }
  nav { display: flex; gap: 4px; flex-wrap: wrap; }
  nav button { background: none; border: none; color: var(--secondary-text-color); font: inherit; padding: 8px 12px;
    border-radius: 8px; cursor: pointer; }
  /* Phones: the tabs stay in one row and scroll sideways. */
  @media (max-width: 600px) {
    nav { flex: 1 1 100%; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; margin: 0 -16px; padding: 0 16px 4px; }
    nav::-webkit-scrollbar { display: none; }
    nav button { flex: none; white-space: nowrap; }
  }
  nav button.active { color: var(--slems-accent); background: color-mix(in srgb, var(--primary-color) 12%, transparent);
    box-shadow: inset 0 -2px 0 var(--primary-color); }
  .grid { display: grid; gap: 16px; margin-bottom: 16px; }
  .grid.two { grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); }
  .grid.cards { grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); }
  @media (max-width: 860px) { .grid.two { grid-template-columns: minmax(0, 1fr); } }
  .card { background: var(--card-background-color); border-radius: var(--ha-card-border-radius, 12px);
    border: 1px solid var(--divider-color); padding: 16px; box-sizing: border-box; min-width: 0; }
  h2 { font-size: 16px; font-weight: 500; margin: 0 0 12px; }
  .hint, .tick, .label, dt, .unit, .empty { color: var(--secondary-text-color); }
  .hint { font-size: 12px; }
  .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; }
  .tile { display: flex; flex-direction: column; gap: 4px; padding: 8px 0; border-bottom: 1px solid var(--divider-color); }
  .tile { min-width: 0; overflow-wrap: break-word; hyphens: auto; }
  .tile.wide { grid-column: 1 / -1; }
  .sim-layout { display: grid; grid-template-columns: minmax(0, 2fr) minmax(300px, 1fr); gap: 16px; align-items: start; }
  .sim-main, .sim-view { display: flex; flex-direction: column; gap: 16px; min-width: 0; }
  .sim-view[hidden] { display: none; }
  #simview { grid-column: 1 / -1; order: -2; }
  .sim-side h3, #simmetrics h3 { margin: 16px 0 8px; font-size: 14px; }
  .sim-group:first-child h3 { margin-top: 8px; }
  .sim-actions { display: flex; justify-content: flex-end; margin-top: 8px; }
  .sim-metrics td.changed { font-weight: 600; }
  .history { display: flex; flex-direction: column; gap: 16px; }
  .history-head { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }
  .history-head .hint { flex: 1 1 320px; margin: 0; }
  .history-parts { display: flex; flex-wrap: wrap; gap: 4px 24px; margin-top: 12px; font-size: 13px; }
  .history-tile-main { font-size: 20px; }
  .history-tile-main.good { color: var(--slems-good); font-weight: 500; }
  .history-tile-main.bad { color: var(--slems-bad); font-weight: 500; }
  .history-chart { display: block; width: 100%; }
  .history-chart text { font-size: 12px; fill: var(--secondary-text-color); }
  .history-chart text.value { fill: var(--primary-text-color); }
  /* Parts of the bars: a loss in another colour than the gain of the same part, small ones would be lost. */
  .part-battery { --gain: var(--c-battery); --loss: #e0343c; }
  .part-price { --gain: var(--primary-color); --loss: #d6409f; }
  .part-cap { --gain: #8479e0; --loss: #a8693a; }
  .part-power { --gain: color-mix(in srgb, var(--primary-color) 55%, black); --loss: #7d8794; }
  :host([dark]) .part-power { --gain: color-mix(in srgb, var(--primary-color) 50%, white); }
  .part-hold { --gain: #f59e0b; --loss: #f59e0b; }
  .history-chart .gain, .swatch-pair .gain { fill: var(--gain); }
  .history-chart .loss, .swatch-pair .loss { fill: var(--loss); }
  .swatch-pair { border-radius: 4px; overflow: hidden; flex: none; }
  .gain-sign, .loss-sign { fill: none; stroke: #fff; stroke-width: 1.7; stroke-linecap: round; }
  /* Dark signs on the light colours. */
  .part-hold .loss-sign, :host([dark]) .part-power .gain-sign { stroke: #10202b; }
  .history-hero { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 20px; margin: 4px 0 16px; }
  .history-hero-value { font-size: 40px; line-height: 1.1; font-weight: 500; font-variant-numeric: tabular-nums; }
  .history-hero-value.good { color: var(--slems-good); }
  .history-hero-value.bad { color: var(--slems-bad); }
  .history-hero-text { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .history-hero-label { font-size: 16px; }
  .history-hero-parts { border-top: 1px solid var(--divider-color); margin: 0 0 16px; padding-top: 8px; }
  .history-hero-parts > div { display: flex; justify-content: space-between; align-items: baseline; gap: 16px; max-width: 460px; padding: 3px 0; }
  .history-hero-parts b { font-weight: 500; white-space: nowrap; font-variant-numeric: tabular-nums; }
  .history-hero-part { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 8px; }
  .history-chart .running { opacity: 0.45; }
  .history-chart line { stroke: var(--divider-color); }
  .history-chart .peak, .swatch.history-peak { fill: var(--primary-color); background: var(--primary-color); }
  .history-chart .hatch { fill: var(--slems-good); }
  .history-chart .peak-prevented { stroke: var(--slems-good); }
  .swatch.history-prevented { background: repeating-linear-gradient(45deg, var(--slems-good) 0 2px, transparent 2px 4px);
    border: 1px solid var(--slems-good); box-sizing: border-box; }
  .history-chart .peak-harmless { fill: none; stroke: var(--secondary-text-color); stroke-dasharray: 4 3; }
  .swatch.history-harmless { border: 1px dashed var(--secondary-text-color); box-sizing: border-box; }
  .history-chart line.month-actual { stroke: var(--primary-text-color); stroke-width: 1.5; }
  .history-chart line.month-usual { stroke: var(--slems-good); stroke-width: 1.5; stroke-dasharray: 5 4; }
  .swatch.history-month-actual, .swatch.history-month-usual { width: 18px; height: 0; border-radius: 0; border-top: 2px solid var(--primary-text-color); }
  .swatch.history-month-usual { border-top: 2px dashed var(--slems-good); }
  .history-chart text.prevented { fill: var(--slems-good); }
  /* Over a line the values stay readable. */
  .history-chart text.value { paint-order: stroke; stroke: var(--card-background-color); stroke-width: 4px; }
  .history-table th, .history-table td { text-align: left; vertical-align: top; white-space: normal; padding: 8px; }
  .history-table thead th { vertical-align: bottom; }
  /* Narrow screens scroll the table sideways instead of breaking its chips. */
  .history-table { min-width: 960px; }
  .h-chip { white-space: nowrap; }
  .history-table tbody th { font-weight: 400; color: var(--primary-text-color); }
  .history-table tbody th button.link { padding: 0; font-weight: 500; text-align: left; }
  .history-table tbody tr[data-action] { cursor: pointer; }
  .history-table tbody tr[data-action]:hover > * { background: color-mix(in srgb, var(--primary-color) 5%, transparent); }
  .history .tiles + .tiles { margin-top: 12px; }
  .history-table tr.selected > * { background: color-mix(in srgb, var(--primary-color) 8%, transparent); }
  .history-table tr.sum > * { font-weight: 600; border-bottom: none; }
  .history-table .sub, .history-detail .sub { display: block; font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; }
  .history-table .loss { color: var(--warning-color, #c2570a); }
  .h-chip { display: inline-block; padding: 1px 8px; border-radius: 10px; font-size: 12px; font-weight: 500;
    color: var(--primary-text-color); background: color-mix(in srgb, var(--secondary-text-color) 14%, transparent); }
  .h-chip.h-ok { background: color-mix(in srgb, var(--success-color, #43a047) 22%, transparent); }
  .h-chip.h-mid { background: color-mix(in srgb, var(--warning-color, #ffa600) 30%, transparent); }
  .h-chip.h-bad { background: var(--error-color, #c62828); color: #fff; }
  .history-detail { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 16px 24px; }
  .history-detail h3 { margin: 0 0 4px; font-size: 14px; font-weight: 500; }
  .history-detail .sub { font-size: 13px; }
  .tariff-table th { white-space: normal; vertical-align: bottom; }
  .tariff-table tr.sum td { font-weight: 600; border-top: 1px solid var(--divider-color); }
  .tariff-table td .sub { display: block; font-size: 12px; color: var(--secondary-text-color); }
  .tariff-table th.side { font-weight: 400; font-size: 12px; color: var(--secondary-text-color); }
  .tariff-table .side-start { border-left: 1px solid var(--divider-color); }
  .tariff-table td.better { background: rgba(67, 160, 71, 0.12); }
  .tariff-table td.worse { background: rgba(229, 57, 53, 0.10); }
  .tariff-table td .sub.better { color: var(--success-color, #2e7d32); }
  .tariff-table td .sub.worse { color: var(--error-color, #c62828); }
  .hw-view { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--secondary-text-color); }
  .hw-view ha-icon.spin { --mdc-icon-size: 18px; animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .table-wrap.stale { opacity: 0.5; transition: opacity 0.2s; }
  .sim-note { margin: 0 0 12px; }
  .sim-metrics th { white-space: normal; }
  @media (max-width: 500px) {
    .sim-metrics th, .sim-metrics td { padding: 4px; font-size: 12px; white-space: normal; }
  }
  /* One column: the inputs first, chart and key figures below. */
  @media (max-width: 900px) { .sim-layout { grid-template-columns: 1fr; } .sim-side { order: -1; } }
  .card-setting { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--divider-color); }
  .tile .label { font-size: 12px; }
  .menu-wrap { position: relative; }
  .menu-button { background: none; border: none; cursor: pointer; color: var(--secondary-text-color); padding: 4px; line-height: 0;
    border-radius: 50%; }
  .menu-button:hover { background: color-mix(in srgb, var(--primary-text-color) 8%, transparent); }
  .menu { position: absolute; right: 0; top: 100%; z-index: 5; min-width: 240px; padding: 4px 0; border-radius: 8px;
    background: var(--card-background-color); box-shadow: 0 4px 16px rgba(0,0,0,0.3); border: 1px solid var(--divider-color); }
  .menu-item { display: block; width: 100%; text-align: left; background: none; border: none; font: inherit; font-size: 14px;
    color: var(--primary-text-color); padding: 10px 16px; cursor: pointer; }
  .menu-item:hover:not(:disabled) { background: color-mix(in srgb, var(--primary-color) 10%, transparent); }
  .menu-item:disabled { color: var(--secondary-text-color); cursor: not-allowed; }
  .info-box { display: flex; gap: 8px; align-items: center; margin: 4px 0 12px; padding: 8px 10px; border-radius: 8px; font-size: 13px;
    border: 1px solid var(--divider-color); background: color-mix(in srgb, var(--primary-color) 8%, transparent); }
  .info-box ha-icon { color: var(--primary-color); --mdc-icon-size: 18px; flex: none; }
  .info-box button { margin-left: auto; }
  #details dl { margin: 0 0 16px; min-width: 300px; }
  [data-more-info] { cursor: pointer; }
  .tile[data-more-info]:hover .value, dd[data-more-info]:hover, dt[data-more-info]:hover + dd, .soc[data-more-info]:hover span { color: var(--slems-accent); }
  .fbox[data-more-info], .fbox[data-action="battery-menu"] { cursor: pointer; }
  .fbox[data-more-info]:hover, .fbox[data-action="battery-menu"]:hover, .fbox[aria-expanded="true"] { border-color: var(--accent); }
  .flow-menu { position: absolute; z-index: 5; width: 240px; }
  .flow-menu .menu { top: 0; left: 0; right: 0; }
  .accuracy { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 8px 32px; margin-top: 12px; }
  .accuracy h3 { margin: 0 0 4px; font-size: 14px; font-weight: 500; }
  .tile .problem-value { display: flex; align-items: center; gap: 6px; color: var(--error-color, #d03b3b); }
  .tile .problem-value ha-icon { --mdc-icon-size: 20px; flex: none; }
  .setting .readonly { font-variant-numeric: tabular-nums; color: var(--secondary-text-color); white-space: nowrap; }
  .tile .value { font-size: 18px; }
  .tile .sub { font-size: 12px; color: var(--secondary-text-color); }
  .flow-root { position: relative; display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));
    grid-template-areas: ". top ." "left center right" "batteries batteries consumers";
    row-gap: 44px; column-gap: 16px; align-items: center; padding: 4px 0 8px; }
  .flow-root.no-consumers { grid-template-areas: ". top ." "left center right" "batteries batteries batteries"; }
  .flow-root.by-device { grid-template-areas: "top top top" "left center right" "batteries batteries consumers"; }
  .flow-root.by-device.no-consumers { grid-template-areas: "top top top" "left center right" "batteries batteries batteries"; }
  .flow-root.no-pv { grid-template-areas: "left center right" "batteries batteries consumers"; }
  .flow-root.no-pv.no-consumers { grid-template-areas: "left center right" "batteries batteries batteries"; }
  .fgroup { display: flex; flex-direction: column; align-items: center; row-gap: 40px; flex: 2 1 0; min-width: 0; max-width: 352px; }
  .fgroup > .fbox { flex: none; }
  .fgroup-parts { display: flex; justify-content: center; gap: 12px; width: 100%; }
  .fcell.batteries.stacked .fgroup { width: 100%; flex: none; }
  .fcell { display: flex; justify-content: center; gap: 12px; position: relative; z-index: 1; }
  .fcell.consumers, .fcell.batteries.stacked { flex-direction: column; align-items: center; }
  .fcell.top { grid-area: top; } .fcell.left { grid-area: left; } .fcell.center { grid-area: center; }
  .fcell.right { grid-area: right; } .fcell.batteries { grid-area: batteries; align-items: flex-start; }
  .fcell.consumers { grid-area: consumers; }
  .flow-lines { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; z-index: 0; }
  .fline-base { fill: none; stroke: var(--divider-color); stroke-width: 2; }
  .fline { fill: none; stroke-dasharray: 2 10; stroke-linecap: round; animation: fdash linear infinite; }
  .fline.reverse { animation-direction: reverse; }
  @keyframes fdash { to { stroke-dashoffset: -12; } }
  @media (prefers-reduced-motion: reduce) { .fline { animation: none; stroke-dasharray: none; } }
  .hub { width: 60px; height: 60px; display: block; }
  .hub-wrap { display: inline-block; }
  .hub-button { position: relative; background: none; border: none; padding: 0; cursor: pointer; border-radius: 14px; line-height: 0; }
  .hub-button:hover, .hub-button[aria-expanded="true"] { box-shadow: 0 0 0 3px color-mix(in srgb, var(--primary-color) 35%, transparent); }
  .hub-badge { position: absolute; top: -8px; right: -10px; width: 26px; height: 26px; border-radius: 50%; display: flex;
    align-items: center; justify-content: center; background: var(--info-color, #039be5); color: #fff;
    border: 2px solid var(--card-background-color); }
  .hub-badge[hidden] { display: none; }
  .hub-badge ha-icon { --mdc-icon-size: 16px; }
  .hub-wrap .menu { left: 50%; right: auto; transform: translateX(-50%); text-align: left; }
  #details dt.dl-section { grid-column: 1 / -1; font-weight: 500; margin-top: 12px; color: var(--primary-text-color); }
  @media (max-width: 500px) { .hub { width: 45px; height: 45px; } }
  .fbox { --accent: var(--divider-color); background: var(--card-background-color); border: 1px solid var(--divider-color);
    border-radius: 12px; padding: 10px 12px; min-width: 0; width: 100%; max-width: 170px; min-height: 104px;
    flex: 1 1 0; box-sizing: border-box; box-shadow: inset 0 3px 0 var(--accent); transition: opacity 0.2s;
    display: flex; flex-direction: column; }
  .fbox.pv { --accent: var(--c-pv); } .fbox.grid { --accent: var(--c-grid); } .fbox.house { --accent: var(--c-house); }
  .fbox.battery, .fbox.inverter { --accent: var(--c-battery); } .fbox.consumer { --accent: var(--c-consumer); }
  .fbox.disabled { opacity: 0.55; }
  .fbox-head { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .fbox-icon { display: inline-flex; align-items: center; justify-content: center; width: 28px; height: 28px; flex-shrink: 0;
    border-radius: 8px; background: color-mix(in srgb, var(--accent) 16%, transparent); }
  .fbox-icon ha-icon { --mdc-icon-size: 18px; color: var(--accent); }
  /* Up to two lines, so longer consumer names stay readable in narrow boxes. */
  .fbox-title { font-size: 12px; line-height: 1.25; color: var(--secondary-text-color); overflow: hidden;
    display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; overflow-wrap: anywhere; }
  .fbox-badge { margin-left: auto; flex-shrink: 0; font-size: 11px; line-height: 1; padding: 3px 6px; border-radius: 8px;
    color: var(--accent); background: color-mix(in srgb, var(--accent) 16%, transparent); font-weight: 500; }
  .fbox-badge[hidden] { display: none; }
  .fbox-value { font-size: 20px; font-weight: 500; margin-top: 6px; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .fbox-detail { font-size: 12px; color: var(--secondary-text-color); min-height: 16px; margin-top: auto; display: flex; align-items: center; gap: 4px; }
  .fbox-detail ha-icon { --mdc-icon-size: 16px; }
  .fbox-note { font-size: 12px; color: var(--info-color, #039be5); min-height: 16px; display: flex; align-items: center; gap: 4px; }
  .fbox-note[hidden] { display: none; }
  .fbox-note ha-icon { --mdc-icon-size: 14px; flex-shrink: 0; }
  .fbox-detail ha-icon[hidden] { display: none; }
  .fbox-soc { display: flex; align-items: center; gap: 6px; margin-top: 6px; font-size: 12px; }
  .fbox-soc .bar { flex: 1; height: 6px; border-radius: 3px; background: var(--divider-color); overflow: hidden; min-width: 40px; }
  .fbox-soc .bar div { height: 100%; border-radius: 3px; background: var(--c-battery); transition: width 0.4s; }
  @media (max-width: 600px) {
    .flow-root { column-gap: 8px; row-gap: 36px; }
    .fbox { padding: 8px; min-height: 96px; }
    .fbox-value { font-size: 16px; }
    .fbox-icon { width: 24px; height: 24px; }
  }
  .chart-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
  .chart-head h2 { margin-bottom: 2px; }
  button.link { background: none; border: none; color: var(--slems-accent); cursor: pointer; font: inherit; padding: 4px; }
  .chart-actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; justify-content: flex-end; }
  .segmented { display: inline-flex; border: 1px solid var(--divider-color); border-radius: 8px; overflow: hidden; }
  .segmented button { background: none; border: none; font: inherit; font-size: 13px; padding: 4px 12px; cursor: pointer;
    color: var(--secondary-text-color); }
  .segmented button + button { border-left: 1px solid var(--divider-color); }
  .segmented button.active { color: var(--slems-accent); background: color-mix(in srgb, var(--primary-color) 12%, transparent);
    box-shadow: inset 0 -2px 0 var(--primary-color); }
  .legend { display: flex; flex-wrap: wrap; gap: 4px 16px; margin: 12px 0 4px; font-size: 12px; color: var(--primary-text-color); }
  .legend-item { display: inline-flex; align-items: center; gap: 6px; background: none; border: none; padding: 2px 0;
    font: inherit; color: inherit; cursor: pointer; }
  span.legend-item { cursor: default; }
  .legend-item.part-off { color: var(--secondary-text-color); }
  .legend-item.part-off .swatch-pair { opacity: 0.4; }
  .legend-item.off { opacity: 0.4; text-decoration: line-through; }
  .chart-wrap { position: relative; }
  .lanes { margin-top: 8px; }
  .lanes-title { margin: 0 0 4px; font-size: 12px; font-weight: 500; color: var(--secondary-text-color); }
  .lanes-legend { display: flex; flex-wrap: wrap; gap: 4px 14px; margin-top: 2px; font-size: 11px; color: var(--secondary-text-color); }
  .lanes-legend > span { display: inline-flex; align-items: center; gap: 5px; }
  .chart { display: block; max-width: 100%; }
  .chart .tick, .price-chart .tick { font-size: 11px; fill: var(--secondary-text-color); font-variant-numeric: tabular-nums; }
  #daychart, #pricechart { position: relative; }
  svg.chart { touch-action: pan-y; }
  svg.price-chart { display: block; max-width: 100%; touch-action: pan-y; margin-top: 8px; }
  #pricechart:empty, #tariffs:empty { display: none; }
  .tooltip { position: absolute; z-index: 2; pointer-events: none; background: var(--card-background-color);
    border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; font-size: 12px;
    box-shadow: 0 2px 8px rgba(0,0,0,0.15); min-width: 180px; }
  .tooltip div { display: flex; align-items: center; gap: 6px; }
  .tooltip b { margin-left: auto; font-weight: 500; font-variant-numeric: tabular-nums; }
  .tt-title { font-weight: 500; margin-bottom: 4px; }
  .swatch { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
  .tooltip .swatch { margin: 0 2px; }
  .swatch-line { flex: none; }
  .table-wrap { overflow-x: auto; margin-top: 12px; }
  table { border-collapse: collapse; width: 100%; font-size: 13px; font-variant-numeric: tabular-nums; }
  th, td { text-align: right; padding: 4px 8px; border-bottom: 1px solid var(--divider-color); white-space: nowrap; }
  th:first-child, td:first-child { text-align: left; }
  th { color: var(--secondary-text-color); font-weight: 500; }
  .card-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .card-head h2 { margin: 0; }
  dl { display: grid; grid-template-columns: auto auto; gap: 6px 12px; margin: 12px 0 0; }
  dd { margin: 0; text-align: right; }
  /* A note below the rows, over the full width. */
  dd.dl-note { grid-column: 1 / -1; text-align: left; font-size: 12px; margin-top: 4px; }
  .soc { display: flex; align-items: center; gap: 8px; margin-top: 12px; }
  .soc-bar { flex: 1; height: 8px; border-radius: 4px; background: var(--divider-color); overflow: hidden; }
  .soc-bar div { height: 100%; background: var(--c-battery); border-radius: 4px; }
  .test-bar { display: block; height: 4px; margin-top: 6px; border-radius: 2px; background: var(--divider-color); overflow: hidden; }
  .test-bar span { display: block; height: 100%; background: var(--primary-color); }
  .chips { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
  .card-chips { justify-content: flex-start; margin-top: 6px; }
  .card-chips .chip { margin-left: 0; }
  dl.section-values { margin-top: 2px; }
  #confirm-extra:not(:empty) { margin-bottom: 20px; }
  dl .self-test-toggle { grid-column: 1 / -1; margin: 2px 0 0 auto; }
  .card.unavailable { opacity: 0.7; }
  .card.unavailable .switch span { cursor: not-allowed; }
  .unavailable-note { margin: 0 0 10px; font-size: 13px; }
  .unavailable-heading { grid-column: 1 / -1; margin: 12px 0 0; font-size: 16px; font-weight: 500; color: var(--secondary-text-color); }
  .settings-top { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: 16px; margin-bottom: 12px; }
  .settings-top-main { display: flex; align-items: flex-start; gap: 8px 16px; flex-wrap: wrap; }
  .settings-search { position: relative; flex: 0 1 360px; min-width: 200px; }
  .settings-search input { box-sizing: border-box; width: 100%; padding: 6px 30px 6px 10px; font: inherit; font-size: 14px;
    color: var(--primary-text-color); background: var(--card-background-color); border: 1px solid var(--divider-color); border-radius: 8px; }
  .settings-search input:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .settings-search input::-webkit-search-cancel-button { display: none; }
  .search-clear { position: absolute; right: 4px; top: 50%; transform: translateY(-50%); background: none; border: none;
    padding: 2px; cursor: pointer; color: var(--secondary-text-color); --mdc-icon-size: 18px; }
  .settings-search input:placeholder-shown + .search-clear { display: none; }
  .settings-view { flex: 1 1 320px; display: flex; justify-content: flex-end; gap: 8px; flex-wrap: wrap; }
  .search-hit { padding: 12px 0 16px; border-top: 1px solid var(--divider-color); }
  .search-hit:first-child { border-top: none; padding-top: 0; }
  .search-path { display: block; padding: 0; margin-bottom: 10px; font-size: 13px; font-weight: 500; text-align: left; }
  .search-hit .unavailable { opacity: 0.7; }
  .search-hits { max-width: 760px; }
  .cluster-heading { margin: 8px 0 10px; font-size: 18px; font-weight: 500; }
  .card.settings-cluster { margin-bottom: 16px; }
  .card.settings-cluster .cluster-heading { margin-top: 0; }
  .setting-block { border-top: 1px solid var(--divider-color); padding: 12px 0 16px; }
  .block-title { margin: 0 0 10px; font-size: 13px; font-weight: 500; text-transform: uppercase; letter-spacing: 0.04em;
    color: var(--secondary-text-color); }
  .settings-nav-layout { display: grid; grid-template-columns: 200px minmax(0, 1fr); gap: 16px; align-items: start; }
  .settings-nav { display: flex; flex-direction: column; gap: 2px; position: sticky; top: 8px; }
  .settings-nav button { background: none; border: none; border-radius: 8px; font: inherit; font-size: 14px; text-align: left;
    padding: 8px 12px; cursor: pointer; color: var(--primary-text-color); }
  .settings-nav button.active { color: var(--slems-accent); background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .settings-nav-layout .setting-block, .settings-cluster > .settings { max-width: 760px; }
  .settings-nav button.sub { padding-left: 28px; font-size: 13px; }
  .settings-nav-phone { display: none; flex-direction: column; gap: 8px; }
  .settings-nav-phone .nav-row { display: flex; flex-wrap: wrap; gap: 6px; }
  .settings-nav-phone .nav-sub { padding-top: 8px; border-top: 1px solid var(--divider-color); }
  .settings-nav-phone button { background: none; border: 1px solid var(--divider-color); border-radius: 16px; font: inherit;
    font-size: 14px; padding: 4px 12px; cursor: pointer; color: var(--primary-text-color); }
  .settings-nav-phone .nav-sub button { font-size: 13px; }
  .settings-nav-phone button.active { color: var(--slems-accent); border-color: var(--slems-accent);
    background: color-mix(in srgb, var(--primary-color) 12%, transparent); }
  .settings-nav-phone .nav-badge { margin-left: 6px; }
  .setting-suggest { display: block; margin-top: 2px; font-size: 12px; line-height: 1.35; color: var(--warning-color, #ffa600); }
  .setting-suggest.ok { display: inline-flex; margin: 0 0 0 4px; vertical-align: middle; color: var(--success-color, #43a047); }
  .setting-suggest.ok ha-icon, .setting-suggest.warn ha-icon { --mdc-icon-size: 16px; }
  .setting-suggest.warn { display: flex; gap: 4px; align-items: flex-start; }
  .setting-suggest.limit { display: flex; gap: 4px; align-items: flex-start; color: var(--info-color, #039be5); }
  .setting-suggest.limit ha-icon { --mdc-icon-size: 16px; flex: none; }
  .assistant-limits { margin-bottom: 16px; }
  .assistant-limits .setting-suggest.limit { font-size: 13px; margin-top: 8px; }
  .assistant-goal { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--secondary-text-color); }
  /* Like the segmented buttons beside it; the arrow from two gradients in the text colour. */
  .assistant-goal select { appearance: none; -webkit-appearance: none; font: inherit; font-size: 13px; line-height: inherit;
    color: var(--secondary-text-color); background-color: transparent; border: 1px solid var(--divider-color);
    border-radius: 8px; padding: 4px 30px 4px 12px; cursor: pointer;
    background-image: linear-gradient(45deg, transparent 50%, currentColor 50%), linear-gradient(135deg, currentColor 50%, transparent 50%);
    background-position: calc(100% - 15px) 55%, calc(100% - 10px) 55%; background-size: 5px 5px; background-repeat: no-repeat; }
  .assistant-goal select:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .assistant-goal select.active { color: var(--slems-accent); background-color: color-mix(in srgb, var(--primary-color) 12%, transparent);
    box-shadow: inset 0 -2px 0 var(--primary-color); }
  .assistant-goal ha-icon.spin { --mdc-icon-size: 18px; color: var(--secondary-text-color); animation: spin 1s linear infinite; }
  .assistant-goal option { color: var(--primary-text-color); background: var(--card-background-color); }
  .assistant-info { flex-basis: 100%; display: flex; justify-content: flex-end; align-items: center; gap: 4px 16px;
    flex-wrap: wrap; min-height: 28px; font-size: 13px; }
  .nav-badge { display: inline-block; min-width: 18px; padding: 0 6px; margin-left: 8px; border-radius: 9px; font-size: 12px;
    line-height: 18px; text-align: center; color: #fff; background: var(--warning-color, #ffa600); vertical-align: middle; }
  .suggest-actions { display: inline-flex; flex-wrap: wrap; gap: 0 4px; }
  .suggest-actions button.link { font-size: 12px; padding: 0 4px; }
  .setting-effective button.link { padding: 0; text-decoration: underline; }
  .feature-tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 8px; }
  .feature-tile { display: flex; flex-direction: column; gap: 4px; padding: 10px 12px; text-align: left; font: inherit;
    cursor: pointer; color: var(--primary-text-color); background: none; border: 1px solid var(--divider-color); border-radius: 8px; }
  .feature-tile:hover { border-color: var(--primary-color); }
  .feature-tile:focus-visible { outline: 2px solid var(--primary-color); outline-offset: 1px; }
  .feature-tile.on { border-left: 3px solid var(--slems-accent); }
  .feature-name { font-size: 14px; font-weight: 500; }
  .feature-state { font-size: 13px; color: var(--secondary-text-color); }
  .feature-tile.on .feature-state { color: var(--slems-accent); }
  .setting-effective { display: block; margin-top: 2px; font-size: 12px; color: var(--slems-accent); line-height: 1.35; }
  @media (max-width: 700px) {
    .settings-nav-layout { grid-template-columns: minmax(0, 1fr); }
    .settings-nav { display: none; }
    .settings-nav-phone { display: flex; }
    .settings-top { grid-template-columns: minmax(0, 1fr); }
    .settings-top > :first-child { display: none; }
    .settings-search { flex-basis: 100%; }
  }
  .chip { font-size: 11px; padding: 2px 8px; border-radius: 10px; border: 1px solid var(--divider-color);
    color: var(--secondary-text-color); margin-left: 4px; }
  .settings { display: flex; flex-direction: column; gap: 10px; }
  .setting { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
  .setting-extra { margin-top: 2px; }
  .setting-extra > :first-child { margin-top: 0; }
  .tile button.info, .setting button.info { background: none; border: none; padding: 0 0 0 4px; cursor: pointer; color: var(--secondary-text-color);
    vertical-align: middle; line-height: 0; }
  .tile button.info ha-icon, .setting button.info ha-icon { --mdc-icon-size: 16px; }
  .setting-note { display: flex; gap: 6px; align-items: flex-start; margin: 12px 0 0; font-size: 12px; line-height: 1.35;
    color: var(--secondary-text-color); }
  .setting-note ha-icon { --mdc-icon-size: 16px; flex: none; color: var(--warning-color, #fab219); }
  .setting-hint { display: block; margin-top: 4px; font-size: 12px; color: var(--secondary-text-color); line-height: 1.35; }
  .setting input[type=number] { width: 90px; font: inherit; padding: 4px 6px; border-radius: 6px; text-align: right;
    border: 1px solid var(--divider-color); background: var(--card-background-color); color: var(--primary-text-color); }
  .setting input[type=time] { font: inherit; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color); color-scheme: light dark; }
  .setting select { font: inherit; padding: 4px 6px; border-radius: 6px; border: 1px solid var(--divider-color);
    background: var(--card-background-color); color: var(--primary-text-color); max-width: 60%; }
  .card-setting .setting > span:first-child { min-width: 0; }
  .card-toggle { display: flex; align-items: center; gap: 4px; margin: 8px 0 -6px auto; font-size: 13px; }
  .card-toggle ha-icon { --mdc-icon-size: 18px; }
  .card-subheading { margin: 0 0 6px; font-size: 14px; font-weight: 500; color: var(--primary-text-color); }
  .self-test-checks { grid-column: 1 / -1; margin: 0; padding-left: 18px; font-size: 13px; color: var(--secondary-text-color); }
  dl .self-test-heading { grid-column: 1 / -1; margin: 10px 0 0; }
  .self-test-checks li { margin: 6px 0; }
  .self-test-checks b { color: var(--primary-text-color); font-weight: 500; }
  .self-test-checks .self-test-failed b { color: var(--error-color); }
  .self-test-checks .self-test-warning b, .self-test-checks .self-test-unclear b { color: var(--warning-color); }
  .card-subheading.disabled { color: var(--secondary-text-color); }
  .setting.disabled > span:first-child { color: var(--secondary-text-color); }
  .setting select:disabled { opacity: 0.5; }
  .setting select { flex-shrink: 0; }
  .card-setting select { min-width: 0; max-width: 55%; font-size: 14px; padding: 3px 4px; }
  .number { display: inline-flex; align-items: center; gap: 4px; white-space: nowrap; }
  .switch { position: relative; display: inline-block; width: 36px; height: 20px; flex-shrink: 0; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .switch span { position: absolute; inset: 0; background: var(--divider-color); border-radius: 10px; cursor: pointer; transition: background 0.2s; }
  .switch span::before { content: ""; position: absolute; width: 16px; height: 16px; left: 2px; top: 2px; border-radius: 50%;
    background: var(--card-background-color); transition: transform 0.2s; }
  .switch input:checked + span { background: var(--primary-color); }
  .switch input:checked + span::before { transform: translateX(16px); }
  dialog { border: none; border-radius: var(--ha-card-border-radius, 12px); padding: 24px; max-width: 420px;
    width: calc(100% - 32px); box-sizing: border-box; background: var(--card-background-color);
    color: var(--primary-text-color); box-shadow: 0 8px 24px rgba(0,0,0,0.3); }
  dialog::backdrop { background: rgba(0,0,0,0.4); }
  dialog p { color: var(--secondary-text-color); line-height: 1.4; margin: 0 0 20px; }
  .dialog-buttons { display: flex; justify-content: flex-end; gap: 8px; }
  button.danger, button.primary { background: var(--error-color, #d03b3b); color: #fff; border: none; border-radius: 8px;
    padding: 8px 16px; font: inherit; cursor: pointer; }
  button.primary { background: var(--primary-color); }
  .cells { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--divider-color); }
  .cells dl { margin-top: 0; }
  .cells dt .sub, #details dt .sub { display: block; font-size: 11px; }
  .muted { color: var(--secondary-text-color); }
  .status { display: inline-flex; align-items: center; gap: 2px; font-size: 12px; margin-left: 6px; }
  .status ha-icon { --mdc-icon-size: 16px; }
  .status.green ha-icon { color: #0ca30c; } .status.yellow ha-icon { color: #fab219; }
  .status.orange ha-icon { color: #ec835a; } .status.red ha-icon { color: #d03b3b; }
  .suggestion { display: grid; grid-template-columns: auto 1fr; gap: 6px 10px; margin-top: 12px; padding: 10px;
    border-radius: 8px; border: 1px solid #ec835a; background: color-mix(in srgb, #ec835a 10%, transparent); }
  .suggestion ha-icon { color: #ec835a; }
  .suggestion-text { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
  .suggestion-text span { color: var(--secondary-text-color); }
  .suggestion button { grid-column: 1 / -1; justify-self: end; }
  .balancing-run { display: flex; align-items: center; gap: 8px; margin-top: 12px; font-size: 13px; flex-wrap: wrap; }
  .balancing-run ha-icon { color: var(--c-battery); }
  .balancing-run button { margin-left: auto; }
  .start-balancing { margin-top: 8px; padding-left: 0; }
  .problem { display: flex; gap: 8px; align-items: flex-start; margin: 4px 0 12px; padding: 8px 10px; border-radius: 8px;
    font-size: 13px; border: 1px solid var(--error-color, #d03b3b); background: color-mix(in srgb, var(--error-color, #d03b3b) 10%, transparent); }
  .problem ha-icon { color: var(--error-color, #d03b3b); --mdc-icon-size: 18px; flex: none; }
  button:disabled { opacity: 0.5; cursor: not-allowed; }
  .balancing-hint { display: block; grid-column: 1 / -1; font-size: 12px; }
`;

// An open browser tab loads a newer module after an update of SLEMS while the
// element is already defined; the new version is used after a page reload.
if (!customElements.get("slems-panel")) {
  customElements.define("slems-panel", SlemsPanel);
}
