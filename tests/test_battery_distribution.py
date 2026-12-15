"""Tests for the distribution between several batteries."""

import pytest

from custom_components.slems.battery_distribution import (
    BatteryDistributor,
    BatteryUnit,
    LossModel,
    RotationSettings,
)
from custom_components.slems.efficiency import LossCurveLearner

SETTINGS = RotationSettings(
    soc_threshold_pct=5, min_interval_s=900, ramp_rate_w_per_s=100, ramp_max_s=30
)
# fixed 15 W, 4 %, 1e-5 per W: sharing pays off above about 1.7 kW
LOSSES = LossModel()


def unit(battery_id: str, soc: float, leaving: float | None = None) -> BatteryUnit:
    return BatteryUnit(battery_id, soc, 2500, 2500, LOSSES, leaving_fraction=leaving)


def settle(distributor, total, units, start=0.0, seconds=300, step=5, full_charge=None):
    """Call repeatedly so that ramps complete; return the last result."""
    result = None
    t = start
    while t <= start + seconds:
        result = distributor.distribute(total, units, SETTINGS, t, full_charge=full_charge)
        t += step
    return result


def test_low_power_uses_one_battery_with_highest_soc() -> None:
    result = settle(BatteryDistributor(), -600, [unit("a", 60), unit("b", 80)])
    assert result.selected == ("b",)
    assert result.power_w == {"a": 0, "b": pytest.approx(-600)}


def test_high_power_is_shared() -> None:
    result = settle(BatteryDistributor(), -3000, [unit("a", 60), unit("b", 80)])
    assert set(result.selected) == {"a", "b"}
    assert result.power_w["a"] == pytest.approx(-1500)
    assert result.power_w["b"] == pytest.approx(-1500)


def test_charging_prefers_lowest_soc() -> None:
    result = settle(BatteryDistributor(), 500, [unit("a", 60), unit("b", 80)])
    assert result.selected == ("a",)


def test_total_is_always_delivered() -> None:
    distributor = BatteryDistributor()
    units = [unit("a", 60), unit("b", 80)]
    settle(distributor, -600, units)
    # Sudden large load: b alone cannot deliver, a helps at once.
    result = distributor.distribute(-4000, units, SETTINGS, 400)
    assert sum(result.power_w.values()) == pytest.approx(-4000)


def test_rotation_after_threshold_with_smooth_transition() -> None:
    distributor = BatteryDistributor()
    settle(distributor, -600, [unit("a", 70), unit("b", 72)], seconds=995)
    # b discharged below a by more than 5 %: switch to a.
    units = [unit("a", 70), unit("b", 64)]
    first = distributor.distribute(-600, units, SETTINGS, 1000)
    assert first.selected == ("a",)
    # During the ramp both deliver, the sum stays constant.
    assert first.power_w["b"] < 0 and first.power_w["a"] < 0
    assert sum(first.power_w.values()) == pytest.approx(-600)
    later = settle(distributor, -600, units, start=1005, seconds=120)
    assert later.power_w == {"a": pytest.approx(-600), "b": 0}


def test_no_rotation_within_threshold_or_interval() -> None:
    distributor = BatteryDistributor()
    settle(distributor, -600, [unit("a", 70), unit("b", 72)])
    assert distributor.distribute(-600, [unit("a", 70), unit("b", 67)], SETTINGS, 400).selected == ("b",)
    distributor.distribute(-600, [unit("a", 70), unit("b", 60)], SETTINGS, 1000)  # rotates to a
    # a now drops below b quickly, but the minimum interval is not over.
    result = distributor.distribute(-600, [unit("a", 50), unit("b", 60)], SETTINGS, 1300)
    assert result.selected == ("a",)


def test_empty_battery_is_skipped() -> None:
    result = settle(BatteryDistributor(), -600, [unit("a", 0), unit("b", 30)])
    assert result.power_w["a"] == 0


def test_loss_curve_learning() -> None:
    learner = LossCurveLearner()
    model = LossModel(fixed_w=10, linear=0.03, quadratic_per_w=2e-5)
    for power in (300, 800, 1300, 1800, 2300):
        # The first sample after a change is not steady and is skipped.
        for _ in range(31):
            # discharging: DC side delivers AC plus losses
            learner.add(-power, -(power + model.loss(power)))
    learned = learner.model(LossModel())
    assert learned.loss(1000) == pytest.approx(model.loss(1000), rel=0.05)
    assert LossCurveLearner().model(LOSSES) is LOSSES


