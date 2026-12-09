import math

import pytest

from engine.detector import find_cycle
from engine.model import Lock, Rule, Scenario, load_scenario
from engine.repair import evaluate, repair_all, repair_step
from engine.simulator import simulate
from engine.solver import solve

TOY_FIX = Rule(("P1", 1), ("P2", 0), "M2")


@pytest.fixture
def toy():
    return load_scenario("toy")


def scn(parts, machines=("M1", "M2"), assembly_time=0):
    return Scenario("t", "t", list(machines), parts, list(parts), assembly_time)


# ---- solver ---------------------------------------------------------------
def test_toy_solver(toy):
    plan = solve(toy, [])
    assert plan.makespan == 7
    assert plan.idle == 0
    assert plan.order["M1"] == [("P1", 0), ("P2", 1)]
    assert plan.order["M2"] == [("P2", 0), ("P1", 1)]


def test_rule_infeasible(toy):
    rules = [TOY_FIX, Rule(("P2", 0), ("P1", 1), "M2")]
    assert solve(toy, rules) is None


def test_unknown_scenario():
    with pytest.raises(KeyError):
        load_scenario("nope")


# ---- simulator ------------------------------------------------------------
def test_toy_freezes(toy):
    sim = simulate(toy, solve(toy, []))
    assert not sim.completed
    assert sim.freeze_time == 3
    assert sim.holds == {"M1": ("P1", 0), "M2": ("P2", 0)}
    assert math.isinf(sim.total_idle)


def test_repaired_toy(toy):
    sim = simulate(toy, solve(toy, [TOY_FIX]))
    assert sim.completed
    assert sim.makespan == 11
    assert sim.idle_by_machine == {"M1": 4, "M2": 0}


def test_blocked_time_counts_as_idle():
    # P1 finishes on M1 at 2 but M2 is busy with P2 until 5 -> M1 blocked 2..5
    s = scn({"P1": [{"M1": 2}, {"M2": 1}], "P2": [{"M2": 5}]})
    sim = simulate(s, solve(s, [Rule(("P2", 0), ("P1", 1), "M2")]))
    assert sim.completed
    assert any(seg.kind == "blocked" for seg in sim.segments)
    assert sim.idle_by_machine["M1"] >= 3


def test_revisit_same_machine():
    s = scn({"P1": [{"M1": 2}, {"M1": 3}], "P2": [{"M2": 1}]})
    sim = simulate(s, solve(s, []))
    assert sim.completed


def test_waits_for_planned_start(toy):
    plan = solve(toy, [TOY_FIX])
    plan.start[("P1", 0)] += 5
    plan.end[("P1", 0)] += 5
    sim = simulate(toy, plan)
    assert sim.completed
    first = [g for g in sim.segments if (g.part, g.step) == ("P1", 0)][0]
    assert first.start == 5


# ---- detector -------------------------------------------------------------
def test_toy_cycle(toy):
    plan = solve(toy, [])
    cycle = find_cycle(toy, plan, simulate(toy, plan))
    assert {(e.waiter, e.holder, e.machine, e.kind) for e in cycle} == {
        ("P1", "P2", "M2", "held"),
        ("P2", "P1", "M1", "held"),
    }


def test_no_cycle_when_completed(toy):
    plan = solve(toy, [TOY_FIX])
    assert find_cycle(toy, plan, simulate(toy, plan)) is None


# ---- repair ---------------------------------------------------------------
def test_toy_repair_step_locks_one_part(toy):
    state = repair_step(toy, [])
    assert state.rules in ([Lock("P1")], [Lock("P2")])
    assert len(state.tried) == 2


def test_toy_repair_all_idle_4(toy):
    state = repair_all(toy, [])
    assert set(state.rules) == {Lock("P1"), Lock("P2")}
    assert not state.fallback
    assert state.sim.completed
    assert state.sim.total_idle == 4
    assert state.sim.idle_by_machine == {"M1": 4, "M2": 0}
    assert state.sim.makespan == 11


def test_evaluate_reports_cycle(toy):
    state = evaluate(toy, [])
    assert state.cycle and not state.sim.completed


def test_contradictory_rules_fall_back(toy):
    # Contradictory rules make the solver infeasible: serial fallback, no crash.
    state = repair_all(toy, [TOY_FIX, Rule(("P2", 0), ("P1", 1), "M2")])
    assert state.fallback and state.sim.completed


def test_lock_all_never_deadlocks():
    from tools.make_scenario import generate
    from engine.model import scenario_from_dict

    s = scenario_from_dict(generate(1), "g")
    state = evaluate(s, [Lock(p) for p in s.parts])
    assert state.sim.completed


def test_rule_from_dict_roundtrip():
    for r in (TOY_FIX, Lock("P3")):
        assert Rule.from_dict(r.to_dict()) == r


def test_fallback_flagged(toy):
    state = repair_all(toy, [], cap=0)
    assert state.fallback
    assert state.sim.completed
