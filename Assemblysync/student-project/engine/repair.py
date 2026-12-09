"""Repair loop: turn one edge of the deadlock cycle into an ordering rule,
re-solve, re-simulate, keep the best candidate; repeat until the floor run
completes. Serial admission is the guaranteed fallback."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .detector import Edge, find_cycle
from .model import Lock, Plan, Rule, Scenario
from .simulator import SimResult, simulate
from .solver import solve


@dataclass
class State:
    plan: Plan
    sim: SimResult
    cycle: list[Edge] | None
    rules: list[Rule]
    fallback: bool = False
    tried: list[dict] = field(default_factory=list)  # candidates of the last step

    def to_dict(self) -> dict:
        return {
            "plan": self.plan.to_dict(),
            "sim": self.sim.to_dict(),
            "cycle": [e.to_dict() for e in self.cycle] if self.cycle else None,
            "rules": [r.to_dict() for r in self.rules],
            "fallback": self.fallback,
            "tried": self.tried,
        }


def evaluate(scn: Scenario, rules: list[Rule]) -> State | None:
    plan = solve(scn, rules)
    if plan is None:
        return None
    sim = simulate(scn, plan)
    return State(plan, sim, find_cycle(scn, plan, sim), list(rules))


def score(st: State) -> tuple:
    s = st.sim
    if s.completed:
        return (0, s.total_idle, s.makespan)
    return (1, -s.ops_done, -(s.freeze_time or 0))


def serial_state(scn: Scenario, rules: list[Rule]) -> State:
    """One part at a time, each step on its fastest machine. Always runs."""
    assign, start, end, t = {}, {}, {}, 0
    for p, steps in scn.parts.items():
        for s, opts in enumerate(steps):
            mc = min(opts, key=lambda k: (opts[k], k))
            assign[p, s], start[p, s] = mc, t
            t += opts[mc]
            end[p, s] = t
    order = {
        mc: sorted((o for o in assign if assign[o] == mc), key=lambda o: start[o])
        for mc in scn.machines
    }
    plan = Plan(assign, start, end, order, t + scn.assembly_time, 0, t)
    sim = simulate(scn, plan)
    plan.idle = sim.total_idle
    plan.idle_by_machine = dict(sim.idle_by_machine)
    return State(plan, sim, None, list(rules), fallback=True)


def candidates(scn: Scenario, st: State) -> list[list]:
    """One candidate per part in the cycle that may still wait between
    machines: lock it. If every part in the cycle is already locked, lock
    every remaining part (the exact floor model, which cannot deadlock)."""
    locked = {r.part for r in st.rules if isinstance(r, Lock)}
    free = [e.waiter for e in st.cycle if e.waiter not in locked]
    if free:
        return [[Lock(p)] for p in free]
    rest = [Lock(p) for p in scn.parts if p not in locked]
    return [rest] if rest else []


def repair_step(scn: Scenario, rules: list) -> State:
    current = evaluate(scn, rules)
    if current is None:
        return serial_state(scn, rules)
    if current.sim.completed:
        return current
    tried, best = [], None
    for rule in candidates(scn, current):
        cand = evaluate(scn, rules + rule)
        info = {"rules": [r.to_dict() for r in rule], "feasible": cand is not None}
        if cand is not None:
            info.update(
                completed=cand.sim.completed,
                idle=None if math.isinf(cand.sim.total_idle) else cand.sim.total_idle,
                makespan=cand.sim.makespan,
            )
            if best is None or score(cand) < score(best):
                best = cand
        tried.append(info)
    if best is None:
        st = serial_state(scn, rules)
    else:
        st = best
    st.tried = tried
    return st


def repair_all(scn: Scenario, rules: list, cap: int = 20) -> State:
    """Jump to the end of the loop: lock every part (the exact floor model,
    which cannot deadlock) in one solve. `cap=0` forces the serial fallback."""
    st = evaluate(scn, rules)
    if st is None:
        return serial_state(scn, rules)
    if st.sim.completed:
        return st
    if cap <= 0:
        return serial_state(scn, st.rules)
    locked = {r.part for r in rules if isinstance(r, Lock)}
    full = rules + [Lock(p) for p in scn.parts if p not in locked]
    done = evaluate(scn, full)
    if done is None or not done.sim.completed:
        return serial_state(scn, full)
    return done