def _rotation_duration(total: float) -> float:
    """Seconds until a rotation has moved all power (5 s control steps)."""
    distributor = BatteryDistributor()
    settle(distributor, total, [unit("a", 70), unit("b", 72)], seconds=995)
    units = [unit("a", 70), unit("b", 60)]
    t = 1000.0
    while True:
        result = distributor.distribute(total, units, SETTINGS, t)
        if result.power_w["b"] == 0:
            return t - 995
        t += 5


def test_ramp_duration_follows_rate_with_maximum() -> None:
    # 100 W/s with 5 s steps: 400 W within one step, 1500 W in 15 s.
    assert _rotation_duration(-400) == 5
    assert _rotation_duration(-1500) == 15
    # A slow rate is capped by the maximum ramp time.
    settings = RotationSettings(5, 900, ramp_rate_w_per_s=10, ramp_max_s=30)
    distributor = BatteryDistributor()
    for t in range(0, 1000, 5):
        distributor.distribute(-600, [unit("a", 70), unit("b", 72)], settings, t)
    units = [unit("a", 70), unit("b", 60)]
    t = 1000
    while distributor.distribute(-600, units, settings, t).power_w["b"] != 0:
        t += 5
    # 10 W/s would take 60 s, the maximum limits it to 30 s.
    assert t - 995 == 30


def test_disabled_battery_ramps_out_with_remaining_fraction() -> None:
    distributor = BatteryDistributor()
    settle(distributor, -2000, [unit("a", 60), unit("b", 80)], seconds=100)
    # 1.2 s into the 5 s ramp-out: b keeps at most its remaining fraction.
    first = distributor.distribute(-2000, [unit("a", 60), unit("b", 80, 0.76)], SETTINGS, 102)
    assert -2000 * 0.76 / 1.76 <= first.power_w["b"] < 0
    assert sum(first.power_w.values()) == pytest.approx(-2000)
    later = distributor.distribute(-2000, [unit("a", 60), unit("b", 80, 0.0)], SETTINGS, 106)
    assert later.power_w == {"a": pytest.approx(-2000), "b": 0}


def test_leaving_battery_never_helps_out() -> None:
    distributor = BatteryDistributor()
    settle(distributor, -600, [unit("a", 60), unit("b", 80)], seconds=100)
    units = [unit("a", 60), unit("b", 80, leaving=0.5)]
    distributor.distribute(-600, units, SETTINGS, 110)
    result = distributor.distribute(-4000, units, SETTINGS, 115)
    assert result.power_w["b"] == 0
    assert result.power_w["a"] == -2500


def test_loss_curve_ignores_transients() -> None:
    learner = LossCurveLearner()
    for power in (500, 1500, 500, 1500) * 30:
        learner.add(-power, -power * 0.5)  # nonsense values during changes
    assert learner.bins == {}


def test_full_charge_battery_is_charged_first() -> None:
    distributor = BatteryDistributor()
    units = [unit("a", 30), unit("b", 60), unit("c", 70)]
    # The due battery has the highest SoC, normally charged last.
    result = distributor.distribute(3000, units, SETTINGS, 0.0, full_charge="c")
    assert result.power_w["c"] == 2500
    assert result.power_w["a"] + result.power_w["b"] == pytest.approx(500)
    result = distributor.distribute(1000, units, SETTINGS, 5.0, full_charge="c")
    assert result.power_w == {"a": 0, "b": 0, "c": 1000}


def below_min(battery_id: str, soc: float) -> BatteryUnit:
    return BatteryUnit(battery_id, soc, 2500, 2500, LOSSES, below_min_soc=True)


def test_charging_prefers_a_battery_below_its_minimum_soc() -> None:
    # b has the lower SoC, but a is below its (higher) minimum.
    result = settle(BatteryDistributor(), 200, [below_min("a", 20), unit("b", 10)])
    assert result.selected == ("a",)
    # Discharging is not affected.
    result = settle(BatteryDistributor(), -200, [below_min("a", 20), unit("b", 10)])
    assert result.selected == ("a",)
    result = settle(BatteryDistributor(), -200, [below_min("a", 10), unit("b", 20)])
    assert result.selected == ("b",)


def test_full_charge_waits_while_another_battery_is_below_its_minimum_soc() -> None:
    units = [below_min("a", 7.1), below_min("b", 9.6), unit("c", 12.8)]
    result = settle(BatteryDistributor(), 200, units, full_charge="c")
    assert result.power_w == {"a": pytest.approx(200), "b": 0, "c": 0}
    # The due battery itself below its minimum: charged first as before.
    units = [unit("a", 30), below_min("c", 8)]
    result = settle(BatteryDistributor(), 3000, units, full_charge="c")
    assert result.power_w["c"] == 2500


def test_rotation_to_a_battery_below_its_minimum_soc_ignores_the_threshold() -> None:
    distributor = BatteryDistributor()
    settle(distributor, 200, [unit("a", 13), unit("b", 14)])
    # b drops below its minimum while a charges; the gap stays under 5 %.
    units = [unit("a", 13), below_min("b", 11)]
    result = distributor.distribute(200, units, SETTINGS, 400.0)
    assert result.selected == ("b",)
    # The minimum rotation interval still applies.
    units = [below_min("a", 10), unit("b", 12)]
    result = distributor.distribute(200, units, SETTINGS, 500.0)
    assert result.selected == ("b",)
    result = distributor.distribute(200, units, SETTINGS, 1400.0)
    assert result.selected == ("a",)


def test_full_charge_battery_discharges_last() -> None:
    units = [unit("a", 30), unit("b", 20), unit("c", 95)]
    result = settle(BatteryDistributor(), -1500, units, full_charge="c")
    assert result.power_w["c"] == 0
    assert result.power_w["a"] + result.power_w["b"] == pytest.approx(-1500)
    # The others cannot deliver the power: it helps.
    result = settle(BatteryDistributor(), -6000, units, full_charge="c")
    assert result.power_w["c"] < 0


def test_charging_stages_base_target_then_full_charge() -> None:
    from dataclasses import replace

    def staged(battery_id: str, soc: float, target: float) -> object:
        return replace(unit(battery_id, soc), base_pct=20.0, target_pct=target)

    # Below the base the lowest first, even before the battery due for its full charge.
    units = [staged("a", 15, 30), staged("b", 12, 30), staged("c", 25, 90)]
    result = settle(BatteryDistributor(), 300, units, full_charge="c")
    assert result.selected == ("b",)
    # Above the base: the one furthest behind its target (c, 65 % behind).
    units = [staged("a", 22, 30), staged("b", 21, 30), staged("c", 25, 90)]
    result = settle(BatteryDistributor(), 300, units, full_charge="c")
    assert result.selected == ("c",)
    # All at their targets: the full charge first, the others the rest.
    units = [staged("a", 30, 30), staged("b", 31, 30), staged("c", 90, 90)]
    result = settle(BatteryDistributor(), 300, units, full_charge="c")
    assert result.power_w["c"] == pytest.approx(300)


def test_the_full_charge_keeps_its_turn_until_another_battery_is_clearly_behind() -> None:
    from dataclasses import replace

    def power_of_c(distributor: BatteryDistributor, t: float, soc_a: float, full_charge="c", **changes) -> float:
        units = [
            replace(unit("a", soc_a), base_pct=20.0, target_pct=23.5, **changes),
            replace(unit("b", 24), base_pct=20.0, target_pct=22.5),
            replace(unit("c", 50), base_pct=20.0, target_pct=23.5),
        ]
        return distributor.distribute(2000, units, SETTINGS, t, full_charge=full_charge).power_w["c"]

    distributor = BatteryDistributor()
    # Not its turn yet: a is below its target.
    assert power_of_c(distributor, 0, 23.4) == 0
    # Once all are there it gets the power and keeps it, also a little below the target.
    assert power_of_c(distributor, 5, 23.5) == 2000
    for t, soc in enumerate((23.4, 23.5, 23.0, 22.5), start=2):
        assert power_of_c(distributor, t * 5, soc) == 2000
    # More than 1 point behind: first back to the target.
    assert power_of_c(distributor, 60, 22.4) == 0
    assert power_of_c(distributor, 65, 23.4) == 0
    assert power_of_c(distributor, 70, 23.5) == 2000
    # Below the minimum state of charge at once.
    assert power_of_c(distributor, 75, 23.4, below_min_soc=True) == 0
    # Another battery due starts without the hold.
    distributor = BatteryDistributor()
    assert power_of_c(distributor, 0, 23.5) == 2000
    power_of_c(distributor, 5, 23.4, full_charge="b")
    assert distributor._full_first is None


def _speed_units(fast_s: float = 1.0, slow_s: float = 6.0):
    from custom_components.slems.battery_distribution import BatteryUnit

    return [
        BatteryUnit("fast", 50, 2500, 2500, response_s=fast_s),
        BatteryUnit("slow", 50, 2500, 2500, response_s=slow_s),
    ]


def _shared_settings():
    from custom_components.slems.battery_distribution import RotationSettings

    return RotationSettings(soc_threshold_pct=10, min_interval_s=0, ramp_rate_w_per_s=10_000, ramp_max_s=0.1)


def test_fast_battery_takes_a_change_first() -> None:
    from custom_components.slems.battery_distribution import BatteryDistributor

    dist = BatteryDistributor()
    units = _speed_units()
    # Settle at 3 kW discharging (both batteries share).
    for t in range(30):
        result = dist.distribute(-3000, units, _shared_settings(), float(t))
    assert result.power_w["slow"] == pytest.approx(-1500, abs=50)
    # A jump to 4 kW: the fast battery takes the extra kW at once.
    result = dist.distribute(-4000, units, _shared_settings(), 30.1)
    assert result.power_w["fast"] < -2400
    assert result.power_w["slow"] > -1600
    assert sum(result.power_w.values()) == pytest.approx(-4000)
    # Later the split is even again.
    for t in range(31, 70):
        result = dist.distribute(-4000, units, _shared_settings(), float(t))
    assert result.power_w["slow"] == pytest.approx(-2000, abs=50)


def test_no_battery_against_the_direction_of_the_total() -> None:
    from custom_components.slems.battery_distribution import BatteryDistributor

    dist = BatteryDistributor()
    units = _speed_units()
    for t in range(30):
        dist.distribute(-3000, units, _shared_settings(), float(t))
    # Suddenly a small surplus: nothing discharges while the total charges.
    result = dist.distribute(500, units, _shared_settings(), 30.1)
    assert all(power >= 0 for power in result.power_w.values())
    assert sum(result.power_w.values()) == pytest.approx(500)
    # A drop to 0.5 kW discharging: the fast one gives up first, never charges.
    for t in range(31, 70):
        dist.distribute(-3000, units, _shared_settings(), float(t))
    result = dist.distribute(-500, units, _shared_settings(), 70.1)
    assert all(power <= 0 for power in result.power_w.values())
    assert sum(result.power_w.values()) == pytest.approx(-500)


def test_similar_batteries_split_as_before() -> None:
    from custom_components.slems.battery_distribution import BatteryDistributor

    dist = BatteryDistributor()
    # Learning noise of similar batteries (0.7 s against 2.2 s) is not a difference.
    units = _speed_units(0.7, 2.2)
    for t in range(30):
        dist.distribute(-3000, units, _shared_settings(), float(t))
    result = dist.distribute(-4000, units, _shared_settings(), 30.1)
    assert result.power_w["fast"] == pytest.approx(result.power_w["slow"], abs=50)


def test_forced_charge_comes_first_whatever_the_direction() -> None:
    # Own PV above the highest output charges the plug-in battery 200 W anyway.
    plug_in = BatteryUnit("plug_in", 50, 600, 0, LOSSES, min_charge_w=200)
    units = [unit("a", 50), plug_in]
    result = settle(BatteryDistributor(), -500, units)
    assert result.power_w["plug_in"] == 200
    assert result.power_w["a"] == pytest.approx(-700)
    result = settle(BatteryDistributor(), 500, units)
    assert result.power_w["plug_in"] >= 200
    assert sum(result.power_w.values()) == pytest.approx(500)


def test_a_battery_at_its_target_only_helps_out_above_the_peak_threshold() -> None:
    """The evening of 2026-12-01: one battery at 58 %, two at 23 % just below
    their targets; at 3.2 kW the load was shared equally for the lower loss
    and the two fell below their base."""
    from dataclasses import replace

    def staged(battery_id: str, soc: float) -> BatteryUnit:
        return replace(unit(battery_id, soc), base_pct=20.0, target_pct=25.0)

    def spared(total: float, units: list[BatteryUnit], **kwargs) -> dict[str, float]:
        distributor = BatteryDistributor()
        result = None
        for t in range(0, 300, 5):
            result = distributor.distribute(total, units, SETTINGS, float(t), spare_reserve=True, **kwargs)
        return result.power_w

    units = [staged("a", 58), staged("b", 23), staged("c", 23.5)]
    # What the one above its target can deliver, it delivers alone, also where sharing loses less.
    assert spared(-2400, units) == {"a": pytest.approx(-2400), "b": 0, "c": 0}
    # More: it runs at its maximum, the others take only the rest.
    power = spared(-3200, units)
    assert power["a"] == pytest.approx(-2500)
    assert power["b"] + power["c"] == pytest.approx(-700)
    # Without the flag (peaks are covered, or no peak shaving): shared as before.
    shared = settle(BatteryDistributor(), -3200, units).power_w
    assert shared == {name: pytest.approx(-3200 / 3) for name in "abc"}
    # Two above their targets share between themselves.
    power = spared(-3200, [staged("a", 58), staged("b", 40), staged("c", 23)])
    assert power == {"a": pytest.approx(-1600), "b": pytest.approx(-1600), "c": 0}
    # None above its target, or no targets at all: as before.
    power = spared(-3200, [staged("a", 25), staged("b", 23), staged("c", 23.5)])
    assert sum(power.values()) == pytest.approx(-3200) and power["a"] > -2500
    power = spared(-3200, [unit("a", 58), unit("b", 23)])
    assert power == {"a": pytest.approx(-1600), "b": pytest.approx(-1600)}
    # The battery due for its full charge is still spared first.
    power = spared(-1500, [staged("a", 58), staged("b", 23), staged("c", 95)], full_charge="c")
    assert power == {"a": pytest.approx(-1500), "b": 0, "c": 0}
    # Charging is not affected.
    assert sum(spared(600, units).values()) == pytest.approx(600)


def test_full_charge_battery_is_not_spared_for_batteries_at_their_target() -> None:
    """The evening of 2026-12-11: the battery due for its full charge at 48 %,
    the two others at their targets of 24 %. They covered the house alone and
    ran empty, the energy for a peak was left in one battery."""
    from dataclasses import replace

    def staged(battery_id: str, soc: float) -> BatteryUnit:
        return replace(unit(battery_id, soc), base_pct=20.0, target_pct=24.0)

    def powers(total: float, units: list[BatteryUnit], spare_reserve: bool = True) -> dict[str, float]:
        distributor = BatteryDistributor()
        result = None
        for t in range(0, 300, 5):
            result = distributor.distribute(
                total, units, SETTINGS, float(t), full_charge="a", spare_reserve=spare_reserve
            )
        return result.power_w

    units = [staged("a", 48), staged("b", 24), staged("c", 23.5)]
    assert powers(-1500, units) == {"a": pytest.approx(-1500), "b": 0, "c": 0}
    # More than it delivers: the others help with the rest.
    power = powers(-3200, units)
    assert power["a"] == pytest.approx(-2500)
    assert power["b"] + power["c"] == pytest.approx(-700)
    # One of the others above its target: that one alone, the one due is spared.
    power = powers(-1500, [staged("a", 48), staged("b", 40), staged("c", 23.5)])
    assert power == {"a": 0, "b": pytest.approx(-1500), "c": 0}
    # No energy kept for peaks: spared as before.
    power = powers(-1500, units, spare_reserve=False)
    assert power["a"] == 0 and power["b"] + power["c"] == pytest.approx(-1500)


def test_full_charge_battery_is_not_spared_for_batteries_the_bms_stopped() -> None:
    """Empty batteries limited after a first BMS stop do not deliver: counted
    on, they got the power, and the battery due for its full charge only
    jumped in for seconds whenever the total rose above what they may give."""
    from dataclasses import replace

    def stopped(battery_id: str, limit_w: float) -> BatteryUnit:
        return replace(unit(battery_id, 12.9), max_discharge_w=limit_w, bms_stopped=True)

    units = [unit("a", 48), stopped("b", 835), stopped("c", 1074)]
    for total in (-1500, -1900, -2300):
        result = settle(BatteryDistributor(), total, units, full_charge="a")
        assert result.power_w["a"] == pytest.approx(total)
    # One of the others delivers: the one due is spared.
    result = settle(BatteryDistributor(), -1500, [unit("a", 48), unit("b", 30), stopped("c", 1074)], full_charge="a")
    assert result.power_w["a"] == 0 and result.power_w["b"] == pytest.approx(-1500)
